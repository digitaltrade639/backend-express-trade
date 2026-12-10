from .base import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
MEDIA_ROOT = "/tmp/etpl-test-media"
BACKGROUND_TASKS_SYNC = True  # run background tasks inline in tests
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"forms": "1000/hour", "careers": "1000/hour", "meeting_status": "1000/hour", "meetings_burst": "1000/min", "meetings": "1000/hour"}}  # noqa: F405
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PRIVATE_MEDIA_ROOT = "/tmp/etpl-test-private"
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
NEWSLETTER_SEND_INTERVAL = 0

# Tests must not depend on a developer's local .env (or ever reach a real mail server).
ENABLE_API_DOCS = False
NEWSLETTER_MAX_PER_DAY = 0
NEWSLETTER_MAX_PER_RUN = 200
ADMIN_LOGIN_MAX_ATTEMPTS = 10
EMAIL_HOST = "localhost"
EMAIL_HOST_USER = EMAIL_HOST_PASSWORD = ""
DEFAULT_FROM_EMAIL = "noreply@example.com"
