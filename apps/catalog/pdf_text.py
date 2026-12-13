"""Read the text out of product PDFs (text layer, plus OCR for image-only pages) so the product search can match their content."""
import logging
import os
import re
import shutil
import subprocess
import tempfile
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
IMAGE_TIME_BUDGET = 150  # seconds; the image + OCR pass stops here and keeps what it has so far
HTML_IMAGE_SIDE = 1400
OCR_DPI = 150
OCR_MAX_PAGES = 40
OCR_MIN_TEXT = 40  # a page with fewer real characters than this is treated as an image and read with OCR
OCR_TIMEOUT = 60  # seconds per page, per tool
OCR_LANG = os.environ.get("OCR_LANG", "eng")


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


BULLET = re.compile(r"^(?:[\u2022\u25cf\u25aa\u25a0\u25ba\u2043\u00b7\u2713\u2714*+\-\u2013]|\d{1,2}[.)])\s+(.+)$")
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
        r"address|reg(?:d|istered)\.?\s*office|corporate\s*office|customer\s*care|helpline|cin|gst(?:in)?)\b",
        re.I,
    ),
    re.compile(r"\b\d{6}\b"),                                               # postal (PIN) code
    re.compile(
        r"\b(?:showrooms?|sales\s*offices?|service\s*(?:centres?|centers?)|branch(?:es)?\s*offices?|"
        r"dealers?|distributors?|locations?|our\s*offices?|find\s*us|store\s*locator)\b", re.I),
    re.compile(r"\b(?:floor|building|road|nagar|marg|street|plot\s*no|sector)\b.*\d", re.I),  # street address
]
CITIES = {
    "ahmedabad", "bengaluru", "bangalore", "bhopal", "bhubaneswar", "chandigarh", "chennai", "coimbatore",
    "cuttack", "dehradun", "delhi", "new delhi", "ernakulam", "kochi", "cochin", "faridabad", "ghaziabad",
    "goa", "gurgaon", "gurugram", "guwahati", "hyderabad", "indore", "jaipur", "jalandhar", "kanpur",
    "kolkata", "calcutta", "lucknow", "ludhiana", "madurai", "mangalore", "mumbai", "nagpur", "nashik",
    "noida", "patna", "pune", "raipur", "ranchi", "surat", "thane", "thiruvananthapuram", "trivandrum",
    "vadodara", "varanasi", "vijayawada", "visakhapatnam", "vizag", "bhilai", "siliguri", "agra",
    "amritsar", "jammu", "srinagar", "shimla", "mysore", "mysuru", "hubli", "kozhikode", "thrissur",
}
GENERIC_HEADINGS = {
    "about", "about us", "about the company", "company profile", "contact", "contact us", "contents",
    "table of contents", "index", "introduction", "overview", "disclaimer", "note", "notes", "terms",
    "terms and conditions", "our products", "products", "catalogue", "catalog", "datasheet",
    "data sheet", "specifications", "technical data", "page", "thank you", "warranty",
}


def is_noise(line):
    """True for contact details and generic headings (About, Contact Us, ...) that should not be searchable."""
    if line.strip(" :.-").lower() in GENERIC_HEADINGS | CITIES:
        return True
    return any(pattern.search(line) for pattern in NOISE_PATTERNS)


JUNK_TITLES = re.compile(r"^(?:untitled|document\d*|microsoft word.*|new document|slide \d+|\S+\.(?:pdf|docx?|indd|cdr|psd|ai))$", re.I)
CONTACT_KEYWORD = re.compile(r"\b(?:tel|ph|phone|mob|mobile|fax|toll|helpline|customer care)\b", re.I)


def is_junk_title(title):
    """Metadata titles left by design tools ("untitled", "Document1", a file name) are not real titles."""
    return bool(JUNK_TITLES.match(title.strip()))


