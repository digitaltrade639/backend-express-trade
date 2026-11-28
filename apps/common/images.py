"""Image helpers: validate, downscale and convert uploads to WebP."""
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

MAX_SIDE = 1600
MAX_PIXELS = 40_000_000  # ~8000x5000; larger images could exhaust memory when decoded


def optimise_image(uploaded, max_side=MAX_SIDE):
    """Return a ContentFile (WebP, longest side <= max_side). Raises ValueError if not an image."""
    try:
        if hasattr(uploaded, "seek"):
            uploaded.seek(0)
        img = Image.open(uploaded)  # reads only the header
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("Image dimensions are too large.")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
    img.thumbnail((max_side, max_side))
    buf = BytesIO()
    img.save(buf, format="WEBP", quality=82, method=6)
    name = Path(getattr(uploaded, "name", "image")).stem + ".webp"
    return ContentFile(buf.getvalue(), name=name)
