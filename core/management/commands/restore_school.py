from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.backup_service import BackupError, recover


class Command(BaseCommand):
    help = "Recover a database and media into a NEW directory. Live data stays untouched."

    def add_arguments(self, parser):
        parser.add_argument("archive")
        parser.add_argument("--output", required=True, type=Path)

    def handle(self, *args, **options):
        target = options["output"].expanduser().resolve()
        try:
            count = recover(options["archive"], target)
        except BackupError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Recovered SQLite and {count} media files in {target}"))
        self.stdout.write("Live data is unchanged. After review, stop all writers and set this in .env before restarting:")
        self.stdout.write(f'DATUS_DATA_DIR="{target.as_posix()}"')
