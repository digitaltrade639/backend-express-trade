"""Image helpers: validate, downscale and convert uploads to WebP."""
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

MAX_SIDE = 1600


def optimise_image(uploaded, max_side=MAX_SIDE):
    """Return a ContentFile (WebP, longest side <= max_side). Raises ValueError if not an image."""
    try:
        img = Image.open(uploaded)
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
    img.thumbnail((max_side, max_side))
    buf = BytesIO()
    img.save(buf, format="WEBP", quality=82, method=6)
    name = Path(getattr(uploaded, "name", "image")).stem + ".webp"
    return ContentFile(buf.getvalue(), name=name)
