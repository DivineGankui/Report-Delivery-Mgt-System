
# =========================================================
# DATUS REPORTCONNECT
# DATUS INTERNATIONAL SCHOOL
# INTELLIGENT REPORT DELIVERY AND EMAIL SENDING ENGINE
#
# FILE: core/delivery_service.py
# =========================================================


# =========================================================
# 01. IMPORTS
# =========================================================

import hashlib
import logging
import smtplib

from django.conf import settings

from django.core.exceptions import (
    ValidationError,
    PermissionDenied,
)

from django.core.validators import validate_email
from django.core.mail import EmailMessage

from django.db import transaction, DatabaseError
from django.utils import timezone

from .models import (
    AcademicReport,
    AcademicYear,
    ReportDelivery,
    EmailBatch,
    EmailLog,
    Enrollment,
    Student,
    TeacherAssignment,
)


logger = logging.getLogger(__name__)


# =========================================================
# 02. DELIVERY CONFIGURATION
# =========================================================

MAX_REPORT_SIZE = 20 * 1024 * 1024

ELIGIBLE_STATUSES = {
    "NOT_SENT",
    "FAILED",
    "NEW_RECIPIENT",
    "REPORT_UPDATED",
}

REVIEW_STATUSES = {
    "SENDING",
    "UNKNOWN",
    "LEGACY_REVIEW",
}


# =========================================================
# 03. NORMALISE EMAIL ADDRESS
# =========================================================

def normalize_email(email):

    email = (email or "").strip()

    if not email:
        return ""

    validate_email(email)

    local_part, domain = email.rsplit("@", 1)

    return f"{local_part}@{domain.lower()}"


# =========================================================
# 04. RETRIEVE CURRENT PARENT EMAIL ADDRESSES
# =========================================================

def get_parent_recipients(enrollment):

    recipients = []
    seen = set()

    addresses = [
        enrollment.parent_email,
        enrollment.second_parent_email,
    ]

    for address in addresses:

        try:

            email = normalize_email(address)

        except ValidationError:

            continue

        if email and email not in seen:

            recipients.append(email)
            seen.add(email)

    return recipients


# =========================================================
# 05. READ AND VALIDATE REPORT PDF
# =========================================================

def read_report_pdf(report):

    if not report.pdf:

        raise ValueError(
            "This academic report has no PDF file."
        )

    with report.pdf.storage.open(
        report.pdf.name,
        "rb"
    ) as pdf_file:

        content = pdf_file.read(
            MAX_REPORT_SIZE + 1
        )

    if not content:

        raise ValueError(
            "The report PDF is empty."
        )

    if len(content) > MAX_REPORT_SIZE:

        raise ValueError(
            "The report exceeds the maximum file size."
        )

    if not content.startswith(b"%PDF-"):

        raise ValueError(
            "The report is not a valid PDF file."
        )

    return content


# =========================================================
# 06. GENERATE REPORT FINGERPRINT
# =========================================================

def get_report_fingerprint(report):

    content = read_report_pdf(report)

    return hashlib.sha256(
        content
    ).hexdigest()


# =========================================================
# 07. RETRIEVE CURRENT VERIFIED REPORT
# =========================================================

def get_verified_report(enrollment):

    if not enrollment.active:

        return None

    term = enrollment.academic_year.open_term
    if not term:
        return None

    latest_report = enrollment.reports.filter(term=term).order_by(
        "-uploaded_at",
        "-pk"
    ).first()

    if latest_report is None:

        return None

    if latest_report.status != AcademicReport.Status.VERIFIED:

        return None

    return latest_report


# =========================================================
# 08. RETRIEVE DELIVERY RECORD
# =========================================================

def get_delivery_record(
    report,
    recipient,
    fingerprint
):

    recipient = normalize_email(recipient)

    return ReportDelivery.objects.filter(
        report=report,
        enrollment_id=report.enrollment_id,
        recipient=recipient,
        report_fingerprint=fingerprint
    ).first()


# =========================================================
# 09. CHECK SUCCESSFUL PREVIOUS DISTRIBUTION
# =========================================================

