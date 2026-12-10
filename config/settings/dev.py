from .base import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
ENABLE_API_DOCS = True

# Rate limits are relaxed for local testing so you can submit forms repeatedly. Production
# (config.settings.prod) keeps the strict defaults from base.py: 10 form submissions per hour per
# IP and 10 admin login attempts per 15 minutes. Set THROTTLE_FORMS / ADMIN_LOGIN_MAX_ATTEMPTS in
# .env to try other values (for example THROTTLE_FORMS=3/hour to see the limit in action).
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

# Local frontends can run on any port (3000, 3001, 5173, ...) and be opened as localhost or 127.0.0.1.
# Without this, the browser blocks the request before it ever reaches the server. Production uses
# only the explicit CORS_ALLOWED_ORIGINS list from the environment.
CORS_ALLOWED_ORIGIN_REGEXES = [r"^http://(localhost|127\.0\.0\.1)(:\d{2,5})?$"]
