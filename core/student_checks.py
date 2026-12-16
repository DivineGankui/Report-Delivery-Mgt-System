from uuid import UUID
from unicodedata import normalize

from django.core import signing
from django.shortcuts import render

from .models import Student, Enrollment


# =========================================================
# 01. NORMALISE STUDENT NAMES
# =========================================================

def clean_name(name):

    return normalize(
        "NFC",
        " ".join(str(name).split())
    )


def name_key(name):

    return clean_name(name).casefold()


# =========================================================
# 02. BUILD STUDENT NAME INDEX
# =========================================================

def name_index():

    result = {}

    rows = Student.objects.order_by().values_list(
        "pk",
        "full_name"
    )

    for pk, name in rows.iterator(chunk_size=1000):

        result.setdefault(
            name_key(name),
            []
        ).append(pk)

    return result


# =========================================================
# 03. RETRIEVE MATCHING STUDENT RECORDS
# =========================================================

def records(ids):

    groups = {}

    qs = Enrollment.objects.filter(

        student_id__in=ids

    ).select_related(

        "school_class",
        "academic_year"

    ).order_by(
        "-academic_year__name"
    )

    for row in qs:

        groups.setdefault(
            row.student_id,
            []
        ).append(row)

    for student in Student.objects.filter(
        pk__in=ids
    ).order_by("created_at"):

        yield student, groups.get(
            student.pk,
            []
        )


# =========================================================
# 04. DUPLICATE STUDENT NAME REVIEW
# =========================================================

def _review_student_name(
    request,
    form,
    name,
    enrollment=None
):

    key = name_key(name)

    # Allow existing students to update contact details.

    if (
        enrollment
        and name_key(
            enrollment.student.full_name
        ) == key
    ):

        return None


    # Retrieve matching student identities.

    ids = sorted(

        str(pk)

        for pk in name_index().get(key, [])

        if not enrollment
        or pk != enrollment.student_id

    )

    if not ids:

        return None


    # Administrator confirmation.

    action = (
        f"edit-{enrollment.pk}"
        if enrollment
        else "create"
    )

    expected = [
        str(request.user.pk),
        action,
        key,
        ids
    ]

    salt = "core.student-review"

    token = request.POST.get(
        "student_review_token"
    )


    if (
        token
        and request.POST.get(
            "different_student"
        ) == "yes"
    ):

        try:

            if signing.loads(

                token,
                salt=salt,
                max_age=900

            ) == expected:

                return None

        except signing.BadSignature:

            pass


    # Display duplicate student warning.

    return render(

        request,

        "core/student_name_review.html",

        {
            "form": form,
            "name": name,
            "matches": list(records(ids)),
            "enrollment": enrollment,
            "token": signing.dumps(
                expected,
                salt=salt
            ),
        }
    )


# =========================================================
# 05. EXCEL STUDENT IDENTITY VALIDATION
# =========================================================

def excel_student(name, raw_id, index):

    value = str(

        raw_id if raw_id is not None else ""

    ).strip()


    # Existing student with supplied ID.

    if value:

        try:

            pk = UUID(value)

        except ValueError:

            raise ValueError(
                "Invalid Student ID. "
                "Copy the complete ID."
            ) from None


        student = Student.objects.select_for_update().filter(

            pk=pk

        ).first()


        if (
            not student
            or name_key(student.full_name) != name_key(name)
        ):

            raise ValueError(
                "Check the Student ID and full name."
            )

        return student, False


    # Prevent accidental duplicate registration.

    if name_key(name) in index:

        raise ValueError(

            "Existing name. Supply the Student ID "
            "from Student Enrolment or register "
            "a different child through Add Student."

        )


    # Create genuinely new student.

    student = Student(
        full_name=name
    )

    student.full_clean()

    student.save(
        force_insert=True
    )

    return student, True