def has_successful_delivery(
    report,
    recipient,
    fingerprint
):

    return get_recipient_status(
        report,
        recipient,
        fingerprint
    ) == "SENT"


# =========================================================
# 10. CHECK HISTORICAL EMAIL RECORDS
# =========================================================

def has_legacy_success(report, recipient):

    recipient = normalize_email(recipient)

    historical_records = ReportDelivery.objects.filter(
        report=report,
        recipient=recipient,
        report_fingerprint="LEGACY"
    )

    if historical_records.filter(
        status=ReportDelivery.Status.UNKNOWN
    ).exists():

        return True

    if historical_records.filter(
        last_sent_at__isnull=False
    ).exists():

        return True

    # Historical logs without a corresponding tracking
    # record must be treated conservatively.

    tracked_records = ReportDelivery.objects.filter(
        report=report,
        recipient=recipient
    ).exclude(
        report_fingerprint="LEGACY"
    )

    if tracked_records.exists():

        return False

    previous_addresses = EmailLog.objects.filter(
        report=report,
        status__in=[
            EmailLog.Status.SENT,
            EmailLog.Status.PENDING,
        ]
    ).values_list(
        "recipient",
        flat=True
    )

    for address in previous_addresses:

        try:

            if normalize_email(address) == recipient:

                return True

        except ValidationError:

            continue

    return False


# =========================================================
# 11. DETERMINE INDIVIDUAL RECIPIENT STATUS
# =========================================================

def get_recipient_status(
    report,
    recipient,
    fingerprint
):

    recipient = normalize_email(recipient)

    delivery = get_delivery_record(
        report,
        recipient,
        fingerprint
    )

    recipient_history = ReportDelivery.objects.filter(
        report__term=report.term,
        enrollment_id=report.enrollment_id,
        recipient=recipient
    ).exclude(
        report_fingerprint="LEGACY"
    )


    # -----------------------------------------------------
    # 11.1 CHECK ACTIVE DISTRIBUTION
    # -----------------------------------------------------

    if recipient_history.filter(
        status=ReportDelivery.Status.SENDING
    ).exists():

        return "SENDING"


    # -----------------------------------------------------
    # 11.2 CHECK UNCERTAIN DISTRIBUTION
    # -----------------------------------------------------

    if recipient_history.filter(
        status=ReportDelivery.Status.UNKNOWN
    ).exists():

        return "UNKNOWN"


    # -----------------------------------------------------
    # 11.3 CHECK PREVIOUS SUCCESSFUL DELIVERY
    # -----------------------------------------------------

    successful_history = recipient_history.filter(
        last_sent_at__isnull=False
    )

    if successful_history.filter(
        report_fingerprint=fingerprint
    ).exists():

        return "SENT"


    # -----------------------------------------------------
    # 11.4 CHECK HISTORICAL DISTRIBUTION
    # -----------------------------------------------------

    if not successful_history.exists():

        if has_legacy_success(report, recipient):

            return "LEGACY_REVIEW"


    # -----------------------------------------------------
    # 11.5 CHECK FAILED DELIVERY
    # -----------------------------------------------------

    if delivery:

        if delivery.status == ReportDelivery.Status.FAILED:

            return "FAILED"


    # -----------------------------------------------------
    # 11.6 CHECK UPDATED REPORT
    # -----------------------------------------------------

    if successful_history.exists():

        return "REPORT_UPDATED"


    # -----------------------------------------------------
    # 11.7 CHECK NEW OR CHANGED PARENT EMAIL
    # -----------------------------------------------------

    previous_success = ReportDelivery.objects.filter(
        report__term=report.term,
        enrollment_id=report.enrollment_id,
        last_sent_at__isnull=False
    ).exists()

    if previous_success:

        return "NEW_RECIPIENT"


    # -----------------------------------------------------
    # 11.8 DEFAULT UNSENT STATUS
    # -----------------------------------------------------

    return "NOT_SENT"


# =========================================================
# 12. RETRIEVE UNSENT RECIPIENTS
# =========================================================

