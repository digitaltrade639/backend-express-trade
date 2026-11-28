from django.contrib import admin

from apps.common.admin import RichTextAdminMixin

from .models import Banner, Page, SiteSetting


@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ("title", "order", "is_active")
    list_editable = ("order", "is_active")


@admin.register(Page)
class PageAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("body",)
    list_display = ("title", "slug", "is_published")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not SiteSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
