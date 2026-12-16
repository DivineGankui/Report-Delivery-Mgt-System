from pathlib import Path
from textwrap import indent
from datetime import datetime
import shutil


# =========================================================
# DATUS REPORTCONNECT
# DUPLICATE STUDENT REGISTRATION PROTECTION
# =========================================================


# =========================================================
# 01. PROJECT CONFIGURATION
# =========================================================

root = Path(__file__).resolve().parent

core = root / "core"

views = core / "views.py"


if not (root / "manage.py").is_file() or not views.is_file():

    raise SystemExit(
        "Save this script beside manage.py."
    )


code = views.read_text(
    encoding="utf-8-sig"
)


if "_review_student_name" in code:

    raise SystemExit(
        "Student review code already exists. "
        "No files changed."
    )


# =========================================================
# 02. SAFE CODE REPLACEMENT FUNCTIONS
# =========================================================

def change(old, new):

    global code

    if code.count(old) != 1:

        raise SystemExit(
            f"Unexpected views.py near {old[:50]!r}. "
            "Nothing changed."
        )

    code = code.replace(
        old,
        new,
        1
    )


def line(old, new, spaces):

    change(
        indent(old, " " * spaces) + "\n",
        indent(new, " " * spaces) + "\n"
    )


# =========================================================
# 03. STUDENT IDENTITY VALIDATION SERVICE
# =========================================================

helpers = '''from uuid import UUID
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
'''


# =========================================================
# 04. UPDATE IMPORTS IN VIEWS.PY
# =========================================================

line(

    "from datetime import datetime",

    """from datetime import datetime

from .student_checks import (
    clean_name,
    name_key,
    name_index,
    excel_student,
    _review_student_name,
)""",

    0

)


# =========================================================
# 05. UPDATE STUDENT REGISTRATION
# =========================================================

line(

    "student = form.save()",

    """name = clean_name(
    form.cleaned_data["full_name"]
)

review = _review_student_name(
    request,
    form,
    name
)

if review is not None:
    return review

form.instance.full_name = name

student = form.save()""",

    16

)


# =========================================================
# 06. AUTOMATICALLY SELECT NEW STUDENT
# =========================================================

line(

    'return redirect("student_enrol")',

    '''return redirect(
    f"{reverse('student_enrol')}?student={student.pk}"
)''',

    12

)


# =========================================================
# 07. UPDATE STUDENT ENROLMENT
# =========================================================

line(

    "form = EnrollmentForm()",

    '''form = EnrollmentForm(
    initial={
        "student": request.GET.get("student")
    }
)''',

    8

)


line(

    "    # 10.2 STUDENT ENROLMENT CONTEXT",

    '''    form.fields["student"].label_from_instance = (
        lambda student: (
            f"{student.full_name} | {student.pk}"
        )
    )

    # 10.2 STUDENT ENROLMENT CONTEXT''',

    0

)


# =========================================================
# 08. UPDATE STUDENT EDIT VALIDATION
# =========================================================

line(

    "if student.full_name != new_name:",

    """new_name = clean_name(new_name)

review = _review_student_name(
    request,
    form,
    new_name,
    enrollment
)

if review is not None:
    return review

if student.full_name != new_name:""",

    20

)


# =========================================================
# 09. UPDATE EXCEL COLUMN VALIDATION
# =========================================================

change(

    "str(cell.value).strip().lower(): index",

    '''" ".join(
                        str(cell.value).lower().split()
                    ).replace(
                        " /", "/"
                    ).replace(
                        "/ ", "/"
                    ): index'''

)


code = code.replace(

    '"parent/ guardian email"',

    '"parent/guardian email"'

)


# =========================================================
# 10. EXCEL DUPLICATE TRACKING
# =========================================================

line(

    "second_email_header = (",

    """index_by_name = name_index()

imported = set()

second_email_header = (""",

    16

)


line(

    "name = str(name).strip()",

    """name = clean_name(name)

if not name:

    raise ValueError(
        "Missing student name."
    )

raw_id = (
    row[headers["student id"]]
    if "student id" in headers
    else None
)""",

    24

)


# =========================================================
# 11. UPDATE EXCEL STUDENT REGISTRATION
# =========================================================

start = code.index(
    "                            student, student_created = ("
)

end = code.index(
    "                        if enrollment_created:",
    start
)

original = code[start:end]


if "".join(original.split()) != "".join(

    """student, student_created = (
    Student.objects.get_or_create(full_name=name))
    enrollment, enrollment_created = (
    Enrollment.objects.update_or_create(
    student=student,
    academic_year=year,
    defaults={
    "school_class": school_class,
    "parent_email": parent,
    "second_parent_email": second_parent,
    }))""".split()

):

    raise SystemExit(
        "Custom Excel import detected. "
        "Nothing changed."
    )


change(

    original,

    indent(

        '''    student, is_new = excel_student(
        name,
        raw_id,
        index_by_name
    )

    identity = (
        student.pk,
        year.pk
    )

    if identity in imported:

        raise ValueError(
            "Repeated student and academic year. "
            "First row kept."
        )

    values = {
        "school_class": school_class,
        "parent_email": parent,
    }

    if second_email_header in headers:

        values["second_parent_email"] = second_parent

    enrollment, enrollment_created = (
        Enrollment.objects.update_or_create(
            student=student,
            academic_year=year,
            defaults=values
        )
    )

imported.add(identity)

if is_new:

    index_by_name.setdefault(
        name_key(name),
        []
    ).append(student.pk)

''',

        " " * 24

    )

)


# =========================================================
# 12. UPDATE EXCEL IMPORT MESSAGES
# =========================================================

