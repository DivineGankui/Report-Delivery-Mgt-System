
from django import forms
from .models import AcademicYear, SchoolClass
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


# =====================================================
# MULTIPLE FILE UPLOAD WIDGET
# =====================================================

class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        single_file_clean = super().clean

        if isinstance(data, (list, tuple)):
            return [
                single_file_clean(file, initial)
                for file in data
            ]

        return single_file_clean(data, initial)


# =====================================================
# USER CREATION FORM
# =====================================================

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


# =====================================================
# STUDENT FORM
# =====================================================

class StudentForm(forms.ModelForm):

    class Meta:
        model = Student
        fields = ("full_name",)

        widgets = {
            "full_name": forms.TextInput(
                attrs={
                    "placeholder": "Student full name"
                }
            )
        }



# =========================================================
# STUDENT ENROLMENT FORM
# =========================================================

class EnrollmentForm(forms.ModelForm):

    # -----------------------------------------------------
    # 01. FORM INITIALIZATION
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
    # 02. MODEL CONFIGURATION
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
        # 03. FIELD LABELS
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
        # 04. FORM WIDGETS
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
# ACADEMIC REPORT UPLOAD FORM
# =========================================================

class ReportUploadForm(forms.Form):

    # -----------------------------------------------------
    # 01. ACADEMIC YEAR SELECTION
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
    # 02. SCHOOL CLASS SELECTION
    # -----------------------------------------------------

    school_class = forms.ModelChoiceField(

        queryset=SchoolClass.objects.filter(
            active=True
        ).order_by("sort_order", "name"),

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
    # 03. MULTIPLE PDF REPORT UPLOAD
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
# ACADEMIC YEAR REGISTRATION FORM
# =========================================================

class AcademicYearForm(forms.ModelForm):

    class Meta:

        model = AcademicYear

        fields = (
            "name",
            "start_date",
            "end_date",
        )

        labels = {
            "name": "Academic Year Name",
            "start_date": "Start Date",
            "end_date": "End Date",
        }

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
    # VALIDATE ACADEMIC SESSION DATES
    # -----------------------------------------------------

    def clean(self):

        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and end_date:

            if end_date < start_date:

                self.add_error(
                    "end_date",
                    "End date cannot be earlier than start date."
                )

        return cleaned_data



    # -----------------------------------------------------
    # 02. SCHOOL CLASS SELECTION
    # -----------------------------------------------------

    school_class = forms.ModelChoiceField(

        queryset=SchoolClass.objects.filter(
            active=True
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
    # 03. MULTIPLE PDF FILE UPLOAD
    # -----------------------------------------------------

    pdfs = MultipleFileField(

        label="PDF Reports",

        required=True,

        widget=MultipleFileInput(
            attrs={
                "accept": ".pdf,application/pdf",
                "multiple": True,
                "class": "upload-pdf-input",
            }
        ),

        help_text=(
            "Select one or more individual student PDF reports. "
            "Files are matched using student names in filenames "
            "and extractable PDF text."
        ),

    )

# =====================================================
# REPORT REVIEW FORM
# =====================================================

class ReportReviewForm(forms.ModelForm):

    class Meta:
        model = AcademicReport

        fields = (
            "enrollment",
            "extracted_name",
            "status",
            "notes",
        )


# =====================================================
# ACADEMIC YEAR FORM
# =====================================================

class AcademicYearForm(forms.ModelForm):

    class Meta:
        model = AcademicYear

        fields = (
            "name",
            "start_date",
            "end_date",
            "current",
            "archived",
        )

        widgets = {
            "start_date": forms.DateInput(
                attrs={"type": "date"}
            ),
            "end_date": forms.DateInput(
                attrs={"type": "date"}
            ),
        }


# =====================================================
# TEACHER ASSIGNMENT FORM
# =====================================================

class TeacherAssignmentForm(forms.ModelForm):

    class Meta:
        model = TeacherAssignment

        fields = (
            "teacher",
            "school_class",
            "academic_year",
        )
