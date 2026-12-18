"""Datus ReportConnect backup feature. Run from the folder containing manage.py.
Applies source edits only. No network access, data changes or automatic scheduling.
Use --check to preview the changes without writing them.
"""
import argparse
import os
import tempfile
from pathlib import Path

FILES = {}
FILES['core/backup_service.py'] = r'''"""Encrypted school snapshots. No public media, download or upload endpoints."""
import hashlib
import logging
import ntpath
import os
import re
import secrets
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.conf import settings
from django.urls import reverse
from django.utils import timezone as local

from .models import AuditEvent, Notification
from .notification_service import notify_admins

log = logging.getLogger(__name__)
MAGIC = b"DATUS01\0"
CHUNK = 1024 * 1024
NAME = re.compile(r"(daily|manual)-(\d{8}T\d{6}Z)-[0-9a-f]{12}\.datus")


class BackupError(Exception):
    """An actionable message safe to show a school administrator."""


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _locations():
    root = Path(settings.DATUS_BACKUP_DIR)
    key = Path(settings.DATUS_BACKUP_KEY_FILE)
    if not root.is_absolute() or not key.is_absolute() or _linked(root) or _linked(key):
        raise BackupError("Use absolute, private storage paths without links.")
    root, key = root.resolve(), key.resolve()
    media = Path(settings.MEDIA_ROOT)
    if _linked(media):
        raise BackupError("The media directory must not be a link.")
    protected = [Path(settings.BASE_DIR), media, *settings.STATICFILES_DIRS]
    if settings.STATIC_ROOT:
        protected.append(Path(settings.STATIC_ROOT))
    for folder in protected:
        folder = folder.resolve()
        if root.is_relative_to(folder) or key.is_relative_to(folder) or folder.is_relative_to(root):
            raise BackupError("Keep backups and the key outside the project, static and media folders.")
    if key.is_relative_to(root):
        raise BackupError("Keep the recovery key separate from the archives.")
    return root, key


@contextmanager
def _lock():
    root, key = _locations()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A separate SQLite lock releases automatically even if the worker crashes.
    with closing(sqlite3.connect(root / ".operations.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            raise BackupError("Backup storage is busy or unavailable. Try again later.") from error
        yield root, key


def _key(root, path, create=False):
    if not path.exists():
        if not create or (root / ".key-id").exists() or next(root.glob("*.datus"), None) is not None:
            raise BackupError("The original recovery key is missing. Restore your saved key.")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(secrets.token_bytes(32))
            f.flush()
            os.fsync(f.fileno())
    data = path.read_bytes()
    if len(data) != 32:
        raise BackupError("The recovery key is invalid.")
    # A replaced key must never silently start a second, incompatible archive set.
    identity = root / ".key-id"
    fingerprint = hashlib.sha256(data).hexdigest()
    if identity.exists() and identity.read_text(encoding="ascii") != fingerprint:
        raise BackupError("The recovery key does not match this archive store.")
    if create and not identity.exists():
        existing = next(root.glob("*.datus"), None)
        if existing is not None:
            if not NAME.fullmatch(existing.name) or _linked(existing):
                raise BackupError("Unexpected file in the backup folder.")
            with open(os.devnull, "wb") as sink:
                _unseal(existing, data, sink, existing.name)
        with identity.open("x", encoding="ascii") as marker:
            marker.write(fingerprint)
    return data


def history():
    root, _ = _locations()
    rows = []
    if root.exists():
        for file in root.glob("*.datus"):
            match = NAME.fullmatch(file.name)
            if match and not _linked(file) and file.is_file():
                try:
                    when = datetime.strptime(match[2], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                rows.append(dict(name=file.name, kind=match[1], created=when, size=file.stat().st_size))
    return sorted(rows, key=lambda r: r["created"], reverse=True)


def _read_db(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def _check_db(path, media_names):
    with _read_db(path) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise BackupError("The database failed its integrity check.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise BackupError("The database contains broken references.")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"core_user", "core_student", "core_academicreport", "django_migrations"} <= tables:
            raise BackupError("This is not a migrated ReportConnect database.")
        missing = sum(1 for (pdf,) in db.execute("SELECT pdf FROM core_academicreport")
                      if not pdf or pdf not in media_names)
        if missing:
            raise BackupError(f"{missing} report file(s) are missing. Check media storage before retrying.")


def _snapshot(dest):
    config = settings.DATABASES["default"]
    if config["ENGINE"] != "django.db.backends.sqlite3":
        raise BackupError("School backups currently require SQLite.")
    source = Path(config["NAME"])
    if not source.is_file():
        raise BackupError("The school database was not found.")
    deadline = time.monotonic() + 300

    def limit(status, remaining, total):
        if time.monotonic() > deadline:
            raise BackupError("The database snapshot timed out. Please retry.")

    with _read_db(source) as src, closing(sqlite3.connect(dest)) as db:
        src.backup(db, pages=256, progress=limit)
        db.execute("PRAGMA journal_mode=DELETE")


def _reserved(name):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def _valid_path(name):
    parts = name.split("/")
    if name == "db.sqlite3":
        return
    if len(parts) < 2 or parts[0] != "media" or any(
        p in ("", ".", "..") or p.endswith((" ", ".")) or ":" in p or "\\" in p
        or "\0" in p or _reserved(p) for p in parts
    ):
        raise BackupError("A media path is unsafe or incompatible with Windows.")


def _files(folder):
    for path in sorted(folder.iterdir()):
        if _linked(path):
            raise BackupError("Media contains a link. Use regular files and folders.")
        if path.is_dir():
            yield from _files(path)
        elif path.is_file():
            yield path
        else:
            raise BackupError("Media contains an unsupported file.")


def _archive(folder):
    db = folder / "db.sqlite3"
    _snapshot(db)
    media = Path(settings.MEDIA_ROOT)
    names = set()
    archive = folder / "snapshot.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        z.write(db, "db.sqlite3")
        if media.exists():
            for path in _files(media):
                relative = path.relative_to(media).as_posix()
                _valid_path("media/" + relative)
                before = path.stat()
                z.write(path, "media/" + relative)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                        after.st_size, after.st_mtime_ns, after.st_ino):
                    raise BackupError("A media file changed during backup. Please retry.")
                names.add(relative)
    _check_db(db, names)
    return archive


# A fresh nonce for each archive. Bind its ID to the ciphertext as authenticated data.
def _seal(archive, dest, key, name):
    nonce = secrets.token_bytes(12)
    enc = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    enc.authenticate_additional_data(MAGIC + name.encode("ascii"))
    with archive.open("rb") as src, dest.open("xb") as out:
        out.write(MAGIC + nonce)
        while block := src.read(CHUNK):
            out.write(enc.update(block))
        out.write(enc.finalize())
        out.write(enc.tag)
        out.flush()
        os.fsync(out.fileno())


def _unseal(path, key, target, name):
    with path.open("rb") as src:
        if src.read(len(MAGIC)) != MAGIC:
            raise BackupError("Unrecognized backup format.")
        nonce = src.read(12)
        start = src.tell()
        remaining = src.seek(-16, os.SEEK_END) - start
        if remaining <= 0:
            raise BackupError("Incomplete backup.")
        dec = Cipher(algorithms.AES(key), modes.GCM(nonce, src.read(16))).decryptor()
        dec.authenticate_additional_data(MAGIC + name.encode("ascii"))
        src.seek(start)
        while remaining:
            block = src.read(min(CHUNK, remaining))
            if not block:
                raise BackupError("Incomplete backup.")
            target.write(dec.update(block))
            remaining -= len(block)
        target.write(dec.finalize())  # Authenticate before any ZIP member is read.


def _record(action, description, actor, success):
    # A notification outage must not invalidate a completed snapshot.
    for operation in ("audit", "notification"):
        try:
            if operation == "audit":
                AuditEvent.objects.create(actor=actor, action=action, details=description)
            else:
                notify_admins(
                    title="School backup completed" if success else "School backup failed",
                    message=description, actor=actor, exclude_actor=False,
                    level=Notification.Level.SUCCESS if success else Notification.Level.ERROR,
                    link=reverse("backup_history"),
                )
        except Exception:
            log.exception("Could not write backup %s", operation)


def create_backup(*, daily=False, actor=None):
    kind = "daily" if daily else "manual"
    try:
        with _lock() as (root, key_path):
            key = _key(root, key_path, create=True)
            if daily and any(r["kind"] == "daily" and local.localdate(r["created"]) == local.localdate()
                             for r in history()):
                return None
            now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            name = f"{kind}-{now}-{secrets.token_hex(6)}.datus"
            with tempfile.TemporaryDirectory(dir=key_path.parent, prefix=".staging-") as tmp:
                folder = Path(tmp)
                archive = _archive(folder)
                with tempfile.TemporaryDirectory(dir=root, prefix=".pending-") as pending:
                    sealed = Path(pending) / "sealed"
                    _seal(archive, sealed, key, name)
                    with open(os.devnull, "wb") as sink:
                        _unseal(sealed, key, sink, name)
                    os.replace(sealed, root / name)
    except Exception as error:
        log.exception("School backup failed")
        reason = str(error) if isinstance(error, BackupError) else "Check the server log, permissions and available space."
        _record("BACKUP_FAILED", f"{kind.title()} backup failed. {reason}", actor, False)
        raise BackupError(reason) from error
    _record("BACKUP_CREATED", f"{kind.title()} backup saved. {name}", actor, True)
    return name


def _recover(path, key, target):
    # Stage on private disk. Authenticate first, then validate paths and copy exclusively.
    with tempfile.TemporaryFile(dir=target) as archive:
        _unseal(path, key, archive, path.name)
        (target / "media").mkdir(mode=0o700)
        names = set()
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                _valid_path(info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise BackupError("Links are not accepted in a backup.")
                dest = target / info.filename
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with z.open(info) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
                if info.filename.startswith("media/"):
                    names.add(info.filename[6:])
        db = target / "db.sqlite3"
        if not db.is_file():
            raise BackupError("No database in this archive.")
        _check_db(db, names)
        return len(names)


def recover(name, output=None):
    if not NAME.fullmatch(name):
        raise BackupError("Invalid backup ID.")
    try:
        with _lock() as (root, key_path):
            source = root / name
            if _linked(source) or not source.is_file():
                raise BackupError("Backup not found.")
            key = _key(root, key_path)
            if output is None:
                with tempfile.TemporaryDirectory(dir=key_path.parent, prefix=".verify-") as tmp:
                    return _recover(source, key, Path(tmp))
            output = Path(output).expanduser().resolve()
            for folder in [settings.BASE_DIR, settings.MEDIA_ROOT, settings.STATIC_ROOT,
                           *settings.STATICFILES_DIRS, root, key_path.parent]:
                if folder and output.is_relative_to(Path(folder).resolve()):
                    raise BackupError("Choose a new private folder outside project and backup storage.")
            if output.exists() or not output.parent.is_dir():
                raise BackupError("Use a new folder under an existing private directory.")
            output.mkdir(mode=0o700)
            try:
                return _recover(source, key, output)
            except BaseException:
                shutil.rmtree(output)
                raise
    except BackupError:
        raise
    except Exception as error:
        raise BackupError("Recovery failed. Check the key, archive integrity and free disk space.") from error
'''
FILES['core/backup_views.py'] = r'''"""The browser can create and check archives, never download or replace school data."""
import logging

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import backup_service as service
from .decorators import admin_required
from .models import AuditEvent

log = logging.getLogger(__name__)


@never_cache
@admin_required
@require_GET
def history(request):
    error = ""
    try:
        rows = service.history()
    except (OSError, service.BackupError):
        log.exception("Cannot list the backup store")
        rows = []
        error = "Backup storage is unavailable. Check the storage path and access permissions."
    return render(request, "core/backups.html", {
        "page": Paginator(rows, 10).get_page(request.GET.get("page")),
        "last": rows[0] if rows else None,
        "latest_daily": next((r for r in rows if r["kind"] == "daily"), None),
        "total_size": sum(row["size"] for row in rows),
        "last_event": AuditEvent.objects.filter(action__in=["BACKUP_CREATED", "BACKUP_FAILED"]).first(),
        "storage_error": error,
    })


@never_cache
@admin_required
@require_POST
def create(request):
    try:
        service.create_backup(actor=request.user)
    except service.BackupError as exc:
        messages.error(request, f"Backup failed. {exc}")
    else:
        messages.success(request, "Encrypted school backup created.")
    return redirect("backup_history")


@never_cache
@admin_required
@require_POST
def verify(request, backup_id):
    try:
        count = service.recover(backup_id)
    except service.BackupError as exc:
        messages.error(request, f"Verification failed. {exc}")
    else:
        messages.success(request, f"Verified {backup_id}. Database checks passed and {count} media files were recovered in temporary storage.")
    return redirect("backup_history")
'''
FILES['core/management/commands/backup_school.py'] = r'''from django.core.management.base import BaseCommand, CommandError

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
'''
FILES['core/management/commands/restore_school.py'] = r'''from pathlib import Path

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
'''
FILES['core/management/commands/schedule_backups.py'] = r'''"""Register one per-user Windows task using the active Python interpreter."""
import hashlib
import os
import subprocess
import sys
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


# Keep project paths in environment variables, never interpolate them as PowerShell.
SCRIPT = r"""
$ErrorActionPreference = "Stop"
$account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$name = $env:DATUS_TASK_NAME
if ($env:DATUS_TASK_MODE -eq 'status') {
    Get-ScheduledTask -TaskName $name | Get-ScheduledTaskInfo |
        Select-Object TaskName, LastRunTime, LastTaskResult, NextRunTime | Format-List
    exit 0
}
$when = [DateTime]::ParseExact($env:DATUS_TASK_TIME, 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
$action = New-ScheduledTaskAction -Execute $env:DATUS_TASK_PYTHON -WorkingDirectory $env:DATUS_TASK_ROOT -Argument 'manage.py backup_school --daily'
$trigger = New-ScheduledTaskTrigger -Daily -At $when
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $options -Principal $principal -Description 'Encrypted Datus ReportConnect school backup' -Force | Out-Null
Get-ScheduledTask -TaskName $name | Get-ScheduledTaskInfo |
    Select-Object TaskName, NextRunTime | Format-List
"""


class Command(BaseCommand):
    help = "Register or inspect a daily Windows backup for the current signed-in account."

    def add_arguments(self, parser):
        parser.add_argument("--at", default="18:00", help="Computer local time in HH:MM")
        parser.add_argument("--status", action="store_true")

    def handle(self, *args, **opts):
        try:
            clock = datetime.strptime(opts["at"], "%H:%M").strftime("%H:%M")
        except ValueError as error:
            raise CommandError("Choose a time in 24-hour HH:MM format.") from error
        if sys.platform != "win32":
            raise CommandError("Run this on Windows. Other systems can schedule manage.py backup_school --daily.")
        root = str(settings.BASE_DIR)
        suffix = hashlib.sha256((root.casefold() + str(settings.DATUS_BACKUP_KEY_FILE)).encode()).hexdigest()[:12]
        env = dict(os.environ, DATUS_TASK_PYTHON=sys.executable, DATUS_TASK_TIME=clock,
                   DATUS_TASK_ROOT=root, DATUS_TASK_NAME="Datus ReportConnect " + suffix,
                   DATUS_TASK_MODE="status" if opts["status"] else "register")
        try:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                           env=env, check=True)
        except (OSError, subprocess.CalledProcessError) as error:
            raise CommandError("Windows could not register or inspect the task. Check Task Scheduler.") from error
'''
FILES['core/test_backups.py'] = r'''import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse

from . import backup_service as service
from .models import AuditEvent, Notification, User


class BackupTests(TransactionTestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.store = self.base / "vault"
        self.key = self.base / "keys/backup.key"
        self.media = self.base / "media"
        self.pdf = self.media / "reports/Sample file.pdf"
        self.pdf.parent.mkdir(parents=True)
        self.pdf.write_bytes(b"%PDF-1.4 Test report")
        self.admin = User.objects.create_user("manager", role=User.Role.ADMIN)
        self.teacher = User.objects.create_user("teacher")
        self.client.force_login(self.admin)
        # Exercise the real SQLite backup API without touching the project's database.
        self.source = self.base / "source.sqlite3"
        with closing(sqlite3.connect(self.source)) as db:
            connection.connection.backup(db)
        options = self.settings(MEDIA_ROOT=self.media, DATUS_BACKUP_DIR=self.store,
                                DATUS_BACKUP_KEY_FILE=self.key)
        options.enable()
        self.addCleanup(options.disable)
        patcher = patch.object(service, "_snapshot", self._copy)
        self.real_snapshot = service._snapshot
        patcher.start()
        self.addCleanup(patcher.stop)

    def _copy(self, dest):
        with patch.dict(connection.settings_dict, NAME=str(self.source)):
            self.real_snapshot(dest)

    def test_manual_recovery(self):
        result = self.client.post(reverse("backup_create"))
        self.assertRedirects(result, reverse("backup_history"))
        name = service.history()[0]["name"]
        data = (self.store / name).read_bytes()
        self.assertTrue(data.startswith(service.MAGIC))
        self.assertNotIn(b"Sample file.pdf", data)
        self.assertNotIn(b"%PDF-", data)
        self.assertEqual(Notification.objects.get().recipient_id, self.admin.pk)
        self.assertTrue(AuditEvent.objects.filter(action="BACKUP_CREATED", actor=self.admin).exists())
        self.assertEqual(service.recover(name), 1)
        self.pdf.write_bytes(b"newer data")
        target = self.base / "recovered"
        call_command("restore_school", name, output=target, verbosity=0)
        self.assertTrue((target / "media/reports/Sample file.pdf").read_bytes().startswith(b"%PDF-"))
        self.assertEqual(self.pdf.read_bytes(), b"newer data")
        with closing(sqlite3.connect(target / "db.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM core_user").fetchone()[0], 2)
        with self.assertRaises(service.BackupError):
            service.recover(name, target)

    def test_access(self):
        self.assertEqual(self.client.get(reverse("backup_create")).status_code, 405)
        secured = Client(enforce_csrf_checks=True)
        secured.force_login(self.admin)
        self.assertEqual(secured.post(reverse("backup_create")).status_code, 403)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("backup_history")).status_code, 302)
        self.assertEqual(self.client.post(reverse("backup_create")).status_code, 302)
        self.assertEqual(self.client.post(reverse("backup_verify", args=["x"])).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("backup_history")).status_code, 302)
        self.assertFalse(self.store.exists())

    def test_daily(self):
        call_command("backup_school", daily=True)
        call_command("backup_school", daily=True)
        self.assertEqual(len(service.history()), 1)
        self.assertEqual(Notification.objects.count(), 1)

    def test_bad_key_and_tampered_archive(self):
        name = service.create_backup()
        path = self.store / name
        target = self.base / "temp"
        self.key.write_bytes(b"0" * 32)
        with self.assertRaises(service.BackupError):
            service.recover(name, target)
        self.assertFalse(target.exists())
        with self.assertLogs(service.log, level="ERROR"), self.assertRaises(service.BackupError):
            service.create_backup()
        self.assertEqual(len(service.history()), 1)
        self.key.unlink()
        with self.assertRaises(service.BackupError):
            service.recover(name)
        self.assertFalse(self.key.exists())
        with self.assertRaises(service.BackupError):
            service.recover("../" + name)

    def test_tamper(self):
        name = service.create_backup()
        file = self.store / name
        file.write_bytes(file.read_bytes()[:-10])
        with self.assertRaises(service.BackupError):
            service.recover(name)
        self.assertFalse(list(self.key.parent.glob(".verify-*")))

    def test_missing_pdf(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE sample(pdf TEXT)")
            db.execute("INSERT INTO sample VALUES('reports/missing.pdf')")
            db.execute("DROP TABLE core_academicreport")
            db.execute("ALTER TABLE sample RENAME TO core_academicreport")
            db.commit()
        with self.assertLogs(service.log, level="ERROR"), self.assertRaises(service.BackupError):
            service.create_backup()
        self.assertEqual(service.history(), [])
        self.assertEqual(Notification.objects.get().level, "ERROR")
        self.assertEqual(AuditEvent.objects.get().action, "BACKUP_FAILED")

    def test_reject_unsafe_paths(self):
        for path in ["../db.sqlite3", "media/../login", "media/C:/db", "media/foo\\bar", "media/NUL"]:
            with self.subTest(path=path), self.assertRaises(service.BackupError):
                service._valid_path(path)
        with self.settings(DATUS_BACKUP_DIR=self.media / "exposed"), self.assertRaises(service.BackupError):
            service.history()

    def test_lock(self):
        with service._lock(), self.assertRaises(service.BackupError):
            with service._lock():
                self.fail("Overlapping jobs must not run.")

    def test_notify_even_if_actor_is_admin(self):
        other = User.objects.create_user("root", is_superuser=True)
        service.create_backup(actor=self.admin)
        self.assertEqual(set(Notification.objects.values_list("recipient_id", flat=True)),
                         {self.admin.pk, other.pk})
        self.assertEqual({n.link for n in Notification.objects.all()}, {reverse("backup_history")})

    def test_windows_schedule_arguments(self):
        from .management.commands import schedule_backups as schedule
        with patch.object(schedule.sys, "platform", "win32"), patch.object(schedule.subprocess, "run") as run:
            call_command("schedule_backups", at="18:05")
            env = run.call_args.kwargs["env"]
            self.assertEqual(env["DATUS_TASK_TIME"], "18:05")
            self.assertEqual(env["DATUS_TASK_PYTHON"], schedule.sys.executable)
            self.assertIn("backup_school --daily", run.call_args.args[0][-1])
            call_command("schedule_backups", status=True)
            self.assertEqual(run.call_args.kwargs["env"]["DATUS_TASK_MODE"], "status")
'''
FILES['static/css/backups.css'] = r'''/* Datus ReportConnect | Backup management */
.dc-backups {max-width:1100px;margin:0 auto;color:#173456;font:15px/1.5 "Segoe UI",system-ui,sans-serif}
.dc-backups :is(h1,h2,h3,p){margin:0;line-height:1.4}
.dc-backups .dc-top,.dc-panel>header,.dc-panel nav{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.dc-backups .dc-top{background:#102e50;border-radius:16px;border-bottom:4px solid #efb841;color:white;padding:clamp(20px,3vw,36px)}
.dc-top .dc-label{font-size:11px;font-weight:750;letter-spacing:2px;color:#ffcd63}
.dc-top h1{font-size:clamp(24px,3vw,32px);margin:5px 0;color:white;letter-spacing:-.7px}
.dc-top p{color:#d3e1ef}
.dc-backups form{margin:0;padding:0}
.dc-backups button{cursor:pointer;background:#fff;border:1px solid #c2d7e5;color:#10526b;border-radius:8px;padding:9px 16px;font-family:inherit;font-weight:600;font-size:14px}
.dc-backups button:hover{background:#ebf6fa}
.dc-backups button:disabled{opacity:.7;cursor:wait}
.dc-backups .dc-main{color:#102e50;background:#ffcb5c;padding:13px 19px;border:none;white-space:nowrap}
.dc-backups .dc-main:hover{background:#ffda85}
.dc-main i{margin-right:6px}
.dc-metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:20px 0}
.dc-metrics div,.dc-panel{background:#fff;border:1px solid #dae5ef;border-radius:14px;box-shadow:0 3px 10px #14294706}
.dc-metrics div{padding:19px 22px}
.dc-metrics span,.dc-item span{display:block;color:#506681;font-size:13px;margin:2px 0}
.dc-metrics strong{font-size:18px;font-weight:650}
.dc-panel>header,.dc-item,.dc-panel nav{padding:19px 22px}
.dc-panel h2{font-size:18px;color:#163451}
.dc-panel h2 span{font-size:14px;background:#edf3fa;border-radius:8px;padding:2px 8px;margin-left:4px}
.dc-panel small{color:#126e62;font-size:13px;font-weight:600}
.dc-panel small i{margin-right:4px}
.dc-item,.dc-panel nav,.dc-empty{border-top:1px solid #e2eaf1}
.dc-item{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;align-items:center}
.dc-item details{grid-column:1/-1;font-size:13px;color:#425a73;min-width:0}
.dc-item summary,.dc-panel nav a{font-weight:600;color:#0a647c;cursor:pointer}
.dc-item code{display:block;overflow-wrap:anywhere;white-space:pre-wrap;background:#f1f6fa;padding:12px;border-radius:8px;margin:8px 0;color:#133456}
.dc-item p{margin-top:8px}
.dc-panel nav{justify-content:center;font-size:14px}
.dc-empty{text-align:center;padding:40px 16px;color:#506681}
.dc-empty i{font-size:23px;color:#168778}
.dc-empty h3{font-size:17px;margin:8px 0;color:#153654}
.dc-backups aside,.dc-backups .dc-warning{margin:18px 0;padding:17px 21px;border-radius:12px;background:#e9f4fa;color:#254764;font-size:14px}
.dc-backups aside p{margin:4px 0}
.dc-backups .dc-warning{background:#fff0ed;color:#962c20}
@media(max-width:760px){
  .dc-metrics{grid-template-columns:1fr;gap:8px}
  .dc-metrics div{padding:12px 16px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
  .dc-metrics strong{font-size:15px}
  .dc-item,.dc-panel>header{padding:16px}
  .dc-top form,.dc-main{width:100%}
}
html[data-theme=dark] .dc-backups :is(.dc-metrics div,.dc-panel){background:var(--panel);border-color:var(--line)}
html[data-theme=dark] .dc-backups,html[data-theme=dark] .dc-panel :is(h2,h3){color:var(--text)}
html[data-theme=dark] .dc-backups :is(.dc-metrics span,.dc-item span,.dc-empty,.dc-item details){color:#bbcbdc}
html[data-theme=dark] .dc-panel :is(small,summary,nav a){color:#8ce6d3}
html[data-theme=dark] .dc-panel :is(.dc-item,nav,.dc-empty){border-color:var(--line)}
html[data-theme=dark] .dc-backups :is(.dc-panel h2 span,aside,.dc-item code){background:#223951;color:#c6dfef}
'''
FILES['templates/core/backups.html'] = r'''{% extends "base.html" %}
{% load static %}
{% block title %}Backups | Datus ReportConnect{% endblock %}
{% block extra_css %}<link rel="stylesheet" href="{% static 'css/backups.css' %}">{% endblock %}
{% block content %}
<section class="dc-backups" aria-labelledby="dc-title">
  <header class="dc-top">
    <div>
      <p class="dc-label">DATA PROTECTION</p>
      <h1 id="dc-title">School backups</h1>
      <p>Save the school database and uploaded reports together.</p>
    </div>
    <form action="{% url 'backup_create' %}" method="post" data-busy="Creating backup…">
      {% csrf_token %}
      <button type="submit" class="dc-main"><i class="fa-solid fa-plus" aria-hidden="true"></i> Create backup</button>
    </form>
  </header>
  {% if storage_error %}<p class="dc-warning" role="alert">{{ storage_error }}</p>
  {% elif last_event.action == 'BACKUP_FAILED' %}<p class="dc-warning" role="alert">{{ last_event.details }}</p>{% endif %}
  <div class="dc-metrics">
    <div><span>Last successful backup</span><strong>{{ last.created|date:"d M Y, H:i"|default:"No backups yet" }}</strong></div>
    <div><span>Last daily backup</span><strong>{{ latest_daily.created|date:"d M Y, H:i"|default:"No daily run yet" }}</strong></div>
    <div><span>Storage used</span><strong>{{ total_size|filesizeformat }}</strong></div>
  </div>
  <section class="dc-panel">
    <header><h2>Backup history <span>{{ page.paginator.count }}</span></h2><small><i class="fa-solid fa-lock" aria-hidden="true"></i> AES-256 encrypted</small></header>
    {% for row in page %}
      <article class="dc-item">
        <div>
          <strong>{{ row.created|date:"D, d M Y · H:i" }}</strong>
          <span>{{ row.kind|title }} · {{ row.size|filesizeformat }}</span>
        </div>
        <form action="{% url 'backup_verify' row.name %}" method="post" data-busy="Verifying…">
          {% csrf_token %}
          <button type="submit" aria-label="Verify backup {{ row.name }}">Verify</button>
        </form>
        <details>
          <summary>Recovery instructions</summary>
          <p>Run this in PowerShell beside manage.py to restore into a new folder. Your live records stay in place.</p>
          <code>python manage.py restore_school {{ row.name }} --output "$HOME\Recovered-{{ row.name|slice:":-6" }}"</code>
          <p>Review the recovered data before switching. Stop the server and scheduled jobs, follow the command output and restart. Check email history before sending any reports.</p>
        </details>
      </article>
    {% empty %}
      <div class="dc-empty">
        <i class="fa-solid fa-database" aria-hidden="true"></i>
        {% if storage_error %}<h3>History unavailable</h3>{% else %}
        <h3>No backups yet</h3><p>Choose Create backup to save your first recovery copy.</p>
        {% endif %}
      </div>
    {% endfor %}
    {% if page.has_other_pages %}
      <nav aria-label="Backup pages">
        {% if page.has_previous %}<a href="?page={{ page.previous_page_number }}">Previous</a>{% endif %}
        Page {{ page.number }} of {{ page.paginator.num_pages }}
        {% if page.has_next %}<a href="?page={{ page.next_page_number }}">Next</a>{% endif %}
      </nav>
    {% endif %}
  </section>
  <aside><strong>Keep your recovery key safe</strong>
    <p>Store a second copy of the key separately from the encrypted backups. Recovery requires both. Daily runs depend on your Windows scheduled task.</p>
  </aside>
</section>
{% endblock %}
{% block extra_js %}
{{ block.super }}
<script>
  document.querySelectorAll(".dc-backups form").forEach(form => {
    form.addEventListener("submit", () => {
      const button = form.querySelector("button");
      button.disabled = true;
      button.textContent = form.dataset.busy;
    });
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) window.location.reload();
  });
</script>
{% endblock %}
'''
FILES['BACKUPS.md'] = r'''# Datus ReportConnect school backups

Use the same Windows account and virtual environment for your web app and scheduled task. The default project uses SQLite and local media. A backup includes the whole database, including access records and session data, and regular files in the media folder. Source code, environment secrets, the recovery key and any external storage are excluded.

## Set up

Open PowerShell in the project folder with the virtual environment active. After installing the files, run these commands one at a time.

```powershell
python -m pip install "cryptography>=46"
python manage.py check
python manage.py backup_school
python manage.py schedule_backups --at 18:00
python manage.py schedule_backups --status
```

Check for a successful first backup and a future run time. Restart the web server and sign in with an administrator account. Open Management → Backups. Click Verify on the new entry. A successful check reads the encrypted file, authenticates it, extracts to private temporary storage and checks the SQLite database and report references. Use Create backup before imports, upgrades and school year changes.

The scheduled task runs daily at 6 pm in the Windows computer's local time and retries failed jobs twice at 15-minute intervals. Change the time by rerunning the schedule command with another 24-hour time. The computer must be on and this account signed in. Windows may run a missed task later. Use a continuously available host if the school computer is frequently off. Disable or remove the Datus ReportConnect task in Task Scheduler if you move the project. Other systems can schedule the same Python interpreter and manage.py with the arguments backup_school --daily.

## Keep the data safe

- The default encrypted archive folder is $HOME\DatusReportBackups. The key is $HOME\.datus-reportconnect\backup.key and is generated automatically at first use. Loss of the key makes recovery impossible. Save a separate secure copy now. Never share or commit it.
- Store independent copies of the .datus files on another protected device. Keep the key separately. Preserve filenames exactly. Each archive is a full copy. No backups are automatically deleted. Monitor free space and follow the school's retention policy. Allow space for the database, a compressed archive and a recovery copy.
- Use a private Windows account with restricted folder permissions and disk encryption. Temporary unencrypted data is processed in the private key directory during backup or verification, and in the destination during recovery. Keep these locations off shared or public drives. Interrupted jobs may leave staging files there.
- For other private folders use absolute DATUS_BACKUP_DIR and DATUS_BACKUP_KEY_FILE paths in .env, with forward slashes. Keep both outside the project, media and static folders. Choose separate paths for different schools or installations. Move the existing key and archive set together when changing locations and recheck the scheduled task.
- The server uses SQLite's online backup and reads the media separately. Schedule outside busy hours and pause uploads, deletions and sending during critical backups. The job checks all report references and fails on missing files or links. It cannot guarantee a single instant across disk and database if files change during copying.
- The bell alerts active admins about successful and failed backup attempts, including the person who clicked Create backup. Alerts require a working database and a running job. A powered-off machine cannot send an alert. Check the last daily run and Windows task results periodically. Manual backups run in the web request. For large report folders use the management command to avoid browser timeouts.

## Recovery drill and switching to recovered data

1. In Backups choose Recovery instructions for the intended snapshot. Use the PowerShell command shown there. You can also list and verify from the project folder.

```powershell
python manage.py backup_school --list
python manage.py backup_school --verify "EXACT_ARCHIVE_NAME.datus"
python manage.py restore_school "EXACT_ARCHIVE_NAME.datus" --output "$HOME\RecoveredSchool"
```

2. Recovery creates a new private directory. An existing directory is refused. If doing a drill, inspect the database and reports there and keep the live configuration as it is. Secure or remove the test copy when done.
3. For disaster recovery use the matching code and environment, the saved key and a trusted encrypted archive. Keep old filenames unchanged. A lost key cannot be reconstructed. Work offline until you have reviewed the recovered records.
4. To go live, stop the web server, scheduled task and other writers. Preserve the latest data and the previous .env privately. Set DATUS_DATA_DIR in .env to the exact absolute folder printed by the recovery command. Use forward slashes. Both db.sqlite3 and media switch together. Run python manage.py check and python manage.py showmigrations. Review any schema differences before using the copy.
5. Review restored administrator access and consider invalidating old sessions before allowing access. Restart and check student counts, PDF files and email history. Reconcile messages sent after the snapshot before resuming distribution to avoid duplicate emails. Re-enable the daily task and make a fresh backup.
6. To roll back, stop all writers again, restore the previous DATUS_DATA_DIR value or remove it if previously unset, and restart. The original files were never overwritten. Later edits in either copy do not merge automatically.
'''
CONFIG = r'''# 18. DATUS SCHOOL BACKUP AND RECOVERY
# Keep the standard project data paths until a verified recovery is selected.
if os.getenv("DATUS_DATA_DIR"):
    _data_dir = Path(os.environ["DATUS_DATA_DIR"]).expanduser()
    if not (_data_dir.is_absolute() and (_data_dir / "db.sqlite3").is_file()
            and (_data_dir / "media").is_dir()):
        raise ValueError("DATUS_DATA_DIR must contain db.sqlite3 and media.")
    DATABASES["default"]["NAME"] = _data_dir / "db.sqlite3"
    MEDIA_ROOT = _data_dir / "media"

DATUS_BACKUP_DIR = Path(os.getenv(
    "DATUS_BACKUP_DIR", str(Path.home() / "DatusReportBackups")
)).expanduser()
DATUS_BACKUP_KEY_FILE = Path(os.getenv(
    "DATUS_BACKUP_KEY_FILE", str(Path.home() / ".datus-reportconnect" / "backup.key")
)).expanduser()
'''
NAV = r'''            {% if request.user.is_superuser or request.user.role == 'ADMIN' %}
            <a href="{% url 'backup_history' %}" title="Backups"
               class="nav-link {% if request.resolver_match.url_name == 'backup_history' %}active{% endif %}">
                <i class="fa-solid fa-database" aria-hidden="true"></i>
                <span>Backups</span>
            </a>
            {% endif %}

'''
ROUTES = r'''    # Administrator backup history, creation and verification
    path("backups/", backup_views.history, name="backup_history"),
    path("backups/create/", backup_views.create, name="backup_create"),
    path("backups/<str:backup_id>/verify/", backup_views.verify, name="backup_verify"),

'''

