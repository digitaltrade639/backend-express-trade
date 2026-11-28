import time

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.urls import reverse

WINDOW_SECONDS = 15 * 60


def client_ip(request):
    """Real client IP. Behind nginx set NUM_PROXIES=1 so X-Forwarded-For (added by nginx) is
    used; otherwise a client could not be told apart from the proxy. Mirrors DRF's logic."""
    proxies = settings.REST_FRAMEWORK.get("NUM_PROXIES")
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if proxies is None or proxies == 0 or not forwarded:
        return request.META.get("REMOTE_ADDR", "")
    addrs = [a.strip() for a in forwarded.split(",")]
    return addrs[-min(proxies, len(addrs))]


class AdminLoginThrottleMiddleware:
    """Slow down password guessing on the admin login: at most ADMIN_LOGIN_MAX_ATTEMPTS POSTs
    per IP per 15 minutes (shared across workers through the file cache)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path == reverse("admin:login"):
            key = f"admin-login:{client_ip(request)}"
            now = time.time()
            count, started = cache.get(key, (0, now))
            if now - started > WINDOW_SECONDS:  # fixed window: start over after 15 minutes
                count, started = 0, now
            if count >= settings.ADMIN_LOGIN_MAX_ATTEMPTS:
                response = HttpResponse("Too many login attempts. Try again in a few minutes.", status=429)
                response["Retry-After"] = str(int(WINDOW_SECONDS - (now - started)))
                return response
            cache.set(key, (count + 1, started), WINDOW_SECONDS)
        return self.get_response(request)
