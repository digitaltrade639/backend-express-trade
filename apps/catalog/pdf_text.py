"""Read the text out of product PDFs so the product search can match their content."""
import logging
import re
import time
from io import BytesIO

from django.core.files.storage import default_storage
from django.utils import timezone
from django.utils.html import escape
from pypdf import PdfReader

from apps.common.images import optimise_image

logger = logging.getLogger(__name__)

MAX_PAGES = 200
MAX_CHARS = 1_000_000
MAX_IMAGES = 60  # per PDF
MIN_IMAGE_SIDE = 40  # skip tiny decorations / bullets
MAX_IMAGE_PIXELS = 25_000_000  # skip huge scans: decoding them can exhaust a small server's memory
IMAGE_TIME_BUDGET = 90  # seconds; the image pass stops here and keeps what it has so far
HTML_IMAGE_SIDE = 1400


def html_dir(document_id):
    return f"product_docs/html/{document_id}"


def clear_html_images(document_id):
    path = html_dir(document_id)
    try:
        _, files = default_storage.listdir(path)
    except (FileNotFoundError, OSError):
        return
    for name in files:
        default_storage.delete(f"{path}/{name}")


BULLET = re.compile(r"^(?:[\u2022\u25cf\u25aa\u25a0\u25ba\u2043\u00b7\u2713\u2714*\-\u2013]|\d{1,2}[.)])\s+(.+)$")
SPEC = re.compile(r"^[A-Za-z0-9][\w /().%&+-]{1,40}:\s*\S.{0,110}$")
MAX_POINTS = 300


HEADING_SIZE_RATIO = 1.15  # a line this much bigger than the body text is a heading
MAX_HEADING_CHARS = 100


# Lines that are never useful to search: contact details, addresses and boilerplate headings.
NOISE_PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                               # email address
    re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|in|net|org|co\.in)\b", re.I),  # website
    re.compile(r"\+?\d[\d\s()/-]{7,}\d"),                                  # phone-like number run
    re.compile(
        r"^(?:ph|phone|tel|telephone|mob|mobile|fax|e-?mail|website|web|toll[\s-]*free(?:\s*no\.?)?|"
        r"address|regd\.?\s*office|corporate\s*office|customer\s*care|helpline|cin|gst(?:in)?)\b",
        re.I,
    ),
]
GENERIC_HEADINGS = {
    "about", "about us", "about the company", "company profile", "contact", "contact us", "contents",
    "table of contents", "index", "introduction", "overview", "disclaimer", "note", "notes", "terms",
    "terms and conditions", "our products", "products", "catalogue", "catalog", "datasheet",
    "data sheet", "specifications", "technical data", "page", "thank you", "warranty",
}


def is_noise(line):
    """True for contact details and generic headings (About, Contact Us, ...) that should not be searchable."""
    if line.strip(" :.-").lower() in GENERIC_HEADINGS:
        return True
    return any(pattern.search(line) for pattern in NOISE_PATTERNS)


def _clean(line):
    return re.sub(r"\s+", " ", line.replace("\x00", "")).strip()


def _heading_lines(segments, body_size):
    """segments: [(text, font_size)]. Join consecutive big-font pieces into heading lines."""
    headings, current = [], []

    def flush():
        line = _clean(" ".join(current))
        if 3 <= len(line) <= MAX_HEADING_CHARS:
            headings.append(line)
        current.clear()

    for text, size in segments:
        big = body_size and size and size >= body_size * HEADING_SIZE_RATIO
        if not big:
            flush()
            continue
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                flush()
            if part.strip():
                current.append(part)
    flush()
    return headings


def _body_size(segments):
    """Most common font size, weighted by characters."""
    weights = {}
    for text, size in segments:
        if size:
            weights[round(size, 1)] = weights.get(round(size, 1), 0) + len(text.strip())
    return max(weights, key=weights.get) if weights else 0


def extract_key_points(text, headings=()):
    """Pick the short, searchable lines of a PDF: its title/headings, bullets, 'Label: value' spec lines.

    ``headings`` (title + larger-font lines found while reading the PDF) come first.
    """
    points, seen = [], set()
    for heading in headings:
        if not is_noise(heading) and heading.lower() not in seen:
            seen.add(heading.lower())
            points.append(heading)
    for line in text.replace("\x00", "").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not 3 <= len(line) <= 150 or is_noise(line):
            continue
        bullet = BULLET.match(line)
        if bullet:
            point = bullet.group(1).strip()
        elif SPEC.match(line):
            point = line
        elif line.isupper() and len(line) <= 60 and 1 <= len(line.split()) <= 8 and not line.endswith("."):
            point = line
        else:
            continue
        if not is_noise(point) and point.lower() not in seen:
            seen.add(point.lower())
            points.append(point)
        if len(points) >= MAX_POINTS:
            break
    return points


def _blocks(text, headings=()):
    """Yield ("h3"|"p", text): blank-line separated paragraphs, with heading lines split out."""
    for block in re.split(r"\n\s*\n", text.replace("\x00", "")):
        paragraph = []
        for line in block.splitlines():
            line = _clean(line)
            if line in headings:
                if paragraph:
                    yield "p", " ".join(paragraph)
                    paragraph = []
                yield "h3", line
            elif line:
                paragraph.append(line)
        if paragraph:
            yield "p", " ".join(paragraph)


def _as_png(pil):
    buf = BytesIO()
    pil.convert("RGBA" if pil.mode in ("RGBA", "LA", "P") else "RGB").save(buf, format="PNG", compress_level=1)
    buf.seek(0)
    return buf


