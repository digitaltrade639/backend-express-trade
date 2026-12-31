import os

from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.common.files import validate_pdf
from apps.common.html import clean_html
from apps.common.images import BANNER_RATIO, CATALOG_RATIO, optimise_image
from apps.common.models import TimeStampedModel
from apps.common.validators import validate_youtube_url

THUMBNAIL_SIDE = 480  # listing cards; full images are served by the detail endpoint


def _unique_slug(instance, source, field="slug"):
    base = slugify(source)[:200] or "item"
    slug, n = base, 2
    qs = type(instance).objects.exclude(pk=instance.pk)
    while qs.filter(**{field: slug}).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


# Limits for staff and the imports. The columns stay wider (150-300) so rows saved before these
# limits still load; they must be shortened the next time they are edited.
NAME_MAX = 50  # category, subcategory and brand names
PRODUCT_NAME_MAX = 50
SHORT_DESCRIPTION_MAX = 150


class Category(TimeStampedModel):
    """Two levels: category (parent=None) and subcategory."""

    name = models.CharField(max_length=150, validators=[MaxLengthValidator(NAME_MAX)],
                            help_text=f"At most {NAME_MAX} characters, e.g. Ceiling Fans.")
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    image = models.ImageField(upload_to="categories/", blank=True, help_text=CATALOG_RATIO.help_text)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    seo_title = models.CharField(max_length=70, blank=True)
    seo_description = models.CharField(max_length=160, blank=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "name"], name="uniq_category_name_per_parent", nulls_distinct=False
            )
        ]

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name

    def clean(self):
        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError({"parent": "A category cannot be its own parent."})
            if self.parent.parent_id:
                raise ValidationError({"parent": "Only two levels are supported (category > subcategory)."})
            if self.pk and self.children.exists():
                raise ValidationError({"parent": "This category has subcategories; it cannot become one."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(self, self.name)
        self.description = clean_html(self.description)
        super().save(*args, **kwargs)


class CategoryImage(models.Model):
    """Banner images for a category's page: any number for the header and for the footer."""

    class Placement(models.TextChoices):
        HEADER = "header", "Header"
        FOOTER = "footer", "Footer"

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="images")
    placement = models.CharField(max_length=10, choices=Placement.choices, default=Placement.HEADER)
    image = models.ImageField(upload_to="categories/banners/", help_text=BANNER_RATIO.help_text)
    alt = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0, help_text="Lower numbers show first")

    class Meta:
        ordering = ["placement", "order", "id"]

    def __str__(self):
        return f"{self.category.name} {self.placement} image {self.pk or 'new'}"

    def save(self, *args, **kwargs):
        if self.image and not self.image._committed:
            self.image = optimise_image(self.image, max_side=2560)  # keeps a 2560×1440 banner sharp
        if not self.alt and self.category_id:
            self.alt = self.category.name
        super().save(*args, **kwargs)


class Brand(TimeStampedModel):
    name = models.CharField(max_length=150, unique=True, validators=[MaxLengthValidator(NAME_MAX)],
                            help_text=f"At most {NAME_MAX} characters, e.g. Usha.")
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    logo = models.ImageField(upload_to="brands/", blank=True)
    image = models.ImageField(upload_to="brands/", blank=True, help_text=CATALOG_RATIO.help_text)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(self, self.name)
        if self.image and not self.image._committed:
            self.image = optimise_image(self.image)
        self.description = clean_html(self.description)
        super().save(*args, **kwargs)



def live_product_q(prefix=""):
    """Products the public can see: published, in an active category, and not past their expiry
    date. `prefix` reaches them through a relation, e.g. "products__" from Brand. Built per call,
    so "today" is always the current date in India (settings.TIME_ZONE)."""
    today = timezone.localdate()
    return (Q(**{f"{prefix}is_active": True, f"{prefix}category__is_active": True})
            & (Q(**{f"{prefix}expiry_date__isnull": True}) | Q(**{f"{prefix}expiry_date__gte": today})))


class ProductQuerySet(models.QuerySet):
    def live(self):
        return self.filter(live_product_q())


