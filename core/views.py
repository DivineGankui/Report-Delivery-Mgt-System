
# =========================================================
# DATUS INTERNATIONAL SCHOOL
# IB PYP REPORT DELIVERY SYSTEM
#
# FILE: core/views.py
# DESCRIPTION: Application views and business logic
# =========================================================



# 01. IMPORTS

from datetime import datetime

from .student_checks import (
    clean_name,
    name_key,
    name_index,
    excel_student,
    _review_student_name,
)
from openpyxl import load_workbook, Workbook
from django import core, forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q
from .terms import filter_records, parse_term, period_context
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import html, timezone
from django.views.decorators.http import require_POST
from django.db.models.deletion import ProtectedError, RestrictedError
from django.core.paginator import Paginator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.utils.http import url_has_allowed_host_and_scheme


import logging

from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.urls import reverse
from django.views.decorators.http import require_http_methods


# 02. MODEL IMPORTS
from .models import (
    User,
    SchoolClass,
    AcademicYear,
    AcademicTerm,
    Student,
    Enrollment,
    TeacherAssignment,
    AcademicReport,
    EmailBatch,
    EmailLog,
    AuditEvent,
)

# =========================================================
# NOTIFICATION SERVICE IMPORTS
# =========================================================

from .models import Notification

from .notification_service import (
    notify_admins,
    notify_class_teachers,
    notify_class_activity,
    notify_user,
) 


# =========================================================
# INTELLIGENT REPORT DELIVERY IMPORTS
# =========================================================

from django.core import signing

from .models import ReportDelivery

from .delivery_service import (
    normalize_email,
    get_parent_recipients,
    get_report_fingerprint,
    get_verified_report,
    get_delivery_record,
    get_recipient_status,
    get_unsent_recipients,
    get_student_delivery_summary,
    get_class_delivery_summary,
    prepare_student_delivery_plans,
    create_delivery_batch,
    send_student_report,
    send_multiple_student_reports,
    finalize_delivery_batch,
    validate_email_content,
    validate_delivery_access,
)


# =========================================================
# 03. FORM IMPORTS
# =========================================================

from .forms import (
    StudentForm,
    StudentEditForm,
    EnrollmentForm,
    AcademicYearForm,
    UserCreateForm,
    TeacherAssignmentForm,
    ReportUploadForm,
    ReportReviewForm,
)

# =========================================================
# 04. DECORATORS AND UTILITIES
# =========================================================

from .decorators import admin_required
from .utils import extract_pdf_text, find_student_match


# =========================================================
# 05. HELPER FUNCTIONS
# =========================================================


# ---------------------------------------------------------
# 05.1 CHECK ADMINISTRATOR ACCESS
# ---------------------------------------------------------

def is_admin(user):

    return user.is_superuser or user.role == "ADMIN"


# ---------------------------------------------------------
# 05.2 GET TEACHER CLASS ASSIGNMENTS
# ---------------------------------------------------------

def teacher_class_ids(user, year):

    return TeacherAssignment.objects.filter(
        teacher=user,
        academic_year=year
    ).values_list(
        "school_class_id",
        flat=True
    )


# ---------------------------------------------------------
# 05.3 CHECK TEACHER ACCESS
# ---------------------------------------------------------

def teacher_has_access(user, school_class, year):

    if is_admin(user):
        return True

    return TeacherAssignment.objects.filter(
        teacher=user,
        school_class=school_class,
        academic_year=year
    ).exists()


# ---------------------------------------------------------
# 05.4 GET SELECTED ACADEMIC YEAR
# ---------------------------------------------------------

def get_selected_year(request):

    year_id = (
        request.GET.get("year")
        or request.POST.get("year")
    )

    if year_id:

        return get_object_or_404(
            AcademicYear,
            pk=year_id
        )

    return AcademicYear.objects.filter(
        current=True
    ).first()


# ---------------------------------------------------------
# 05.5 CREATE AUDIT EVENT
# ---------------------------------------------------------

def create_audit(request, action, details=""):

    AuditEvent.objects.create(
        actor=request.user,
        action=action,
        details=str(details)
    )


# ---------------------------------------------------------
# 05.6 GET ACCESSIBLE REPORTS
# ---------------------------------------------------------

def get_accessible_reports(user):

    reports = AcademicReport.objects.select_related(
        "enrollment__student",
        "enrollment__school_class",
        "enrollment__academic_year",
        "uploaded_by"
    )

    if is_admin(user):

        return reports

    assignments = TeacherAssignment.objects.filter(
        teacher=user
    ).values_list(
        "school_class_id",
        "academic_year_id"
    )

    permission_filter = Q(pk__in=[])

    for class_id, year_id in assignments:

        permission_filter |= Q(
            enrollment__school_class_id=class_id,
            enrollment__academic_year_id=year_id
        )

    return reports.filter(permission_filter)


# ---------------------------------------------------------
# 05.7 VALIDATE PDF FILES
# ---------------------------------------------------------

def valid_pdf(
    uploaded_file,
    max_size=20 * 1024 * 1024
):

    """
    Validate PDF extension, file size and file signature.
    Maximum permitted file size: 20 MB.
    """

    if not uploaded_file:

        return False

    if not uploaded_file.name.lower().endswith(".pdf"):

        return False

    if uploaded_file.size > max_size:

        return False

    try:

        uploaded_file.seek(0)

        signature = uploaded_file.read(5)

        uploaded_file.seek(0)

        return signature == b"%PDF-"

    except Exception:

        return False


# ---------------------------------------------------------
# 05.8 VALIDATE EMAIL RECIPIENTS
# ---------------------------------------------------------

def clean_email_addresses(*addresses):

    """
    Remove blank and duplicate email addresses.
    Validate each recipient before sending reports.
    """

    recipients = []
    seen = set()

    for address in addresses:

        address = (address or "").strip()

        if not address:

            continue

        key = address.casefold()

        if key in seen:

            continue

        validate_email(address)

        seen.add(key)

        recipients.append(address)

    return recipients

# =========================================================
# AUTOMATIC NOTIFICATION DISPATCH
# =========================================================

notification_logger = logging.getLogger(__name__)


def dispatch_notification(notification_function, **kwargs):

    def send_notification():

        try:

            notification_function(**kwargs)

        except Exception:

            notification_logger.exception(
                "Failed to generate system notification."
            )

    transaction.on_commit(send_notification)


# =========================================================
# 06. USER PROFILE
# =========================================================

@login_required
def profile(request):

    return render(
        request,
        "core/profile.html"
    )


# =========================================================
# 07. MAIN DASHBOARD
# =========================================================

@login_required
def dashboard(request):

    # -----------------------------------------------------
    # 07.1 ACADEMIC YEAR
    # -----------------------------------------------------

    years = AcademicYear.objects.all()

    year = get_selected_year(request)
    period = period_context(request, year)


    # -----------------------------------------------------
    # 07.2 ACTIVE SCHOOL CLASSES
    # -----------------------------------------------------

    classes = SchoolClass.objects.filter(
        active=True
    )

    if year and not is_admin(request.user):

        classes = classes.filter(
            id__in=teacher_class_ids(
                request.user,
                year
            )
        )

    rows = []


    # -----------------------------------------------------
    # 07.3 DASHBOARD STATISTICS
    # -----------------------------------------------------

    if year:

        class_ids = list(
            classes.values_list(
                "id",
                flat=True
            )
        )


        # STUDENT ENROLMENT COUNTS

        enrollment_counts = {

            item["school_class_id"]: item["total"]

            for item in Enrollment.objects.filter(
                academic_year=year,
                school_class_id__in=class_ids
            ).values(
                "school_class_id"
            ).annotate(
                total=Count("id")
            )

        }


        # UPLOADED REPORT COUNTS

        report_counts = {

            item["enrollment__school_class_id"]:
                item["total"]

            for item in AcademicReport.objects.filter(
                term=period["term"],
                enrollment__academic_year=year,
                enrollment__school_class_id__in=class_ids
            ).values(
                "enrollment__school_class_id"
            ).annotate(
                total=Count("id")
            )

        }


        # SENT EMAIL COUNTS

        sent_counts = {

            item["batch__school_class_id"]:
                item["total"]

            for item in EmailLog.objects.filter(
                batch__term=period["term"],
                batch__academic_year=year,
                batch__school_class_id__in=class_ids,
                status=EmailLog.Status.SENT
            ).values(
                "batch__school_class_id"
            ).annotate(
                total=Count("id")
            )

        }


        # -------------------------------------------------
        # 07.4 CLASS MANAGEMENT CARDS
        # -------------------------------------------------

        for school_class in classes:

            rows.append({

                "class": school_class,

                "students": enrollment_counts.get(
                    school_class.id,
                    0
                ),

                "reports": report_counts.get(
                    school_class.id,
                    0
                ),

                "sent": sent_counts.get(
                    school_class.id,
                    0
                ),

            })


        # -------------------------------------------------
        # 07.5 TOTAL STUDENTS
        # -------------------------------------------------

        students = Enrollment.objects.filter(
            academic_year=year,
            school_class_id__in=class_ids
        ).count()


        # -------------------------------------------------
        # 07.6 TOTAL REPORTS
        # -------------------------------------------------

        reports = AcademicReport.objects.filter(
            term=period["term"],
            enrollment__academic_year=year,
            enrollment__school_class_id__in=class_ids
        ).count()


        # -------------------------------------------------
        # 07.7 TOTAL EMAILS SENT
        # -------------------------------------------------

        sent = EmailLog.objects.filter(
            batch__term=period["term"],
            batch__academic_year=year,
            batch__school_class_id__in=class_ids,
            status=EmailLog.Status.SENT
        ).count()

    else:

        students = 0
        reports = 0
        sent = 0


    # -----------------------------------------------------
    # 07.8 DASHBOARD CONTEXT
    # -----------------------------------------------------

    context = {

        **period,
        "years": years,
        "year": year,
        "rows": rows,
        "students": students,
        "reports": reports,
        "sent": sent,
        "is_admin": is_admin(request.user),

    }


    # -----------------------------------------------------
    # 07.9 RENDER DASHBOARD
    # -----------------------------------------------------

    return render(
        request,
        "core/dashboard.html",
        context
    )


# =========================================================
# 08. CLASS DETAILS
# =========================================================

@login_required
def class_detail(request, pk):

    # 08.1 RETRIEVE CLASS AND ACADEMIC YEAR
    school_class = get_object_or_404(SchoolClass, pk=pk)
    year = get_selected_year(request)
    period = period_context(request, year)

    if not year:
        messages.warning(request, "Create an academic year first.")
        return redirect("dashboard")

    # 08.2 VALIDATE CLASS ACCESS
    if not teacher_has_access(request.user, school_class, year):
        messages.error(request, "You are not assigned to this class for the selected academic year.")
        return redirect("dashboard")

    # 08.3 RETRIEVE CLASS ENROLMENTS
    class_enrollments = Enrollment.objects.filter(
        school_class=school_class, academic_year=year
    )
    enrollments = class_enrollments.select_related(
        "student", "school_class", "academic_year"
    ).prefetch_related(Prefetch(
        "reports", queryset=AcademicReport.objects.filter(term=period["term"]).order_by("-uploaded_at", "-pk"),
        to_attr="term_reports",
    )).annotate(
        sent_email_count=Count(
            "reports__emaillog",
            filter=Q(
                reports__emaillog__batch__term=period["term"],
                reports__emaillog__status=EmailLog.Status.SENT,
                reports__emaillog__batch__school_class=school_class,
                reports__emaillog__batch__academic_year=year,
            ),
            distinct=True,
        )
    ).order_by("student__full_name")

    # 08.4 CLASS REPORT STATISTICS
    class_reports = AcademicReport.objects.filter(
        term=period["term"],
        enrollment__school_class=school_class,
        enrollment__academic_year=year,
    )
    total_students = class_enrollments.count()
    total_reports = class_reports.count()
    verified_reports = class_reports.filter(
        status=AcademicReport.Status.VERIFIED
    ).count()

    # 08.5 INTELLIGENT DELIVERY SUMMARY
    delivery_summary = (
        get_class_delivery_summary(school_class, year) if period["term_open"]
        else {"students": [], "totals": {}}
    )
    delivery_totals = delivery_summary["totals"]
    student_delivery_map = {
        item["enrollment"].pk: item
        for item in delivery_summary["students"]
    }

    # 08.6 STUDENT SEARCH
    query = request.GET.get("q", "").strip()
    if query:
        enrollments = enrollments.filter(student__full_name__icontains=query)

    # 08.7 ATTACH INDIVIDUAL DELIVERY INFORMATION
    enrollments = list(enrollments)
    for enrollment in enrollments:
        if not period["term_open"]:
            enrollment.can_send_report = False
            continue
        summary = student_delivery_map.get(enrollment.pk)
        if summary is None:
            summary = get_student_delivery_summary(enrollment)
        enrollment.delivery_summary = summary
        enrollment.delivery_status = summary["status"]
        enrollment.can_send_report = summary["can_send"]
        enrollment.sent_recipient_count = summary["sent_count"]
        enrollment.unsent_recipient_count = summary["unsent_count"]
        enrollment.failed_recipient_count = summary["failed_count"]
        enrollment.review_recipient_count = summary["review_count"]

    # 08.8 CLASS DETAILS CONTEXT
    context = {
        "school_class": school_class,
        **period,
        "year": year,
        "enrollments": enrollments,
        "q": query,
        "is_admin": is_admin(request.user),
        "total_students": total_students,
        "total_reports": total_reports,
        "verified_reports": verified_reports,
        "delivery_totals": delivery_totals,
        **delivery_totals,
    }
    # Preserve the existing all-enrolment count (delivery totals are active only).
    context["total_students"] = total_students

    # 08.9 RENDER CLASS DETAILS PAGE
    return render(request, "core/class_detail.html", context)


