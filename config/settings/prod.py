from .base import *  # noqa: F401,F403

DEBUG = False
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)  # noqa: F405
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True

# HSTS preload is deliberately not enabled: it is effectively irreversible for the domain.
# Enable it only once the client has confirmed HTTPS-everywhere for all subdomains.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
