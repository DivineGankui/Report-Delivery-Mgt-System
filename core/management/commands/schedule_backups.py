"""Register one per-user Windows task using the active Python interpreter."""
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