def get_unsent_recipients(
    report,
    fingerprint=None
):

    if not report.enrollment.active:

        return []

    current_report = get_verified_report(
        report.enrollment
    )

    if current_report is None:

        return []

    if current_report.pk != report.pk:

        return []

    if fingerprint is None:

        fingerprint = get_report_fingerprint(
            report
        )

    recipients = get_parent_recipients(
        report.enrollment
    )

    unsent_recipients = []

    for recipient in recipients:

        status = get_recipient_status(
            report,
            recipient,
            fingerprint
        )

        if status in ELIGIBLE_STATUSES:

            unsent_recipients.append(
                recipient
            )

    return unsent_recipients


# =========================================================
# 13. STUDENT DISTRIBUTION SUMMARY
# =========================================================

def get_student_delivery_summary(enrollment):

    summary = {
        "enrollment": enrollment,
        "student": enrollment.student,
        "report": None,
        "fingerprint": "",
        "recipients": [],
        "sent_count": 0,
        "unsent_count": 0,
        "failed_count": 0,
        "review_count": 0,
        "total_recipients": 0,
        "status": "NOT_READY",
        "can_send": False,
    }


    # -----------------------------------------------------
    # 13.1 RETRIEVE VERIFIED REPORT
    # -----------------------------------------------------

    report = get_verified_report(
        enrollment
    )

    if report is None:

        return summary

    summary["report"] = report


    # -----------------------------------------------------
    # 13.2 RETRIEVE PARENT EMAIL ADDRESSES
    # -----------------------------------------------------

    recipients = get_parent_recipients(
        enrollment
    )

    summary["total_recipients"] = len(
        recipients
    )

    if not recipients:

        summary["status"] = "NO_EMAIL"

        return summary


    # -----------------------------------------------------
    # 13.3 GENERATE REPORT FINGERPRINT
    # -----------------------------------------------------

    try:

        fingerprint = get_report_fingerprint(
            report
        )

    except (OSError, ValueError):

        summary["status"] = "FILE_ERROR"

        return summary

    summary["fingerprint"] = fingerprint


    # -----------------------------------------------------
    # 13.4 CHECK INDIVIDUAL RECIPIENTS
    # -----------------------------------------------------

    for recipient in recipients:

        status = get_recipient_status(
            report,
            recipient,
            fingerprint
        )

        summary["recipients"].append({
            "email": recipient,
            "status": status,
            "can_send": status in ELIGIBLE_STATUSES,
            "can_resend": status == "SENT",
        })

        if status == "SENT":

            summary["sent_count"] += 1

        elif status == "FAILED":

            summary["failed_count"] += 1
            summary["unsent_count"] += 1

        elif status in REVIEW_STATUSES:

            summary["review_count"] += 1

        else:

            summary["unsent_count"] += 1


    # -----------------------------------------------------
    # 13.5 DETERMINE OVERALL STUDENT STATUS
    # -----------------------------------------------------

    if (
        summary["sent_count"]
        == summary["total_recipients"]
    ):

        summary["status"] = "SENT"

    elif summary["review_count"] > 0:

        summary["status"] = "REQUIRES_REVIEW"

    elif summary["sent_count"] > 0:

        summary["status"] = "PARTIAL"

    elif (
        summary["failed_count"] > 0
        and summary["failed_count"]
        == summary["unsent_count"]
    ):

        summary["status"] = "FAILED"

    else:

        summary["status"] = "NOT_SENT"

    summary["can_send"] = (
        summary["unsent_count"] > 0
    )

    return summary


# =========================================================
# 14. CLASS DISTRIBUTION SUMMARY
# =========================================================