# =========================================================
# 09. ADD STUDENT
# =========================================================

@login_required
@admin_required
def student_create(request):

    # -----------------------------------------------------
    # 09.1 PROCESS STUDENT REGISTRATION
    # -----------------------------------------------------

    if request.method == "POST":

        form = StudentForm(request.POST)

        if form.is_valid():

            with transaction.atomic():

                name = clean_name(
                    form.cleaned_data["full_name"]
                )

                review = _review_student_name(
                    request,
                    form,
                    name
                )

                if review is not None:
                    return review

                form.instance.full_name = name

                student = form.save()

                # CREATE AUDIT RECORD

                create_audit(
                    request,
                    "STUDENT_CREATED",
                    student.full_name
                )

                # AUTOMATIC SYSTEM NOTIFICATION

                dispatch_notification(
                    notify_admins,
                    title="New Student Registered",
                    message=(
                        "A new student identity record "
                        "has been created successfully."
                    ),
                    category=Notification.Category.STUDENT,
                    level=Notification.Level.SUCCESS,
                    actor=request.user,
                    link=reverse("dashboard"),
                    exclude_actor=False
                )

            # SUCCESS MESSAGE

            messages.success(
                request,
                "Student record created successfully."
            )

            return redirect(
                f"{reverse('student_enrol')}?student={student.pk}"
            )

    else:

        form = StudentForm()

    # -----------------------------------------------------
    # 09.2 ADD STUDENT CONTEXT
    # -----------------------------------------------------

    context = {
        "form": form,
        "title": "Add Student",
        "subtitle": (
            "Create a student identity record."
        ),
    }

    # -----------------------------------------------------
    # 09.3 RENDER ADD STUDENT TEMPLATE
    # -----------------------------------------------------

    return render(
        request,
        "core/add_student.html",
        context
    )

# =========================================================
# 10. STUDENT ENROLMENT
# =========================================================

@login_required
@admin_required
def student_enrol(request):

    # -----------------------------------------------------
    # 10.1 PROCESS STUDENT ENROLMENT
    # -----------------------------------------------------

    if request.method == "POST":

        form = EnrollmentForm(request.POST)

        if form.is_valid():

            with transaction.atomic():

                enrollment = form.save()

                school_class = enrollment.school_class
                year = enrollment.academic_year

                class_url = (
                    f"{reverse('class_detail', args=[school_class.pk])}"
                    f"?year={year.pk}"
                )

                # CREATE AUDIT RECORD

                create_audit(
                    request,
                    "ENROLLMENT_CREATED",
                    enrollment
                )

                # AUTOMATIC SYSTEM NOTIFICATION

                dispatch_notification(
                    notify_class_activity,
                    title="New Student Enrolled",
                    message=(
                        f"A new student has been enrolled "
                        f"in {school_class.name} "
                        f"for the {year.name} academic year."
                    ),
                    category=Notification.Category.STUDENT,
                    level=Notification.Level.SUCCESS,
                    actor=request.user,
                    school_class=school_class,
                    academic_year=year,
                    link=class_url,
                    exclude_actor=False
                )

            # SUCCESS MESSAGE

            messages.success(
                request,
                "Student enrolled successfully."
            )

            return redirect(class_url)

    else:

        form = EnrollmentForm(
            initial={
                "student": request.GET.get("student")
            }
        )

    # -----------------------------------------------------
    form.fields["student"].label_from_instance = (
        lambda student: (
            f"{student.full_name} | {student.pk}"
        )
    )

    # 10.2 STUDENT ENROLMENT CONTEXT
    # -----------------------------------------------------

    context = {
        "form": form,
        "title": "Student Enrolment",
        "subtitle": (
            "Manage academic placement and "
            "parent contact information."
        ),
    }

    # -----------------------------------------------------
    # 10.3 RENDER STUDENT ENROLMENT TEMPLATE
    # -----------------------------------------------------

    return render(
        request,
        "core/student_enrolment.html",
        context
    )


# =========================================================
# 11. ACADEMIC YEAR MANAGEMENT
# =========================================================



# ---------------------------------------------------------
# 11.1 ACADEMIC YEAR LIST
# ---------------------------------------------------------

@login_required
@admin_required
def academic_years(request):

    # -----------------------------------------------------
    # 11.1.1 RETRIEVE ALL ACADEMIC YEARS
    # -----------------------------------------------------

    years = AcademicYear.objects.all()


    # -----------------------------------------------------
    # 11.1.2 IDENTIFY CURRENT ACADEMIC YEAR
    # -----------------------------------------------------

    current_year = AcademicYear.objects.filter(
        current=True,
        archived=False
    ).first()


    # -----------------------------------------------------
    # 11.1.3 ACADEMIC YEAR CONTEXT
    # -----------------------------------------------------

    context = {

        "years": years,
        "term_choices": AcademicTerm.choices,
        "unassigned_count": AcademicReport.objects.filter(term=None).count(),

        "current_year": current_year,

        "total_years": years.count(),

    }


    # -----------------------------------------------------
    # 11.1.5 RENDER ACADEMIC YEARS PAGE
    # -----------------------------------------------------

    return render(
        request,
        "core/years.html",
        context
    )



# ---------------------------------------------------------
# 11.2 CREATE ACADEMIC YEAR
# ---------------------------------------------------------

@login_required
@admin_required
def year_create(request):

    form = AcademicYearForm(
        request.POST or None
    )

    if request.method == "POST" and form.is_valid():

        with transaction.atomic():

            year = form.save()

            # CREATE AUDIT RECORD

            create_audit(
                request,
                "ACADEMIC_YEAR_CREATED",
                year.name
            )

            # AUTOMATIC SYSTEM NOTIFICATION

            dispatch_notification(
                notify_admins,
                title="New Academic Year Created",
                message=(
                    f"The {year.name} academic year "
                    "has been created successfully."
                ),
                category=Notification.Category.ACADEMIC,
                level=Notification.Level.SUCCESS,
                actor=request.user,
                academic_year=year,
                link=reverse("years"),
                exclude_actor=False
            )

        messages.success(
            request,
            "Academic year saved successfully."
        )

        return redirect("years")

    context = {
        "form": form,
        "title": "Add Academic Year",
        "subtitle": (
            "Historical records remain attached "
            "to their original year."
        ),
    }

    return render(
        request,
        "core/form.html",
        context
    )


# =========================================================
# 12. USER MANAGEMENT
# =========================================================

@login_required
@admin_required
def users(request):

    # -----------------------------------------------------
    # 12.1 CREATE USER ACCOUNT
    # -----------------------------------------------------

    if request.method == "POST":

        form = UserCreateForm(request.POST)

        if form.is_valid():

            with transaction.atomic():

                user = form.save()

                # CREATE AUDIT RECORD

                create_audit(
                    request,
                    "USER_CREATED",
                    f"{user.username} ({user.role})"
                )

                # AUTOMATIC ADMIN NOTIFICATION

                dispatch_notification(
                    notify_admins,
                    title="New User Account Created",
                    message=(
                        f"A new {user.get_role_display()} "
                        "account has been created."
                    ),
                    category=Notification.Category.USER,
                    level=Notification.Level.SUCCESS,
                    actor=request.user,
                    link=reverse("users"),
                    exclude_actor=False
                )

                # WELCOME NOTIFICATION FOR NEW USER

                dispatch_notification(
                    notify_user,
                    recipient=user,
                    title="Welcome to Datus ReportConnect",
                    message=(
                        "Your account has been created "
                        "successfully. Welcome to the "
                        "academic report management system."
                    ),
                    category=Notification.Category.SYSTEM,
                    level=Notification.Level.SUCCESS,
                    actor=request.user,
                    link=reverse("dashboard")
                )

            messages.success(
                request,
                "Account created successfully."
            )

            return redirect("users")

    else:

        form = UserCreateForm()

    # -----------------------------------------------------
    # 12.2 RETRIEVE SYSTEM USERS
    # -----------------------------------------------------

    all_users = User.objects.all().order_by(
        "username"
    )

    # -----------------------------------------------------
    # 12.3 USER MANAGEMENT CONTEXT
    # -----------------------------------------------------

    context = {
        "form": form,
        "users": all_users,
        "all_users": all_users,
        "title": "User Management",
        "subtitle": (
            "Manage system users and access permissions."
        ),
    }

    # -----------------------------------------------------
    # 12.4 RENDER USER MANAGEMENT TEMPLATE
    # -----------------------------------------------------

    return render(
        request,
        "core/users.html",
        context
    )


# =========================================================
# 13. TEACHER ASSIGNMENT
# =========================================================

@login_required
@admin_required
def assign_teacher(request):

    form = TeacherAssignmentForm(
        request.POST or None
    )

    if request.method == "POST" and form.is_valid():

        with transaction.atomic():

            assignment = form.save()

            school_class = assignment.school_class
            year = assignment.academic_year
            teacher = assignment.teacher

            class_url = (
                f"{reverse('class_detail', args=[school_class.pk])}"
                f"?year={year.pk}"
            )

            # CREATE AUDIT RECORD

            create_audit(
                request,
                "TEACHER_ASSIGNED",
                assignment
            )

            # NOTIFY ADMINISTRATORS

            dispatch_notification(
                notify_admins,
                title="Class Teacher Assigned",
                message=(
                    f"A teacher has been assigned to "
                    f"{school_class.name} for the "
                    f"{year.name} academic year."
                ),
                category=Notification.Category.USER,
                level=Notification.Level.SUCCESS,
                actor=request.user,
                school_class=school_class,
                academic_year=year,
                link=reverse("users"),
                exclude_actor=False
            )

            # NOTIFY ASSIGNED TEACHER

            dispatch_notification(
                notify_user,
                recipient=teacher,
                title="New Class Assignment",
                message=(
                    f"You have been assigned to "
                    f"{school_class.name} for the "
                    f"{year.name} academic year."
                ),
                category=Notification.Category.USER,
                level=Notification.Level.INFO,
                actor=request.user,
                school_class=school_class,
                academic_year=year,
                link=class_url
            )

        messages.success(
            request,
            "Teacher assignment saved successfully."
        )

        return redirect("users")

    context = {
        "form": form,
        "title": "Assign Class Teacher",
        "subtitle": (
            "Teacher access is limited to assigned "
            "class and academic year."
        ),
    }

    return render(
        request,
        "core/form.html",
        context
    )


# =========================================================
# 14. EXCEL STUDENT IMPORT
# =========================================================

