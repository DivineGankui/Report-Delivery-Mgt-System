from django.core.management.base import BaseCommand, CommandError

from core.backup_service import BackupError, create_backup, history, recover


class Command(BaseCommand):
    help = "Create an encrypted school backup, list backups or test a restore."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--daily", action="store_true", help="Skip a successful daily run for this local date.")
        group.add_argument("--list", action="store_true")
        group.add_argument("--verify", metavar="ARCHIVE")

    def handle(self, *args, **options):
        try:
            if options["list"]:
                for item in history():
                    self.stdout.write(f'{item["name"]}  {item["size"]:,} bytes')
                return
            if options["verify"]:
                count = recover(options["verify"])
                return f"Verified database and {count} media files."
            result = create_backup(daily=options["daily"])
            return f"Backup created. {result}" if result else "Daily backup already completed today."
        except (BackupError, OSError) as error:
            raise CommandError(str(error)) from error
