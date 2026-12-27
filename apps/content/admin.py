from django.contrib import admin

from apps.common.admin import REMOVABLE_FILES, CharLimitAdminMixin, RichTextAdminMixin

from .models import Banner, Page, SiteSetting


@admin.register(Banner)
class BannerAdmin(CharLimitAdminMixin, admin.ModelAdmin):
    formfield_overrides = REMOVABLE_FILES
    list_display = ("title", "order", "is_active", "is_ambiance")
    list_editable = ("order", "is_active", "is_ambiance")
    list_filter = ("is_ambiance", "is_active")


class HiddenFromMenuMixin:
    """Keep the model out of the admin home page and sidebar. Its URLs still work for people with permission."""

    def get_model_perms(self, request):
        return {}


@admin.register(Page)
class PageAdmin(HiddenFromMenuMixin, RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("body",)
    list_display = ("title", "slug", "is_published")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(SiteSetting)
class SiteSettingAdmin(HiddenFromMenuMixin, admin.ModelAdmin):
    def has_add_permission(self, request):
        return not SiteSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