@login_required
@admin_required
def import_students(request):

    result = None

    if request.method == "POST":

        workbook_file = request.FILES.get(
            "workbook"
        )


        # -------------------------------------------------
        # 14.1 VALIDATE WORKBOOK
        # -------------------------------------------------

        if not workbook_file:

            messages.error(
                request,
                "Please select an Excel workbook."
            )

        elif not workbook_file.name.lower().endswith(
            (".xlsx", ".xlsm")
        ):

            messages.error(
                request,
                "Please upload an Excel .xlsx or .xlsm file."
            )

        else:

            workbook = None

            try:


                # -----------------------------------------
                # 14.2 LOAD EXCEL WORKBOOK
                # -----------------------------------------

                workbook = load_workbook(
                    workbook_file,
                    data_only=True,
                    read_only=True
                )

                worksheet = workbook.active

                if worksheet.max_row < 2:

                    raise ValueError(
                        "The workbook contains no student records."
                    )


                # -----------------------------------------
                # 14.3 READ COLUMN HEADERS
                # -----------------------------------------

                headers = {

                    " ".join(
                        str(cell.value).lower().split()
                    ).replace(
                        " /", "/"
                    ).replace(
                        "/ ", "/"
                    ): index

                    for index, cell in enumerate(
                        worksheet[1]
                    )

                    if cell.value

                }


                # -----------------------------------------
                # 14.4 REQUIRED EXCEL COLUMNS
                # -----------------------------------------

                required = [

                    "full name",
                    "class",
                    "parent/guardian email",
                    "academic year",

                ]

                missing = [

                    header

                    for header in required

                    if header not in headers

                ]

                if missing:

                    raise ValueError(
                        "Missing columns: "
                        + ", ".join(missing)
                    )


                # -----------------------------------------
                # 14.5 IMPORT COUNTERS
                # -----------------------------------------

                created = 0
                updated = 0
                skipped = 0

                errors = []

                index_by_name = name_index()

                imported = set()

                second_email_header = (
                    "second parent/guardian email"
                )


                # -----------------------------------------
                # 14.6 PROCESS STUDENT ROWS
                # -----------------------------------------

                for row_number, row in enumerate(

                    worksheet.iter_rows(
                        min_row=2,
                        values_only=True
                    ),

                    start=2

                ):

                    try:

                        name = row[
                            headers["full name"]
                        ]

                        class_name = row[
                            headers["class"]
                        ]

                        parent = row[
                            headers["parent/guardian email"]
                        ]

                        year_name = row[
                            headers["academic year"]
                        ]


                        # VALIDATE REQUIRED VALUES

                        if not all([

                            name,
                            class_name,
                            parent,
                            year_name

                        ]):

                            skipped += 1

                            continue


                        # CLEAN EXCEL VALUES

                        name = clean_name(name)

                        if not name:

                            raise ValueError(
                                "Missing student name."
                            )

                        raw_id = (
                            row[headers["student id"]]
                            if "student id" in headers
                            else None
                        )

                        class_name = str(
                            class_name
                        ).strip()

                        parent = str(parent).strip()

                        year_name = str(
                            year_name
                        ).strip()


                        # VALIDATE PARENT EMAIL

                        validate_email(parent)

                        second_parent = ""


                        # OPTIONAL SECOND PARENT EMAIL

                        if second_email_header in headers:

                            second_parent = str(

                                row[
                                    headers[
                                        second_email_header
                                    ]
                                ] or ""

                            ).strip()

                            if second_parent:

                                validate_email(
                                    second_parent
                                )


                        # RETRIEVE CLASS

                        school_class = SchoolClass.objects.get(
                            name__iexact=class_name
                        )


                        # RETRIEVE ACADEMIC YEAR

                        year = AcademicYear.objects.get(
                            name=year_name
                        )


                        # ---------------------------------
                        # 14.7 SAVE STUDENT AND ENROLMENT
                        # ---------------------------------

                        with transaction.atomic():

                            student, is_new = excel_student(
                                name,
                                raw_id,
                                index_by_name
                            )

                            identity = (
                                student.pk,
                                year.pk
                            )

                            if identity in imported:

                                raise ValueError(
                                    "Repeated student and academic year. "
                                    "First row kept."
                                )

                            values = {
                                "school_class": school_class,
                                "parent_email": parent,
                            }

                            if second_email_header in headers:

                                values["second_parent_email"] = second_parent

                            enrollment, enrollment_created = (
                                Enrollment.objects.update_or_create(
                                    student=student,
                                    academic_year=year,
                                    defaults=values
                                )
                            )

                        imported.add(identity)

                        if is_new:

                            index_by_name.setdefault(
                                name_key(name),
                                []
                            ).append(student.pk)

                        if enrollment_created:

                            created += 1

                        else:

                            updated += 1


                    # -------------------------------------
                    # 14.8 HANDLE ROW ERRORS
                    # -------------------------------------

                    except (

                        SchoolClass.DoesNotExist,
                        AcademicYear.DoesNotExist,
                        ValidationError,
                        IndexError,
                        TypeError,
                        ValueError

                    ) as exc:

                        skipped += 1

                        errors.append(
                            f"Row {row_number}: {str(exc)}"
                        )


                # -----------------------------------------
                # 14.9 RECORD IMPORT AUDIT
                # -----------------------------------------

                create_audit(
                    request,
                    "EXCEL_IMPORT",
                    (
                        f"Created {created}; "
                        f"updated {updated}; "
                        f"skipped {skipped}"
                    )
                )


                # -----------------------------------------
                # 14.10 IMPORT RESULTS
                # -----------------------------------------

                result = {

                    "created": created,

                    "updated": updated,

                    "skipped": skipped,

                    "errors": errors[:20],

                }

                if errors:

                    messages.warning(
                        request,
                        f"Skipped {skipped} row(s). "
                        f"First issue: {errors[0]}"
                    )

                else:

                    messages.success(
                        request,
                        "Excel import processing completed."
                    )


            # ---------------------------------------------
            # 14.11 HANDLE WORKBOOK ERRORS
            # ---------------------------------------------

            except Exception as exc:

                messages.error(
                    request,
                    f"Import failed: {exc}"
                )


            # ---------------------------------------------
            # 14.12 CLOSE WORKBOOK
            # ---------------------------------------------

            finally:

                if workbook is not None:

                    workbook.close()


    # -----------------------------------------------------
    # 14.13 RENDER IMPORT PAGE
    # -----------------------------------------------------

    context = {

        "result": result,

    }

    return render(
        request,
        "core/import.html",
        context
    )


# =========================================================
# 15. PDF REPORT UPLOAD
# =========================================================

@login_required
def upload_reports(request):

    year = AcademicYear.objects.filter(current=True, archived=False).first()
    if not year or not year.open_term:
        messages.warning(request, "An administrator must open a term under Years & Terms before uploading.")
        return redirect("dashboard")

    form = ReportUploadForm(

        request.POST or None,

        request.FILES or None,
        initial={"academic_year": year},
    )
    form.fields["academic_year"].queryset = AcademicYear.objects.filter(
        pk=year.pk, current=True, archived=False, current_term=year.open_term
    )
    form.fields["academic_year"].empty_label = None
    if request.method == "POST" and request.POST.get("term") != str(year.open_term):
        messages.error(request, "The reporting term changed. Select the files again.")
        return redirect("upload_reports")

    summary = []


    # -----------------------------------------------------
    # 15.1 PROCESS REPORT UPLOAD
    # -----------------------------------------------------

    if request.method == "POST" and form.is_valid():

        year = form.cleaned_data[
            "academic_year"
        ]

        school_class = form.cleaned_data[
            "school_class"
        ]


        # -------------------------------------------------
        # 15.2 VALIDATE TEACHER ACCESS
        # -------------------------------------------------

        if not teacher_has_access(
            request.user,
            school_class,
            year
        ):

            messages.error(
                request,
                (
                    "You are not assigned to this "
                    "class and academic year."
                )
            )

            return redirect("dashboard")


        # -------------------------------------------------
        # 15.3 RETRIEVE ACTIVE STUDENT ENROLMENTS
        # -------------------------------------------------

        enrollments = list(

            Enrollment.objects.filter(

                academic_year=year,

                school_class=school_class,

                active=True

            ).select_related(
                "student"
            )

        )


        # -------------------------------------------------
        # 15.4 RETRIEVE UPLOADED PDF FILES
        # -------------------------------------------------

        files = request.FILES.getlist(
            "pdfs"
        )

        if not files:

            messages.warning(
                request,
                "Please select at least one PDF file."
            )

        else:


            # ---------------------------------------------
            # 15.5 PROCESS INDIVIDUAL PDF FILES
            # ---------------------------------------------

            for uploaded_file in files:

                try:


                    # VALIDATE PDF

                    if not valid_pdf(uploaded_file):

                        summary.append((

                            uploaded_file.name,

                            (
                                "Skipped: invalid PDF "
                                "or file exceeds 20 MB."
                            )

                        ))

                        continue


                    # EXTRACT PDF TEXT

                    uploaded_file.seek(0)

                    extracted_text = extract_pdf_text(
                        uploaded_file
                    )

                    uploaded_file.seek(0)


                    # MATCH STUDENT NAME

                    matches = find_student_match(

                        uploaded_file.name,

                        extracted_text,

                        enrollments

                    )


                    # -------------------------------------
                    # 15.6 SINGLE CONFIDENT MATCH
                    # -------------------------------------

                    if len(matches) == 1:

                        enrollment = matches[0]

                        # A browser may still have an upload form open during a term change.
                        with transaction.atomic():
                            if not AcademicYear.objects.select_for_update().filter(
                                pk=year.pk, current=True, archived=False, current_term=year.open_term
                            ).exists():
                                messages.error(request, "The term changed. Review files already uploaded.")
                                return redirect("reports")
                            AcademicReport.objects.create(
                                term=year.open_term,
                                enrollment=enrollment,
                                pdf=uploaded_file,
                                original_filename=uploaded_file.name[:255],
                                extracted_name=enrollment.student.full_name,
                                status=AcademicReport.Status.REVIEW,
                                uploaded_by=request.user,
                            )

                        summary.append((

                            uploaded_file.name,

                            (
                                f"Matched to "
                                f"{enrollment.student.full_name} "
                                "— pending verification."
                            )

                        ))


                    # -------------------------------------
                    # 15.7 AMBIGUOUS MATCH
                    # -------------------------------------

                    elif len(matches) > 1:

                        summary.append((

                            uploaded_file.name,

                            (
                                "Ambiguous student name — "
                                "match manually in reports."
                            )

                        ))


                    # -------------------------------------
                    # 15.8 NO CONFIDENT MATCH
                    # -------------------------------------

                    else:

                        summary.append((

                            uploaded_file.name,

                            (
                                "No confident match — "
                                "check filename/PDF text "
                                "and match manually."
                            )

                        ))


                # -----------------------------------------
                # 15.9 HANDLE PDF PROCESSING ERRORS
                # -----------------------------------------

                except Exception as exc:

                    summary.append((

                        uploaded_file.name,

                        f"Processing failed: {str(exc)}"

                    ))


            # ---------------------------------------------
            # 15.10 CREATE UPLOAD AUDIT
            # ---------------------------------------------

            create_audit(

                request,

                "REPORT_UPLOAD",

                (
                    f"{len(files)} files processed "
                    f"for {school_class} {year} {year.get_current_term_display()}"
                )

            )

            messages.success(

                request,

                (
                    "PDF processing completed. "
                    "Verify every match before sending."
                )

            )


    # -----------------------------------------------------
    # 15.11 RENDER UPLOAD REPORTS PAGE
    # -----------------------------------------------------

    context = {

        "form": form,

        "summary": summary,
        "year": year,

    }

    return render(
        request,
        "core/upload.html",
        context
    )


# =========================================================
# 16. REPORT LIST
# =========================================================

@login_required
def reports_list(request):

    reports = get_accessible_reports(
        request.user
    )


    # -----------------------------------------------------
    # 16.1 FILTER PARAMETERS
    # -----------------------------------------------------

    reports, filters = filter_records(request, reports, "enrollment__academic_year_id")
    status = request.GET.get(
        "status",
        ""
    ).strip()

    query = request.GET.get(
        "q",
        ""
    ).strip()


    # -----------------------------------------------------
    # 16.2 FILTER REPORT STATUS
    # -----------------------------------------------------

    if status:

        valid_statuses = [

            choice[0]

            for choice in AcademicReport.Status.choices

        ]

        if status in valid_statuses:

            reports = reports.filter(
                status=status
            )


    # -----------------------------------------------------
    # 16.3 SEARCH STUDENT REPORTS
    # -----------------------------------------------------

    if query:

        reports = reports.filter(
            enrollment__student__full_name__icontains=query
        )


    # -----------------------------------------------------
    # 16.4 REPORT LIST CONTEXT
    # -----------------------------------------------------

    context = {

        **filters,
        "reports": reports,

        "statuses": AcademicReport.Status.choices,

        "q": query,

        "selected_status": status,

    }

    return render(
        request,
        "core/reports.html",
        context
    )


# =========================================================
# 17. REPORT REVIEW AND VERIFICATION
# =========================================================

