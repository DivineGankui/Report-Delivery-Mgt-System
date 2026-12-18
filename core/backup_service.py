"""Encrypted school snapshots. No public media, download or upload endpoints."""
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
