
# =========================================================
# DATUS REPORTCONNECT
# DATUS INTERNATIONAL SCHOOL
# IB PYP REPORT MANAGEMENT SYSTEM
#
# FILE: notification_service.py
# DESCRIPTION: Central notification management service
# =========================================================


# =========================================================
# 01. IMPORTS
# =========================================================

from django.db.models import Q
from django.utils import timezone
from urllib.parse import urlsplit

from .models import (
    User,
    Notification,
    TeacherAssignment,
)


# =========================================================
# 02. RETRIEVE ACTIVE ADMINISTRATORS
# =========================================================

def get_admin_recipients():

    return User.objects.filter(

        is_active=True

    ).filter(

        Q(role=User.Role.ADMIN) |
        Q(is_superuser=True)

    ).distinct()


# =========================================================
# 03. RETRIEVE ASSIGNED CLASS TEACHERS
# =========================================================

def get_class_teacher_recipients(
    school_class,
    academic_year
):

    if school_class is None or academic_year is None:

        return User.objects.none()

    teacher_ids = TeacherAssignment.objects.filter(

        school_class=school_class,

        academic_year=academic_year

    ).values_list(

        "teacher_id",

        flat=True

    )

    return User.objects.filter(

        pk__in=teacher_ids,

        role=User.Role.TEACHER,

        is_active=True

    ).distinct()


# =========================================================
# 04. VALIDATE INTERNAL NOTIFICATION LINK
# =========================================================

def validate_notification_link(link):

    if not link:

        return ""

    if not isinstance(link, str):

        return ""

    if len(link) > 500:

        return ""

    if any(ord(char) < 32 for char in link):

        return ""

    if "\\" in link:

        return ""

    if not link.startswith("/"):

        return ""

    if link.startswith("//"):

        return ""

    try:

        parsed = urlsplit(link)

    except ValueError:

        return ""

    if parsed.scheme or parsed.netloc:

        return ""

    return link


# =========================================================
# 05. CREATE NOTIFICATION FOR MULTIPLE RECIPIENTS
# =========================================================

def create_notifications(
    recipients,
    title,
    message,
    category=Notification.Category.SYSTEM,
    level=Notification.Level.INFO,
    actor=None,
    school_class=None,
    academic_year=None,
    link="",
    exclude_actor=True
):

    # -----------------------------------------------------
    # 05.1 VALIDATE NOTIFICATION CONTENT
    # -----------------------------------------------------

    title = str(title).strip()

    message = str(message).strip()

    if not title or not message:

        return 0

    if len(title) > 200:

        raise ValueError(
            "Notification title cannot exceed 200 characters."
        )

    if category not in Notification.Category.values:

        raise ValueError(
            "Invalid notification category."
        )

    if level not in Notification.Level.values:

        raise ValueError(
            "Invalid notification level."
        )


    # -----------------------------------------------------
    # 05.2 VALIDATE DESTINATION LINK
    # -----------------------------------------------------

    link = validate_notification_link(link)


    # -----------------------------------------------------
    # 05.3 PREPARE NOTIFICATION RECIPIENTS
    # -----------------------------------------------------

    recipient_ids = set()

    actor_id = actor.pk if actor is not None else None

    for recipient in recipients:

        if recipient.pk is None:

            continue

        if exclude_actor and recipient.pk == actor_id:

            continue

        recipient_ids.add(recipient.pk)


    # -----------------------------------------------------
    # 05.4 FILTER ACTIVE USER ACCOUNTS
    # -----------------------------------------------------

    active_recipients = User.objects.filter(

        pk__in=recipient_ids,

        is_active=True

    )


    # -----------------------------------------------------
    # 05.5 PREPARE INDIVIDUAL NOTIFICATIONS
    # -----------------------------------------------------

    notifications = []

    for recipient in active_recipients:

        notifications.append(

            Notification(

                recipient=recipient,

                actor=actor,

                title=title,

                message=message,

                category=category,

                level=level,

                school_class=school_class,

                academic_year=academic_year,

                link=link,

                is_read=False

            )

        )


    # -----------------------------------------------------
    # 05.6 SAVE NOTIFICATIONS TO DATABASE
    # -----------------------------------------------------

    if not notifications:

        return 0

    Notification.objects.bulk_create(

        notifications,

        batch_size=500

    )

    return len(notifications)


# =========================================================
# 06. NOTIFY ALL ADMINISTRATORS
# =========================================================

