
# =========================================================
# DATUS REPORTCONNECT
# DATUS INTERNATIONAL SCHOOL
# IB PYP REPORT MANAGEMENT SYSTEM
#
# FILE: forms.py
# DESCRIPTION: System forms and data validation
# =========================================================


# =========================================================
# 01. IMPORTS
# =========================================================

from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import (
    User,
    Student,
    Enrollment,
    SchoolClass,
    AcademicYear,
    AcademicReport,
    TeacherAssignment,
)


# =========================================================
# 02. MULTIPLE FILE UPLOAD WIDGET
# =========================================================

class MultipleFileInput(forms.ClearableFileInput):

    allow_multiple_selected = True


class MultipleFileField(forms.FileField):

    widget = MultipleFileInput

    def clean(self, data, initial=None):

        single_file_clean = super().clean

        if isinstance(data, (list, tuple)):

            if not data:
                return single_file_clean(None, initial)

            return [
                single_file_clean(file, initial)
                for file in data
            ]

        return single_file_clean(data, initial)


# =========================================================
# 03. USER CREATION FORM
# =========================================================

class UserCreateForm(UserCreationForm):

    class Meta:

        model = User

        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
        )


# =========================================================
# 04. STUDENT REGISTRATION FORM
# =========================================================

class StudentForm(forms.ModelForm):

    class Meta:

        model = Student

        fields = (
            "full_name",
        )

        widgets = {

            "full_name": forms.TextInput(
                attrs={
                    "placeholder": "Student full name",
                }
            ),

        }


# =========================================================
# 05. STUDENT ENROLMENT FORM
# =========================================================

class EnrollmentForm(forms.ModelForm):


    # -----------------------------------------------------
    # 05.1 FORM INITIALIZATION
    # -----------------------------------------------------

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["student"].empty_label = (
            "Select a registered student"
        )

        self.fields["school_class"].empty_label = (
            "Select school class"
        )

        self.fields["academic_year"].empty_label = (
            "Select academic year"
        )


    # -----------------------------------------------------
    # 05.2 MODEL CONFIGURATION
    # -----------------------------------------------------

    class Meta:

        model = Enrollment

        fields = (

            "student",

            "school_class",

            "academic_year",

            "parent_email",

            "second_parent_email",

            "active",

        )


        # -------------------------------------------------
        # 05.3 FIELD LABELS
        # -------------------------------------------------

        labels = {

            "student": "Student",

            "school_class": "School Class",

            "academic_year": "Academic Year",

            "parent_email": "Parent / Guardian Email",

            "second_parent_email": "Second Parent Email",

            "active": "Active Enrolment",

        }


        # -------------------------------------------------
        # 05.4 FORM WIDGETS
        # -------------------------------------------------

        widgets = {

            "student": forms.Select(
                attrs={
                    "class": "enrolment-select",
                }
            ),

            "school_class": forms.Select(
                attrs={
                    "class": "enrolment-select",
                }
            ),

            "academic_year": forms.Select(
                attrs={
                    "class": "enrolment-select",
                }
            ),

            "parent_email": forms.EmailInput(
                attrs={
                    "class": "enrolment-input",
                    "placeholder": "parent@example.com",
                    "autocomplete": "off",
                }
            ),

            "second_parent_email": forms.EmailInput(
                attrs={
                    "class": "enrolment-input",
                    "placeholder": "guardian@example.com",
                    "autocomplete": "off",
                }
            ),

            "active": forms.CheckboxInput(
                attrs={
                    "class": "enrolment-checkbox",
                }
            ),

        }


# =========================================================
# 06. STUDENT EDIT FORM
# =========================================================

class StudentEditForm(forms.Form):


    # -----------------------------------------------------
    # 06.1 STUDENT FULL NAME
    # -----------------------------------------------------

    full_name = forms.CharField(

        label="Student Full Name",

        max_length=Student._meta.get_field(
            "full_name"
        ).max_length,

        required=True,

        strip=True,

        widget=forms.TextInput(
            attrs={
                "class": "se-input",
                "placeholder": "Enter student full name",
                "autocomplete": "off",
            }
        ),

    )


    # -----------------------------------------------------
    # 06.2 PRIMARY PARENT EMAIL
    # -----------------------------------------------------

    parent_email = forms.EmailField(

        label="Parent / Guardian Email",

        max_length=254,

        required=False,

        widget=forms.EmailInput(
            attrs={
                "class": "se-input",
                "placeholder": "parent@example.com",
                "autocomplete": "off",
            }
        ),

    )


    # -----------------------------------------------------
    # 06.3 SECOND PARENT EMAIL
    # -----------------------------------------------------

    second_parent_email = forms.EmailField(

        label="Second Parent / Guardian Email",

        max_length=254,

        required=False,

        widget=forms.EmailInput(
            attrs={
                "class": "se-input",
                "placeholder": "guardian@example.com",
                "autocomplete": "off",
            }
        ),

    )


    # -----------------------------------------------------
    # 06.4 INITIALIZE EXISTING STUDENT INFORMATION
    # -----------------------------------------------------

    def __init__(self, *args, enrollment, **kwargs):

        self.enrollment = enrollment

        self.student = enrollment.student

        initial = dict(
            kwargs.pop("initial", {}) or {}
        )

        initial.update({

            "full_name": self.student.full_name,

            "parent_email": enrollment.parent_email,

            "second_parent_email": (
                enrollment.second_parent_email
            ),

        })

        kwargs["initial"] = initial

        super().__init__(*args, **kwargs)


    # -----------------------------------------------------
    # 06.5 NORMALIZE EMAIL ADDRESSES
    # -----------------------------------------------------

    @staticmethod
    def normalize_address(value):

        value = (value or "").strip()

        if not value:

            return ""

        local_part, domain = value.rsplit("@", 1)

        return f"{local_part}@{domain.lower()}"


    # -----------------------------------------------------
    # 06.6 VALIDATE STUDENT NAME
    # -----------------------------------------------------

    def clean_full_name(self):

        full_name = self.cleaned_data.get(
            "full_name",
            ""
        )

        full_name = " ".join(
            full_name.split()
        )

        if not full_name:

            raise forms.ValidationError(
                "Enter the student's full name."
            )

        return full_name


    # -----------------------------------------------------
    # 06.7 VALIDATE PRIMARY PARENT EMAIL
    # -----------------------------------------------------

    def clean_parent_email(self):

        return self.normalize_address(

            self.cleaned_data.get(
                "parent_email",
                ""
            )

        )


    # -----------------------------------------------------
    # 06.8 VALIDATE SECOND PARENT EMAIL
    # -----------------------------------------------------

    def clean_second_parent_email(self):

        return self.normalize_address(

            self.cleaned_data.get(
                "second_parent_email",
                ""
            )

        )


    # -----------------------------------------------------
    # 06.9 PREVENT DUPLICATE PARENT EMAIL ADDRESSES
    # -----------------------------------------------------

    def clean(self):

        cleaned_data = super().clean()

        parent_email = cleaned_data.get(
            "parent_email"
        )

        second_parent_email = cleaned_data.get(
            "second_parent_email"
        )

        if parent_email and second_parent_email:

            if (
                parent_email.casefold()
                == second_parent_email.casefold()
            ):

                self.add_error(

                    "second_parent_email",

                    "The second parent email must be "
                    "different from the first parent email."

                )

        return cleaned_data


