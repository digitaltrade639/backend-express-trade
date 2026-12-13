from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

# The admin URL is configurable so it is not the default /admin/ that scanners probe.
ADMIN_URL = env("ADMIN_URL", default="admin/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third party
    "rest_framework",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "tinymce",
    # local
    "apps.accounts",
    "apps.catalog",
    "apps.content",
    "apps.enquiries",
    "apps.careers",
    "apps.newsletter",
    "apps.visitors",
    "apps.common",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.http.ConditionalGetMiddleware",  # ETag / 304 for repeat GETs
    "apps.common.middleware.AdminLoginThrottleMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # project-wide overrides, e.g. the admin theme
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

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = env("MEDIA_ROOT", default=str(BASE_DIR / "media"))
# Production (Hostinger) serves /media/ from nginx. Environments without nginx (the Render staging
# site) set SERVE_MEDIA=true so Django serves product images itself. Private uploads (resumes) are
# never served either way.
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=False)

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    # Deny by default: no authentication on the API and admin-only permission. Public views opt in
    # via apps.common.api.PublicAPIMixin. (Staff use the Django admin, not the API.)
    "EXCEPTION_HANDLER": "apps.common.api.api_exception_handler",  # every error in the common format
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAdminUser"],
    # Only public *writes* are throttled. Reads are cheap and cacheable, and a server-rendered
    # frontend would share a single IP, so a per-IP read limit could take the site down.
    "DEFAULT_THROTTLE_RATES": {
        "forms": env("THROTTLE_FORMS", default="10/hour"),
        # Applications carry a file upload and send email, so they get a tighter limit per IP.
        "careers": env("THROTTLE_CAREERS", default="3/hour"),
        # A visitor waiting for a live Meet link polls every ~3 s (20/min per open tab).
        "meeting_status": env("THROTTLE_MEETING_STATUS", default="120/min"),
        # Meeting requests alert staff straight away, so each IP gets its own tighter limits:
        # a short burst limit (double clicks are fine, scripts are not) and an hourly one.
        "meetings_burst": env("THROTTLE_MEETINGS_BURST", default="2/min"),
        "meetings": env("THROTTLE_MEETINGS", default="6/hour"),
    },
    # Behind nginx every request comes from the proxy; set NUM_PROXIES=1 in production
    # so throttling uses the real client IP from X-Forwarded-For.
    "NUM_PROXIES": env.int("NUM_PROXIES", default=None),
}

# File-based so throttle counters are shared by all gunicorn workers (locmem would give each
# worker its own counter). The directory must be writable by the app user.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": env("CACHE_DIR", default=str(BASE_DIR / ".cache")),
    }
}
PUBLIC_CACHE_SECONDS = env.int("PUBLIC_CACHE_SECONDS", default=60)  # Cache-Control on public GETs

# Max retries for failed enquiry/application emails (see retry_failed_deliveries)
DELIVERY_MAX_ATTEMPTS = env.int("DELIVERY_MAX_ATTEMPTS", default=5)
RESUME_MAX_BYTES = 5 * 1024 * 1024

# Used to build WhatsApp links when a visitor gives a 10-digit local number
DEFAULT_COUNTRY_CODE = env("DEFAULT_COUNTRY_CODE", default="91")
MEETING_MAX_DAYS_AHEAD = 90

# Live Meet link (visitor's page polls GET /api/v1/meetings/<token>/status/)
MEETING_LIVE_WAIT_SECONDS = env.int("MEETING_LIVE_WAIT_SECONDS", default=300)   # then "we'll email you the link"
MEETING_LINK_TTL_SECONDS = env.int("MEETING_LINK_TTL_SECONDS", default=86400)   # link no longer shown after this
MEETING_POLL_SECONDS = env.int("MEETING_POLL_SECONDS", default=3)               # hint sent to the frontend
MEETING_DESK_POLL_SECONDS = env.int("MEETING_DESK_POLL_SECONDS", default=4)     # staff desk refresh interval
MEETING_NOTIFY_POLL_SECONDS = env.int("MEETING_NOTIFY_POLL_SECONDS", default=10)  # bell in the admin header
# A staff member's claim on a LIVE request lapses if no link was provided within this time, so the
# request is offered to everyone again. (Claims on scheduled requests never lapse.)
MEETING_CLAIM_SECONDS = env.int("MEETING_CLAIM_SECONDS", default=120)
# Repeat requests from one visitor (matched by email or phone, whatever their IP):
# - an open request of the same kind from the last N hours is not duplicated;
# - at most this many requests per contact in 24 hours.
MEETING_DUPLICATE_HOURS = env.int("MEETING_DUPLICATE_HOURS", default=24)
MEETING_MAX_PER_CONTACT_PER_DAY = env.int("MEETING_MAX_PER_CONTACT_PER_DAY", default=5)

