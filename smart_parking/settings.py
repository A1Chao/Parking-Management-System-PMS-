"""
Django settings for smart_parking project.
智慧停车管理系统配置（MySQL 8.0 + PyMySQL，离线静态资源本地化）
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path):
    """Lightweight .env loader so no external dependency is required."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-smart-parking-campus-local-key-change-in-production",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "1").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = os.environ.get(
    "DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,0.0.0.0"
).split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "parking.apps.ParkingConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "parking.middleware.LoginRequiredWhitelistMiddleware",
]

ROOT_URLCONF = "smart_parking.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "parking.context_processors.parking_globals",
            ],
        },
    },
]

WSGI_APPLICATION = "smart_parking.wsgi.application"
ASGI_APPLICATION = "smart_parking.asgi.application"

# Database: MySQL 8.0 + PyMySQL by default; allow SQLite only when explicitly opted in (e.g. unit tests)
if os.environ.get("USE_SQLITE", "0") == "1":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("MYSQL_DATABASE", "smart_parking"),
            "USER": os.environ.get("MYSQL_USER", "root"),
            "PASSWORD": os.environ.get("MYSQL_PASSWORD", "123456"),
            "HOST": os.environ.get("MYSQL_HOST", "127.0.0.1"),
            "PORT": os.environ.get("MYSQL_PORT", "3306"),
            "OPTIONS": {
                "charset": "utf8mb4",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
            },
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 6},
    },
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
# Single-timezone campus deployment: naive local Asia/Shanghai datetimes ensure
# MySQL DATETIME queries and natural-day billing boundaries match local wall clock.
USE_TZ = False

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

# Session settings
SESSION_COOKIE_AGE = 60 * 60 * 12  # 12 hours
SESSION_SAVE_EVERY_REQUEST = True

# Whitelist paths accessible without authentication
LOGIN_EXEMPT_PREFIXES = (
    "/login/",
    "/captcha/",
    "/static/",
    "/media/",
    "/favicon.ico",
)

# Domain & recognition configuration (never hardcoded in views)
PARKING_CONFIG = {
    "LOW_CONFIDENCE_THRESHOLD": float(
        os.environ.get("PLATE_CONFIDENCE_THRESHOLD", "0.75")
    ),
    "IDEMPOTENCY_SECONDS": int(os.environ.get("ENTRY_IDEMPOTENCY_SECONDS", "60")),
    "OVERTIME_HOURS": int(os.environ.get("PARKING_OVERTIME_HOURS", "24")),
    "MONTHLY_CARD_WARN_DAYS": int(os.environ.get("MONTHLY_CARD_WARN_DAYS", "7")),
    "HYPERLPR_MODEL_DIR": os.environ.get(
        "HYPERLPR_MODEL_DIR", str(BASE_DIR / "models_weights" / "hyperlpr3")
    ),
    "DEFAULT_BILLING": {
        "free_minutes": 15,
        "billing_unit_minutes": 15,
        "first_hour_price": "5.00",
        "subsequent_price": "2.00",
        "daily_cap": "30.00",
    },
}

DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB for camera base64 uploads
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