def _save_page_images(page, document_id, page_no, counter, deadline=None):
    """Store the page's embedded images as WebP files; return their public URLs."""
    urls = []
    try:
        images = list(page.images)
    except Exception:
        logger.warning("Could not read images on page %s of document %s", page_no, document_id)
        return urls
    for n, img in enumerate(images, 1):
        if counter[0] >= MAX_IMAGES or (deadline and time.monotonic() > deadline):
            break
        try:
            pil = img.image
            if pil.width < MIN_IMAGE_SIDE or pil.height < MIN_IMAGE_SIDE:
                continue
            if pil.width * pil.height > MAX_IMAGE_PIXELS:
                continue
            if pil.format == "JPEG":  # decode a downscaled copy: far less memory and time
                pil.draft("RGB", (HTML_IMAGE_SIDE, HTML_IMAGE_SIDE))
            webp = optimise_image(_as_png(pil), max_side=HTML_IMAGE_SIDE)
            del pil
            name = default_storage.save(f"{html_dir(document_id)}/p{page_no}-{n}.webp", webp)
            urls.append(default_storage.url(name))
            counter[0] += 1
        except Exception:
            logger.warning("Skipped an unreadable image on page %s of document %s", page_no, document_id)
    return urls


def pdf_to_html(file, document_id, images=True, deadline=None):
    """Convert a PDF to simple, safe HTML: one <section> per page with paragraphs and its images.

    ``images=False`` skips the (slow, memory-hungry) image pass; ``deadline`` is a time.monotonic() value
    after which no more images are processed.

    Returns (html, plain_text, key_points). All text is escaped, so the HTML only contains tags built here.
    """
    reader = PdfReader(file)
    if reader.is_encrypted:
        reader.decrypt("")
    if images:
        clear_html_images(document_id)
    sections, texts, counter, headings = [], [], [0], []
    title = _clean(str(getattr(reader.metadata, "title", None) or ""))
    if len(title) >= 3:
        headings.append(title)
    for page_no, page in enumerate(reader.pages[:MAX_PAGES], 1):
        segments = []

        def visitor(text, cm, tm, font_dict, font_size, _segments=segments):
            if text:
                _segments.append((text, font_size))

        raw = page.extract_text(visitor_text=visitor) or ""
        texts.append(raw)
        page_headings = _heading_lines(segments, _body_size(segments))
        headings.extend(page_headings)
        heading_set = set(page_headings)
        body = [f"<{tag}>{escape(t)}</{tag}>" for tag, t in _blocks(raw, heading_set)]
        if images:
            body += [f'<img src="{escape(url)}" alt="Page {page_no} image" loading="lazy">'
                     for url in _save_page_images(page, document_id, page_no, counter, deadline)]
        if body:
            sections.append(f'<section class="pdf-page" data-page="{page_no}">{"".join(body)}</section>')
    text = re.sub(r"\s+", " ", "\n".join(texts).replace("\x00", "")).strip()[:MAX_CHARS]
    return "".join(sections), text, extract_key_points("\n".join(texts), headings)


def extract_pdf_text(file) -> str:
    """Return the whitespace-normalised text of a PDF (empty for scanned/image-only PDFs)."""
    reader = PdfReader(file)
    if reader.is_encrypted:
        reader.decrypt("")  # many "protected" PDFs only restrict printing/copying
    parts, size = [], 0
    for page in reader.pages[:MAX_PAGES]:
        text = page.extract_text() or ""
        parts.append(text)
        size += len(text)
        if size >= MAX_CHARS:
            break
    text = "\n".join(parts).replace("\x00", "")
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARS]


def index_document(document_id: int, force: bool = False) -> None:
    """Extract text, HTML and key points of one ProductDocument and store them. Never raises.

    Key points an admin has edited are kept unless ``force`` is set or the PDF file was replaced.
    """
    from .models import ProductDocument

    document = ProductDocument.objects.filter(pk=document_id).first()
    if document is None:
        return
    keep_points = (
        not force
        and document.text_status != ProductDocument.TextStatus.PENDING
        and bool(document.key_points)
    )
    status, text, html, points = ProductDocument.TextStatus.FAILED, "", "", []
    # Pass 1 (fast): text, key points and HTML without images. Search works as soon as this is saved,
    # even if the slower image pass below is cut short (small servers can be slow or restart mid-way).
    try:
        document.file.open("rb")
        try:
            html, text, points = pdf_to_html(document.file, document_id, images=False)
        finally:
            document.file.close()
        status = ProductDocument.TextStatus.DONE if (text or html) else ProductDocument.TextStatus.EMPTY
    except Exception:
        logger.exception("Could not extract text from ProductDocument %s", document_id)
    values = dict(
        extracted_text=text, html_content=html, text_status=status, text_extracted_at=timezone.now()
    )
    if not keep_points:
        values["key_points"] = "\n".join(points)
    # update() so we do not re-trigger the post_save signal.
    ProductDocument.objects.filter(pk=document_id).update(**values)
    if status == ProductDocument.TextStatus.FAILED:
        return

    # Pass 2 (slow): embedded images, within a time budget. Failure keeps the text-only HTML.
    try:
        document.file.open("rb")
        try:
            html_with_images, _, _ = pdf_to_html(
                document.file, document_id, images=True, deadline=time.monotonic() + IMAGE_TIME_BUDGET
            )
        finally:
            document.file.close()
        extra = {"text_status": ProductDocument.TextStatus.DONE} if html_with_images else {}
        ProductDocument.objects.filter(pk=document_id).update(html_content=html_with_images, **extra)
    except Exception:
        logger.exception("Image pass failed for ProductDocument %s", document_id)
