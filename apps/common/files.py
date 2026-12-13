"""Private file storage and upload validation (resumes are never served publicly)."""
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage

DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}  # a scanned or photographed CV; never SVG (it can carry scripts)
RESUME_EXTENSIONS = DOCUMENT_EXTENSIONS | IMAGE_EXTENSIONS
RESUME_TYPES_TEXT = "PDF, DOC, DOCX or image (JPG, PNG, WEBP)"
# Leading bytes of each type: PDF, legacy .doc (OLE2), .docx (zip), JPEG, PNG. WebP is checked separately.
_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    ".docx": (b"PK\x03\x04",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


def _signature_matches(ext, head):
    if ext == ".webp":  # RIFF container whose form type is WEBP
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return any(head.startswith(sig) for sig in _SIGNATURES[ext])


MAX_RESUME_IMAGE_PIXELS = 25_000_000  # about 5000 x 5000; decoding needs ~3 bytes per pixel in memory


def _validate_real_image(file):
    """The bytes must really decode as an image of a sane size: not a disguised file, not a truncated
    or corrupt image, and not a tiny file that expands to gigabytes of pixels."""
    from PIL import Image

    too_large = ValidationError("The image dimensions are too large.")
    try:
        image = Image.open(file)  # reads the header only
        if image.width * image.height > MAX_RESUME_IMAGE_PIXELS:
            raise too_large
        image.load()  # decodes every pixel: a truncated or corrupt file fails here
    except ValidationError:
        raise
    except Image.DecompressionBombError:
        raise too_large from None
    except Exception:  # not an image, truncated, corrupt
        raise ValidationError("The image could not be read. Upload a valid JPG, PNG or WEBP file.") from None
    finally:
        file.seek(0)


def private_storage():
    """Callable storage so the location follows settings (and tests can override it)."""
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


def resume_upload_to(instance, filename):
    """Random name, keeps only the (validated) extension; the client filename is dropped."""
    return f"resumes/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


def validate_resume(file):
    ext = Path(file.name).suffix.lower()
    if ext not in RESUME_EXTENSIONS:
        raise ValidationError(f"Resume must be a {RESUME_TYPES_TEXT} file.")
    if file.size > settings.RESUME_MAX_BYTES:
        mb = settings.RESUME_MAX_BYTES // (1024 * 1024)
        raise ValidationError(f"Resume must be {mb} MB or smaller.")
    head = file.read(12)
    file.seek(0)
    if not _signature_matches(ext, head):
        raise ValidationError("File content does not match its extension.")
    if ext in IMAGE_EXTENSIONS:
        _validate_real_image(file)


def validate_pdf(file):
    if not file.name.lower().endswith(".pdf"):
        raise ValidationError("Only PDF documents are allowed.")
    head = file.read(5)
    file.seek(0)
    if head != b"%PDF-":
        raise ValidationError("File content is not a valid PDF.")


def validate_image(file):
    """A JPG, PNG or WEBP whose content really is that image (never SVG: it can carry scripts)."""
    ext = Path(file.name).suffix.lower()
    if ext not in IMAGE_EXTENSIONS:
        raise ValidationError("Only JPG, PNG or WEBP images are allowed.")
    head = file.read(16)
    file.seek(0)
    if not _signature_matches(ext, head):
        raise ValidationError("File content does not match its extension.")
    _validate_real_image(file)
