import sqlite3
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
