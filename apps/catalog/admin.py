from django.contrib import admin

from apps.common.admin import RichTextAdminMixin

from .models import (
    Category,
    Product,
    ProductDocument,
    ProductImage,
    ProductSpec,
    ProductVariant,
)


@admin.register(Category)
class CategoryAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("name", "parent", "order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


class ImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class SpecInline(admin.TabularInline):
    model = ProductSpec
    extra = 1


class VariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0


class DocumentInline(admin.TabularInline):
    model = ProductDocument
    extra = 0


@admin.register(Product)
class ProductAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("name", "category", "is_ambiance", "is_published", "is_featured", "updated_at")
    list_filter = ("is_published", "is_featured", "is_ambiance", "category")
    search_fields = ("name", "short_description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ImageInline, SpecInline, VariantInline, DocumentInline]
    actions = ["publish", "unpublish"]

    @admin.action(description="Publish selected products")
    def publish(self, request, queryset):
        for product in queryset:
            product.is_published = True
            product.save()

    @admin.action(description="Unpublish selected products")
    def unpublish(self, request, queryset):
        queryset.update(is_published=False)