@login_required
def report_review(request, pk):

    # -----------------------------------------------------
    # 17.1 RETRIEVE ACCESSIBLE REPORT
    # -----------------------------------------------------

    report = get_object_or_404(
        get_accessible_reports(request.user),
        pk=pk
    )


    # -----------------------------------------------------
    # 17.2 INITIALISE REPORT REVIEW FORM
    # -----------------------------------------------------

    year = report.enrollment.academic_year
    editable = bool(report.term and report.term == year.open_term)
    if request.method == "POST" and not editable:
        raise PermissionDenied("Only the active term may be edited.")

    form = ReportReviewForm(
        request.POST if request.method == "POST" else None,
        instance=report
    )
    choices = Enrollment.objects.filter(academic_year=year)
    if not is_admin(request.user):
        choices = choices.filter(school_class_id__in=teacher_class_ids(request.user, year))
    form.fields["enrollment"].queryset = choices.select_related("student", "school_class", "academic_year")
    if report.emaillog_set.exists() or ReportDelivery.objects.filter(report=report).exists():
        form.fields["enrollment"].disabled = True


    # -----------------------------------------------------
    # 17.3 SAVE REPORT REVIEW
    # -----------------------------------------------------

    if request.method == "POST" and form.is_valid():

        with transaction.atomic():
            if not AcademicYear.objects.select_for_update().filter(
                pk=year.pk, current=True, archived=False, current_term=report.term
            ).exists():
                raise PermissionDenied
            reviewed_report = form.save()

        if reviewed_report.enrollment:
            student_name = str(
                reviewed_report.enrollment.student
            )
        else:
            student_name = "Unmatched student"

        create_audit(
            request,
            "REPORT_REVIEWED",
            (
                f"{student_name}: "
                f"{reviewed_report.status}"
            )
        )

        messages.success(
            request,
            "Report review saved successfully."
        )

        return redirect(f"{reverse('reports')}?year={year.pk}&term={report.term}")


    # -----------------------------------------------------
    # 17.4 PREPARE STUDENT INFORMATION
    # -----------------------------------------------------

    if report.enrollment:

        subtitle = (
            f"{report.enrollment.student} · "
            f"{report.enrollment.academic_year}"
        )

    else:

        subtitle = (
            "Unmatched student report — "
            "manual verification required."
        )


    # -----------------------------------------------------
    # 17.5 REPORT REVIEW CONTEXT
    # -----------------------------------------------------

    context = {

        "form": form,

        "title": "Review Report",

        "subtitle": subtitle,

        "report": report,
        "term_choices": AcademicTerm.choices,
        "may_assign": is_admin(request.user) and not report.term,
        "editable": editable,

    }


    # -----------------------------------------------------
    # 17.6 RENDER DEDICATED REVIEW TEMPLATE
    # -----------------------------------------------------

    return render(
        request,
        "core/report_review.html",
        context
    )


# =========================================================
# 18. INTELLIGENT CLASS REPORT DISTRIBUTION
# =========================================================

@login_required
@require_http_methods(["GET", "POST"])
def send_class_reports(request, pk):

    # -----------------------------------------------------
    # 18.1 RETRIEVE CLASS AND ACADEMIC YEAR
    # -----------------------------------------------------

    school_class = get_object_or_404(
        SchoolClass,
        pk=pk
    )

    year = get_selected_year(request)

    if not year:

        messages.error(
            request,
            "Select an academic year first."
        )

        return redirect("dashboard")


    # -----------------------------------------------------
    # 18.2 VALIDATE USER ACCESS
    # -----------------------------------------------------

    if not teacher_has_access(
        request.user,
        school_class,
        year
    ):

        raise PermissionDenied


    class_url = (
        f"{reverse('class_detail', args=[school_class.pk])}"
        f"?year={year.pk}"
    )


    # -----------------------------------------------------
    # 18.3 DEFAULT EMAIL CONTENT
    # -----------------------------------------------------

    if not period_context(request, year)["term_open"]:
        messages.error(request, "Only the active term is open for distribution.")
        return redirect(class_url)

    subject = f"Academic Assessment Report - {year.get_current_term_display()} {year}"

    message = (
        "Dear Parent/Guardian,\n\n"
        "Please find attached your child's academic "
        "assessment report.\n\n"
        "Kind regards,\n"
        "Datus International School"
    )


    # =====================================================
    # 18.4 PROCESS CONFIRMED DISTRIBUTION
    # =====================================================

    if request.method == "POST":

        # TEMPORARY TESTING PROTECTION
        # Prevent real email distribution until testing
        # and the remaining safety checks are completed.

        if settings.EMAIL_BACKEND != (
            "django.core.mail.backends.console.EmailBackend"
        ):

            messages.warning(
                request,
                "Bulk distribution is currently restricted "
                "to console email testing."
            )

            return redirect(class_url)


        subject = request.POST.get(
            "subject",
            ""
        ).strip()

        message = request.POST.get(
            "message",
            ""
        ).strip()

        confirmation_token = request.POST.get(
            "confirmation_token",
            ""
        )


        # -------------------------------------------------
        # 18.5 VALIDATE DISTRIBUTION CONFIRMATION
        # -------------------------------------------------

        try:

            preview = signing.loads(
                confirmation_token,
                salt="datus.class.distribution",
                max_age=900
            )

            if (
                preview.get("term") != year.open_term
                or preview["user_id"] != str(request.user.pk)
                or preview["class_id"] != str(school_class.pk)
                or preview["year_id"] != str(year.pk)
            ):

                raise ValidationError(
                    "The distribution confirmation is invalid."
                )


            mode = preview["mode"]

            if mode not in {"unsent", "selected"}:

                raise ValidationError(
                    "Invalid distribution mode."
                )


            subject, message = validate_email_content(
                subject,
                message
            )


            if request.POST.get("confirm_send") != "yes":

                raise ValidationError(
                    "Please confirm the email distribution."
                )


            approved_plans = preview["plans"]

            if not approved_plans:

                raise ValidationError(
                    "There are no outstanding reports to send."
                )


            # ---------------------------------------------
            # 18.6 RETRIEVE APPROVED STUDENT IDS
            # ---------------------------------------------

            enrollment_ids = [

                int(item["enrollment_id"])

                for item in approved_plans

            ]


            # ---------------------------------------------
            # 18.7 RECHECK CURRENT DELIVERY ELIGIBILITY
            # ---------------------------------------------

            current_plans = prepare_student_delivery_plans(

                school_class=school_class,

                academic_year=year,

                enrollment_ids=enrollment_ids

            )


            current_plan_map = {

                str(item["enrollment"].pk): item

                for item in current_plans

            }


            final_plans = []


            # ---------------------------------------------
            # 18.8 VERIFY APPROVED REPORTS AND RECIPIENTS
            # ---------------------------------------------

            for approved in approved_plans:

                current = current_plan_map.get(
                    str(approved["enrollment_id"])
                )

                if current is None:

                    raise ValidationError(
                        "A student's delivery eligibility "
                        "has changed. Preview the reports again."
                    )


                if (
                    str(current["report_id"])
                    != str(approved["report_id"])

                    or current["fingerprint"]
                    != approved["fingerprint"]

                    or set(current["recipients"])
                    != set(approved["recipients"])
                ):

                    raise ValidationError(
                        "A report or parent email address "
                        "has changed. Preview the reports again."
                    )


                final_plans.append({

                    "enrollment": current["enrollment"],

                    "report_id": current["report_id"],

                    "fingerprint": current["fingerprint"],

                    "recipients": approved["recipients"],

                })


        # -------------------------------------------------
        # 18.9 HANDLE INVALID CONFIRMATIONS
        # -------------------------------------------------

        except signing.BadSignature:

            messages.error(
                request,
                "Your distribution confirmation has expired. "
                "Please preview the reports again."
            )

            return redirect(class_url)


        except ValidationError as exc:

            for error in exc.messages:

                messages.error(
                    request,
                    error
                )

            return redirect(class_url)


        except (KeyError, TypeError, ValueError):

            messages.error(
                request,
                "Invalid distribution information."
            )

            return redirect(class_url)


        # -------------------------------------------------
        # 18.10 CREATE EMAIL DISTRIBUTION BATCH
        # -------------------------------------------------

        try:

            batch = create_delivery_batch(

                school_class=school_class,

                academic_year=year,

                user=request.user,

                subject=subject,

                message=message

            )

        except ValidationError as exc:

            for error in exc.messages:

                messages.error(request, error)

            return redirect(class_url)

        except DatabaseError:

            notification_logger.exception(
                "Unable to create distribution batch."
            )

            messages.error(
                request,
                "The distribution could not be started."
            )

            return redirect(class_url)


        result = {

            "sent": 0,

            "failed": 0,

            "skipped": 0,

            "review": 0,

            "students_processed": 0,

        }


        # -------------------------------------------------
        # 18.11 SEND ONLY APPROVED OUTSTANDING REPORTS
        # -------------------------------------------------

        try:

            delivery_result = send_multiple_student_reports(

                batch=batch,

                user=request.user,

                student_plans=final_plans

            )

            for key in result:

                result[key] = delivery_result.get(
                    key,
                    0
                )


        except Exception:

            notification_logger.exception(
                "Class report distribution interrupted."
            )

            result["review"] += 1

            messages.warning(
                request,
                "Distribution was interrupted. "
                "Review email history before retrying."
            )


        # -------------------------------------------------
        # 18.12 RECONCILE EMAIL DELIVERY RESULTS
        # -------------------------------------------------

        try:

            log_counts = batch.logs.aggregate(

                sent=Count(
                    "id",
                    filter=Q(
                        status=EmailLog.Status.SENT
                    )
                ),

                failed=Count(
                    "id",
                    filter=Q(
                        status=EmailLog.Status.FAILED
                    )
                ),

                pending=Count(
                    "id",
                    filter=Q(
                        status=EmailLog.Status.PENDING
                    )
                )

            )


            result["sent"] = max(
                result["sent"],
                log_counts["sent"]
            )

            result["failed"] = max(
                result["failed"],
                log_counts["failed"]
            )

            result["review"] = max(
                result["review"],
                log_counts["pending"]
            )


            # FINALISE DISTRIBUTION BATCH

            finalize_delivery_batch(
                batch,
                result
            )


        except DatabaseError:

            notification_logger.exception(
                "Distribution finalisation failed."
            )

            messages.error(
                request,
                "The distribution result could not be "
                "finalised. Do not retry until the "
                "administrator reviews the email history."
            )

            return redirect("email_history")


        # -------------------------------------------------
        # 18.13 CREATE DISTRIBUTION AUDIT RECORD
        # -------------------------------------------------

        create_audit(

            request,

            "INTELLIGENT_CLASS_DISTRIBUTION",

            (
                f"Batch: {batch.pk}; "
                f"Class: {school_class}; "
                f"Year: {year}; "
                f"Mode: {mode}; "
                f"Sent: {result['sent']}; "
                f"Failed: {result['failed']}; "
                f"Skipped: {result['skipped']}; "
                f"Review: {result['review']}"
            )

        )


        # -------------------------------------------------
        # 18.14 DETERMINE NOTIFICATION STATUS
        # -------------------------------------------------

        if (

            result["sent"] > 0

            and result["failed"] == 0

            and result["review"] == 0

            and result["skipped"] == 0

        ):

            notification_title = (
                "Report Distribution Completed"
            )

            notification_level = (
                Notification.Level.SUCCESS
            )


        elif (

            result["sent"] > 0

            or result["review"] > 0

            or result["skipped"] > 0

        ):

            notification_title = (
                "Report Distribution Requires Attention"
            )

            notification_level = (
                Notification.Level.WARNING
            )


        else:

            notification_title = (
                "Report Distribution Failed"
            )

            notification_level = (
                Notification.Level.ERROR
            )


        # -------------------------------------------------
        # 18.15 AUTOMATIC SYSTEM NOTIFICATION
        # -------------------------------------------------

        dispatch_notification(

            notify_class_activity,

            school_class=school_class,

            academic_year=year,

            title=notification_title,

            message=(

                f"Report distribution for "
                f"{school_class} ({year}, {year.get_current_term_display()}). "

                f"{result['sent']} accepted by email backend, "

                f"{result['failed']} failed, "

                f"{result['skipped']} skipped, "

                f"{result['review']} require review."

            ),

            category=Notification.Category.EMAIL,

            level=notification_level,

            actor=request.user,

            link=reverse("email_history"),

            exclude_actor=False

        )


        # -------------------------------------------------
        # 18.16 DISPLAY DISTRIBUTION RESULTS
        # -------------------------------------------------

        if result["sent"] > 0:

            messages.success(

                request,

                f"{result['sent']} report email(s) "
                "accepted by the email backend."

            )


        if result["failed"] > 0:

            messages.error(

                request,

                f"{result['failed']} email delivery "
                "attempt(s) failed."

            )


        if result["skipped"] > 0:

            messages.info(

                request,

                f"{result['skipped']} delivery attempt(s) "
                "were skipped."

            )


        if result["review"] > 0:

            messages.warning(

                request,

                f"{result['review']} delivery attempt(s) "
                "require manual review."

            )


        return redirect("email_history")


    # =====================================================
    # 18.17 IDENTIFY DISTRIBUTION MODE
    # =====================================================

    mode = request.GET.get(
        "mode",
        "unsent"
    ).strip().lower()


    if mode not in {"unsent", "selected"}:

        messages.error(
            request,
            "Invalid report distribution mode."
        )

        return redirect(class_url)


    enrollment_ids = None


    # -----------------------------------------------------
    # 18.18 PROCESS SELECTED STUDENTS
    # -----------------------------------------------------

    if mode == "selected":

        raw_ids = request.GET.getlist(
            "students"
        )

        try:

            enrollment_ids = list(

                dict.fromkeys(

                    int(value)

                    for value in raw_ids

                )

            )

            if any(
                value <= 0
                for value in enrollment_ids
            ):

                raise ValueError

        except (TypeError, ValueError):

            messages.error(
                request,
                "Invalid student selection."
            )

            return redirect(class_url)


        if not enrollment_ids:

            messages.warning(
                request,
                "Select at least one student."
            )

            return redirect(class_url)


        # VALIDATE SELECTED STUDENT MEMBERSHIP

        valid_ids = set(

            Enrollment.objects.filter(

                pk__in=enrollment_ids,

                school_class=school_class,

                academic_year=year,

                active=True

            ).values_list(

                "pk",

                flat=True

            )

        )


        if valid_ids != set(enrollment_ids):

            messages.error(
                request,
                "One or more selected students do not "
                "belong to this class and academic year."
            )

            return redirect(class_url)


    # -----------------------------------------------------
    # 18.19 PREPARE INTELLIGENT DELIVERY PLANS
    # -----------------------------------------------------

    student_plans = prepare_student_delivery_plans(

        school_class=school_class,

        academic_year=year,

        enrollment_ids=enrollment_ids

    )


    # -----------------------------------------------------
    # 18.20 PREPARE DISTRIBUTION PREVIEW
    # -----------------------------------------------------

    ready = []

    approved_plans = []

    recipient_count = 0


    for plan in student_plans:

        enrollment = plan["enrollment"]

        report = get_verified_report(
            enrollment
        )

        if report is None:

            continue


        if str(report.pk) != str(plan["report_id"]):

            continue


        recipients = list(
            plan["recipients"]
        )


        if not recipients:

            continue


        ready.append({

            "enrollment": enrollment,

            "student": enrollment.student,

            "report": report,

            "recipients": recipients,

            "recipient_count": len(recipients),

        })


        approved_plans.append({

            "enrollment_id": str(enrollment.pk),

            "report_id": str(plan["report_id"]),

            "fingerprint": plan["fingerprint"],

            "recipients": recipients,

        })


        recipient_count += len(recipients)


    # -----------------------------------------------------
    # 18.21 RETRIEVE CLASS DELIVERY STATISTICS
    # -----------------------------------------------------
    delivery_summary = get_class_delivery_summary(school_class,year)
    delivery_totals = delivery_summary["totals"]


    # -----------------------------------------------------
    # 18.22 GENERATE SIGNED CONFIRMATION TOKEN
    # -----------------------------------------------------

    confirmation_token = signing.dumps(
        {
            "term": year.open_term,
            "user_id": str(request.user.pk),
            "class_id": str(school_class.pk),
            "year_id": str(year.pk),
            "mode": mode,
            "plans": approved_plans,
        },

        salt="datus.class.distribution",

        compress=True

    )


    # -----------------------------------------------------
    # 18.23 PREPARE DISTRIBUTION PAGE CONTEXT
    # -----------------------------------------------------
    context = {

        "title": (
            "Send Selected Reports"
            if mode == "selected"
            else "Send Unsent Reports"

        ),

        "school_class": school_class,
        "year": year,
        "ready": ready,
        "ready_count": len(ready),
        "recipient_count": recipient_count,
        "subject": subject,
        "message": message,
        "mode": mode,
        "class_url": class_url,
        "delivery_totals": delivery_totals,
        "confirmation_token": confirmation_token,
        "is_admin": is_admin(request.user),

    }


    # -----------------------------------------------------
    # 18.24 RENDER DISTRIBUTION CONFIRMATION PAGE
    # -----------------------------------------------------

    return render(

        request,

        "core/send.html",

        context

    )