def get_class_delivery_summary(
    school_class,
    academic_year
):

    enrollments = Enrollment.objects.filter(
        school_class=school_class,
        academic_year=academic_year,
        active=True
    ).select_related(
        "student",
        "school_class",
        "academic_year"
    ).order_by(
        "student__full_name"
    )

    students = []

    totals = {
        "total_students": 0,
        "sent_students": 0,
        "unsent_students": 0,
        "partial_students": 0,
        "failed_students": 0,
        "review_students": 0,
        "not_ready_students": 0,
        "sendable_students": 0,
        "sent_recipients": 0,
        "unsent_recipients": 0,
        "review_recipients": 0,
        "failed_recipients": 0,
    }

    for enrollment in enrollments:

        summary = get_student_delivery_summary(
            enrollment
        )

        students.append(summary)

        totals["total_students"] += 1

        totals["sent_recipients"] += (
            summary["sent_count"]
        )

        totals["unsent_recipients"] += (
            summary["unsent_count"]
        )

        totals["review_recipients"] += (
            summary["review_count"]
        )

        totals["failed_recipients"] += (
            summary["failed_count"]
        )

        if summary["can_send"]:

            totals["sendable_students"] += 1

        status = summary["status"]

        if status == "SENT":

            totals["sent_students"] += 1

        elif status == "PARTIAL":

            totals["partial_students"] += 1

        elif status == "FAILED":

            totals["failed_students"] += 1

        elif status == "NOT_SENT":

            totals["unsent_students"] += 1

        elif status == "REQUIRES_REVIEW":

            totals["review_students"] += 1

        else:

            totals["not_ready_students"] += 1

    return {
        "students": students,
        "totals": totals,
    }


# =========================================================
# 15. VALIDATE DISTRIBUTION PERMISSIONS
# =========================================================

def validate_delivery_access(user, enrollment):

    if not user.is_authenticated:

        raise PermissionDenied(
            "Authentication is required."
        )

    if not user.is_active:

        raise PermissionDenied(
            "This account is inactive."
        )

    if user.is_superuser or user.role == "ADMIN":

        return True

    has_access = TeacherAssignment.objects.filter(
        teacher=user,
        school_class_id=enrollment.school_class_id,
        academic_year_id=enrollment.academic_year_id
    ).exists()

    if not has_access:

        raise PermissionDenied(
            "You are not assigned to this class."
        )

    return True


# =========================================================
# 16. VALIDATE EMAIL CONTENT
# =========================================================

def validate_email_content(subject, message):

    subject = (subject or "").strip()
    message = (message or "").strip()

    if not subject:

        raise ValidationError(
            "Email subject is required."
        )

    if len(subject) > 200:

        raise ValidationError(
            "Email subject must not exceed 200 characters."
        )

    if "\n" in subject or "\r" in subject:

        raise ValidationError(
            "Invalid email subject."
        )

    if not message:

        raise ValidationError(
            "Email message is required."
        )

    return subject, message


# =========================================================
# 17. CREATE EMAIL DISTRIBUTION BATCH
# =========================================================

@transaction.atomic
def create_delivery_batch(
    school_class,
    academic_year,
    user,
    subject,
    message
):

    subject, message = validate_email_content(
        subject,
        message
    )

    if not user.is_authenticated or not user.is_active:

        raise PermissionDenied

    if not (
        user.is_superuser
        or user.role == "ADMIN"
    ):

        if not TeacherAssignment.objects.filter(
            teacher=user,
            school_class=school_class,
            academic_year=academic_year
        ).exists():

            raise PermissionDenied

    active_year = AcademicYear.objects.select_for_update().get(pk=academic_year.pk)
    if not active_year.open_term or active_year.open_term != academic_year.open_term:
        raise ValidationError("The active term changed. Preview the reports again.")

    return EmailBatch.objects.create(
        term=active_year.open_term,
        school_class=school_class,
        academic_year=academic_year,
        initiated_by=user,
        subject=subject,
        message=message,
        status=EmailBatch.Status.SENDING
    )


# =========================================================
# 18. RESERVE INDIVIDUAL EMAIL DELIVERY
# =========================================================

