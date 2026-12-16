from django.test import TestCase
from django.urls import reverse

from .models import User, Student

from .student_checks import (
    excel_student,
    name_index
)


class StudentNameTests(TestCase):

    def setUp(self):

        admin = User.objects.create_user(

            username="test_names_admin",

            role="ADMIN",

            is_superuser=True,

            is_staff=True

        )

        self.client.force_login(admin)

        self.student = Student.objects.create(
            full_name="Ama   Mensah"
        )


    def test_review_and_confirm(self):

        url = reverse("student_create")

        data = {
            "full_name": " AMA mensah "
        }

        response = self.client.post(
            url,
            data
        )

        self.assertTemplateUsed(
            response,
            "core/student_name_review.html"
        )

        self.assertEqual(
            Student.objects.count(),
            1
        )

        data.update(

            different_student="yes",

            student_review_token=(
                response.context["token"]
            )

        )

        self.client.post(
            url,
            data
        )

        self.assertEqual(
            Student.objects.count(),
            2
        )

        # Repeating the confirmation should
        # not create a third record.

        self.client.post(
            url,
            data
        )

        self.assertEqual(
            Student.objects.count(),
            2
        )


    def test_excel_checks(self):

        index = name_index()

        pk = self.student.pk


        with self.assertRaises(ValueError):

            excel_student(
                "AMA MENSAH",
                "",
                index
            )


        with self.assertRaises(ValueError):

            excel_student(
                "Another Child",
                pk,
                index
            )


        self.assertEqual(

            excel_student(
                "Ama Mensah",
                pk,
                index
            ),

            (self.student, False)

        )