# =========================================================
# END OF INTELLIGENT CLASS REPORT DISTRIBUTION
# =========================================================

# =========================================================
# 19. EMAIL HISTORY
# =========================================================

@login_required
def email_history(request):

    # -----------------------------------------------------
    # 19.1 RETRIEVE EMAIL BATCHES
    # -----------------------------------------------------

    batches = EmailBatch.objects.select_related(

        "school_class",
        "academic_year",
        "initiated_by"

    ).annotate(

        total=Count("logs"),

        sent=Count(
            "logs",
            filter=Q(
                logs__status=EmailLog.Status.SENT
            )
        ),

        failed=Count(
            "logs",
            filter=Q(
                logs__status=EmailLog.Status.FAILED
            )
        )

    ).order_by("-created_at")


    # -----------------------------------------------------
    # 19.2 RESTRICT TEACHER ACCESS
    # -----------------------------------------------------

    can_delete = is_admin(request.user)

    if not can_delete:

        assignments = TeacherAssignment.objects.filter(

            teacher=request.user

        ).values_list(

            "school_class_id",
            "academic_year_id"

        )

        permission_filter = Q(pk__in=[])

        for class_id, year_id in assignments:

            permission_filter |= Q(

                school_class_id=class_id,
                academic_year_id=year_id

            )

        batches = batches.filter(
            permission_filter
        )


    # -----------------------------------------------------
    # 19.3 EMAIL DISTRIBUTION STATISTICS
    # -----------------------------------------------------

    batches, filters = filter_records(request, batches, "academic_year_id")
    batches = list(batches)

    total_batches = len(batches)

    successful_batches = sum(

        1 for batch in batches

        if batch.total > 0
        and batch.sent == batch.total
        and batch.failed == 0

    )

    total_sent = sum(
        batch.sent for batch in batches
    )

    total_failed = sum(
        batch.failed for batch in batches
    )


    # -----------------------------------------------------
    # 19.4 RENDER EMAIL HISTORY PAGE
    # -----------------------------------------------------

    context = {

        **filters,
        "batches": batches,

        "total_batches": total_batches,

        "successful_batches": successful_batches,

        "total_sent": total_sent,

        "total_failed": total_failed,

        "can_delete_email_history": can_delete,

    }

    return render(

        request,

        "core/history.html",

        context

    )


# =========================================================
# 19A. DELETE EMAIL DISTRIBUTION RECORD
# =========================================================

@login_required
@admin_required
@require_POST
def delete_email_history(request, pk):

    # -----------------------------------------------------
    # 19A.1 RETRIEVE EMAIL DISTRIBUTION RECORD
    # -----------------------------------------------------

    batch = get_object_or_404(

        EmailBatch,

        pk=pk

    )


    # -----------------------------------------------------
    # 19A.2 CAPTURE AUDIT INFORMATION
    # -----------------------------------------------------

    batch_details = (

        f"Batch ID: {batch.pk} | "

        f"Class: {batch.school_class} | "

        f"Academic Year: {batch.academic_year} | "

        f"Date: {batch.created_at}"

    )


    # -----------------------------------------------------
    # 19A.3 DELETE DISTRIBUTION RECORD
    # -----------------------------------------------------

    try:

        with transaction.atomic():

            batch.delete()

            create_audit(

                request,

                "EMAIL_HISTORY_DELETED",

                batch_details

            )

    except (ProtectedError, RestrictedError):

        messages.error(

            request,

            "This distribution record cannot be deleted "
            "because it has protected related records."

        )

        return redirect("email_history")


    # -----------------------------------------------------
    # 19A.4 SUCCESS NOTIFICATION
    # -----------------------------------------------------

    messages.success(

        request,

        "Email distribution record deleted successfully."

    )


    # -----------------------------------------------------
    # 19A.5 RETURN TO EMAIL HISTORY
    # -----------------------------------------------------

    return redirect("email_history")

# =========================================================
# 20. EXCEL IMPORT TEMPLATE DOWNLOAD
# =========================================================

@login_required
@admin_required
def download_template(request):

    # -----------------------------------------------------
    # 20.1 CREATE EXCEL WORKBOOK
    # -----------------------------------------------------

    workbook = Workbook()

    worksheet = workbook.active

    worksheet.title = "Students"


    # -----------------------------------------------------
    # 20.2 EXCEL COLUMN HEADERS
    # -----------------------------------------------------

    worksheet.append([

        "Full Name",

        "Class",

        "Parent/ Guardian Email",

        "Second Parent/Guardian Email",

        "Academic Year", "Student ID"

    ])


    # -----------------------------------------------------
    # 20.3 EXAMPLE STUDENT RECORD
    # -----------------------------------------------------

    worksheet.append([

        "Example Student",

        "Y1",

        "parent@example.com",

        "second@example.com",

        "2026/2027", ""

    ])


    # -----------------------------------------------------
    # 20.4 PREPARE DOWNLOAD RESPONSE
    # -----------------------------------------------------

    response = HttpResponse(

        content_type=(

            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"

        )

    )

    response["Content-Disposition"] = (

        'attachment; '
        'filename="Datus_Student_Import_Template.xlsx"'

    )


    # -----------------------------------------------------
    # 20.5 DOWNLOAD WORKBOOK
    # -----------------------------------------------------

    workbook.save(response)

    return response


# =========================================================
# 21. CLASS MANAGEMENT
# =========================================================

@login_required
@admin_required
def class_create(request):

    # -----------------------------------------------------
    # 21.1 SCHOOL CLASS FORM
    # -----------------------------------------------------

    class ClassForm(forms.ModelForm):

        class Meta:

            model = SchoolClass

            fields = (

                "name",

                "sort_order",

                "active"

            )


    # -----------------------------------------------------
    # 21.2 INITIALIZE CLASS FORM
    # -----------------------------------------------------

    form = ClassForm(
        request.POST or None
    )


    # -----------------------------------------------------
    # 21.3 PROCESS CLASS CREATION
    # -----------------------------------------------------

    if request.method == "POST" and form.is_valid():

        school_class = form.save()

        create_audit(

            request,

            "CLASS_CREATED",

            school_class.name

        )

        messages.success(

            request,

            "Class saved successfully."

        )

        return redirect("dashboard")


    # -----------------------------------------------------
    # 21.4 RENDER CLASS CREATION PAGE
    # -----------------------------------------------------

    context = {

        "form": form,

        "title": "Add Class",

        "subtitle": (
            "Add a school class to the class list."
        ),

    }

    return render(

        request,

        "core/form.html",

        context

    )


# =========================================================
# 22. STUDENT MANAGEMENT AND PERMANENT DELETION
# =========================================================


# ---------------------------------------------------------
# 22.1 STUDENT MANAGEMENT LOGGER
# ---------------------------------------------------------

student_logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# 22.2 CHECK ACTIVE EMAIL DISTRIBUTION
# ---------------------------------------------------------

def student_distribution_active(student):

    enrollments = Enrollment.objects.filter(
        student=student
    )

    class_year_filter = Q(pk__in=[])

    for class_id, year_id in enrollments.values_list(
        "school_class_id",
        "academic_year_id"
    ):

        class_year_filter |= Q(
            school_class_id=class_id,
            academic_year_id=year_id
        )

    return EmailBatch.objects.filter(

        class_year_filter,

        status=EmailBatch.Status.SENDING

    ).exists()


# ---------------------------------------------------------
# 22.3 CLEAN UP STUDENT PDF FILES
# ---------------------------------------------------------

def cleanup_student_report_files(files):

    failed = 0

    for storage, filename in files:

        try:

            # Preserve files referenced by another report.

            if AcademicReport.objects.filter(
                pdf=filename
            ).exists():

                continue

            # Remove the physical PDF from storage.

            storage.delete(filename)

        except Exception:

            failed += 1

            student_logger.exception(
                "Student report file cleanup failed."
            )

    return failed


# ---------------------------------------------------------
# 22.4 STUDENT DELETION CONFIRMATION AND PROCESSING
# ---------------------------------------------------------

