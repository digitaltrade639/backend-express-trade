from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Staff accounts only: website visitors never log in. `role` decides what a staff member
    can do (see apps/accounts/roles.py); is_staff is always true and superusers are admins."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Admin (full access, manages users)"
        EDITOR = "editor", "Editor (add and change, no delete)"
        VIEWER = "viewer", "Viewer (read-only)"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.VIEWER)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        self.is_staff = True
        super().save(*args, **kwargs)
        from .roles import sync_user_group

        sync_user_group(self)