class Product(TimeStampedModel):
    class Vertical(models.TextChoices):
        MAIN = "main", "Express Tradecom"
        AMBIANCE = "ambiance", "Ambiance"

    name = models.CharField(
        max_length=200, validators=[MaxLengthValidator(PRODUCT_NAME_MAX)],
        help_text=f"At most {PRODUCT_NAME_MAX} characters, e.g. Usha Fontana Ceiling Fan.")
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    brand = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", limit_choices_to={"parent__isnull": True})
    sub_category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.PROTECT, related_name="sub_products",
        limit_choices_to={"parent__isnull": False})
    is_ambiance = models.BooleanField(
        default=False, help_text="Tick for products of the Ambiance vertical (shown on the Ambiance page)")
    short_description = models.CharField(
        max_length=300, blank=True, validators=[MaxLengthValidator(SHORT_DESCRIPTION_MAX)],
        help_text=f"At most {SHORT_DESCRIPTION_MAX} characters: one line shown on product cards.")
    youtube_url = models.URLField(
        "YouTube link", max_length=300, blank=True, validators=[validate_youtube_url],
        help_text="Optional product video, e.g. https://www.youtube.com/watch?v=... or https://youtu.be/...")
    description = models.TextField(blank=True, help_text="Product overview (HTML allowed).")
    key_features = models.JSONField(default=list, blank=True, help_text="List of short feature strings.")
    is_featured = models.BooleanField(default=False)
    featured_order = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Position among featured products (1 first). Only used when Featured is ticked; "
                  "featured products without a number come after the numbered ones.")
    is_active = models.BooleanField(default=True)
    expiry_date = models.DateField(
        null=True, blank=True,
        help_text="Optional. The product shows on the website up to and including this date, then "
                  "disappears from the listing by itself. Leave empty to show it always.")
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    seo_title = models.CharField(max_length=70, blank=True)
    seo_description = models.CharField(max_length=160, blank=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        # Featured first, in their set order (unnumbered ones last); then everything else A to Z.
        ordering = ["-is_featured", models.F("featured_order").asc(nulls_last=True), "name"]
        indexes = [
            models.Index(fields=["is_active", "is_ambiance", "category"]),
            models.Index(fields=["brand"]),
        ]

    def __str__(self):
        return self.name

    @property
    def is_expired(self):
        return bool(self.expiry_date and self.expiry_date < timezone.localdate())

    @property
    def vertical(self):
        """"ambiance" or "main": the older two-value form of `is_ambiance`, still returned by the API."""
        return self.Vertical.AMBIANCE if self.is_ambiance else self.Vertical.MAIN

    def clean(self):
        if self.category_id and self.category.parent_id:
            raise ValidationError({"category": "Choose a top-level category; use sub_category for the subcategory."})
        if self.sub_category_id:
            if not self.category_id or self.sub_category.parent_id != self.category_id:
                raise ValidationError({"sub_category": "Must be a subcategory of the chosen category."})
        elif self.category_id and self.category.children.exists():
            raise ValidationError({"sub_category": "Choose a subcategory of this category."})
        if not isinstance(self.key_features, list) or not all(
            isinstance(x, str) for x in self.key_features
        ):
            raise ValidationError({"key_features": "Must be a list of strings."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(self, self.name)
        if self.is_active and not self.published_at:
            self.published_at = timezone.now()
        if not self.is_featured:
            self.featured_order = None  # the order only applies to featured products
        self.description = clean_html(self.description)
        super().save(*args, **kwargs)


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/", help_text=CATALOG_RATIO.help_text)
    thumbnail = models.ImageField(upload_to="products/thumbs/", blank=True, editable=False)
    alt = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_primary", "order", "id"]

    def __str__(self):
        return f"{self.product.name} image {self.pk or 'new'}"

    def save(self, *args, **kwargs):
        # Optimise only freshly uploaded files (not already-saved ones).
        if self.image and not self.image._committed:
            source = self.image
            self.image = optimise_image(source)
            self.thumbnail = optimise_image(source, max_side=THUMBNAIL_SIDE)
        if not self.alt and self.product_id:
            self.alt = self.product.name
        super().save(*args, **kwargs)


class ProductSpec(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="specs")
    group = models.CharField(max_length=100, blank=True, help_text="e.g. Electrical, Physical")
    key = models.CharField(max_length=100)
    value = models.CharField(max_length=300)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.key}: {self.value}"


class ProductVariant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField(max_length=150)
    sku = models.CharField(max_length=60, blank=True)
    attributes = models.JSONField(default=dict, blank=True, help_text="e.g. {\"wattage\": \"12W\"}")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.product.name} - {self.name}"


def detect_orientation(file):
    """"horizontal" or "vertical" from the PDF's first page (its rotation taken into account);
    "" when the file cannot be read."""
    from pypdf import PdfReader

    try:
        file.seek(0)
        page = PdfReader(file).pages[0]
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        if (page.rotation or 0) % 180:
            width, height = height, width
        return ProductDocument.Orientation.HORIZONTAL if width > height else ProductDocument.Orientation.VERTICAL
    except Exception:
        return ""
    finally:
        try:
            file.seek(0)
        except Exception:
            pass


class ProductDocument(models.Model):
    class Type(models.TextChoices):
        DATASHEET = "datasheet", "Datasheet"
        CATALOGUE = "catalogue", "Catalogue"
        OTHER = "other", "Other"

    class Orientation(models.TextChoices):
        HORIZONTAL = "horizontal", "Horizontal (landscape)"
        VERTICAL = "vertical", "Vertical (portrait)"

    class TextStatus(models.TextChoices):
        PENDING = "pending", "Extracting…"
        DONE = "done", "Done"
        EMPTY = "empty", "No text found (scanned PDF?)"
        FAILED = "failed", "Failed"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=150)
    file = models.FileField(upload_to="product_docs/", validators=[validate_pdf], help_text="PDF files only (.pdf).")
    doc_type = models.CharField(max_length=10, choices=Type.choices, default=Type.DATASHEET)
    orientation = models.CharField(
        max_length=10, choices=Orientation.choices, blank=True,
        help_text="Page layout of the PDF. Leave blank to detect it from the first page on upload.")
    # Text read from the PDF so product search can match its content (see pdf_text.py).
    extracted_text = models.TextField(blank=True, editable=False)
    key_points = models.TextField(
        blank=True,
        help_text="One per line. Picked from the PDF automatically (bullets, spec lines, headings); "
                  "edit freely. Product search matches these, not the whole PDF text.",
    )
    html_content = models.TextField(blank=True, editable=False)  # the PDF as HTML, images included
    text_status = models.CharField(
        max_length=10, choices=TextStatus.choices, default=TextStatus.PENDING, editable=False
    )
    text_extracted_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.title and self.file:  # title is not asked for in the admin: use the file name
            self.title = os.path.splitext(os.path.basename(self.file.name))[0].replace("_", " ")[:150]
        if self.file and not self.file._committed and not self.orientation:
            self.orientation = detect_orientation(self.file)
        if self.file and not self.file._committed:  # new or replaced upload: text must be re-read
            self.text_status = self.TextStatus.PENDING
            self.extracted_text = self.html_content = ""
            from .pdf_text import (
                with_title,  # the title shows at once; the rest follows when extraction ends
            )
            self.key_points = "\n".join(with_title(self.title, []))
        super().save(*args, **kwargs)
