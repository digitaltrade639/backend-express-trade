from django.db import models

from apps.catalog.models import _unique_slug
from apps.common.files import private_storage, resume_upload_to, validate_resume
from apps.common.html import clean_html
from apps.common.models import TimeStampedModel
from apps.enquiries.models import DeliveryTrackedModel, phone_validator


class JobOpening(TimeStampedModel):
    FULL_TIME, PART_TIME, CONTRACT, INTERNSHIP = "full_time", "part_time", "contract", "internship"
    TYPE_CHOICES = [
        (FULL_TIME, "Full time"),
        (PART_TIME, "Part time"),
        (CONTRACT, "Contract"),
        (INTERNSHIP, "Internship"),
    ]

    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    location = models.CharField(max_length=120, blank=True)
    employment_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=FULL_TIME)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(self, self.title)
        self.description = clean_html(self.description)
        super().save(*args, **kwargs)


class CareerApplication(DeliveryTrackedModel):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, validators=[phone_validator])
    message = models.TextField(blank=True, max_length=2000)
    job = models.ForeignKey(
        JobOpening, null=True, blank=True, on_delete=models.SET_NULL, related_name="applications"
    )
    job_title = models.CharField(max_length=150, blank=True, editable=False)
    resume = models.FileField(
        upload_to=resume_upload_to,
        storage=private_storage,
        validators=[validate_resume],
    )

    class Meta(DeliveryTrackedModel.Meta):
        pass

    def save(self, *args, **kwargs):
        if self.job_id and not self.job_title:
            self.job_title = self.job.title
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.created_at:%Y-%m-%d})"
