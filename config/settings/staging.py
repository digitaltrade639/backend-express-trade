"""Staging / testing environment on Render. Production runs on Hostinger (config.settings.prod).

Same hardening as production (HTTPS only, secure cookies, deny-by-default API) plus what Render
needs. Everything else comes from environment variables, see render.yaml and
docs/development/10-render-staging.md.
"""
from .prod import *  # noqa: F401,F403

# Render sets these on every web service.
_render_host = env("RENDER_EXTERNAL_HOSTNAME", default="")  # noqa: F405
_render_url = env("RENDER_EXTERNAL_URL", default="")  # noqa: F405
if _render_host:
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, _render_host]  # noqa: F405
    CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, f"https://{_render_host}"]  # noqa: F405
# Links in emails (newsletter unsubscribe, admin desk) point at this site unless overridden.
API_BASE_URL = env("API_BASE_URL", default=_render_url or API_BASE_URL).rstrip("/")  # noqa: F405

# Render's health check calls the service over plain HTTP inside its network: do not redirect it.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]

# *.onrender.com is a throwaway test host: a year-long HSTS pin would stick in testers' browsers.
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False

# No nginx here: Django serves uploaded product images (the disk is wiped on every deploy, which
# is fine for testing), and testers can use the Swagger UI.
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=True)  # noqa: F405
ENABLE_API_DOCS = env.bool("ENABLE_API_DOCS", default=True)  # noqa: F405
