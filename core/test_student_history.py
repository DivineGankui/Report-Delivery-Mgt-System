import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    AcademicReport, AcademicYear, EmailBatch, EmailLog, Enrollment, ReportDelivery,
    SchoolClass, Student, TeacherAssignment, User,
)


class StudentHistoryTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.admin = User.objects.create(username="head", role="ADMIN")
        self.teacher = User.objects.create(username="teacher", role="TEACHER")
        self.student = Student.objects.create(full_name="Test Student")
        self.new_year = AcademicYear.objects.create(name="2026/2027", current=True, current_term=1)
        self.old_year = AcademicYear.objects.create(name="2025/2026", archived=True)
        self.school = SchoolClass.objects.create(name="PYP 3")
        self.other = SchoolClass.objects.create(name="PYP 4")
        self.old = self.enrol(self.student, self.school, self.old_year, active=False)
        self.new = self.enrol(self.student, self.other, self.new_year)
        self.url = reverse("student_report_history", args=[self.student.pk])
        self.client.force_login(self.admin)

    def enrol(self, student, school, year, active=True):
        return Enrollment.objects.create(
            student=student, school_class=school, academic_year=year, active=active,
            parent_email="parent@example.org",
        )

    def report(self, enrollment, term=1, status="VERIFIED", name="sample.pdf"):
        return AcademicReport.objects.create(
            enrollment=enrollment, uploaded_by=self.admin, term=term, status=status,
            pdf=ContentFile(b"%PDF-1.4 test", name=name), original_filename=name,
        )

    def assign(self, school, year):
        return TeacherAssignment.objects.create(
            teacher=self.teacher, school_class=school, academic_year=year
        )

    def test_browse_years_and_older_versions_without_merging_names(self):
        old = self.report(self.old, 3)
        previous = self.report(self.new, 1)
        latest = self.report(self.new, 1, "REVIEW")
        other = Student.objects.create(full_name=self.student.full_name)
        self.report(self.enrol(other, self.school, self.new_year), name="unrelated.pdf")
        r = self.client.get(self.url)
        self.assertEqual([a.pk for a in r.context["page_obj"]], [latest.pk, previous.pk, old.pk])
        self.assertEqual(r.context["year_count"], 2)
        self.assertEqual(r.context["total_reports"], 3)
        self.assertContains(r, "Earlier version", count=1)
        self.assertNotContains(r, "unrelated.pdf")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertContains(self.client.get(reverse("class_detail", args=[self.other.pk])), self.url)
        self.assertContains(self.client.get(reverse("reports")), self.url)
        self.assertContains(self.client.get(reverse("report_review", args=[old.pk])), self.url)

    def test_term_year_status_and_unassigned_filters(self):
        self.report(self.old, 1, "FLAGGED")
        self.report(self.new, 1, "FLAGGED")
        self.report(self.new, 1, "REVIEW")
        self.report(self.new, None, name="unassigned.pdf")
        r = self.client.get(self.url, {"year":self.new_year.pk, "term":"1", "status":"FLAGGED"})
        self.assertEqual(r.context["page_obj"].paginator.count, 1)
        self.assertContains(r, "Earlier version")
        self.assertNotContains(r, "unassigned.pdf")
        r = self.client.get(self.url, {"term": "unassigned"})
        self.assertContains(r, "unassigned.pdf")
        self.assertEqual(r.context["page_obj"].paginator.count, 1)
        for field in ("term", "status", "year", "origin"):
            self.assertEqual(self.client.get(self.url, {field: "bad"}).status_code, 404)

    def test_teacher_needs_exact_class_and_year_for_each_row_and_pdf(self):
        archive = self.report(self.old, 2, name="old-private.pdf")
        allowed = self.report(self.new, 1, name="current.pdf")
        self.client.force_login(self.teacher)
        self.assign(self.school, self.new_year)
        self.assign(self.other, self.old_year)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        assignment = self.assign(self.other, self.new_year)
        r = self.client.get(self.url)
        self.assertEqual(r.context["total_reports"], 1)
        self.assertNotContains(r, self.old_year.name)
        self.assertNotContains(r, archive.original_filename)
        self.assertContains(r, allowed.original_filename)
        self.assertEqual(self.client.get(self.url, {"origin":self.old.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse("report_pdf", args=[archive.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("report_pdf", args=[allowed.pk])).status_code, 200)
        assignment.delete()
        self.assertEqual(self.client.get(reverse("report_pdf", args=[allowed.pk])).status_code, 404)

    def test_pdf_headers_download_and_missing_file(self):
        report = self.report(self.old)
        url = reverse("report_pdf", args=[report.pk])
        for query, header in [({}, "inline"), ({"download":1}, "attachment")]:
            r = self.client.get(url, query)
            self.assertEqual(r["Content-Type"], "application/pdf")
            self.assertTrue(r["Content-Disposition"].startswith(header))
            self.assertIn("no-store", r["Cache-Control"])
            self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4 test")
        self.assertEqual(self.client.post(url).status_code, 405)
        report.pdf.storage.delete(report.pdf.name)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        for target in (self.url, url):
            self.assertEqual(self.client.get(target).status_code, 302)

    def test_empty_and_paginated_history(self):
        self.assertContains(self.client.get(self.url), "No reports to show")
        for _ in range(13):
            self.report(self.new)
        r = self.client.get(self.url, {"year":self.new_year.pk, "term":"1", "page":2})
        self.assertContains(r, "Page 2 of 2")
        self.assertContains(r, "term=1")
        self.assertEqual(len(r.context["page_obj"]), 1)
        self.assertContains(self.client.get(self.url, {"term":2}), "No matching reports")

    def test_email_attempts_and_surviving_delivery_records(self):
        report = self.report(self.new)
        batch = EmailBatch.objects.create(
            academic_year=self.new_year, school_class=self.other,
            initiated_by=self.admin, term=1, subject="Demo", message="Demo",
        )
        for status in ("SENT", "FAILED", "PENDING"):
            EmailLog.objects.create(
                batch=batch, report=report, student_name=self.student.full_name,
                recipient=self.new.parent_email, status=status,
                sent_at=timezone.now() if status == "SENT" else None,
            )
        ReportDelivery.objects.create(
            enrollment=self.new, report=report, recipient=self.new.parent_email,
            status="SENT", last_sent_at=timezone.now(), report_fingerprint="test",
        )
        r = self.client.get(self.url)
        self.assertContains(r, "Accepted by mail server")
        self.assertContains(r, "1 failed")
        self.assertContains(r, "1 awaiting confirmation")
        self.assertNotContains(r, self.new.parent_email)
        batch.delete()
        self.assertContains(self.client.get(self.url), "Delivery summary only")