@login_required
@admin_required
@require_http_methods(["GET", "POST"])
def student_delete(request, pk):

    # -----------------------------------------------------
    # 22.4.1 VERIFY ADMINISTRATOR PERMISSION
    # -----------------------------------------------------

    if not is_admin(request.user):

        raise PermissionDenied


    # -----------------------------------------------------
    # 22.4.2 RETRIEVE STUDENT RECORD
    # -----------------------------------------------------

    student = get_object_or_404(
        Student,
        pk=pk
    )


    # -----------------------------------------------------
    # 22.4.3 RETRIEVE ASSOCIATED ENROLMENTS
    # -----------------------------------------------------

    enrollments = Enrollment.objects.filter(

        student=student

    ).select_related(

        "school_class",
        "academic_year"

    )


    # -----------------------------------------------------
    # 22.4.4 RETRIEVE ASSOCIATED ACADEMIC REPORTS
    # -----------------------------------------------------

    reports = AcademicReport.objects.filter(
        enrollment__student=student
    )


    # -----------------------------------------------------
    # 22.4.5 RETRIEVE ASSOCIATED EMAIL LOGS
    # -----------------------------------------------------

    email_logs = EmailLog.objects.filter(
        report__enrollment__student=student
    )


    # -----------------------------------------------------
    # 22.4.6 PREPARE RETURN URL
    # -----------------------------------------------------

    return_enrollment = None

    enrollment_id = (

        request.POST.get("enrollment")

        or request.GET.get("enrollment")

    )

    if enrollment_id:

        try:

            return_enrollment = enrollments.filter(
                pk=int(enrollment_id)
            ).first()

        except (ValueError, TypeError):

            return_enrollment = None

    if return_enrollment is None:

        return_enrollment = enrollments.order_by(
            "-academic_year__name"
        ).first()

    return_url = reverse("dashboard")

    if return_enrollment:

        return_url = reverse(

            "class_detail",

            kwargs={
                "pk": return_enrollment.school_class_id
            }

        )

        return_url += (
            f"?year={return_enrollment.academic_year_id}"
        )


    # -----------------------------------------------------
    # 22.4.7 PROCESS PERMANENT DELETION
    # -----------------------------------------------------

    if request.method == "POST":

        confirmation = request.POST.get(
            "confirmation",
            ""
        ).strip()


        # VALIDATE DELETION CONFIRMATION

        if confirmation != "DELETE":

            messages.error(

                request,

                "Type DELETE to confirm permanent deletion."

            )

        else:

            try:

                with transaction.atomic():

                    # -------------------------------------
                    # LOCK STUDENT RECORD
                    # -------------------------------------

                    student = get_object_or_404(

                        Student.objects.select_for_update(),

                        pk=pk

                    )


                    # -------------------------------------
                    # CHECK ACTIVE EMAIL DISTRIBUTION
                    # -------------------------------------

                    if student_distribution_active(student):

                        messages.error(

                            request,

                            "This student cannot be deleted "
                            "while an associated class email "
                            "distribution is in progress."

                        )

                        return redirect(return_url)


                    # -------------------------------------
                    # RETRIEVE RELATED RECORDS
                    # -------------------------------------

                    student_enrollments = (
                        Enrollment.objects.filter(
                            student=student
                        )
                    )

                    student_reports = (
                        AcademicReport.objects.filter(
                            enrollment__student=student
                        )
                    )

                    student_email_logs = (
                        EmailLog.objects.filter(
                            report__enrollment__student=student
                        )
                    )


                    # -------------------------------------
                    # CAPTURE RECORD COUNTS
                    # -------------------------------------

                    enrollment_count = (
                        student_enrollments.count()
                    )

                    report_count = student_reports.count()

                    email_log_count = (
                        student_email_logs.count()
                    )

                    student_id = str(student.pk)


                    # -------------------------------------
                    # CAPTURE PHYSICAL PDF FILE REFERENCES
                    # -------------------------------------

                    report_files = []

                    for report in student_reports:

                        if report.pdf and report.pdf.name:

                            report_files.append((

                                report.pdf.storage,

                                report.pdf.name

                            ))


                    # -------------------------------------
                    # DELETE STUDENT EMAIL LOGS
                    # -------------------------------------

                    student_email_logs.delete()


                    # -------------------------------------
                    # DELETE ACADEMIC REPORT RECORDS
                    # -------------------------------------

                    student_reports.delete()


                    # -------------------------------------
                    # DELETE STUDENT ENROLMENTS
                    # -------------------------------------

                    student_enrollments.delete()


                    # -------------------------------------
                    # DELETE STUDENT IDENTITY RECORD
                    # -------------------------------------

                    student.delete()


                    # -------------------------------------
                    # CREATE DELETION AUDIT RECORD
                    # -------------------------------------

                    create_audit(

                        request,

                        "STUDENT_DELETED",

                        (
                            f"Student ID: {student_id}; "
                            f"Enrolments: {enrollment_count}; "
                            f"Reports: {report_count}; "
                            f"Email logs: {email_log_count}"
                        )

                    )


                    # -------------------------------------
                    # CLEAN UP FILES AFTER DATABASE COMMIT
                    # -------------------------------------

                    def remove_report_files():

                        failed_files = (
                            cleanup_student_report_files(
                                report_files
                            )
                        )

                        if failed_files:

                            messages.warning(

                                request,

                                f"{failed_files} report file "
                                "cleanup operations failed. "
                                "Contact the administrator."

                            )

                    transaction.on_commit(
                        remove_report_files
                    )


            # ---------------------------------------------
            # HANDLE PROTECTED DATABASE RELATIONSHIPS
            # ---------------------------------------------

            except (ProtectedError, RestrictedError):

                messages.error(

                    request,

                    "The student could not be deleted "
                    "because protected related records "
                    "still exist."

                )

                return redirect(return_url)


            # ---------------------------------------------
            # HANDLE DATABASE ERRORS
            # ---------------------------------------------

            except DatabaseError:

                student_logger.exception(
                    "Student deletion failed."
                )

                messages.error(

                    request,

                    "Student deletion failed due to a "
                    "database error. Please try again."

                )

                return redirect(return_url)


            # ---------------------------------------------
            # SUCCESS NOTIFICATION
            # ---------------------------------------------

            messages.success(

                request,

                "Student record and associated database "
                "records deleted successfully."

            )

            return redirect(return_url)


    # -----------------------------------------------------
    # 22.4.8 STUDENT DELETION CONTEXT
    # -----------------------------------------------------

    context = {

        "student": student,

        "enrollments": enrollments,

        "enrollment_count": enrollments.count(),

        "report_count": reports.count(),

        "email_log_count": email_logs.count(),

        "return_enrollment": return_enrollment,

        "return_url": return_url,

        "distribution_active": (
            student_distribution_active(student)
        ),

        "title": "Delete Student",

        "subtitle": (
            "Permanent student record removal."
        ),

    }


    # -----------------------------------------------------
    # 22.4.9 RENDER STUDENT DELETION PAGE
    # -----------------------------------------------------

    return render(

        request,

        "core/student_delete.html",

        context

    )


# =========================================================
# 23. INDIVIDUAL STUDENT REPORT DISTRIBUTION
# =========================================================

from django.core import signing

from .delivery_service import (
    create_delivery_batch,
    send_student_report,
    finalize_delivery_batch,
    validate_email_content,
    validate_delivery_access,
)


# ---------------------------------------------------------
# 23.1 INDIVIDUAL REPORT SENDING VIEW
# ---------------------------------------------------------

@login_required
@require_http_methods(["GET", "POST"])
def send_individual_report(request, pk):

    # -----------------------------------------------------
    # 23.2 RETRIEVE STUDENT ENROLMENT
    # -----------------------------------------------------

    enrollment = get_object_or_404(
        Enrollment.objects.select_related(
            "student",
            "school_class",
            "academic_year"
        ),
        pk=pk
    )

    school_class = enrollment.school_class
    year = enrollment.academic_year

    validate_delivery_access(
        request.user,
        enrollment
    )

    class_url = (
        f"{reverse('class_detail', args=[school_class.pk])}"
        f"?year={year.pk}"
    )

    if not enrollment.active:

        messages.error(
            request,
            "This student enrolment is inactive."
        )

        return redirect(class_url)


    # -----------------------------------------------------
    # 23.3 RETRIEVE STUDENT DELIVERY SUMMARY
    # -----------------------------------------------------

    summary = get_student_delivery_summary(
        enrollment
    )

    report = summary["report"]

    if report is None:

        messages.warning(
            request,
            "This student has no current verified report."
        )

        return redirect(class_url)

    if summary["status"] == "FILE_ERROR":

        messages.error(
            request,
            "The report PDF could not be accessed."
        )

        return redirect(class_url)

    if not summary["recipients"]:

        messages.warning(
            request,
            "This student has no valid parent email address."
        )

        return redirect(class_url)


    # -----------------------------------------------------
    # 23.4 DEFAULT EMAIL CONTENT
    # -----------------------------------------------------

    if not period_context(request, year)["term_open"]:
        messages.error(request, "Only the active term is open for distribution.")
        return redirect(class_url)

    subject = f"Academic Assessment Report - {year.get_current_term_display()} {year}"

    message = (
        "Dear Parent/Guardian,\n\n"
        "Please find attached your child's academic "
        "assessment report.\n\n"
        "Kind regards,\n"
        "Datus International School"
    )

    recipient_details = summary["recipients"]

    selected_recipients = [
        item["email"]
        for item in recipient_details
        if item["can_send"]
    ]


    # -----------------------------------------------------
    # 23.5 PROCESS EMAIL SENDING REQUEST
    # -----------------------------------------------------

    if request.method == "POST":

        subject = request.POST.get(
            "subject",
            ""
        ).strip()

        message = request.POST.get(
            "message",
            ""
        ).strip()

        selected_recipients = request.POST.getlist(
            "recipients"
        )

        confirm_send = (
            request.POST.get("confirm_send") == "1"
        )

        confirm_resend = (
            request.POST.get("confirm_resend") == "1"
        )

        confirmation_token = request.POST.get(
            "confirmation_token",
            ""
        )

        try:

            # ---------------------------------------------
            # 23.6 VALIDATE CONFIRMATION TOKEN
            # ---------------------------------------------

            preview = signing.loads(
                confirmation_token,
                salt="datus.individual.delivery",
                max_age=900
            )

            if (
                preview.get("term") != year.open_term
                or preview["user_id"] != str(request.user.pk)
                or preview["enrollment_id"] != str(enrollment.pk)
                or preview["report_id"] != report.pk
                or preview["fingerprint"] != summary["fingerprint"]
            ):

                raise ValidationError(
                    "The report has changed. Please review it again."
                )


            # ---------------------------------------------
            # 23.7 VALIDATE EMAIL CONTENT
            # ---------------------------------------------

            subject, message = validate_email_content(
                subject,
                message
            )

            if not confirm_send:

                raise ValidationError(
                    "Please confirm the email distribution."
                )

            if not selected_recipients:

                raise ValidationError(
                    "Select at least one parent email address."
                )


            # ---------------------------------------------
            # 23.8 VALIDATE SELECTED RECIPIENTS
            # ---------------------------------------------

            current_statuses = {
                item["email"]: item["status"]
                for item in recipient_details
            }

            selected_recipients = list(
                dict.fromkeys(
                    normalize_email(address)
                    for address in selected_recipients
                )
            )

            resend_required = False

            for recipient in selected_recipients:

                if (
                    recipient not in current_statuses
                    or recipient not in preview["recipients"]
                ):

                    raise ValidationError(
                        "A selected parent email has changed."
                    )

                status = current_statuses[recipient]

                if status in {
                    "SENDING",
                    "UNKNOWN",
                    "LEGACY_REVIEW",
                }:

                    raise ValidationError(
                        "A selected recipient requires manual "
                        "delivery review."
                    )

                if status == "SENT":

                    if preview["recipients"][recipient] != "SENT":

                        raise ValidationError(
                            "A selected report has already been "
                            "sent. Please review the updated status."
                        )

                    resend_required = True


            # ---------------------------------------------
            # 23.9 REQUIRE RESEND CONFIRMATION
            # ---------------------------------------------

            if resend_required and not confirm_resend:

                raise ValidationError(
                    "Confirm that you intentionally want "
                    "to resend the report."
                )


        except signing.BadSignature:

            messages.error(
                request,
                "Your sending confirmation has expired. "
                "Please review the report again."
            )

            return redirect(
                "send_individual_report",
                pk=enrollment.pk
            )

        except ValidationError as exc:

            for error in exc.messages:

                messages.error(
                    request,
                    error
                )

            return redirect(
                "send_individual_report",
                pk=enrollment.pk
            )


        # -------------------------------------------------
        # 23.10 CREATE EMAIL DISTRIBUTION BATCH
        # -------------------------------------------------

        try:
            batch = create_delivery_batch(
                school_class=school_class, academic_year=year,
                user=request.user, subject=subject, message=message,
            )
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect(class_url)

        result = {
            "sent": 0,
            "failed": 0,
            "skipped": 0,
            "review": 0,
        }


        # -------------------------------------------------
        # 23.11 SEND INDIVIDUAL STUDENT REPORT
        # -------------------------------------------------

        try:

            # Separate previously sent recipients from
            # outstanding recipients to avoid accidental
            # resending during concurrent requests.

            for recipient in selected_recipients:

                recipient_result = send_student_report(
                    enrollment=enrollment,
                    batch=batch,
                    user=request.user,
                    expected_report_id=report.pk,
                    expected_fingerprint=summary["fingerprint"],
                    selected_recipients=[recipient],
                    allow_resend=(
                        confirm_resend
                        and preview["recipients"][recipient] == "SENT"
                    )
                )

                for key in result:

                    result[key] += recipient_result.get(
                        key,
                        0
                    )

        except Exception:

            notification_logger.exception(
                "Individual report distribution interrupted."
            )

            result["review"] += 1

            messages.warning(
                request,
                "Distribution was interrupted. "
                "Review the email history before retrying."
            )

        finally:

            finalize_delivery_batch(
                batch,
                result
            )


        # -------------------------------------------------
        # 23.12 RECORD AUDIT EVENT
        # -------------------------------------------------

        create_audit(
            request,
            "INDIVIDUAL_REPORT_DISTRIBUTION",
            (
                f"Enrollment: {enrollment.pk}; "
                f"Batch: {batch.pk}; "
                f"Sent: {result['sent']}; "
                f"Failed: {result['failed']}; "
                f"Skipped: {result['skipped']}; "
                f"Review: {result['review']}"
            )
        )


        # -------------------------------------------------
        # 23.13 DETERMINE NOTIFICATION LEVEL
        # -------------------------------------------------

        if (
            result["sent"] > 0
            and result["failed"] == 0
            and result["review"] == 0
            and result["skipped"] == 0
        ):

            notification_title = (
                "Individual Report Sent"
            )

            notification_level = (
                Notification.Level.SUCCESS
            )

        elif (
            result["review"] > 0
            or result["sent"] > 0
            or result["skipped"] > 0
        ):

            notification_title = (
                "Report Distribution Requires Attention"
            )

            notification_level = (
                Notification.Level.WARNING
            )

        else:

            notification_title = (
                "Report Distribution Failed"
            )

            notification_level = (
                Notification.Level.ERROR
            )


        # -------------------------------------------------
        # 23.14 GENERATE SYSTEM NOTIFICATION
        # -------------------------------------------------

        dispatch_notification(
            notify_class_activity,
            school_class=school_class,
            academic_year=year,
            title=notification_title,
            message=(
                f"Individual report distribution for "
                f"{school_class} ({year}, {year.get_current_term_display()}). "
                f"{result['sent']} accepted by email backend, "
                f"{result['failed']} failed, "
                f"{result['skipped']} skipped, "
                f"{result['review']} require review."
            ),
            category=Notification.Category.EMAIL,
            level=notification_level,
            actor=request.user,
            link=reverse("email_history"),
            exclude_actor=False
        )


        # -------------------------------------------------
        # 23.15 DISPLAY DISTRIBUTION RESULT
        # -------------------------------------------------

        if result["sent"] > 0:

            messages.success(
                request,
                f"Report email accepted for "
                f"{result['sent']} recipient(s)."
            )

        if result["failed"] > 0:

            messages.error(
                request,
                f"{result['failed']} sending attempt(s) failed."
            )

        if result["skipped"] > 0:

            messages.info(
                request,
                f"{result['skipped']} recipient(s) skipped."
            )

        if result["review"] > 0:

            messages.warning(
                request,
                f"{result['review']} delivery attempt(s) "
                "require manual review."
            )

        return redirect(class_url)


    # -----------------------------------------------------
    # 23.16 GENERATE SIGNED CONFIRMATION TOKEN
    # -----------------------------------------------------

    confirmation_token = signing.dumps(
        {
            "term": year.open_term,
            "user_id": str(request.user.pk),
            "enrollment_id": str(enrollment.pk),
            "report_id": report.pk,
            "fingerprint": summary["fingerprint"],
            "recipients": {
                item["email"]: item["status"]
                for item in recipient_details
            },
        },
        salt="datus.individual.delivery"
    )


    # -----------------------------------------------------
    # 23.17 PREPARE TEMPLATE CONTEXT
    # -----------------------------------------------------

    context = {
        "title": "Send Student Report",
        "subtitle": "Individual report distribution",
        "enrollment": enrollment,
        "student": enrollment.student,
        "school_class": school_class,
        "year": year,
        "report": report,
        "summary": summary,
        "recipients": recipient_details,
        "selected_recipients": selected_recipients,
        "subject": subject,
        "message": message,
        "confirmation_token": confirmation_token,
        "class_url": class_url,
        "is_admin": is_admin(request.user),
    }


    # -----------------------------------------------------
    # 23.18 RENDER INDIVIDUAL SENDING PAGE
    # -----------------------------------------------------

    return render(
        request,
        "core/send_individual.html",
        context
    )



