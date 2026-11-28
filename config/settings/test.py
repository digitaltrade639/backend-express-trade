from .base import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
MEDIA_ROOT = "/tmp/etpl-test-media"
BACKGROUND_TASKS_SYNC = True  # run background tasks inline in tests
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"anon": "1000/min", "forms": "1000/hour"}}  # noqa: F405
PRIVATE_MEDIA_ROOT = "/tmp/etpl-test-private"
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
NEWSLETTER_SEND_INTERVAL = 0
