
# =========================================================
# DATUS REPORTCONNECT
# IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
#
# FILE: core/urls.py
# DESCRIPTION: Core application URL configuration
# =========================================================


# =========================================================
# 01. REQUIRED IMPORTS
# =========================================================

from django.urls import path
from . import views, backup_views


# =========================================================
# 02. APPLICATION URL CONFIGURATION
# =========================================================

urlpatterns = [
    # Administrator backup history, creation and verification
    path("backups/", backup_views.history, name="backup_history"),
    path("backups/create/", backup_views.create, name="backup_create"),
    path("backups/<str:backup_id>/verify/", backup_views.verify, name="backup_verify"),

    # -----------------------------------------------------
    # 03. DASHBOARD
    # -----------------------------------------------------

    path(
        "",
        views.dashboard,
        name="dashboard"
    ),


    # -----------------------------------------------------
    # 04. CLASS MANAGEMENT
    # -----------------------------------------------------

    path(
        "classes/add/",
        views.class_create,
        name="class_create"
    ),

    path(
        "classes/<int:pk>/",
        views.class_detail,
        name="class_detail"
    ),

# =========================================================
# STUDENT MANAGEMENT
# =========================================================

path(
    "students/add/",
    views.student_create,
    name="student_create"
),

path(
    "students/enrol/",
    views.student_enrol,
    name="student_enrol"
),

path(
    "students/import/",
    views.import_students,
    name="import_students"
),

path(
    "students/template/",
    views.download_template,
    name="download_template"
),

path(
    "students/<int:pk>/edit/",
    views.student_edit,
    name="student_edit"
),

path(
    "students/<uuid:pk>/delete/",
    views.student_delete,
    name="student_delete"
),

path(
    "students/<int:pk>/send-report/",
    views.send_individual_report,
    name="send_individual_report"
),
    # -----------------------------------------------------
    # 06. STUDENT PERMANENT DELETION
    # -----------------------------------------------------

    path(
        "students/<uuid:pk>/delete/",
        views.student_delete,
        name="student_delete"
    ),


    # -----------------------------------------------------
    # 07. ACADEMIC YEAR MANAGEMENT
    # -----------------------------------------------------

    path(
        "academic-years/",
        views.academic_years,
        name="years"
    ),

    path(
        "academic-years/add/",
        views.year_create,
        name="year_create"
    ),


    # -----------------------------------------------------
    # 08. USER AND TEACHER MANAGEMENT
    # -----------------------------------------------------

    path(
        "accounts/users/",
        views.users,
        name="users"
    ),

    path(
        "accounts/assign-teacher/",
        views.assign_teacher,
        name="assign_teacher"
    ),


    # -----------------------------------------------------
    # 09. ACADEMIC REPORT MANAGEMENT
    # -----------------------------------------------------

    path(
        "reports/upload/",
        views.upload_reports,
        name="upload_reports"
    ),

    path(
        "reports/",
        views.reports_list,
        name="reports"
    ),

    path(
        "reports/<int:pk>/review/",
        views.report_review,
        name="report_review"
    ),


    # -----------------------------------------------------
    # 10. INDIVIDUAL STUDENT REPORT DISTRIBUTION
    # -----------------------------------------------------

    path(
        "students/<int:pk>/send-report/",
        views.send_individual_report,
        name="send_individual_report"
    ),


    # -----------------------------------------------------
    # 11. CLASS REPORT DISTRIBUTION
    # -----------------------------------------------------

    path(
        "classes/<int:pk>/send/",
        views.send_class_reports,
        name="send_class_reports"
    ),


    # -----------------------------------------------------
    # 12. EMAIL DISTRIBUTION HISTORY
    # -----------------------------------------------------

    path(
        "email-history/",
        views.email_history,
        name="email_history"
    ),

    path(
        "email-history/<int:pk>/delete/",
        views.delete_email_history,
        name="delete_email_history"
    ),


    # -----------------------------------------------------
    # 13. USER PROFILE
    # -----------------------------------------------------

    path(
        "profile/",
        views.profile,
        name="profile"
    ),

    # =====================================================
    # NOTIFICATION MANAGEMENT SYSTEM
    # =====================================================

    # 01. NOTIFICATION CENTRE

    path(
        "notifications/",
        views.notifications,
        name="notifications"
    ),

    # 02. RECENT NOTIFICATIONS API

    path(
        "notifications/feed/",
        views.notification_feed,
        name="notification_feed"
    ),

    # 03. UNREAD NOTIFICATION COUNTER

    path(
        "notifications/unread-count/",
        views.notification_unread_count,
        name="notification_unread_count"
    ),

    # 04. MARK INDIVIDUAL NOTIFICATION AS READ

    path(
        "notifications/<int:pk>/read/",
        views.notification_mark_read,
        name="notification_mark_read"
    ),

    # 05. MARK ALL NOTIFICATIONS AS READ

    path(
        "notifications/mark-all-read/",
        views.notification_mark_all_read,
        name="notification_mark_all_read"
    ),

    # 06. MARK NOTIFICATION AS UNREAD

    path(
        "notifications/<int:pk>/unread/",
        views.notification_mark_unread,
        name="notification_mark_unread"
    ),

]



# =========================================================
# END OF CORE APPLICATION URL CONFIGURATION
#
# DATUS REPORTCONNECT
# DATUS INTERNATIONAL SCHOOL
# =========================================================
