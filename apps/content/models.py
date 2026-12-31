from django.core.validators import MaxLengthValidator, RegexValidator
from django.db import models

from apps.common.html import clean_html
from apps.common.images import BANNER_RATIO, MOBILE_BANNER_RATIO, optimise_image
from apps.common.models import TimeStampedModel
from apps.common.validators import validate_absolute_http_url, validate_site_link


class OptimisedImageMixin:
    """Convert freshly uploaded image fields to WebP before saving."""

    image_fields: tuple[tuple[str, int], ...] = ()

    def save(self, *args, **kwargs):
        for name, max_side in self.image_fields:
            f = getattr(self, name)
            if f and not f._committed:
                setattr(self, name, optimise_image(f, max_side=max_side))
        super().save(*args, **kwargs)


BANNER_TITLE_MAX = 50
BANNER_SUBTITLE_MAX = 150


class Banner(OptimisedImageMixin, TimeStampedModel):
    """Homepage hero carousel slide (PRD: about 4-5 images)."""

    # 2560 / 1920: keep a 2560×1440 desktop and a 1080×1920 mobile banner sharp
    image_fields = (("image_desktop", 2560), ("image_mobile", 1920))

    # The columns stay wider so banners saved before these limits still load; they must be
    # shortened the next time they are edited.
    title = models.CharField(max_length=120, validators=[MaxLengthValidator(BANNER_TITLE_MAX)],
                             help_text=f"At most {BANNER_TITLE_MAX} characters.")
    subtitle = models.CharField(max_length=250, blank=True, validators=[MaxLengthValidator(BANNER_SUBTITLE_MAX)],
                                help_text=f"At most {BANNER_SUBTITLE_MAX} characters.")
    image_desktop = models.ImageField(upload_to="banners/", help_text=BANNER_RATIO.help_text)
    image_mobile = models.ImageField(upload_to="banners/", blank=True, help_text=MOBILE_BANNER_RATIO.help_text)
    alt = models.CharField(max_length=200, blank=True)
    button_label = models.CharField(max_length=40, blank=True)
    link_url = models.CharField(
        max_length=300, blank=True, validators=[validate_site_link],
        help_text="A path like /products, or a full https:// URL",
    )
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    is_ambiance = models.BooleanField(default=False, help_text="Tick for banners of the Ambiance vertical")

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class Testimonial(TimeStampedModel):
    """Static content supplied by the client (PRD 3.8): loaded with the
    `import_testimonials` command, intentionally not editable in the admin."""

    author = models.CharField(max_length=120)
    company = models.CharField(max_length=150, blank=True)
    designation = models.CharField(max_length=120, blank=True)
    text = models.TextField()
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.author} ({self.company})" if self.company else self.author


class Page(OptimisedImageMixin, TimeStampedModel):
    """Informational pages (about, ambiance, ...) looked up by slug."""

    image_fields = (("hero_image", 2400),)

    slug = models.SlugField(unique=True, help_text="e.g. about, ambiance")
    title = models.CharField(max_length=150)
    subtitle = models.CharField(max_length=250, blank=True)
    hero_image = models.ImageField(upload_to="pages/", blank=True)
    body = models.TextField(blank=True, help_text="Page content (HTML allowed).")
    redirect_url = models.CharField(
        max_length=300, blank=True, validators=[validate_absolute_http_url],
        help_text="If set, the site should send visitors here (e.g. an Ambiance subdomain).",
    )
    is_published = models.BooleanField(default=True)
    seo_title = models.CharField(max_length=70, blank=True)
    seo_description = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["slug"]

    def save(self, *args, **kwargs):
        self.body = clean_html(self.body)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


phone_validator = RegexValidator(
    r"^\+?[0-9]{8,15}$", "Digits only, optional leading +, including country code (e.g. 919876543210)."
)


class SiteSetting(TimeStampedModel):
    """Single-row site configuration. Use SiteSetting.load()."""

    whatsapp_number = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    whatsapp_message = models.CharField(
        max_length=200, blank=True, default="Hello, I would like to know more about your products."
    )
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    enquiry_recipient_emails = models.TextField(
        blank=True, help_text="Who receives product/contact enquiries. Comma or newline separated. "
        "Falls back to the contact email."
    )
    career_recipient_emails = models.TextField(
        blank=True, help_text="Who receives career applications. Comma or newline separated. "
        "Falls back to the enquiry recipients."
    )
    ambiance_url = models.CharField(
        max_length=300, blank=True, default="/ambiance", validators=[validate_site_link],
        help_text="Where the Ambiance link points (a page path, or a subdomain URL).",
    )
    ga4_measurement_id = models.CharField(max_length=20, blank=True, help_text="e.g. G-XXXXXXXXXX")

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # enforce a single row
        existing = type(self).objects.filter(pk=1).values_list("created_at", flat=True).first()
        if existing:
            self.created_at = existing
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # the settings row is never deleted

    @staticmethod
    def _split(value):
        return [e.strip() for e in value.replace("\n", ",").split(",") if e.strip()]

    def enquiry_recipients(self):
        return self._split(self.enquiry_recipient_emails) or self._split(self.contact_email)

    def career_recipients(self):
        return self._split(self.career_recipient_emails) or self.enquiry_recipients()

    @classmethod
    def load(cls):
        """The settings row, or an unsaved default instance if none exists yet. Reading never
        writes (this backs a public GET); `save()` always targets the single row (pk=1)."""
        return cls.objects.filter(pk=1).first() or cls()