def notify_admins(
    title,
    message,
    category=Notification.Category.SYSTEM,
    level=Notification.Level.INFO,
    actor=None,
    school_class=None,
    academic_year=None,
    link="",
    exclude_actor=True
):

    recipients = get_admin_recipients()

    return create_notifications(

        recipients=recipients,

        title=title,

        message=message,

        category=category,

        level=level,

        actor=actor,

        school_class=school_class,

        academic_year=academic_year,

        link=link,

        exclude_actor=exclude_actor

    )


# =========================================================
# 07. NOTIFY ASSIGNED CLASS TEACHERS
# =========================================================

def notify_class_teachers(
    school_class,
    academic_year,
    title,
    message,
    category=Notification.Category.SYSTEM,
    level=Notification.Level.INFO,
    actor=None,
    link="",
    exclude_actor=True
):

    recipients = get_class_teacher_recipients(

        school_class,

        academic_year

    )

    return create_notifications(

        recipients=recipients,

        title=title,

        message=message,

        category=category,

        level=level,

        actor=actor,

        school_class=school_class,

        academic_year=academic_year,

        link=link,

        exclude_actor=exclude_actor

    )


# =========================================================
# 08. NOTIFY ADMINISTRATORS AND CLASS TEACHERS
# =========================================================

def notify_class_activity(
    school_class,
    academic_year,
    title,
    message,
    category=Notification.Category.SYSTEM,
    level=Notification.Level.INFO,
    actor=None,
    link="",
    exclude_actor=True
):

    # -----------------------------------------------------
    # 08.1 RETRIEVE ADMINISTRATORS
    # -----------------------------------------------------

    admins = get_admin_recipients()


    # -----------------------------------------------------
    # 08.2 RETRIEVE ASSIGNED CLASS TEACHERS
    # -----------------------------------------------------

    teachers = get_class_teacher_recipients(

        school_class,

        academic_year

    )


    # -----------------------------------------------------
    # 08.3 COMBINE RECIPIENTS WITHOUT DUPLICATES
    # -----------------------------------------------------

    recipients = (admins | teachers).distinct()


    # -----------------------------------------------------
    # 08.4 GENERATE NOTIFICATIONS
    # -----------------------------------------------------

    return create_notifications(

        recipients=recipients,

        title=title,

        message=message,

        category=category,

        level=level,

        actor=actor,

        school_class=school_class,

        academic_year=academic_year,

        link=link,

        exclude_actor=exclude_actor

    )


# =========================================================
# 09. NOTIFY AN INDIVIDUAL USER
# =========================================================

def notify_user(
    recipient,
    title,
    message,
    category=Notification.Category.SYSTEM,
    level=Notification.Level.INFO,
    actor=None,
    school_class=None,
    academic_year=None,
    link=""
):

    return create_notifications(

        recipients=[recipient],

        title=title,

        message=message,

        category=category,

        level=level,

        actor=actor,

        school_class=school_class,

        academic_year=academic_year,

        link=link,

        exclude_actor=False

    )


# =========================================================
# 10. RETRIEVE USER NOTIFICATIONS
# =========================================================

def get_user_notifications(user):

    if not user.is_authenticated or not user.is_active:

        return Notification.objects.none()

    return Notification.objects.filter(

        recipient=user

    ).select_related(

        "actor",

        "school_class",

        "academic_year"

    )


# =========================================================
# 11. RETRIEVE UNREAD NOTIFICATION COUNT
# =========================================================

def get_unread_notification_count(user):

    return get_user_notifications(user).filter(

        is_read=False

    ).count()


# =========================================================
# 12. MARK INDIVIDUAL NOTIFICATION AS READ
# =========================================================

def mark_notification_as_read(user, notification_id):

    return get_user_notifications(user).filter(

        pk=notification_id,

        is_read=False

    ).update(

        is_read=True,

        read_at=timezone.now()

    )


# =========================================================
# 13. MARK ALL USER NOTIFICATIONS AS READ
# =========================================================

def mark_all_notifications_as_read(user):

    return get_user_notifications(user).filter(

        is_read=False

    ).update(

        is_read=True,

        read_at=timezone.now()

    )


# =========================================================
# 14. DELETE INDIVIDUAL USER NOTIFICATION
# =========================================================

def delete_user_notification(user, notification_id):

    deleted_count, _ = get_user_notifications(user).filter(

        pk=notification_id

    ).delete()

    return deleted_count


# =========================================================
# 15. DELETE ALL READ NOTIFICATIONS
# =========================================================

def delete_read_notifications(user):

    deleted_count, _ = get_user_notifications(user).filter(

        is_read=True

    ).delete()

    return deleted_count


# =========================================================
# END OF NOTIFICATION SERVICE
# =========================================================