# Bulk product import from a developer's computer (manage.py push_product_pdfs). Empty = the upload
# endpoint is closed. Use a long random value (32+ characters) and remove it again after the import.
IMPORT_TOKEN = env("IMPORT_TOKEN", default="")

ENABLE_API_DOCS = env.bool("ENABLE_API_DOCS", default=False)  # Swagger UI; off in production

SPECTACULAR_SETTINGS = {
    "TITLE": "Express Tradecom API",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",  # (the default hook)
        "apps.common.schema.hide_honeypot_fields",
        "apps.common.schema.document_responses",
    ],
}

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# Background tasks run in threads (see apps/common/background.py)
BACKGROUND_TASKS_SYNC = env.bool("BACKGROUND_TASKS_SYNC", default=False)
BACKGROUND_MAX_WORKERS = env.int("BACKGROUND_MAX_WORKERS", default=4)

# Email
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@example.com")
# Inboxes show this name instead of the bare address (a nameless sender looks like spam).
# Set EMAIL_FROM_NAME= (empty) to turn it off, or give DEFAULT_FROM_EMAIL as "Name <address>".
EMAIL_FROM_NAME = env("EMAIL_FROM_NAME", default="Express Tradecom")
if EMAIL_FROM_NAME and "<" not in DEFAULT_FROM_EMAIL:
    from email.utils import formataddr

    DEFAULT_FROM_EMAIL = formataddr((EMAIL_FROM_NAME, DEFAULT_FROM_EMAIL))

# Resumes and other private uploads: outside MEDIA_ROOT, never served by the web server.
PRIVATE_MEDIA_ROOT = env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media"))
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# SMTP (used with EMAIL_BACKEND=...smtp.EmailBackend in production)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=25)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
if EMAIL_HOST.endswith("gmail.com"):
    # Google shows app passwords as "abcd efgh ijkl mnop"; the spaces are not part of the password.
    EMAIL_HOST_PASSWORD = EMAIL_HOST_PASSWORD.replace(" ", "")
# Never wait forever on a mail server: a hung connection would block a background thread.
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=20)
# Error emails and Django system mail use the same sender as everything else.
SERVER_EMAIL = env("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)

# Newsletter
# Links in emails point at the Nuxt frontend (pages) and the API (one-click unsubscribe).
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000").rstrip("/")
API_BASE_URL = env("API_BASE_URL", default="http://localhost:8000").rstrip("/")
NEWSLETTER_BACKEND = "apps.newsletter.backends.SMTPBackend"
# Cap per run (cron every 10 min) so we stay under the SMTP provider's sending limits.
NEWSLETTER_MAX_PER_RUN = env.int("NEWSLETTER_MAX_PER_RUN", default=200)
# Daily cap for newsletter emails (0 = no cap). Gmail allows about 500/day, Google Workspace about
# 2000/day, and enquiry emails count towards the same quota, so leave headroom (e.g. 400 / 1500).
NEWSLETTER_MAX_PER_DAY = env.int("NEWSLETTER_MAX_PER_DAY", default=0)
NEWSLETTER_SEND_INTERVAL = env.float("NEWSLETTER_SEND_INTERVAL", default=0.3)  # seconds between emails

# Admin sessions: shorter than Django's 2-week default
SESSION_COOKIE_AGE = 60 * 60 * 12
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
ADMIN_LOGIN_MAX_ATTEMPTS = env.int("ADMIN_LOGIN_MAX_ATTEMPTS", default=10)  # per IP per 15 minutes

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {"django.security": {"level": "WARNING"}},
}

# Rich-text editor for staff (admin only). The toolbar is limited to formatting that survives
# our server-side sanitiser (apps/common/html.py); anything else would be silently stripped.
TINYMCE_DEFAULT_CONFIG = {
    "license_key": "gpl",  # TinyMCE 7 is GPL-2.0-or-later; see docs/development/00-overview.md
    "promotion": False,
    "branding": False,  # hides the "Build with TinyMCE" label (GPL licence has no branding clause)
    "menubar": False,
    "height": 360,
    "width": "100%",
    "plugins": "lists link table autoresize",
    "toolbar": "undo redo | blocks | bold italic underline strikethrough | bullist numlist "
               "| blockquote link table | removeformat",
    "block_formats": "Paragraph=p; Heading 2=h2; Heading 3=h3; Heading 4=h4",
    # Emit semantic tags, not inline styles (inline styles would be stripped on save).
    "formats": {"underline": {"inline": "u"}, "strikethrough": {"inline": "s"}},
    "entity_encoding": "raw",
    "relative_urls": False,
    "convert_urls": False,
    "link_default_target": "",
    "target_list": False,
    "link_assume_external_targets": "https",
    "paste_data_images": False,
    "browser_spellcheck": True,
}