def reserve_report_delivery(
    enrollment,
    recipient,
    batch,
    user,
    expected_report_id,
    expected_fingerprint,
    allow_resend=False
):

    recipient = normalize_email(recipient)

    if not recipient:

        raise ValidationError(
            "Recipient email is required."
        )

    if transaction.get_connection().in_atomic_block:

        raise RuntimeError(
            "Email delivery must run outside an existing "
            "database transaction."
        )

    with transaction.atomic():

        # -------------------------------------------------
        # 18.1 LOCK STUDENT AND ENROLMENT RECORDS
        # -------------------------------------------------

        Student.objects.select_for_update().get(
            pk=enrollment.student_id
        )

        enrollment = Enrollment.objects.select_for_update().get(
            pk=enrollment.pk
        )

        validate_delivery_access(
            user,
            enrollment
        )

        if not enrollment.active:

            return {
                "status": "SKIPPED",
                "reason": "Inactive enrolment.",
            }


        # -------------------------------------------------
        # 18.2 VALIDATE EMAIL BATCH
        # -------------------------------------------------

        batch = EmailBatch.objects.select_for_update().get(
            pk=batch.pk
        )

        if (
            not batch.term
            or batch.term != enrollment.academic_year.open_term
            or batch.school_class_id
            != enrollment.school_class_id

            or batch.academic_year_id
            != enrollment.academic_year_id

            or batch.initiated_by_id
            != user.pk

            or batch.status
            != EmailBatch.Status.SENDING
        ):

            raise PermissionDenied(
                "Invalid distribution batch."
            )


        # -------------------------------------------------
        # 18.3 VALIDATE CURRENT RECIPIENT
        # -------------------------------------------------

        if recipient not in get_parent_recipients(
            enrollment
        ):

            return {
                "status": "SKIPPED",
                "reason": "Recipient email has changed.",
            }


        # -------------------------------------------------
        # 18.4 RETRIEVE VERIFIED REPORT
        # -------------------------------------------------

        report = get_verified_report(
            enrollment
        )

        if report is None:

            return {
                "status": "SKIPPED",
                "reason": "No current verified report.",
            }

        if report.pk != expected_report_id:

            return {
                "status": "SKIPPED",
                "reason": "Report has changed. Review again.",
            }


        # -------------------------------------------------
        # 18.5 READ EXACT PDF CONTENT
        # -------------------------------------------------

        try:

            pdf_content = read_report_pdf(
                report
            )

        except (OSError, ValueError):

            return {
                "status": "FAILED",
                "reason": "Unable to read report PDF.",
            }

        fingerprint = hashlib.sha256(
            pdf_content
        ).hexdigest()

        if fingerprint != expected_fingerprint:

            return {
                "status": "SKIPPED",
                "reason": "Report content has changed.",
            }


        # -------------------------------------------------
        # 18.6 CHECK DELIVERY STATUS
        # -------------------------------------------------

        status = get_recipient_status(
            report,
            recipient,
            fingerprint
        )

        if status in REVIEW_STATUSES:

            return {
                "status": "REVIEW",
                "reason": "Previous delivery requires review.",
            }

        if status == "SENT" and not allow_resend:

            return {
                "status": "SKIPPED",
                "reason": "Report already sent.",
            }

        if (
            status not in ELIGIBLE_STATUSES
            and not (
                status == "SENT"
                and allow_resend
            )
        ):

            return {
                "status": "SKIPPED",
                "reason": "Recipient is not eligible.",
            }


        # -------------------------------------------------
        # 18.7 CREATE PERMANENT DELIVERY RECORD
        # -------------------------------------------------

        delivery, created = (
            ReportDelivery.objects.get_or_create(
                report=report,
                enrollment=enrollment,
                recipient=recipient,
                report_fingerprint=fingerprint
            )
        )

        if delivery.status in [
            ReportDelivery.Status.SENDING,
            ReportDelivery.Status.UNKNOWN,
        ]:

            return {
                "status": "REVIEW",
                "reason": "Another delivery requires review.",
            }


        # -------------------------------------------------
        # 18.8 RESERVE DELIVERY ATTEMPT
        # -------------------------------------------------

        now = timezone.now()

        updated = ReportDelivery.objects.filter(
            pk=delivery.pk,
            status=delivery.status,
            attempt_count=delivery.attempt_count
        ).update(
            status=ReportDelivery.Status.SENDING,
            sent_by=user,
            attempt_count=delivery.attempt_count + 1,
            last_attempt_at=now,
            last_error="",
            updated_at=now
        )

        if updated != 1:

            return {
                "status": "SKIPPED",
                "reason": "Another sending request is active.",
            }


        # -------------------------------------------------
        # 18.9 CREATE EMAIL HISTORY RECORD
        # -------------------------------------------------

        log = EmailLog.objects.create(
            batch=batch,
            report=report,
            student_name=enrollment.student.full_name,
            recipient=recipient,
            status=EmailLog.Status.PENDING
        )


        # -------------------------------------------------
        # 18.10 RETURN RESERVED DELIVERY
        # -------------------------------------------------

        return {
            "status": "RESERVED",
            "delivery_id": delivery.pk,
            "log_id": log.pk,
            "report_id": report.pk,
            "recipient": recipient,
            "pdf_content": pdf_content,
            "filename": (
                report.original_filename
                or "assessment_report.pdf"
            ),
            "subject": batch.subject,
            "message": batch.message,
        }