# =========================================================
# END OF INDIVIDUAL STUDENT REPORT DISTRIBUTION
# =========================================================


# =========================================================
# 24. STUDENT INFORMATION EDITING
# =========================================================

@login_required
@admin_required
@require_http_methods(["GET", "POST"])
def student_edit(request, pk):

    # -----------------------------------------------------
    # 24.1 VALIDATE ADMINISTRATOR ACCESS
    # -----------------------------------------------------

    if not is_admin(request.user):

        raise PermissionDenied


    # -----------------------------------------------------
    # 24.2 RETRIEVE STUDENT ENROLMENT
    # -----------------------------------------------------

    enrollment = get_object_or_404(

        Enrollment.objects.select_related(
            "student",
            "school_class",
            "academic_year"
        ),

        pk=pk

    )

    student = enrollment.student

    school_class = enrollment.school_class

    year = enrollment.academic_year

    class_url = (
        f"{reverse('class_detail', args=[school_class.pk])}"
        f"?year={year.pk}"
    )


    # -----------------------------------------------------
    # 24.3 PROCESS STUDENT UPDATE
    # -----------------------------------------------------

    if request.method == "POST":

        try:

            with transaction.atomic():

                # LOCK STUDENT RECORD

                student = get_object_or_404(

                    Student.objects.select_for_update(),

                    pk=student.pk

                )

                # LOCK ENROLMENT RECORD

                enrollment = get_object_or_404(

                    Enrollment.objects.select_for_update(),

                    pk=pk,

                    student=student

                )

                enrollment.student = student

                school_class = enrollment.school_class

                year = enrollment.academic_year

                class_url = (
                    f"{reverse('class_detail', args=[school_class.pk])}"
                    f"?year={year.pk}"
                )


                # -----------------------------------------
                # 24.4 CHECK ACTIVE REPORT DISTRIBUTION
                # -----------------------------------------

                distribution_active = (

                    student_distribution_active(student)

                    or ReportDelivery.objects.filter(

                        enrollment__student=student,

                        status=ReportDelivery.Status.SENDING

                    ).exists()

                )

                if distribution_active:

                    messages.warning(

                        request,

                        "Student information cannot be "
                        "updated while report distribution "
                        "is in progress."

                    )

                    return redirect(
                        "student_edit",
                        pk=pk
                    )


                # -----------------------------------------
                # 24.5 VALIDATE STUDENT EDIT FORM
                # -----------------------------------------

                form = StudentEditForm(

                    request.POST,

                    enrollment=enrollment

                )

                if form.is_valid():

                    changed_fields = []

                    enrollment_fields = []


                    # -------------------------------------
                    # 24.6 UPDATE STUDENT FULL NAME
                    # -------------------------------------

                    new_name = form.cleaned_data[
                        "full_name"
                    ]

                    new_name = clean_name(new_name)

                    review = _review_student_name(
                        request,
                        form,
                        new_name,
                        enrollment
                    )

                    if review is not None:
                        return review

                    if student.full_name != new_name:

                        student.full_name = new_name

                        student.save(
                            update_fields=["full_name"]
                        )

                        changed_fields.append(
                            "Student full name"
                        )


                    # -------------------------------------
                    # 24.7 UPDATE PRIMARY PARENT EMAIL
                    # -------------------------------------

                    new_parent_email = form.cleaned_data[
                        "parent_email"
                    ]

                    if (
                        (enrollment.parent_email or "")
                        != new_parent_email
                    ):

                        enrollment.parent_email = (
                            new_parent_email
                        )

                        enrollment_fields.append(
                            "parent_email"
                        )

                        changed_fields.append(
                            "Parent email"
                        )


                    # -------------------------------------
                    # 24.8 UPDATE SECOND PARENT EMAIL
                    # -------------------------------------

                    new_second_email = form.cleaned_data[
                        "second_parent_email"
                    ]

                    if (
                        (enrollment.second_parent_email or "")
                        != new_second_email
                    ):

                        enrollment.second_parent_email = (
                            new_second_email
                        )

                        enrollment_fields.append(
                            "second_parent_email"
                        )

                        changed_fields.append(
                            "Second parent email"
                        )


                    # -------------------------------------
                    # 24.9 HANDLE UNCHANGED INFORMATION
                    # -------------------------------------

                    if not changed_fields:

                        messages.info(

                            request,

                            "No changes were made to "
                            "the student information."

                        )

                        return redirect(class_url)


                    # -------------------------------------
                    # 24.10 SAVE UPDATED ENROLMENT
                    # -------------------------------------

                    if enrollment_fields:

                        enrollment.save(

                            update_fields=enrollment_fields

                        )


                    # -------------------------------------
                    # 24.11 CREATE AUDIT RECORD
                    # -------------------------------------

                    create_audit(

                        request,

                        "STUDENT_INFORMATION_UPDATED",

                        (
                            f"Student ID: {student.pk}; "
                            f"Enrollment ID: {enrollment.pk}; "
                            f"Class: {school_class}; "
                            f"Academic Year: {year}; "
                            f"Updated fields: "
                            f"{', '.join(changed_fields)}"
                        )

                    )


                    # -------------------------------------
                    # 24.12 AUTOMATIC SYSTEM NOTIFICATION
                    # -------------------------------------

                    dispatch_notification(

                        notify_class_activity,

                        school_class=school_class,

                        academic_year=year,

                        title="Student Information Updated",

                        message=(

                            f"A student record in "
                            f"{school_class} ({year}) "
                            "has been updated."

                        ),

                        category=Notification.Category.STUDENT,

                        level=Notification.Level.INFO,

                        actor=request.user,

                        link=class_url,

                        exclude_actor=True

                    )


                    # -------------------------------------
                    # 24.13 SUCCESS MESSAGE
                    # -------------------------------------

                    messages.success(

                        request,

                        f"{student.full_name}'s information "
                        "has been updated successfully."

                    )


                    # -------------------------------------
                    # 24.14 EMAIL CHANGE INFORMATION
                    # -------------------------------------

                    if enrollment_fields:

                        messages.info(

                            request,

                            "Parent email information has "
                            "changed. Report delivery "
                            "eligibility will be recalculated. "
                            "Previous delivery history "
                            "has been preserved."

                        )

                    return redirect(class_url)


        # -------------------------------------------------
        # 24.15 HANDLE DATABASE ERRORS
        # -------------------------------------------------

        except DatabaseError:

            student_logger.exception(
                "Student information update failed."
            )

            messages.error(

                request,

                "Student information could not be "
                "updated. Please try again."

            )

            return redirect(
                "student_edit",
                pk=pk
            )


    # -----------------------------------------------------
    # 24.16 LOAD EXISTING STUDENT INFORMATION
    # -----------------------------------------------------

    else:

        form = StudentEditForm(
            enrollment=enrollment
        )


    # -----------------------------------------------------
    # 24.17 RETRIEVE REPORT DELIVERY SUMMARY
    # -----------------------------------------------------

    delivery_summary = get_student_delivery_summary(
        enrollment
    )


    # -----------------------------------------------------
    # 24.18 STUDENT EDIT PAGE CONTEXT
    # -----------------------------------------------------

    context = {

        "title": "Edit Student Information",

        "subtitle": (
            "Manage student and parent contact information."
        ),

        "form": form,
        "student": student,
        "enrollment": enrollment,
        "school_class": school_class,
        "year": year,
        "class_url": class_url,
        "delivery_summary": delivery_summary,
        "original_parent_email": (
            enrollment.parent_email or ""
        ),

        "original_second_parent_email": (
            enrollment.second_parent_email or ""
        ),
        "is_admin": is_admin(request.user),

    }


    # -----------------------------------------------------
    # 24.19 RENDER STUDENT EDIT PAGE
    # -----------------------------------------------------

    return render(

        request,

        "core/student_edit.html",

        context

    )

