import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings

class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN="ADMIN","Administrator"
        TEACHER="TEACHER","Class Teacher"
    role=models.CharField(max_length=12,choices=Role.choices,default=Role.TEACHER)
    def __str__(self):
        return self.get_full_name() or self.username

class SchoolClass(models.Model):
    name=models.CharField(max_length=40,unique=True)
    sort_order=models.PositiveSmallIntegerField(default=0)
    active=models.BooleanField(default=True)
    class Meta:
        ordering=["sort_order","name"]
        verbose_name="Class"
    def __str__(self): return self.name


class AcademicTerm(models.IntegerChoices):
    FIRST = 1, "First Term"
    SECOND = 2, "Second Term"
    THIRD = 3, "Third Term"


class AcademicYear(models.Model):
    # Null until an administrator explicitly opens a reporting period.
    current_term = models.PositiveSmallIntegerField(
        choices=AcademicTerm.choices, null=True, blank=True
    )

    @property
    def open_term(self):
        if self.current and not self.archived and self.current_term in AcademicTerm.values:
            return self.current_term
        return None


    name=models.CharField(max_length=9,unique=True)
    start_date=models.DateField(null=True,blank=True)
    end_date=models.DateField(null=True,blank=True)
    current=models.BooleanField(default=False)
    archived=models.BooleanField(default=False)
    class Meta: ordering=["-name"]
    def save(self,*args,**kwargs):
        if self.current:
            AcademicYear.objects.exclude(pk=self.pk).update(current=False)
        super().save(*args,**kwargs)
    def __str__(self): return self.name


class Student(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    full_name=models.CharField(max_length=180,db_index=True)
    created_at=models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.full_name

class Enrollment(models.Model):
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="enrollments")
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT,related_name="enrollments")
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT,related_name="enrollments")
    parent_email=models.EmailField()
    second_parent_email=models.EmailField(blank=True)
    active=models.BooleanField(default=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["student","academic_year"],name="unique_student_year")]
        ordering=["student__full_name"]
    def __str__(self): return f"{self.student.full_name} · {self.school_class} · {self.academic_year}"

class TeacherAssignment(models.Model):
    teacher=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="assignments")
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT)
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["teacher","school_class","academic_year"],name="unique_teacher_assignment")]
    def __str__(self): return f"{self.teacher} · {self.school_class} · {self.academic_year}"

def report_path(instance,filename):
    return f"reports/{instance.enrollment.academic_year.name}/{instance.enrollment.school_class.name}/{instance.enrollment.student.id}/{filename}"

class AcademicReport(models.Model):
    # Never infer the term of pre-migration records from the upload date.
    term = models.PositiveSmallIntegerField(
        choices=AcademicTerm.choices, null=True, blank=True, db_index=True
    )

    @property
    def term_label(self):
        return self.get_term_display() if self.term else "Unassigned"


    class Status(models.TextChoices):
        REVIEW="REVIEW","Pending review"
        VERIFIED="VERIFIED","Verified"
        FLAGGED="FLAGGED","Needs manual review"
    enrollment=models.ForeignKey(Enrollment,on_delete=models.PROTECT,related_name="reports")
    pdf=models.FileField(upload_to=report_path)
    original_filename=models.CharField(max_length=255)
    extracted_name=models.CharField(max_length=180,blank=True)
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.REVIEW)
    notes=models.TextField(blank=True)
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    uploaded_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-uploaded_at"]
    def __str__(self): return f"{self.enrollment.student} report"

class EmailBatch(models.Model):
    # Never infer the term of pre-migration records from the upload date.
    term = models.PositiveSmallIntegerField(
        choices=AcademicTerm.choices, null=True, blank=True, db_index=True
    )

    @property
    def term_label(self):
        return self.get_term_display() if self.term else "Unassigned"


    class Status(models.TextChoices):
        DRAFT="DRAFT","Draft"
        SENDING="SENDING","Sending"
        COMPLETE="COMPLETE","Completed"
        PARTIAL="PARTIAL","Partially sent"
        FAILED="FAILED","Failed"
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT)
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT)
    initiated_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    subject=models.CharField(max_length=200)
    message=models.TextField()
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.DRAFT)
    created_at=models.DateTimeField(auto_now_add=True)
    completed_at=models.DateTimeField(null=True,blank=True)
    def __str__(self): return f"{self.school_class} · {self.academic_year} · {self.created_at:%d %b %Y}"

class EmailLog(models.Model):
    class Status(models.TextChoices):
        PENDING="PENDING","Pending"
        SENT="SENT","Sent to mail server"
        FAILED="FAILED","Failed"
    batch=models.ForeignKey(EmailBatch,on_delete=models.CASCADE,related_name="logs")
    report=models.ForeignKey(AcademicReport,on_delete=models.PROTECT)
    student_name=models.CharField(max_length=180)
    recipient=models.EmailField()
    status=models.CharField(max_length=10,choices=Status.choices,default=Status.PENDING)
    error=models.TextField(blank=True)
    sent_at=models.DateTimeField(null=True,blank=True)
    def __str__(self): return f"{self.student_name} → {self.recipient} ({self.status})"