def edit_once(text, marker, replacement, label):
    if text.count(marker) != 1:
        raise SystemExit(f"Cannot safely locate {label}. No changes made.")
    return text.replace(marker, replacement, 1)


def plan():
    if not Path("manage.py").is_file() or not Path("core/notification_service.py").is_file():
        raise SystemExit("Open PowerShell beside ReportConnect's manage.py and run this installer again.")
    result = {}

    def load(name):
        path = Path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(Path.cwd()):
            raise SystemExit(f"Unsafe destination {name}. No changes made.")
        return path.read_text(encoding="utf-8") if path.exists() else None

    def set_text(name, text):
        before = load(name)
        if before == text:
            return
        if name.endswith(".py"):
            compile(text, name, "exec")
        path = Path(name)
        original = path.read_bytes() if before is not None else None
        newline = "\r\n" if original and b"\r\n" in original else "\n"
        result[path] = (original, text.replace("\n", newline).encode("utf-8"))

    for name, text in FILES.items():
        if load(name) not in (None, text):
            raise SystemExit(f"Existing custom file {name} differs. No files changed.")
        set_text(name, text)

    name = "config/settings.py"
    settings = load(name)
    if CONFIG not in settings:
        if any(x in settings for x in ("DATUS_DATA_DIR", "DATUS_BACKUP_DIR", "DATUS_BACKUP_KEY_FILE")):
            raise SystemExit("Custom backup settings already present. No changes made.")
        set_text(name, settings.rstrip()+"\n\n"+CONFIG)

    name = "core/urls.py"
    urls = load(name)
    if ROUTES not in urls:
        if 'backup_views' in urls or 'backups/' in urls:
            raise SystemExit("A backup route already exists. No changes made.")
        urls = edit_once(urls, "from . import views\n", "from . import views, backup_views\n", "view imports")
        urls = edit_once(urls, "urlpatterns = [\n", "urlpatterns = [\n"+ROUTES.rstrip()+"\n", "URL patterns")
        set_text(name, urls)

    for name in ("templates/base.html","templates/registration/login.html"):
        text = load(name)
        if name == "templates/base.html" and NAV not in text:
            if "backup_history" in text:
                raise SystemExit("An existing backup menu needs review. No changes made.")
            marker = "            <!-- ACADEMIC YEARS -->"
            text = edit_once(text, marker, NAV+marker, "Management sidebar")
        if Path("static/images/Datus-Logo.png").is_file():
            text = text.replace("images/Datus-logo.png", "images/Datus-Logo.png")
        set_text(name, text)

    name = "requirements.txt"
    req = load(name)
    if not any(line.lower().strip().startswith("cryptography") for line in req.splitlines()):
        set_text(name, req.rstrip()+"\n\ncryptography>=46\n")
    return result


def put(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    edits = plan()
    if not edits:
        print("Backup feature already installed.")
        return
    for path, (old, _) in edits.items():
        print("Update" if old is not None else "Create", path)
    if args.check:
        print("Preview only. No files changed.")
        return
    written = []
    try:
        for path, (before, after) in edits.items():
            if (path.read_bytes() if path.exists() else None) != before:
                raise RuntimeError(f"Concurrent change to {path}")
            put(path, after)
            written.append(path)
    except BaseException:
        for path in reversed(written):
            old = edits[path][0]
            if old is None:
                path.unlink()
            else:
                put(path, old)
        raise
    print("Installed. See BACKUPS.md for setup, recovery and key storage instructions.")


if __name__ == "__main__":
    main()
