from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Access is controlled only through `role`, so the raw group / permission / staff /
    superuser controls are hidden. Superusers are created from the command line."""

    list_display = ("username", "email", "role", "is_active", "last_login")
    list_filter = ("role", "is_active")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "email")}),
        ("Access", {"fields": ("role", "is_active")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("username", "email", "role", "password1", "password2")}),
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        # An Admin-role user must not be able to take over a superuser account.
        return qs if request.user.is_superuser else qs.filter(is_superuser=False)