class AuditEvent(models.Model):
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    action=models.CharField(max_length=100)
    details=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-created_at"]
    def __str__(self): return f"{self.action} · {self.created_at:%Y-%m-%d %H:%M}"


# =========================================================
# NOTIFICATION MANAGEMENT MODEL
# DATUS REPORTCONNECT
# =========================================================

class Notification(models.Model):

    # -----------------------------------------------------
    # 01. NOTIFICATION CATEGORIES
    # -----------------------------------------------------

    class Category(models.TextChoices):

        STUDENT = "STUDENT", "Student Management"

        REPORT = "REPORT", "Report Management"

        EMAIL = "EMAIL", "Email Distribution"

        USER = "USER", "User Management"

        ACADEMIC = "ACADEMIC", "Academic Management"

        SECURITY = "SECURITY", "Security"

        SYSTEM = "SYSTEM", "System"


    # -----------------------------------------------------
    # 02. NOTIFICATION PRIORITY LEVELS
    # -----------------------------------------------------

    class Level(models.TextChoices):

        INFO = "INFO", "Information"

        SUCCESS = "SUCCESS", "Success"

        WARNING = "WARNING", "Warning"

        ERROR = "ERROR", "Error"


    # -----------------------------------------------------
    # 03. NOTIFICATION RECIPIENT
    # -----------------------------------------------------

    recipient = models.ForeignKey(

        settings.AUTH_USER_MODEL,

        on_delete=models.CASCADE,

        related_name="notifications"

    )


    # -----------------------------------------------------
    # 04. USER WHO TRIGGERED THE NOTIFICATION
    # -----------------------------------------------------

    actor = models.ForeignKey(

        settings.AUTH_USER_MODEL,

        on_delete=models.SET_NULL,

        null=True,

        blank=True,

        related_name="triggered_notifications"

    )


    # -----------------------------------------------------
    # 05. NOTIFICATION TITLE
    # -----------------------------------------------------

    title = models.CharField(

        max_length=200

    )


    # -----------------------------------------------------
    # 06. NOTIFICATION MESSAGE
    # -----------------------------------------------------

    message = models.TextField()


    # -----------------------------------------------------
    # 07. NOTIFICATION CATEGORY
    # -----------------------------------------------------

    category = models.CharField(

        max_length=20,

        choices=Category.choices,

        default=Category.SYSTEM

    )


    # -----------------------------------------------------
    # 08. NOTIFICATION PRIORITY LEVEL
    # -----------------------------------------------------

    level = models.CharField(

        max_length=10,

        choices=Level.choices,

        default=Level.INFO

    )


    # -----------------------------------------------------
    # 09. ASSOCIATED SCHOOL CLASS
    # -----------------------------------------------------

    school_class = models.ForeignKey(

        SchoolClass,

        on_delete=models.SET_NULL,

        null=True,

        blank=True,

        related_name="notifications"

    )


    # -----------------------------------------------------
    # 10. ASSOCIATED ACADEMIC YEAR
    # -----------------------------------------------------

    academic_year = models.ForeignKey(

        AcademicYear,

        on_delete=models.SET_NULL,

        null=True,

        blank=True,

        related_name="notifications"

    )


    # -----------------------------------------------------
    # 11. NOTIFICATION DESTINATION URL
    # -----------------------------------------------------

    link = models.CharField(

        max_length=500,

        blank=True,

        default=""

    )


    # -----------------------------------------------------
    # 12. NOTIFICATION READ STATUS
    # -----------------------------------------------------

    is_read = models.BooleanField(

        default=False

    )


    # -----------------------------------------------------
    # 13. DATE AND TIME NOTIFICATION WAS READ
    # -----------------------------------------------------

    read_at = models.DateTimeField(

        null=True,

        blank=True

    )


    # -----------------------------------------------------
    # 14. NOTIFICATION CREATION DATE
    # -----------------------------------------------------

    created_at = models.DateTimeField(

        auto_now_add=True

    )


    # -----------------------------------------------------
    # 15. MODEL CONFIGURATION
    # -----------------------------------------------------

    class Meta:

        ordering = ["-created_at", "-pk"]

        verbose_name = "Notification"

        verbose_name_plural = "Notifications"

        indexes = [

            models.Index(

                fields=[
                    "recipient",
                    "is_read",
                    "-created_at"
                ],

                name="notif_rec_read_date_idx"

            ),

            models.Index(

                fields=[
                    "recipient",
                    "-created_at"
                ],

                name="notif_rec_date_idx"

            ),

        ]


    # -----------------------------------------------------
    # 16. NOTIFICATION STRING REPRESENTATION
    # -----------------------------------------------------

    def __str__(self):

        return f"{self.recipient} - {self.title}"