def is_contact_line(line):
    """Contact details / address lines to leave out of the HTML (digit runs alone may be spec tables)."""
    if NOISE_PATTERNS[0].search(line) or NOISE_PATTERNS[1].search(line) or NOISE_PATTERNS[3].search(line):
        return True
    return bool(NOISE_PATTERNS[2].search(line) and CONTACT_KEYWORD.search(line))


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
            if line and is_contact_line(line):
                continue
            if line in headings:
                if paragraph:
                    yield "p", " ".join(paragraph)
                    paragraph = []
                yield "h3", line
            elif line:
                paragraph.append(line)
        if paragraph:
            yield "p", " ".join(paragraph)


def ocr_available():
    return bool(shutil.which("pdftoppm") and shutil.which("tesseract"))


def _ocr_lines(text):
    """Drop OCR garbage (stray symbols from photos/textures); keep lines that look like words."""
    out = []
    for line in text.splitlines():
        line = _clean(line)
        letters = sum(c.isalpha() for c in line)
        if len(line) >= 3 and letters >= 3 and letters / len(line) >= 0.6:
            out.append(line)
    return "\n".join(out)


def _ocr_page(pdf_path, page_no):
    """OCR one PDF page (pdftoppm + tesseract). Returns "" when the tools are missing or fail."""
    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, "page")
        try:
            subprocess.run(
                ["pdftoppm", "-r", str(OCR_DPI), "-png", "-gray", "-f", str(page_no), "-l", str(page_no),
                 "-singlefile", pdf_path, base],
                check=True, capture_output=True, timeout=OCR_TIMEOUT)
            result = subprocess.run(
                ["tesseract", base + ".png", "stdout", "-l", OCR_LANG, "--psm", "3"],
                check=True, capture_output=True, timeout=OCR_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            logger.warning("OCR failed on page %s", page_no)
            return ""
    return _ocr_lines(result.stdout.decode("utf-8", "replace"))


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


def pdf_to_html(file, document_id, images=True, deadline=None, ocr=False):
    """Convert a PDF to simple, safe HTML: one <section> per page with paragraphs and its images.

    ``images=False`` skips the (slow, memory-hungry) image pass; ``deadline`` is a time.monotonic() value
    after which no more images or OCR are processed. ``ocr=True`` reads pages without a text layer
    (scans, brochures with outlined text) with tesseract, when it is installed.

    Returns (html, plain_text, key_points). All text is escaped, so the HTML only contains tags built here.
    """
    ocr = ocr and ocr_available()
    ocr_dir = tempfile.mkdtemp(prefix="pdfocr-") if ocr else None
    try:
        return _pdf_to_html(file, document_id, images, deadline, ocr_dir)
    finally:
        if ocr_dir:
            shutil.rmtree(ocr_dir, ignore_errors=True)


def _pdf_to_html(file, document_id, images, deadline, ocr_dir):
    reader = PdfReader(file)
    if reader.is_encrypted:
        reader.decrypt("")
    if images:
        clear_html_images(document_id)
    ocr_path, ocr_pages = None, 0
    sections, texts, counter, headings = [], [], [0], []
    title = _clean(str(getattr(reader.metadata, "title", None) or ""))
    if len(title) >= 3 and not is_junk_title(title):
        headings.append(title)
    for page_no, page in enumerate(reader.pages[:MAX_PAGES], 1):
        segments = []

        def visitor(text, cm, tm, font_dict, font_size, _segments=segments):
            if text:
                _segments.append((text, font_size))

        raw = page.extract_text(visitor_text=visitor) or ""
        page_headings = _heading_lines(segments, _body_size(segments))
        heading_set = set(page_headings)
        blocks = list(_blocks(raw, heading_set))
        if ocr_dir and ocr_pages < OCR_MAX_PAGES and not (deadline and time.monotonic() > deadline) \
                and sum(len(t) for _, t in blocks) < OCR_MIN_TEXT:
            if ocr_path is None:
                ocr_path = os.path.join(ocr_dir, "doc.pdf")
                if isinstance(file, (str, os.PathLike)):
                    shutil.copyfile(file, ocr_path)
                else:
                    file.seek(0)
                    with open(ocr_path, "wb") as out:
                        out.write(file.read())
            ocr_pages += 1
            ocr_text = _ocr_page(ocr_path, page_no)
            raw = f"{raw}\n\n{ocr_text}" if raw.strip() and ocr_text else (ocr_text or raw)
            blocks = list(_blocks(raw, heading_set))
        texts.append(raw)
        headings.extend(page_headings)
        body = [f"<{tag}>{escape(t)}</{tag}>" for tag, t in blocks]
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


def with_title(title, points):
    """Put the document's own title first in the key points (once)."""
    title = _clean(title or "")
    if not title or is_junk_title(title) or is_noise(title):
        return list(points)
    return [title] + [p for p in points if p.lower() != title.lower()]


def html_with_title(title, html):
    """Put the document title at the top of the PDF-as-HTML as an <h1> (only when there is content)."""
    title = _clean(title or "")
    return f"<h1>{escape(title)}</h1>{html}" if title and html else html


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
        extracted_text=text, html_content=html_with_title(document.title, html), text_status=status, text_extracted_at=timezone.now()
    )
    if not keep_points:
        values["key_points"] = "\n".join(with_title(document.title, points))
    # update() so we do not re-trigger the post_save signal.
    ProductDocument.objects.filter(pk=document_id).update(**values)
    if status == ProductDocument.TextStatus.FAILED:
        return

    # Pass 2 (slow): embedded images, within a time budget. Failure keeps the text-only HTML.
    try:
        document.file.open("rb")
        try:
            html_with_images, ocr_text, ocr_points = pdf_to_html(
                document.file, document_id, images=True, ocr=True,
                deadline=time.monotonic() + IMAGE_TIME_BUDGET,
            )
        finally:
            document.file.close()
        extra = {"text_status": ProductDocument.TextStatus.DONE} if html_with_images else {}
        if ocr_text and len(ocr_text) > len(text):  # OCR found text the text layer did not have
            extra["extracted_text"] = ocr_text
            if not keep_points:
                extra["key_points"] = "\n".join(with_title(document.title, ocr_points))
        ProductDocument.objects.filter(pk=document_id).update(
            html_content=html_with_title(document.title, html_with_images), **extra)
    except Exception:
        logger.exception("Image pass failed for ProductDocument %s", document_id)


