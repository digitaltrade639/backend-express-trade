from django.db import models

from apps.common.files import private_storage, resume_upload_to, validate_resume
from apps.enquiries.models import DeliveryTrackedModel, phone_validator


class CareerApplication(DeliveryTrackedModel):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, validators=[phone_validator])
    message = models.TextField(blank=True, max_length=2000)
    resume = models.FileField(
        upload_to=resume_upload_to,
        storage=private_storage,
        validators=[validate_resume],
    )

    class Meta(DeliveryTrackedModel.Meta):
        pass

    def __str__(self):
        return f"{self.name} ({self.created_at:%Y-%m-%d})"
