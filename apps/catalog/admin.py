from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from apps.common.admin import RichTextAdminMixin

from .models import (
    Brand,
    Category,
    Product,
    ProductDocument,
    ProductImage,
    ProductSpec,
    ProductVariant,
)
from .pdf_text import index_document


@admin.register(Category)
class CategoryAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("name", "parent", "order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Brand)
class BrandAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("name", "website", "is_active")
    list_filter = ("is_active",)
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
    fields = ("title", "file", "doc_type", "key_points", "text_status", "html_preview")
    readonly_fields = ("text_status", "html_preview")

    @admin.display(description="PDF as HTML")
    def html_preview(self, obj):
        if not obj.pk or not obj.html_content:
            return "-"
        # Safe: html_content is built in pdf_text.pdf_to_html from escaped text and our own <img> tags.
        return format_html(
            '<details><summary>Show</summary><div style="max-height:400px;overflow:auto;'
            'max-width:700px">{}</div></details>',
            mark_safe(obj.html_content),  # noqa: S308
        )


@admin.register(Product)
class ProductAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("name", "brand", "category", "sub_category", "is_ambiance", "is_published", "is_featured", "updated_at")
    list_filter = ("is_published", "is_featured", "is_ambiance", "brand", "category")
    search_fields = ("name", "short_description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ImageInline, SpecInline, VariantInline, DocumentInline]
    actions = ["publish", "unpublish", "reindex_pdfs"]

    @admin.action(description="Re-read text from PDFs of selected products")
    def reindex_pdfs(self, request, queryset):
        for doc in ProductDocument.objects.filter(product__in=queryset):
            index_document(doc.pk, force=True)

    @admin.action(description="Publish selected products")
    def publish(self, request, queryset):
        for product in queryset:
            product.is_published = True
            product.save()

    @admin.action(description="Unpublish selected products")
    def unpublish(self, request, queryset):
        queryset.update(is_published=False)