line(

    '''messages.success(
    request,
    "Excel import processing completed."
)''',

    '''if errors:

    messages.warning(
        request,
        f"Skipped {skipped} row(s). "
        f"First issue: {errors[0]}"
    )

else:

    messages.success(
        request,
        "Excel import processing completed."
    )''',

    16

)


# =========================================================
# 13. UPDATE EXCEL DOWNLOAD TEMPLATE
# =========================================================

line(

    '"Academic Year"',

    '"Academic Year", "Student ID"',

    8

)


line(

    '"2026/2027"',

    '"2026/2027", ""',

    8

)


# =========================================================
# 14. DUPLICATE STUDENT WARNING TEMPLATE
# =========================================================

template = '''{% extends "base.html" %}

{% block title %}
Check Student Name | Datus ReportConnect
{% endblock %}

{% block content %}

<section class="form-card"
         style="max-width:750px;
                margin:2rem auto;
                overflow-wrap:anywhere;">

    <h1>
        Check this student's name
    </h1>

    <p>
        We found a matching student record for
        <strong>{{ name }}</strong>.
        No changes have been saved.
    </p>

    {% for student, placements in matches %}

        <article style="
            border:1px solid #cbd5e1;
            padding:1rem;
            border-radius:10px;
            margin:1rem 0;
        ">

            <strong>
                {{ student.full_name }}
            </strong>

            <p>
                Student ID
                <code>{{ student.pk }}</code>
            </p>

            <p>
                Registered
                {{ student.created_at|date:"j M Y, H:i" }}
            </p>

            {% for item in placements %}

                <p>

                    {{ item.school_class }}

                    ·

                    {{ item.academic_year }}

                    {% if not item.active %}
                        (Inactive)
                    {% endif %}

                    <a href="{% url 'student_edit' item.pk %}">
                        View details
                    </a>

                </p>

            {% empty %}

                <p>
                    No enrolments yet.
                </p>

            {% endfor %}

            {% if not enrollment %}

                <a href="{% url 'student_enrol' %}?student={{ student.pk }}">

                    Enrol this student

                </a>

            {% endif %}

        </article>

    {% endfor %}


    <form method="post">

        {% csrf_token %}

        {% for field in form %}

            {{ field.as_hidden }}

        {% endfor %}

        <input type="hidden"
               name="student_review_token"
               value="{{ token }}">

        <label>

            <input type="checkbox"
                   name="different_student"
                   value="yes"
                   required>

            I have verified that this is a different
            child with the same name.

        </label>

        <p>

            <button type="submit"
                    class="btn btn-primary">

                {% if enrollment %}

                    Save changes

                {% else %}

                    Register a different student

                {% endif %}

            </button>

            <a href="{{ request.path }}">
                Cancel
            </a>

        </p>

    </form>

</section>

{% endblock %}
'''


# =========================================================
# 15. EXISTING DUPLICATE STUDENT DETECTION COMMAND
# =========================================================

command = '''from django.core.management.base import BaseCommand

from core.student_checks import (
    name_index,
    records
)


class Command(BaseCommand):

    help = (
        "Show matching student names "
        "without changing any records."
    )


    def handle(self, *args, **options):

        groups = [

            ids

            for ids in name_index().values()

            if len(ids) > 1

        ]


        self.stdout.write(

            f"Names shared by multiple records: "
            f"{len(groups)}"

        )


        for number, ids in enumerate(groups, 1):

            self.stdout.write(
                f"Group {number}"
            )


            for student, placements in records(ids):

                details = ", ".join(

                    f"{e.school_class} ({e.academic_year})"

                    for e in placements

                ) or "No enrolments"


                self.stdout.write(

                    f"  {student.full_name} | "
                    f"{student.pk} | "
                    f"{details}"

                )
'''


# =========================================================
# 16. AUTOMATED STUDENT VALIDATION TESTS
# =========================================================

tests = '''from django.test import TestCase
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
'''


# =========================================================
# 17. DETERMINE TEMPLATE LOCATION
# =========================================================

templates = root / "templates/core"

if not (templates / "add_student.html").exists():

    templates = core / "templates/core"


# =========================================================
# 18. PREPARE NEW PROJECT FILES
# =========================================================

files = {

    core / "student_checks.py": helpers,

    templates / "student_name_review.html": template,

    core / "management/commands/review_student_names.py":
        command,

    core / "test_student_names.py": tests,

}


# =========================================================
# 19. VALIDATE PYTHON SYNTAX
# =========================================================

compile(
    code,
    str(views),
    "exec"
)


for path, text in files.items():

    if path.exists():

        raise SystemExit(
            f"{path} already exists. "
            "Nothing changed."
        )

    if path.suffix == ".py":

        compile(
            text,
            str(path),
            "exec"
        )


# =========================================================
# 20. BACK UP EXISTING VIEWS.PY
# =========================================================

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

backup = root / (
    f"views_before_student_checks_{stamp}.bak"
)

shutil.copy2(
    views,
    backup
)

print(
    "Backup saved at",
    backup
)


# =========================================================
# 21. CREATE NEW PROJECT FILES
# =========================================================

for path, text in files.items():

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with path.open(
        "x",
        encoding="utf-8"
    ) as out:

        out.write(text)


# =========================================================
# 22. SAVE CORRECTED VIEWS.PY
# =========================================================

temp = core / f"views_{stamp}.tmp"

temp.write_text(
    code,
    encoding="utf-8"
)

temp.replace(views)


# =========================================================
# 23. INSTALLATION COMPLETE
# =========================================================

print(
    "Student checks installed. "
    "No student records were changed."
)