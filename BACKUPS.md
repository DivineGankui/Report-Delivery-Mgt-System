# Datus ReportConnect school backups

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
