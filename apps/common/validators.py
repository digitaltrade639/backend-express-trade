"""Validators for staff-entered links. Links end up in href attributes on the public site, so
`javascript:` URLs and protocol-relative `//host` URLs (off-site, scheme-less) must never pass."""
import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

_http_url = URLValidator(schemes=["http", "https"])
_RELATIVE = re.compile(r"^/(?!/)[^\s\\]*$")  # one leading slash, no spaces, no backslashes


def validate_site_link(value):
    """A same-site path ("/products") or a full http(s) URL."""
    if not value or _RELATIVE.match(value):
        return
    validate_absolute_http_url(value)


_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}


def validate_youtube_url(value):
    """A full http(s) link to a YouTube video (youtube.com or youtu.be)."""
    if not value:
        return
    from urllib.parse import urlsplit

    validate_absolute_http_url(value)
    if (urlsplit(value).hostname or "").lower() not in _YOUTUBE_HOSTS:
        raise ValidationError("Enter a YouTube link, e.g. https://www.youtube.com/watch?v=... or https://youtu.be/...")


def validate_absolute_http_url(value):
    try:
        _http_url(value)
    except ValidationError:
        raise ValidationError(
            "Enter a path starting with a single / or a full http:// or https:// URL."
        ) from None
