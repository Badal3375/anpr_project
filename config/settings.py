"""Django settings for the ANPR project.

Most values can be overridden with environment variables so the same code
runs on a laptop and on a server.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "anpr",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------------
# ANPR settings
# --------------------------------------------------------------------------
# OCR backend: "auto" (tesseract, then easyocr), "tesseract" or "easyocr".
ANPR_OCR_BACKEND = os.environ.get("ANPR_OCR_BACKEND", "auto")
# Full path to the tesseract binary if it is not on PATH (common on Windows),
# e.g. C:\Program Files\Tesseract-OCR\tesseract.exe
ANPR_TESSERACT_CMD = os.environ.get("ANPR_TESSERACT_CMD", "")
ANPR_EASYOCR_GPU = os.environ.get("ANPR_EASYOCR_GPU", "0") == "1"

# Regex for a *well-formed* plate (after removing spaces/dashes, upper-case).
# Default = Indian format, e.g. MH12AB1234, DL1CAB1234, KA03M1234.
# Plates that do not match are still returned, just ranked lower and flagged.
ANPR_PLATE_REGEX = os.environ.get("ANPR_PLATE_REGEX", r"^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{4}$")
# Try to repair look-alike characters (O/0, I/1, B/8, S/5 ...) for Indian-style plates.
ANPR_FIX_FORMAT = os.environ.get("ANPR_FIX_FORMAT", "1") == "1"

# Optional shared secret for the JSON API. If set, clients must send
# the header  X-API-Key: <value>.
ANPR_API_KEY = os.environ.get("ANPR_API_KEY", "")
ANPR_MAX_UPLOAD_MB = int(os.environ.get("ANPR_MAX_UPLOAD_MB", "10"))
DATA_UPLOAD_MAX_MEMORY_SIZE = (ANPR_MAX_UPLOAD_MB * 20) * 1024 * 1024  # room for multi-file uploads
FILE_UPLOAD_MAX_MEMORY_SIZE = ANPR_MAX_UPLOAD_MB * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"anpr": {"handlers": ["console"], "level": os.environ.get("ANPR_LOG_LEVEL", "INFO")}},
}