# =========================================================
# END OF NOTIFICATION MODEL
# =========================================================


# =========================================================
# REPORT DELIVERY TRACKING MODEL
# DATUS REPORTCONNECT
# =========================================================

class ReportDelivery(models.Model):

    # -----------------------------------------------------
    # 01. DELIVERY STATUS
    # -----------------------------------------------------

    class Status(models.TextChoices):

        PENDING = "PENDING", "Pending"

        SENDING = "SENDING", "Sending"

        SENT = "SENT", "Sent to mail server"

        FAILED = "FAILED", "Failed"

        UNKNOWN = "UNKNOWN", "Requires confirmation"


    # -----------------------------------------------------
    # 02. ASSOCIATED ACADEMIC REPORT
    # -----------------------------------------------------

    report = models.ForeignKey(
        AcademicReport,
        on_delete=models.CASCADE,
        related_name="deliveries"
    )


    # -----------------------------------------------------
    # 03. STUDENT ENROLMENT
    # -----------------------------------------------------

    enrollment = models.ForeignKey(
        Enrollment,
        on_delete=models.CASCADE,
        related_name="report_deliveries"
    )


    # -----------------------------------------------------
    # 04. PARENT OR GUARDIAN EMAIL ADDRESS
    # -----------------------------------------------------

    recipient = models.EmailField(
        max_length=254
    )


    # -----------------------------------------------------
    # 05. REPORT CONTENT FINGERPRINT
    # -----------------------------------------------------

    report_fingerprint = models.CharField(
        max_length=64
    )


    # -----------------------------------------------------
    # 06. CURRENT DELIVERY STATUS
    # -----------------------------------------------------

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING
    )


    # -----------------------------------------------------
    # 07. USER WHO INITIATED THE LATEST ATTEMPT
    # -----------------------------------------------------

    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_deliveries"
    )


    # -----------------------------------------------------
    # 08. NUMBER OF SENDING ATTEMPTS
    # -----------------------------------------------------

    attempt_count = models.PositiveIntegerField(
        default=0
    )


    # -----------------------------------------------------
    # 09. FIRST SUCCESSFUL SEND
    # -----------------------------------------------------

    first_sent_at = models.DateTimeField(
        null=True,
        blank=True
    )


    # -----------------------------------------------------
    # 10. MOST RECENT SUCCESSFUL SEND
    # -----------------------------------------------------

    last_sent_at = models.DateTimeField(
        null=True,
        blank=True
    )


    # -----------------------------------------------------
    # 11. MOST RECENT SENDING ATTEMPT
    # -----------------------------------------------------

    last_attempt_at = models.DateTimeField(
        null=True,
        blank=True
    )


    # -----------------------------------------------------
    # 12. DELIVERY ERROR INFORMATION
    # -----------------------------------------------------

    last_error = models.TextField(
        blank=True,
        default=""
    )


    # -----------------------------------------------------
    # 13. RECORD CREATION DATE
    # -----------------------------------------------------

    created_at = models.DateTimeField(
        auto_now_add=True
    )


    # -----------------------------------------------------
    # 14. RECORD UPDATE DATE
    # -----------------------------------------------------

    updated_at = models.DateTimeField(
        auto_now=True
    )


    # -----------------------------------------------------
    # 15. MODEL CONFIGURATION
    # -----------------------------------------------------

    class Meta:

        ordering = ["-updated_at", "-pk"]

        verbose_name = "Report Delivery"

        verbose_name_plural = "Report Deliveries"

        constraints = [

            models.UniqueConstraint(
                fields=[
                    "report",
                    "enrollment",
                    "recipient",
                    "report_fingerprint"
                ],
                name="unique_report_delivery"
            ),

        ]

        indexes = [

            models.Index(
                fields=["report", "status"],
                name="delivery_report_status_idx"
            ),

            models.Index(
                fields=["enrollment", "status"],
                name="delivery_enrol_status_idx"
            ),

            models.Index(
                fields=["recipient", "status"],
                name="delivery_email_status_idx"
            ),

        ]


    # -----------------------------------------------------
    # 16. PREVIOUS SUCCESSFUL DISTRIBUTION CHECK
    # -----------------------------------------------------

    @property
    def has_been_sent(self):

        return self.last_sent_at is not None


    # -----------------------------------------------------
    # 17. MODEL STRING REPRESENTATION
    # -----------------------------------------------------

    def __str__(self):

        return (
            f"Report {self.report_id} - "
            f"{self.get_status_display()}"
        )


# =========================================================
# END OF REPORT DELIVERY TRACKING MODEL
# =========================================================
