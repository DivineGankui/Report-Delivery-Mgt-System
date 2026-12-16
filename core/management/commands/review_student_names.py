from django.core.management.base import BaseCommand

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