# =========================================================
# 25. NOTIFICATION MANAGEMENT SYSTEM
# =========================================================


# ---------------------------------------------------------
# 25.1 RETRIEVE USER NOTIFICATIONS
# ---------------------------------------------------------

def get_user_notifications(user):

    notifications = Notification.objects.filter(
        recipient=user
    )

    # Restrict class-specific notifications to
    # currently authorised teachers.

    if not is_admin(user):

        assignments = TeacherAssignment.objects.filter(
            teacher=user
        ).values_list(
            "school_class_id",
            "academic_year_id"
        )

        permission_filter = Q(
            school_class__isnull=True
        )

        for class_id, year_id in assignments:

            permission_filter |= Q(
                school_class_id=class_id,
                academic_year_id=year_id
            )

        notifications = notifications.filter(
            permission_filter
        )

    return notifications.order_by(
        "-created_at",
        "-pk"
    )

# =========================================================
# 25.2 VALIDATE NOTIFICATION DESTINATION
# =========================================================

def get_safe_notification_link(request, notification):

    link = (notification.link or "").strip()

    if (
        link
        and link.startswith("/")
        and not link.startswith("//")
        and "\\" not in link
        and not any(ord(char) < 32 for char in link)
        and url_has_allowed_host_and_scheme(
            url=link,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure()
        )
    ):

        return link

    return ""

# ---------------------------------------------------------
# 25.3 SERIALISE NOTIFICATION DATA
# ---------------------------------------------------------

def serialize_notification(request, notification):

    return {

        "id": notification.pk,

        "title": notification.title,

        "message": notification.message,

        "category": notification.category,

        "category_display": (
            notification.get_category_display()
        ),

        "level": notification.level,

        "level_display": (
            notification.get_level_display()
        ),

        "is_read": notification.is_read,

        "created_at": (
            notification.created_at.isoformat()
        ),

        "read_at": (
            notification.read_at.isoformat()
            if notification.read_at
            else None
        ),

        "link": get_safe_notification_link(
            request,
            notification
        ),

    }


# =========================================================
# 25.4 LEGACY NOTIFICATION PAGE REDIRECT
# =========================================================

@never_cache
@login_required
@require_http_methods(["GET"])
def notifications(request):

    return redirect("dashboard")

# =========================================================
# 25.5 NOTIFICATION DROPDOWN FEED API
# =========================================================

@never_cache
@login_required
@require_http_methods(["GET"])
def notification_feed(request):

    # -----------------------------------------------------
    # 25.5.1 RETRIEVE AUTHORISED NOTIFICATIONS
    # -----------------------------------------------------

    notifications = get_user_notifications(request.user)

    # Notification IDs increase as new records are created.
    # Use a stable order for the dropdown and cursor pagination.
    notifications = notifications.order_by("-pk")


    # -----------------------------------------------------
    # 25.5.2 CALCULATE NOTIFICATION COUNTS
    # -----------------------------------------------------

    counts = notifications.aggregate(
        total_count=Count("pk"),
        unread_count=Count("pk", filter=Q(is_read=False)),
        latest_notification_id=Max("pk"),
    )

    total_count = counts["total_count"]
    unread_count = counts["unread_count"]
    read_count = total_count - unread_count

    latest_notification_id = (
        counts["latest_notification_id"] or 0
    )


    # -----------------------------------------------------
    # 25.5.3 APPLY READ / UNREAD FILTER
    # -----------------------------------------------------

    selected_status = request.GET.get(
        "status", "all"
    ).strip().lower()

    if selected_status not in {"all", "read", "unread"}:
        selected_status = "all"

    filtered_notifications = notifications

    if selected_status == "unread":
        filtered_notifications = notifications.filter(
            is_read=False
        )
        filtered_count = unread_count

    elif selected_status == "read":
        filtered_notifications = notifications.filter(
            is_read=True
        )
        filtered_count = read_count

    else:
        filtered_count = total_count


    # -----------------------------------------------------
    # 25.5.4 PAGINATE NOTIFICATIONS
    # -----------------------------------------------------

    page_size = 10

    cursor = request.GET.get("cursor", "").strip()

    current_page = 1
    next_page = None

    total_pages = max(
        1,
        (filtered_count + page_size - 1) // page_size
    )

    if cursor:

        # Cursor pagination keeps older results stable when
        # new notifications arrive while the dropdown is open.
        try:
            cursor_id = int(cursor)

            if not 0 < cursor_id <= 2**63 - 1:
                raise ValueError

        except (ValueError, OverflowError):

            return JsonResponse(
                {
                    "success": False,
                    "message": "Invalid notification cursor.",
                },
                status=400
            )

        records = list(
            filtered_notifications.filter(
                pk__lt=cursor_id
            )[:page_size + 1]
        )

        has_more = len(records) > page_size
        records = records[:page_size]

        # A cursor does not identify a fixed page number.
        current_page = None

    elif "page" in request.GET:

        # Keep page-number requests compatible with older
        # versions of the notification interface.
        paginator = Paginator(
            filtered_notifications,
            page_size
        )

        page_obj = paginator.get_page(
            request.GET.get("page", 1)
        )

        records = list(page_obj)
        current_page = page_obj.number
        total_pages = paginator.num_pages
        filtered_count = paginator.count

        has_more = page_obj.has_next()

        if has_more:
            next_page = page_obj.next_page_number()

    else:

        # Initial load and automatic refresh.
        records = list(
            filtered_notifications[:page_size + 1]
        )

        has_more = len(records) > page_size
        records = records[:page_size]

        if has_more:
            next_page = 2


    # -----------------------------------------------------
    # 25.5.5 PREPARE THE NEXT CURSOR
    # -----------------------------------------------------

    next_cursor = (
        str(records[-1].pk)
        if has_more and records
        else None
    )


    # -----------------------------------------------------
    # 25.5.6 SERIALISE NOTIFICATIONS
    # -----------------------------------------------------

    notification_data = [
        serialize_notification(request, notification)
        for notification in records
    ]


    # -----------------------------------------------------
    # 25.5.7 RETURN JSON RESPONSE
    # -----------------------------------------------------

    return JsonResponse({

        "success": True,
        "status": selected_status,

        "total_count": total_count,
        "unread_count": unread_count,
        "read_count": read_count,
        "filtered_count": filtered_count,

        # Used by notifications.js to detect a new arrival.
        "latest_notification_id": latest_notification_id,

        # Cursor-based loading for the header dropdown.
        "has_more": has_more,
        "next_cursor": next_cursor,

        # Backwards compatibility for numbered pagination.
        "current_page": current_page,
        "total_pages": total_pages,
        "next_page": next_page,

        "notifications": notification_data,

    })


# =========================================================
# 25.6 UNREAD NOTIFICATION COUNTER API
# =========================================================

@never_cache
@login_required
@require_http_methods(["GET"])
def notification_unread_count(request):

    notifications = get_user_notifications(request.user)

    counts = notifications.aggregate(
        unread_count=Count("pk", filter=Q(is_read=False)),
        latest_notification_id=Max("pk"),
    )

    return JsonResponse({

        "success": True,
        "unread_count": counts["unread_count"],
        "latest_notification_id": (
            counts["latest_notification_id"] or 0
        ),

    })


# =========================================================
# 25.7 MARK INDIVIDUAL NOTIFICATION AS READ
# =========================================================

@never_cache
@login_required
@require_POST
@csrf_protect
def notification_mark_read(request, pk):

    # -----------------------------------------------------
    # RETRIEVE AUTHORISED NOTIFICATION
    # -----------------------------------------------------

    notifications = get_user_notifications(
        request.user
    )

    notification = get_object_or_404(

        notifications,

        pk=pk

    )


    # -----------------------------------------------------
    # UPDATE NOTIFICATION READ STATUS
    # -----------------------------------------------------

    notifications.filter(

        pk=notification.pk,

        is_read=False

    ).update(

        is_read=True,

        read_at=timezone.now()

    )


    # -----------------------------------------------------
    # RETRIEVE UPDATED UNREAD COUNT
    # -----------------------------------------------------

    unread_count = notifications.filter(
        is_read=False
    ).count()


    # -----------------------------------------------------
    # RETURN UPDATED NOTIFICATION INFORMATION
    # -----------------------------------------------------

    return JsonResponse({

        "success": True,

        "message": "Notification marked as read.",

        "notification_id": notification.pk,

        "unread_count": unread_count,

        "link": get_safe_notification_link(
            request,
            notification
        ),

    })


# 25.8 MARK ALL NOTIFICATIONS AS READ
@never_cache
@login_required
@require_POST
@csrf_protect
def notification_mark_all_read(request):

    # -----------------------------------------------------
    # RETRIEVE PERSONAL NOTIFICATIONS
    # -----------------------------------------------------

    notifications = get_user_notifications(
        request.user
    )


    # -----------------------------------------------------
    # UPDATE ALL UNREAD NOTIFICATIONS
    # -----------------------------------------------------
    updated_count = notifications.filter(
        is_read=False
    ).update(
        is_read=True,
        read_at=timezone.now()
    )


    # -----------------------------------------------------
    # RECHECK UNREAD NOTIFICATIONS
    # -----------------------------------------------------
    unread_count = notifications.filter(
        is_read=False
    ).count()


    # -----------------------------------------------------
    # RETURN JSON RESPONSE
    # -----------------------------------------------------
    return JsonResponse({
        "success": True,
        "message": "Notifications marked as read.",
        "updated_count": updated_count,
        "unread_count": unread_count,
    })


# =========================================================
# 25.9 MARK NOTIFICATION AS UNREAD
# =========================================================
@never_cache
@login_required
@require_POST
@csrf_protect
def notification_mark_unread(request, pk):

    # RETRIEVE AUTHORISED NOTIFICATION

    notifications = get_user_notifications(
        request.user
    )

    notification = get_object_or_404(

        notifications,

        pk=pk

    )


    # UPDATE NOTIFICATION STATUS

    notifications.filter(

        pk=notification.pk,

        is_read=True

    ).update(

        is_read=False,

        read_at=None

    )


    # RETRIEVE UPDATED UNREAD COUNT

    unread_count = notifications.filter(
        is_read=False
    ).count()


    return JsonResponse({

        "success": True,

        "message": "Notification marked as unread.",

        "notification_id": notification.pk,

        "unread_count": unread_count,

    })




# =========================================================
# END OF NOTIFICATION MANAGEMENT SYSTEM
# =========================================================


# =========================================================
# END OF VIEWS.PY
#
# DATUS INTERNATIONAL SCHOOL
# DATUS REPORTCONNECT
# =========================================================


# Academic terms. Switching the school's period and browsing an archive are separate actions.
@login_required
@admin_required
@require_POST
@transaction.atomic
def activate_term(request):
    term = parse_term(request.POST.get("term"))
    years = list(AcademicYear.objects.select_for_update().order_by("pk"))
    year = next((y for y in years if str(y.pk) == request.POST.get("year")), None)
    if not year or year.archived or request.POST.get("confirm") != "yes":
        messages.error(request, "Choose a non-archived year and confirm the term change.")
    elif EmailBatch.objects.filter(status=EmailBatch.Status.SENDING).exists():
        messages.error(request, "Wait for report distribution to finish before switching terms.")
    else:
        previous = next((y for y in years if y.current), None)
        old_label = (f"{previous} {previous.get_current_term_display()}"
                     if previous and previous.open_term else "No active term")
        year.current = True
        year.current_term = term
        year.save(update_fields=["current", "current_term"])
        label = f"{year} {year.get_current_term_display()}"
        create_audit(request, "TERM_ACTIVATED", f"{old_label} to {label}")
        messages.success(request, f"{label} is now open for reports.")
    return redirect("years")


@login_required
@admin_required
@require_POST
@transaction.atomic
def assign_report_term(request, pk):
    """Classify one historical PDF without changing past delivery records."""
    term = parse_term(request.POST.get("term"))
    report = get_object_or_404(AcademicReport.objects.select_for_update(), pk=pk)
    if report.term or request.POST.get("confirm") != "yes":
        messages.error(request, "Only unassigned reports can be classified. Confirm your selection.")
        return redirect("report_review", pk=pk)
    report.term = term
    report.save(update_fields=["term"])
    year = report.enrollment.academic_year
    create_audit(request, "REPORT_TERM_ASSIGNED", f"Report {pk}, {year}, {report.term_label}")
    messages.success(request, f"Report assigned to {year}, {report.term_label}. No email was sent.")
    return redirect("report_review", pk=pk)
