"""Private file storage and upload validation (resumes are never served publicly)."""
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage

RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}
# Leading bytes: PDF, legacy .doc (OLE2), .docx (zip)
_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    ".docx": (b"PK\x03\x04",),
}


def private_storage():
    """Callable storage so the location follows settings (and tests can override it)."""
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


def resume_upload_to(instance, filename):
    """Random name, keeps only the (validated) extension; the client filename is dropped."""
    return f"resumes/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


def validate_resume(file):
    ext = Path(file.name).suffix.lower()
    if ext not in RESUME_EXTENSIONS:
        raise ValidationError("Resume must be a PDF, DOC or DOCX file.")
    if file.size > settings.RESUME_MAX_BYTES:
        mb = settings.RESUME_MAX_BYTES // (1024 * 1024)
        raise ValidationError(f"Resume must be {mb} MB or smaller.")
    head = file.read(8)
    file.seek(0)
    if not any(head.startswith(sig) for sig in _SIGNATURES[ext]):
        raise ValidationError("File content does not match its extension.")


def validate_pdf(file):
    if not file.name.lower().endswith(".pdf"):
        raise ValidationError("Only PDF documents are allowed.")
    head = file.read(5)
    file.seek(0)
    if head != b"%PDF-":
        raise ValidationError("File content is not a valid PDF.")
