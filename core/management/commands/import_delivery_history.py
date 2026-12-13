
# =========================================================
# DATUS REPORTCONNECT
# HISTORICAL REPORT DELIVERY IMPORT
# =========================================================


# =========================================================
# 01. IMPORTS
# =========================================================

from django.core.management.base import BaseCommand
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import (
    EmailLog,
    ReportDelivery,
)

from core.delivery_service import normalize_email


# =========================================================
# 02. MANAGEMENT COMMAND
# =========================================================

class Command(BaseCommand):

    help = (
        "Import historical email distribution records "
        "into the report delivery tracking system."
    )


    # -----------------------------------------------------
    # 03. COMMAND ARGUMENTS
    # -----------------------------------------------------

    def add_arguments(self, parser):

        parser.add_argument(
            "--apply",
            action="store_true",
            help="Save imported records to the database."
        )


    # -----------------------------------------------------
    # 04. EXECUTE IMPORT
    # -----------------------------------------------------

    def handle(self, *args, **options):

        apply_changes = options["apply"]

        self.stdout.write(
            "\nDATUS REPORTCONNECT"
        )

        self.stdout.write(
            "Historical Delivery Import\n"
        )

        if not apply_changes:

            self.stdout.write(
                self.style.WARNING(
                    "PREVIEW MODE: No database changes "
                    "will be made.\n"
                )
            )


        # -------------------------------------------------
        # 05. INITIALISE IMPORT COUNTERS
        # -------------------------------------------------

        created = 0
        existing = 0
        skipped = 0
        grouped = {}


        # -------------------------------------------------
        # 06. RETRIEVE HISTORICAL EMAIL LOGS
        # -------------------------------------------------

        logs = EmailLog.objects.select_related(
            "report",
            "report__enrollment",
            "batch",
            "batch__initiated_by"
        ).order_by(
            "pk"
        )

        total_logs = logs.count()

        self.stdout.write(
            f"Email history records found: {total_logs}"
        )


        # -------------------------------------------------
        # 07. GROUP HISTORICAL DELIVERY RECORDS
        # -------------------------------------------------

        for log in logs.iterator(chunk_size=500):

            try:

                recipient = normalize_email(
                    log.recipient
                )

            except ValidationError:

                skipped += 1
                continue

            if not recipient:

                skipped += 1
                continue

            report = log.report

            if not report.enrollment_id:

                skipped += 1
                continue

            key = (
                report.pk,
                report.enrollment_id,
                recipient
            )

            if key not in grouped:

                grouped[key] = {
                    "report_id": report.pk,
                    "enrollment_id": report.enrollment_id,
                    "recipient": recipient,
                    "attempt_count": 0,
                    "first_sent_at": None,
                    "last_sent_at": None,
                    "last_attempt_at": None,
                    "sent_by_id": None,
                    "last_error": "",
                    "has_success": False,
                    "has_pending": False,
                }

            record = grouped[key]

            record["attempt_count"] += 1

            attempt_at = (
                log.sent_at
                or log.batch.completed_at
                or log.batch.created_at
            )

            if (
                record["last_attempt_at"] is None
                or attempt_at >= record["last_attempt_at"]
            ):

                record["last_attempt_at"] = attempt_at

                record["sent_by_id"] = (
                    log.batch.initiated_by_id
                )

                record["last_error"] = (
                    log.error or ""
                )


            # ---------------------------------------------
            # 07.1 PREVIOUS SUCCESSFUL SEND
            # ---------------------------------------------

            if log.status == EmailLog.Status.SENT:

                record["has_success"] = True

                if log.sent_at:

                    if (
                        record["first_sent_at"] is None
                        or log.sent_at < record["first_sent_at"]
                    ):

                        record["first_sent_at"] = (
                            log.sent_at
                        )

                    if (
                        record["last_sent_at"] is None
                        or log.sent_at > record["last_sent_at"]
                    ):

                        record["last_sent_at"] = (
                            log.sent_at
                        )


            # ---------------------------------------------
            # 07.2 UNCERTAIN PREVIOUS SEND
            # ---------------------------------------------

            elif log.status == EmailLog.Status.PENDING:

                record["has_pending"] = True


        # -------------------------------------------------
        # 08. IMPORT GROUPED DELIVERY RECORDS
        # -------------------------------------------------

        with transaction.atomic():

            for record in grouped.values():

                # HISTORICAL PDF FINGERPRINT IS UNKNOWN

                fingerprint = "LEGACY"

                lookup = {
                    "report_id": record["report_id"],
                    "enrollment_id": record["enrollment_id"],
                    "recipient": record["recipient"],
                    "report_fingerprint": fingerprint,
                }

                if ReportDelivery.objects.filter(
                    **lookup
                ).exists():

                    existing += 1
                    continue


                # -----------------------------------------
                # 08.1 DETERMINE HISTORICAL STATUS
                # -----------------------------------------

                if (
                    record["has_success"]
                    or record["has_pending"]
                ):

                    status = ReportDelivery.Status.UNKNOWN

                else:

                    status = ReportDelivery.Status.FAILED


                # -----------------------------------------
                # 08.2 PREPARE DELIVERY INFORMATION
                # -----------------------------------------

                defaults = {
                    "status": status,

                    "attempt_count": (
                        record["attempt_count"]
                    ),

                    "first_sent_at": (
                        record["first_sent_at"]
                    ),

                    "last_sent_at": (
                        record["last_sent_at"]
                    ),

                    "last_attempt_at": (
                        record["last_attempt_at"]
                    ),

                    "sent_by_id": (
                        record["sent_by_id"]
                    ),

                    "last_error": (
                        record["last_error"]
                    ),
                }


                # -----------------------------------------
                # 08.3 SAVE OR PREVIEW RECORD
                # -----------------------------------------

                if apply_changes:

                    delivery, was_created = (
                        ReportDelivery.objects.get_or_create(
                            **lookup,
                            defaults=defaults
                        )
                    )

                    if was_created:

                        created += 1

                    else:

                        existing += 1

                else:

                    created += 1


        # -------------------------------------------------
        # 09. DISPLAY IMPORT RESULTS
        # -------------------------------------------------

        self.stdout.write(
            "\n----------------------------------------"
        )

        self.stdout.write(
            "DELIVERY IMPORT SUMMARY"
        )

        self.stdout.write(
            "----------------------------------------"
        )

        self.stdout.write(
            f"Email logs processed: {total_logs}"
        )

        self.stdout.write(
            f"Unique delivery groups: {len(grouped)}"
        )

        self.stdout.write(
            f"New delivery records: {created}"
        )

        self.stdout.write(
            f"Existing delivery records: {existing}"
        )

        self.stdout.write(
            f"Invalid records skipped: {skipped}"
        )

        self.stdout.write(
            "----------------------------------------\n"
        )

        if apply_changes:

            self.stdout.write(
                self.style.SUCCESS(
                    "Historical delivery import "
                    "completed successfully."
                )
            )

        else:

            self.stdout.write(
                self.style.WARNING(
                    "Preview completed. Run with --apply "
                    "to save the delivery records."
                )
            )


# =========================================================
# END OF HISTORICAL DELIVERY IMPORT
# =========================================================
