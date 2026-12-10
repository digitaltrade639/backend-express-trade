"""{% vstatic "path" %}: the static URL plus ?v=<fingerprint of the file's content>.

The URL changes whenever the file changes, so browsers fetch a new script or stylesheet straight
away instead of running a cached old copy (an old script on a new page can break it: e.g. the
meeting desk section stuck on "Loading..."). Works the same in development and production and
needs no change to how static files are stored or collected.
"""
import hashlib
import os
from functools import lru_cache

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@lru_cache(maxsize=256)
def _fingerprint(file_path, mtime_ns, size):
    """Cached per (file, modification time, size): a changed file gets a new fingerprint."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()[:10]


def _find(path):
    found = finders.find(path)
    if found:
        return found
    collected = os.path.join(settings.STATIC_ROOT or "", path)
    return collected if os.path.isfile(collected) else None


@register.simple_tag
def vstatic(path):
    url = static(path)
    file_path = _find(path)
    if not file_path:
        return url  # unknown file: the plain URL, exactly like {% static %}
    stat = os.stat(file_path)
    return f"{url}?v={_fingerprint(file_path, stat.st_mtime_ns, stat.st_size)}"
