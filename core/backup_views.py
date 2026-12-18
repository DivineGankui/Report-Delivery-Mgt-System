"""The browser can create and check archives, never download or replace school data."""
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