# =========================================================
# 07. ACADEMIC REPORT UPLOAD FORM
# =========================================================

class ReportUploadForm(forms.Form):


    # -----------------------------------------------------
    # 07.1 ACADEMIC YEAR SELECTION
    # -----------------------------------------------------

    academic_year = forms.ModelChoiceField(

        queryset=AcademicYear.objects.all(),

        label="Academic Year",

        empty_label="Select academic year",

        required=True,

        widget=forms.Select(
            attrs={
                "class": "upload-select",
            }
        ),

    )


    # -----------------------------------------------------
    # 07.2 SCHOOL CLASS SELECTION
    # -----------------------------------------------------

    school_class = forms.ModelChoiceField(

        queryset=SchoolClass.objects.filter(
            active=True
        ).order_by(
            "sort_order",
            "name"
        ),

        label="School Class",

        empty_label="Select school class",

        required=True,

        widget=forms.Select(
            attrs={
                "class": "upload-select",
            }
        ),

    )


    # -----------------------------------------------------
    # 07.3 MULTIPLE PDF REPORT UPLOAD
    # -----------------------------------------------------

    pdfs = MultipleFileField(

        label="PDF Reports",

        required=True,

        help_text=(
            "Select one or more PDF files. "
            "Files are matched using student names "
            "in filenames and PDF text."
        ),

        widget=MultipleFileInput(
            attrs={
                "class": "upload-file-input",
                "accept": ".pdf,application/pdf",
                "multiple": True,
            }
        ),

    )


# =========================================================
# 08. REPORT REVIEW FORM
# =========================================================

class ReportReviewForm(forms.ModelForm):

    class Meta:

        model = AcademicReport

        fields = (

            "enrollment",

            "extracted_name",

            "status",

            "notes",

        )


# =========================================================
# 09. ACADEMIC YEAR FORM
# =========================================================

class AcademicYearForm(forms.ModelForm):


    # -----------------------------------------------------
    # 09.1 MODEL CONFIGURATION
    # -----------------------------------------------------

    class Meta:

        model = AcademicYear

        fields = (

            "name",

            "start_date",

            "end_date",

            "current",

            "archived",

        )


        # -------------------------------------------------
        # 09.2 FIELD LABELS
        # -------------------------------------------------

        labels = {

            "name": "Academic Year Name",

            "start_date": "Start Date",

            "end_date": "End Date",

            "current": "Current Academic Year",

            "archived": "Archived Academic Year",

        }


        # -------------------------------------------------
        # 09.3 FORM WIDGETS
        # -------------------------------------------------

        widgets = {

            "name": forms.TextInput(
                attrs={
                    "placeholder": "e.g. 2027/2028",
                    "autocomplete": "off",
                }
            ),

            "start_date": forms.DateInput(
                format="%Y-%m-%d",
                attrs={
                    "type": "date",
                }
            ),

            "end_date": forms.DateInput(
                format="%Y-%m-%d",
                attrs={
                    "type": "date",
                }
            ),

        }


    # -----------------------------------------------------
    # 09.4 VALIDATE ACADEMIC SESSION DATES
    # -----------------------------------------------------

    def clean(self):

        cleaned_data = super().clean()

        start_date = cleaned_data.get(
            "start_date"
        )

        end_date = cleaned_data.get(
            "end_date"
        )

        if start_date and end_date:

            if end_date < start_date:

                self.add_error(

                    "end_date",

                    "End date cannot be earlier "
                    "than start date."

                )

        return cleaned_data


# =========================================================
# 10. TEACHER ASSIGNMENT FORM
# =========================================================

class TeacherAssignmentForm(forms.ModelForm):

    class Meta:

        model = TeacherAssignment

        fields = (

            "teacher",

            "school_class",

            "academic_year",

        )


# =========================================================
# END OF SYSTEM FORMS
# =========================================================