def copy_index(source_id: int, target_id: int) -> None:
    """Give a document the results already extracted from another document of the same PDF file.

    Several products can share one catalogue: it is read once and copied, instead of running the
    slow extraction (images, OCR) again for each product. Images are copied into the target's own
    folder so deleting either document never breaks the other's HTML.
    """
    from .models import ProductDocument

    source = ProductDocument.objects.filter(pk=source_id).first()
    target = ProductDocument.objects.filter(pk=target_id).first()
    if source is None or target is None:
        return
    clear_html_images(target_id)
    try:
        _, names = default_storage.listdir(html_dir(source_id))
    except (FileNotFoundError, OSError):
        names = []
    for name in names:
        with default_storage.open(f"{html_dir(source_id)}/{name}", "rb") as fh:
            default_storage.save(f"{html_dir(target_id)}/{name}", fh)

    html = source.html_content
    prefix = html_with_title(source.title, "x")[:-1]  # "<h1>Source title</h1>" (or "" when it has none)
    if prefix and html.startswith(prefix):
        html = html[len(prefix):]
    html = html.replace(f"{html_dir(source_id)}/", f"{html_dir(target_id)}/")
    points = [p for p in source.key_points.splitlines() if p.strip()]
    if points and with_title(source.title, []) == points[:1]:
        points = points[1:]
    ProductDocument.objects.filter(pk=target_id).update(
        extracted_text=source.extracted_text,
        html_content=html_with_title(target.title, html),
        key_points="\n".join(with_title(target.title, points)),
        text_status=source.text_status,
        text_extracted_at=timezone.now(),
    )