# =========================================================
# 19. RECORD DELIVERY RESULT
# =========================================================

def record_delivery_result(
    delivery_id,
    log_id,
    outcome,
    error=""
):

    with transaction.atomic():

        delivery = ReportDelivery.objects.select_for_update().get(
            pk=delivery_id
        )

        log = EmailLog.objects.select_for_update().get(
            pk=log_id
        )

        if delivery.status != ReportDelivery.Status.SENDING:

            raise RuntimeError(
                "Delivery reservation is no longer active."
            )

        now = timezone.now()


        # -------------------------------------------------
        # 19.1 SUCCESSFUL DELIVERY
        # -------------------------------------------------

        if outcome == "SENT":

            delivery.status = ReportDelivery.Status.SENT

            if delivery.first_sent_at is None:

                delivery.first_sent_at = now

            delivery.last_sent_at = now
            delivery.last_error = ""

            log.status = EmailLog.Status.SENT
            log.sent_at = now
            log.error = ""


        # -------------------------------------------------
        # 19.2 CONFIRMED DELIVERY FAILURE
        # -------------------------------------------------

        elif outcome == "FAILED":

            delivery.status = ReportDelivery.Status.FAILED
            delivery.last_error = error

            log.status = EmailLog.Status.FAILED
            log.error = error


        # -------------------------------------------------
        # 19.3 UNCERTAIN DELIVERY OUTCOME
        # -------------------------------------------------

        elif outcome == "UNKNOWN":

            delivery.status = ReportDelivery.Status.UNKNOWN
            delivery.last_error = error

            # Keep the original email log pending because
            # the existing EmailLog model has no UNKNOWN status.

            log.status = EmailLog.Status.PENDING
            log.error = error

        else:

            raise ValueError(
                "Invalid delivery outcome."
            )


        # -------------------------------------------------
        # 19.4 SAVE DELIVERY RECORDS
        # -------------------------------------------------

        delivery.save(
            update_fields=[
                "status",
                "first_sent_at",
                "last_sent_at",
                "last_error",
                "updated_at",
            ]
        )

        log.save(
            update_fields=[
                "status",
                "sent_at",
                "error",
            ]
        )


# =========================================================
# 20. SEND INDIVIDUAL REPORT EMAIL
# =========================================================

