import tempfile
from contextlib import redirect_stdout
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from .delivery_service import create_delivery_batch, get_student_delivery_summary, get_verified_report
from .models import (
    AcademicReport, AcademicYear, AuditEvent, EmailBatch, Enrollment, SchoolClass,
    Student, TeacherAssignment, User,
)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
class AcademicTermTests(TransactionTestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.admin = User.objects.create(username="admin", role="ADMIN")
        self.teacher = User.objects.create(username="teacher", role="TEACHER")
        self.year = AcademicYear.objects.create(name="2026/2027", current=True, current_term=1)
        self.school = SchoolClass.objects.create(name="PYP 3")
        self.student = Student.objects.create(full_name="Test Learner")
        self.e = Enrollment.objects.create(
            student=self.student, school_class=self.school, academic_year=self.year,
            parent_email="parent@example.org",
        )
        self.client.force_login(self.admin)
        self.bulk = reverse("send_class_reports", args=[self.school.pk])
        self.single = reverse("send_individual_report", args=[self.e.pk])

    def report(self, term, status="VERIFIED"):
        return AcademicReport.objects.create(
            term=term, enrollment=self.e, status=status, uploaded_by=self.admin,
            original_filename=f"period-{term}.pdf",
            pdf=SimpleUploadedFile(f"period-{term}.pdf", b"%PDF-1.6 test"),
        )

    def activate(self, term, year=None):
        return self.client.post(reverse("activate_term"), {
            "year": (year or self.year).pk, "term": term, "confirm": "yes",
        })

    def test_activate_year_and_term(self):
        self.assertEqual(self.client.get(reverse("activate_term")).status_code, 405)
        self.assertEqual(self.activate(8).status_code, 404)
        new = AcademicYear.objects.create(name="2027/2028")
        self.activate(2, new)
        self.year.refresh_from_db()
        self.assertFalse(self.year.current)
        self.assertEqual(AcademicYear.objects.get(current=True).open_term, 2)
        self.assertTrue(AuditEvent.objects.filter(action="TERM_ACTIVATED").exists())
        self.assertContains(self.client.get(reverse("years")), "Second Term")
        self.activate(3, AcademicYear.objects.create(name="2025/2026", archived=True))
        self.assertEqual(AcademicYear.objects.get(current=True).open_term, 2)

    def test_permissions(self):
        report = self.report(None)
        self.client.force_login(self.teacher)
        self.activate(3)
        self.assertEqual(AcademicYear.objects.get(current=True).open_term, 1)
        self.assertEqual(self.client.get(reverse("report_review", args=[report.pk])).status_code, 404)
        TeacherAssignment.objects.create(teacher=self.teacher, school_class=self.school, academic_year=self.year)
        self.client.post(reverse("assign_report_term", args=[report.pk]), {"term": 1, "confirm":"yes"})
        report.refresh_from_db()
        self.assertIsNone(report.term)
        self.assertNotContains(self.client.get(reverse("report_review", args=[report.pk])), "Assign term")

    def test_no_guess_and_one_time_assignment(self):
        report = self.report(None)
        self.assertIsNone(get_verified_report(self.e))
        self.assertContains(self.client.get(reverse("report_review", args=[report.pk])), "Assign term")
        for term in [2, 3]:
            self.client.post(reverse("assign_report_term", args=[report.pk]), {"term": term, "confirm":"yes"})
        report.refresh_from_db()
        self.assertEqual(report.term, 2)
        self.assertIsNone(get_verified_report(self.e))
        self.assertFalse(EmailBatch.objects.exists())

    def test_latest_only_within_term(self):
        first = self.report(1)
        self.report(2)
        self.report(None)
        self.assertEqual(get_verified_report(self.e), first)
        self.report(1, "REVIEW")
        self.assertIsNone(get_verified_report(self.e))

    def test_dashboard_class_and_filters(self):
        self.report(1)
        old = self.report(2)
        self.report(2, "REVIEW")
        self.report(None)
        self.assertEqual(self.client.get("/").context["reports"], 1)
        self.assertEqual(self.client.get("/?term=2").context["reports"], 2)
        url = reverse("class_detail", args=[self.school.pk])
        self.assertContains(self.client.get(url), self.single)
        archive = self.client.get(url, {"term": 2})
        self.assertNotContains(archive, self.single)
        self.assertEqual(archive.context["total_reports"], 2)
        self.assertContains(archive, "Pending review")
        self.assertEqual(self.client.get(self.single, {"term":2}).status_code, 302)
        self.assertEqual(self.client.get(self.bulk, {"term":2}).status_code, 302)
        reports = self.client.get(reverse("reports"), {"term":2, "status":"VERIFIED", "year":self.year.pk})
        self.assertEqual(list(reports.context["reports"]), [old])
        self.assertEqual(self.client.post(reverse("report_review", args=[old.pk])).status_code, 403)
        self.assertEqual(self.client.get("/?term=999").status_code, 404)

    def test_upload_and_stale_form(self):
        url = reverse("upload_reports")
        self.assertContains(self.client.get(url), "First Term")
        for term in (2, 1):
            self.client.post(url, {
                "term": term, "academic_year":self.year.pk, "school_class":self.school.pk,
                "pdfs": SimpleUploadedFile("Test Learner.pdf", b"%PDF-1.6 test", content_type="application/pdf")
            })
        self.assertEqual(AcademicReport.objects.get().term, 1)
        self.assertEqual(AcademicReport.objects.get().status, "REVIEW")

    def test_no_active_term_blocks_distribution_and_uploads(self):
        self.report(None)
        AcademicYear.objects.update(current_term=None)
        self.assertEqual(self.client.get(reverse("upload_reports")).status_code, 302)
        for url in (self.single, self.bulk):
            self.assertEqual(self.client.get(url).status_code, 302)
        with self.assertRaises(ValidationError):
            create_delivery_batch(self.school, self.year, self.admin, "Report", "My message")

    def test_active_send_blocks_switch(self):
        create_delivery_batch(self.school, self.year, self.admin, "Report", "My message")
        self.activate(2)
        self.assertEqual(AcademicYear.objects.get(current=True).open_term, 1)

    def test_old_confirmation_rejected(self):
        self.report(1)
        self.report(2)
        previews = [(url, self.client.get(url).context["confirmation_token"])
                    for url in (self.single, self.bulk)]
        self.activate(2)
        for url, token in previews:
            self.client.post(url, {"subject":"Report", "message":"Hello", "confirmation_token":token,
                                   "confirm_send":"yes" if url == self.bulk else "1",
                                   "recipients":self.e.parent_email})
        self.assertFalse(EmailBatch.objects.exists())

    def test_bulk_then_individual_in_next_term(self):
        for term, url in [(1, self.bulk), (2, self.single)]:
            self.activate(term)
            report = self.report(term)
            preview = self.client.get(url)
            self.assertContains(preview, report.term_label)
            with redirect_stdout(StringIO()):
                response = self.client.post(url, {
                    "subject":"Report", "message":"Hello", "recipients":self.e.parent_email,
                    "confirm_send":"yes" if url == self.bulk else "1",
                    "confirmation_token":preview.context["confirmation_token"],
                })
            self.assertTrue(EmailBatch.objects.filter(term=term).exists(), (term, [str(m) for m in response.wsgi_request._messages]))
            batch = EmailBatch.objects.get(term=term)
            self.assertEqual(batch.logs.get().report_id, report.pk)
            self.assertEqual(batch.logs.get().status, "SENT")
            self.e.refresh_from_db()
            self.assertEqual(get_student_delivery_summary(self.e)["status"], "SENT")
            self.report(term)  # Same file uploaded again in the same term.
            self.assertFalse(get_student_delivery_summary(self.e)["can_send"])
        history = self.client.get(reverse("email_history"), {"year": self.year.pk, "term":1})
        self.assertEqual(history.context["total_batches"], 1)
        self.assertEqual(history.context["batches"][0].term, 1)
