from .base import *  # noqa: F401,F403

DEBUG = False
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True

# Relaxed rate limits, the same as dev.py. Each one can still be tightened from .env, e.g.
# THROTTLE_FORMS=10/hour, THROTTLE_MEETINGS_BURST=2/min, ADMIN_LOGIN_MAX_ATTEMPTS=10.
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "forms": env("THROTTLE_FORMS", default="10000/hour"),  # noqa: F405
        "meeting_status": env("THROTTLE_MEETING_STATUS", default="100000/hour"),  # noqa: F405
        "careers": env("THROTTLE_CAREERS", default="10000/hour"),  # noqa: F405
        "meetings_burst": env("THROTTLE_MEETINGS_BURST", default="10000/min"),  # noqa: F405
        "meetings": env("THROTTLE_MEETINGS", default="10000/hour"),  # noqa: F405
    },
}
ADMIN_LOGIN_MAX_ATTEMPTS = env.int("ADMIN_LOGIN_MAX_ATTEMPTS", default=1000)  # noqa: F405

# HSTS preload is deliberately not enabled: it is effectively irreversible for the domain.
# Enable it only once the client has confirmed HTTPS-everywhere for all subdomains.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