def send_report_to_recipient(
    enrollment,
    recipient,
    batch,
    user,
    expected_report_id,
    expected_fingerprint,
    allow_resend=False
):

    # -----------------------------------------------------
    # 20.1 RESERVE DELIVERY BEFORE CONTACTING SMTP
    # -----------------------------------------------------

    try:

        reservation = reserve_report_delivery(
            enrollment=enrollment,
            recipient=recipient,
            batch=batch,
            user=user,
            expected_report_id=expected_report_id,
            expected_fingerprint=expected_fingerprint,
            allow_resend=allow_resend
        )

    except DatabaseError:

        logger.warning(
            "Unable to reserve report delivery."
        )

        return {
            "status": "SKIPPED",
            "reason": "Database busy. Review before retrying.",
        }

    if reservation["status"] != "RESERVED":

        return reservation


    # -----------------------------------------------------
    # 20.2 PREPARE EMAIL AND PDF ATTACHMENT
    # -----------------------------------------------------

    outcome = "FAILED"
    error = ""

    try:

        email = EmailMessage(
            subject=reservation["subject"],
            body=reservation["message"],
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[reservation["recipient"]]
        )

        email.attach(
            reservation["filename"],
            reservation["pdf_content"],
            "application/pdf"
        )

        # Build message before starting SMTP transmission.

        email.message()

    except Exception:

        error = "Unable to prepare report email."

    else:

        # -------------------------------------------------
        # 20.3 TRANSMIT EMAIL
        # -------------------------------------------------

        try:

            sent_count = email.send(
                fail_silently=False
            )

            if sent_count == 1:

                outcome = "SENT"

            else:

                outcome = "UNKNOWN"

                error = (
                    "The email backend did not confirm "
                    "successful transmission."
                )


        # -------------------------------------------------
        # 20.4 CONFIRMED SMTP REJECTION
        # -------------------------------------------------

        except (
            smtplib.SMTPAuthenticationError,
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPDataError,
            smtplib.SMTPConnectError,
        ):

            outcome = "FAILED"

            error = (
                "The mail server rejected the email "
                "or authentication failed."
            )


        # -------------------------------------------------
        # 20.5 UNCERTAIN SMTP FAILURE
        # -------------------------------------------------

        except Exception:

            outcome = "UNKNOWN"

            error = (
                "Email transmission could not be confirmed. "
                "Manual review is required before retrying."
            )


    # -----------------------------------------------------
    # 20.6 RECORD FINAL DELIVERY RESULT
    # -----------------------------------------------------

    try:

        record_delivery_result(
            delivery_id=reservation["delivery_id"],
            log_id=reservation["log_id"],
            outcome=outcome,
            error=error
        )

    except DatabaseError:

        logger.error(
            "Unable to save report delivery result."
        )

        return {
            "status": "UNKNOWN",
            "reason": (
                "Delivery result could not be saved. "
                "Do not resend until reviewed."
            ),
        }

    return {
        "status": outcome,
        "reason": error,
        "delivery_id": reservation["delivery_id"],
    }


# =========================================================
# 21. SEND REPORT TO ONE STUDENT
# =========================================================

def send_student_report(
    enrollment,
    batch,
    user,
    expected_report_id,
    expected_fingerprint,
    selected_recipients=None,
    allow_resend=False
):

    validate_delivery_access(
        user,
        enrollment
    )

    enrollment = Enrollment.objects.get(
        pk=enrollment.pk
    )

    result = {
        "sent": 0,
        "failed": 0,
        "skipped": 0,
        "review": 0,
        "details": [],
    }

    report = get_verified_report(
        enrollment
    )

    if report is None:

        result["skipped"] += 1

        return result

    if report.pk != expected_report_id:

        result["skipped"] += 1

        return result

    current_recipients = get_parent_recipients(
        enrollment
    )


    # -----------------------------------------------------
    # 21.1 DEFAULT UNSENT RECIPIENT SELECTION
    # -----------------------------------------------------

    if selected_recipients is None:

        if allow_resend:

            raise ValidationError(
                "Resending requires explicit recipient selection."
            )

        recipients = current_recipients


    # -----------------------------------------------------
    # 21.2 MANUAL RECIPIENT SELECTION
    # -----------------------------------------------------

    else:

        if isinstance(selected_recipients, str):

            raise ValidationError(
                "Recipients must be provided as a list."
            )

        recipients = []

        for address in selected_recipients:

            recipient = normalize_email(
                address
            )

            if recipient not in current_recipients:

                raise ValidationError(
                    "A selected recipient is no longer valid."
                )

            if recipient not in recipients:

                recipients.append(recipient)


    # -----------------------------------------------------
    # 21.3 SEND TO EACH SELECTED RECIPIENT
    # -----------------------------------------------------

    for recipient in recipients:

        delivery_result = send_report_to_recipient(
            enrollment=enrollment,
            recipient=recipient,
            batch=batch,
            user=user,
            expected_report_id=expected_report_id,
            expected_fingerprint=expected_fingerprint,
            allow_resend=allow_resend
        )

        status = delivery_result["status"]

        result["details"].append({
            "recipient": recipient,
            "status": status,
            "reason": delivery_result.get(
                "reason",
                ""
            ),
        })

        if status == "SENT":

            result["sent"] += 1

        elif status == "FAILED":

            result["failed"] += 1

        elif status in {
            "UNKNOWN",
            "REVIEW",
        }:

            result["review"] += 1

        else:

            result["skipped"] += 1

    return result


