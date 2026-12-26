"""Student report archive and protected PDF access."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Exists, F, OuterRef, Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import (
    AcademicReport, AcademicYear, EmailLog, Enrollment, ReportDelivery,
    TeacherAssignment,
)
from .terms import filter_records
from .views import is_admin


def _enrollments(user):
    """Permission is an exact class/year pair, including for former students."""
    records = Enrollment.objects.all()
    if is_admin(user):
        return records
    assigned = TeacherAssignment.objects.filter(
        teacher=user, school_class_id=OuterRef("school_class_id"),
        academic_year_id=OuterRef("academic_year_id"),
    )
    return records.filter(Exists(assigned))


def _reports(user):
    return AcademicReport.objects.filter(enrollment__in=_enrollments(user))


def _email_summary(report):
    # Count each recorded attempt, not unique parents or confirmed inbox delivery.
    logs = report.history_logs
    if logs:
        accepted = [log.sent_at for log in logs if log.status == EmailLog.Status.SENT and log.sent_at]
        return {
            "sent": sum(log.status == EmailLog.Status.SENT for log in logs),
            "failed": sum(log.status == EmailLog.Status.FAILED for log in logs),
            "pending": sum(log.status == EmailLog.Status.PENDING for log in logs),
            "date": max(accepted, default=None),
        }
    # Delivery tracking can survive removal of an email-history batch.
    tracked = report.history_tracking
    accepted = [d.last_sent_at for d in tracked if d.last_sent_at]
    return {
        "sent": len(accepted),
        "failed": sum(d.status == ReportDelivery.Status.FAILED for d in tracked),
        "pending": sum(d.status in {"SENDING", "UNKNOWN", "PENDING"} for d in tracked),
        "date": max(accepted, default=None),
        "summary_only": bool(tracked),
    }


@login_required
@require_safe
@never_cache
def student_report_history(request, pk):
    enrollments = _enrollments(request.user).filter(student_id=pk)
    context_rows = enrollments.select_related("student", "academic_year", "school_class")
    origin = request.GET.get("origin")
    if origin and (not origin.isdecimal() or len(origin) > 18):
        raise Http404
    if origin:
        context_rows = context_rows.filter(pk=origin)
    current = context_rows.order_by("-academic_year__name", "-pk").first()
    if current is None:
        raise Http404

    archive = AcademicReport.objects.filter(enrollment__in=enrollments)
    reports, filters = filter_records(request, archive, "enrollment__academic_year_id")
    filters["filter_years"] = AcademicYear.objects.filter(
        pk__in=enrollments.values("academic_year_id")
    ).order_by("-name")
    status = request.GET.get("status", "")
    if status:
        if status not in AcademicReport.Status.values:
            raise Http404
        reports = reports.filter(status=status)

    # Compare against all versions, even when the verification filter hides one.
    newer = AcademicReport.objects.filter(
        enrollment_id=OuterRef("enrollment_id")
    ).filter(
        Q(uploaded_at__gt=OuterRef("uploaded_at"))
        | Q(uploaded_at=OuterRef("uploaded_at"), pk__gt=OuterRef("pk"))
    )
    reports = reports.annotate(
        superseded=Exists(newer.filter(term=OuterRef("term")))
    ).select_related(
        "enrollment__school_class", "enrollment__academic_year",
    ).prefetch_related(
        Prefetch("emaillog_set", queryset=EmailLog.objects.only(
            "report_id", "status", "sent_at"
        ), to_attr="history_logs"),
        Prefetch("deliveries", queryset=ReportDelivery.objects.only(
            "report_id", "status", "last_sent_at"
        ), to_attr="history_tracking"),
    ).order_by(
        "-enrollment__academic_year__name", F("term").desc(nulls_last=True),
        "-uploaded_at", "-pk",
    )
    page = Paginator(reports, 12).get_page(request.GET.get("page"))
    for report in page:
        report.email_summary = _email_summary(report)

    return render(request, "core/student_report_history.html", {
        **filters,
        "origin": current,
        "student": current.student,
        "page_obj": page,
        "statuses": AcademicReport.Status.choices,
        "status": status,
        "total_reports": archive.count(),
        "year_count": archive.values("enrollment__academic_year_id").distinct().count(),
        "filtered": bool(status or filters["filter_term"] or filters["filter_year"]),
    })


@login_required
@require_safe
@never_cache
def report_pdf(request, pk=None, path=None):
    """Also handle legacy MEDIA_URL links under Django's development server."""
    visible = _reports(request.user)
    if pk is not None:
        report = get_object_or_404(visible, pk=pk)
    else:
        report = visible.filter(pdf=path).first()
    if not report or not report.pdf:
        raise Http404("Report PDF unavailable.")
    try:
        stream = report.pdf.open("rb")
    except OSError as exc:
        raise Http404("Report PDF unavailable.") from exc
    response = FileResponse(
        stream, as_attachment=request.GET.get("download") == "1",
        filename=f"report-{report.pk}.pdf", content_type="application/pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
