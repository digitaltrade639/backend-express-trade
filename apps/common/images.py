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


from django.core.exceptions import ValidationError  # noqa: E402
from django.utils.deconstruct import deconstructible  # noqa: E402


@deconstructible
class AspectRatioValidator:
    """A recommended image size: width:height ratio (within 1%) and at least min_width x min_height.

    The models use only its `help_text` (shown under the upload field in the admin): staff asked
    for a hint, not a check, so any image is accepted. Calling it still validates a file, should a
    field ever need the check again (add it to the field's validators)."""

    TOLERANCE = 0.01

    def __init__(self, ratio_w, ratio_h, min_width, min_height, examples=""):
        self.ratio_w, self.ratio_h = ratio_w, ratio_h
        self.min_width, self.min_height = min_width, min_height
        self.examples = examples

    def __eq__(self, other):
        return isinstance(other, AspectRatioValidator) and (
            (self.ratio_w, self.ratio_h, self.min_width, self.min_height, self.examples)
            == (other.ratio_w, other.ratio_h, other.min_width, other.min_height, other.examples))

    @property
    def help_text(self):
        return (f"Image ratio {self.ratio_w}:{self.ratio_h}, at least {self.min_width}×{self.min_height} px"
                + (f" (e.g. {self.examples})." if self.examples else "."))

    def __call__(self, file):
        if getattr(file, "_committed", False):
            return  # an image already saved: only new uploads are checked
        try:
            file.seek(0)
            width, height = Image.open(file).size
        except Exception:
            return  # not an image: the ImageField reports that itself
        finally:
            try:
                file.seek(0)
            except Exception:
                pass
        expected = self.ratio_w / self.ratio_h
        if abs(width / height - expected) / expected > self.TOLERANCE:
            raise ValidationError(
                f"This image is {width}×{height} px. It must have a {self.ratio_w}:{self.ratio_h} ratio"
                + (f", e.g. {self.examples}." if self.examples else "."), code="aspect_ratio")
        if width < self.min_width or height < self.min_height:
            raise ValidationError(
                f"This image is {width}×{height} px, too small. Use at least {self.min_width}×{self.min_height} px.",
                code="too_small")


# Recommended sizes, shown as help text in the admin (not enforced).
BANNER_RATIO = AspectRatioValidator(16, 9, 1280, 720, "2560×1440 or 1280×720")
MOBILE_BANNER_RATIO = AspectRatioValidator(9, 16, 720, 1280, "720×1280 or 1080×1920")
CATALOG_RATIO = AspectRatioValidator(5, 4, 720, 576, "720×576 or 1440×1152")
