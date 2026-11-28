"""Allow-list HTML sanitiser for staff-editable rich text (product description, page body).

Staff are trusted, but the frontend renders this HTML, so a pasted <script> or onerror handler
would become stored XSS for every visitor. Sanitising on save removes that risk."""
import re
from html import unescape

import nh3

ALLOWED_TAGS = {
    "p", "br", "hr", "strong", "b", "em", "i", "u", "s", "sub", "sup", "span",
    "h2", "h3", "h4", "h5", "ul", "ol", "li", "blockquote",
    "a", "img", "table", "thead", "tbody", "tfoot", "tr", "th", "td",
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height", "title"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}


def clean_html(value):
    if not value:
        return value
    return nh3.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto", "tel"},
        link_rel="noopener noreferrer",
    )


_LINK = re.compile(r'<a\s[^>]*?href="([^"]*)"[^>]*>(.*?)</a>', re.I | re.S)


def _strip_tags(value):
    return unescape(nh3.clean(value, tags=set()))


def html_to_text(html):
    """Readable plain-text version of sanitised HTML (for the text/plain part of an email)."""

    def link(match):
        url, label = match.group(1), _strip_tags(match.group(2)).strip()
        return url if not label or label == url else f"{label} ({url})"

    text = _LINK.sub(link, html or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "- ", text, flags=re.I)
    text = re.sub(r"</(li|tr)>", "\n", text, flags=re.I)
    text = re.sub(r"</t[dh]>", " | ", text, flags=re.I)
    text = re.sub(r"</(p|h[1-6]|ul|ol|blockquote|table)>", "\n\n", text, flags=re.I)
    text = _strip_tags(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def looks_like_html(value):
    return bool(re.search(r"<[a-z][^>]*>", value or "", re.I))
