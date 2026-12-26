from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import *
@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets=UserAdmin.fieldsets+(("Datus permissions",{"fields":("role",)}),)
    add_fieldsets=UserAdmin.add_fieldsets+(("Datus permissions",{"fields":("role",)}),)
    list_display=("username","email","first_name","last_name","role","is_active")
@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin): list_display=("name","sort_order","active")
@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("name", "current", "current_term", "archived")
    readonly_fields = ("current_term",)
@admin.register(Student)
class StudentAdmin(admin.ModelAdmin): search_fields=("full_name",); list_display=("full_name","id")
@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display=("student","school_class","academic_year","parent_email","second_parent_email")
    list_filter=("school_class","academic_year")
    search_fields=("student__full_name","parent_email")
@admin.register(TeacherAssignment)
class TeacherAssignmentAdmin(admin.ModelAdmin): list_display=("teacher","school_class","academic_year")


class ReportAdminForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        enrollment = data.get("enrollment")
        if enrollment:
            active = enrollment.academic_year.open_term
            if not active or active != (self.instance.term or data.get("term")):
                raise forms.ValidationError("Use the active reporting term for this academic year.")
        return data


@admin.register(AcademicReport)
class AcademicReportAdmin(admin.ModelAdmin):
    list_display=("enrollment","term","status","uploaded_by","uploaded_at")
    form = ReportAdminForm

    def get_readonly_fields(self, request, obj=None):
        return ("term", "enrollment") if obj else ()

    def has_change_permission(self, request, obj=None):
        if obj and (not obj.term or obj.term != obj.enrollment.academic_year.open_term):
            return False
        return super().has_change_permission(request, obj)

    list_filter=("term","status","enrollment__school_class","enrollment__academic_year")
@admin.register(EmailBatch)
class EmailBatchAdmin(admin.ModelAdmin):
    list_display = ("school_class", "academic_year", "term", "status", "initiated_by", "created_at")
    list_filter = ("academic_year", "term")
    readonly_fields = ("term",)
@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin): list_display=("student_name","recipient","status","sent_at"); list_filter=("status",)
@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin): list_display=("action","actor","created_at"); readonly_fields=("actor","action","details","created_at")
