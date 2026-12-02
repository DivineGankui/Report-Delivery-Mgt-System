# Datus International School — Academic Report Management System

A complete Django application for managing academic years, school classes, student/guardian records, individual PDF assessment reports, teacher access, report verification, individual parent email delivery and distribution history.

## Included functionality
- Login/logout with administrator and class-teacher roles.
- Admin-controlled staff account creation; no public self-registration.
- Ten initial class groups: Blueberry, Sunflower, Cherry, Olive, Y1, Y2, Y3, Y4, Y5, Y6.
- Academic years with preserved historical enrollment records.
- Student identities and year-specific class/guardian enrollment records.
- Excel `.xlsx` import and downloadable template.
- Multi-PDF upload and best-effort student-name matching using filenames and extractable PDF text.
- Manual report review and verification before sending.
- Teacher assignment by class and academic year.
- Class-scoped teacher access.
- Class send-review screen with recipients and individual PDF previews.
- Separate email per parent/guardian with that student's individual PDF attached.
- Email batch and per-recipient history, including failures.
- Audit events for key administrative actions.
- Dark navy, royal blue and purple design based on the supplied login reference.
- SQLite default database for local Windows setup.

## Windows installation

Extract this ZIP to:
`C:\xampp\htdocs\PROJECTS\DatusReportSystem`

Open VS Code terminal in that folder and run:

bat
py -m venv .venv
.venv\Scripts\activate.bat

.venv\Scripts\activate
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py seed_school
python manage.py createsuperuser
python manage.py runserver

## passwords and logins forAdministrator
1. Username: Datus
2. Password: Datuspyp2025

Visit `http://127.0.0.1:8000/`. Sign in with the superuser credentials created above.

## First-time setup

1. Sign in as superuser.
2. Open Academic years in the sidebar and create the current year, e.g. `2026/2027`. Mark it current.
3. The ten class groups are created by `python manage.py seed_school`.
4. Create staff accounts from Users & teachers. Select Administrator or Class Teacher.
5. Assign each class teacher to their class and academic year.
6. Download the Excel template and populate it using the exact column headings. Import the workbook.
7. Upload PDFs for the relevant class and year. Ensure the filename or selectable PDF text includes the student's full name.
8. Open Report verification. Review the match and set status to Verified. Do not send unverified reports.
9. Open the class, select Review & send reports, check every student and recipient, compose the email, tick the confirmation box and send.
10. Review Email history for each recipient's send attempt.

## Excel import headings

- Full Name
- Class
- Parent/ Guardian Email
- Second Parent/Guardian Email
- Academic Year

The second parent column is optional. Class names and academic-year labels must already exist. A student can have one enrollment per academic year. The import updates that year's class and parent email fields if the student/year already exists.

## Email configuration

The application uses Django's SMTP email backend. Edit `.env` and configure the school's authorised SMTP details:

```env
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=school-address@example.com
EMAIL_HOST_PASSWORD=app-password-or-provider-secret
DEFAULT_FROM_EMAIL=Datus International School <school-address@example.com>
```

For a safe local test, use:

```env
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
```

With the console backend, emails are printed in the terminal and are not delivered. Configure a real provider only after testing. Never put SMTP credentials in source code or commit `.env`.

## Important operating rules

- The app records when Django's email backend accepts a message for sending. A `SENT` record does not prove the recipient opened or received it in their inbox. True delivery/bounce status requires a provider webhook integration.
- Name matching is intentionally conservative and is not guaranteed. A PDF may not contain extractable text if scanned as an image. Review all suggested matches manually.
- Parent email addresses are treated as independent recipients, each receiving only their own child's PDF.
- Historical records remain linked to their original academic year.
- Teacher access is limited by explicit teacher/class/year assignments in the app screens.
- Administrators should keep backups of the database and media folder.
- Use HTTPS, secure backups, restricted server access, malware scanning for uploads and a properly managed email provider before production use.
- This application is a functional baseline; conduct school acceptance testing with synthetic records before importing real student data.

## Main project structure

```text
DatusReportSystem/
├── config/                 Django settings, URLs, ASGI, WSGI
├── core/                   Models, views, forms, permissions, admin
│   └── management/commands/seed_school.py
├── templates/              Login and application pages
├── static/css/app.css      Application styling
├── media/                  Uploaded PDF reports (created at runtime)
├── manage.py
├── requirements.txt
└── .env.example
```

## Useful commands

```bat
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py seed_school
python manage.py createsuperuser
python manage.py runserver
```
