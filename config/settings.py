import os
from pathlib import Path
from dotenv import load_dotenv


# =========================================================
# 1. BASE DIRECTORY AND ENVIRONMENT
# =========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# Load the project's .env file.
# Give the .env file priority during local development.
load_dotenv(BASE_DIR / ".env", override=True)


# =========================================================
# 2. SECURITY SETTINGS
# =========================================================

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "unsafe-development-key-change-me"
)

DEBUG = os.getenv(
    "DJANGO_DEBUG", "True"
).lower() == "true"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv(
        "DJANGO_ALLOWED_HOSTS",
        "127.0.0.1,localhost"
    ).split(",")
    if host.strip()
]


# =========================================================
# 3. APPLICATION DEFINITION
# =========================================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Main application
    "core",
]


# =========================================================
# 4. MIDDLEWARE
# =========================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.session_guard.session_guard",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# =========================================================
# 5. URL CONFIGURATION
# =========================================================

ROOT_URLCONF = "config.urls"


# =========================================================
# 6. TEMPLATES
# =========================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",

        "DIRS": [
            BASE_DIR / "templates",
        ],

        "APP_DIRS": True,

        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# =========================================================
# 7. WSGI AND ASGI CONFIGURATION
# =========================================================

WSGI_APPLICATION = "config.wsgi.application"

ASGI_APPLICATION = "config.asgi.application"


# =========================================================
# 8. DATABASE CONFIGURATION
# =========================================================

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


# =========================================================
# 9. CUSTOM USER MODEL
# =========================================================

AUTH_USER_MODEL = "core.User"


# =========================================================
# 10. PASSWORD VALIDATION
# =========================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]


# =========================================================
# 11. INTERNATIONALIZATION
# =========================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = os.getenv(
    "TIME_ZONE",
    "Africa/Accra"
)

USE_I18N = True

USE_TZ = True


# =========================================================
# 12. STATIC FILES CONFIGURATION
# =========================================================

STATIC_URL = "static/"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"


# =========================================================
# 13. MEDIA FILES CONFIGURATION
# =========================================================

MEDIA_URL = "media/"

MEDIA_ROOT = BASE_DIR / "media"


# =========================================================
# 14. DEFAULT PRIMARY KEY
# =========================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# =========================================================
# 15. AUTHENTICATION AND REDIRECTION
# =========================================================

LOGIN_URL = "/accounts/login/"

LOGIN_REDIRECT_URL = "/"

LOGOUT_REDIRECT_URL = "/accounts/login/"


# =========================================================
# 16. EMAIL CONFIGURATION
# DATUS REPORT DELIVERY MANAGEMENT SYSTEM
# =========================================================


# ---------------------------------------------------------
# 16.1 EMAIL BACKEND
# ---------------------------------------------------------

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend"
)


# ---------------------------------------------------------
# 16.2 SMTP SERVER CONFIGURATION
# ---------------------------------------------------------

EMAIL_HOST = os.getenv(
    "EMAIL_HOST",
    "smtp.gmail.com"
).strip()

EMAIL_PORT = int(
    os.getenv("EMAIL_PORT", "587")
)


# ---------------------------------------------------------
# 16.3 EMAIL CONNECTION SECURITY
# ---------------------------------------------------------

# ---------------------------------------------------------
# 16.3 EMAIL CONNECTION SECURITY
# ---------------------------------------------------------

EMAIL_USE_TLS = (
    os.getenv("EMAIL_USE_TLS", "True").lower() == "true"
)

EMAIL_USE_SSL = (
    os.getenv("EMAIL_USE_SSL", "False").lower() == "true"
)


# Prevent TLS and SSL from being enabled simultaneously
if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ValueError(
        "EMAIL_USE_TLS and EMAIL_USE_SSL "
        "cannot both be enabled."
    )


# ---------------------------------------------------------
# 16.4 EMAIL AUTHENTICATION
# ---------------------------------------------------------

EMAIL_HOST_USER = os.getenv(
    "EMAIL_HOST_USER",
    ""
).strip()


# Remove spaces from the Gmail app password
EMAIL_HOST_PASSWORD = os.getenv(
    "EMAIL_HOST_PASSWORD",
    ""
).replace(" ", "").strip()


# ---------------------------------------------------------
# 16.5 DEFAULT SENDER INFORMATION
# ---------------------------------------------------------

DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    f"Datus International School <{EMAIL_HOST_USER}>"
).strip()

SERVER_EMAIL = DEFAULT_FROM_EMAIL


# ---------------------------------------------------------
# 16.6 EMAIL CONNECTION TIMEOUT
# ---------------------------------------------------------

EMAIL_TIMEOUT = int(
    os.getenv("EMAIL_TIMEOUT", "30")
)


# =========================================================
# 17. SESSION AND SECURITY OPTIONS
# =========================================================

SESSION_COOKIE_HTTPONLY = True

CSRF_COOKIE_HTTPONLY = True

X_FRAME_OPTIONS = "DENY"

# 18. DATUS SCHOOL BACKUP AND RECOVERY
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


# =========================================================
# AUTOMATIC LOGOUT AND SESSION SECURITY
# =========================================================

SESSION_COOKIE_NAME = "datus_session_v2"

SESSION_COOKIE_AGE = 15 * 60

SESSION_EXPIRE_AT_BROWSER_CLOSE = True

SESSION_SAVE_EVERY_REQUEST = False