# =========================================================
# 22. SEND REPORTS TO MULTIPLE STUDENTS
# =========================================================

def send_multiple_student_reports(
    batch,
    user,
    student_plans
):

    totals = {
        "sent": 0,
        "failed": 0,
        "skipped": 0,
        "review": 0,
        "students_processed": 0,
    }

    processed_enrollments = set()

    for plan in student_plans:

        enrollment = plan["enrollment"]

        if enrollment.pk in processed_enrollments:

            continue

        processed_enrollments.add(
            enrollment.pk
        )

        result = send_student_report(
            enrollment=enrollment,
            batch=batch,
            user=user,
            expected_report_id=plan["report_id"],
            expected_fingerprint=plan["fingerprint"],
            selected_recipients=plan.get(
                "recipients"
            ),
            allow_resend=False
        )

        totals["sent"] += result["sent"]
        totals["failed"] += result["failed"]
        totals["skipped"] += result["skipped"]
        totals["review"] += result["review"]

        totals["students_processed"] += 1

    return totals


# =========================================================
# 23. FINALISE EMAIL DISTRIBUTION BATCH
# =========================================================

def finalize_delivery_batch(batch, result):

    sent = result.get("sent", 0)
    failed = result.get("failed", 0)
    review = result.get("review", 0)

    with transaction.atomic():

        batch = EmailBatch.objects.select_for_update().get(
            pk=batch.pk
        )

        if batch.status != EmailBatch.Status.SENDING:

            return batch

        pending_logs = batch.logs.filter(
            status=EmailLog.Status.PENDING
        ).exists()

        if pending_logs:

            review = max(review, 1)

        if (
            sent > 0
            and failed == 0
            and review == 0
        ):

            batch.status = EmailBatch.Status.COMPLETE

        elif sent > 0:

            batch.status = EmailBatch.Status.PARTIAL

        else:

            batch.status = EmailBatch.Status.FAILED

        batch.completed_at = timezone.now()

        batch.save(
            update_fields=[
                "status",
                "completed_at",
            ]
        )

    return batch


# =========================================================
# 24. PREPARE STUDENT DISTRIBUTION PLANS
# =========================================================

def prepare_student_delivery_plans(
    school_class,
    academic_year,
    enrollment_ids=None
):

    enrollments = Enrollment.objects.filter(
        school_class=school_class,
        academic_year=academic_year,
        active=True
    ).select_related(
        "student",
        "school_class",
        "academic_year"
    )

    if enrollment_ids is not None:

        enrollments = enrollments.filter(
            pk__in=enrollment_ids
        )

    plans = []

    for enrollment in enrollments:

        summary = get_student_delivery_summary(
            enrollment
        )

        if not summary["can_send"]:

            continue

        report = summary["report"]

        if report is None:

            continue

        recipients = [

            item["email"]

            for item in summary["recipients"]

            if item["status"] in ELIGIBLE_STATUSES

        ]

        if not recipients:

            continue

        plans.append({
            "enrollment": enrollment,
            "report_id": report.pk,
            "fingerprint": summary["fingerprint"],
            "recipients": recipients,
        })

    return plans


# =========================================================
# END OF INTELLIGENT REPORT DELIVERY SERVICE
#
# DATUS REPORTCONNECT
# DATUS INTERNATIONAL SCHOOL
# =========================================================
