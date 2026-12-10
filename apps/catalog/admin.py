from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from apps.common.admin import REMOVABLE_FILES

from .models import (
    Brand,
    Category,
    Product,
    ProductDocument,
    ProductImage,
)
from .pdf_text import index_document


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    exclude = ("slug", "description", "seo_title", "seo_description")  # slug is built from the name on save
    formfield_overrides = REMOVABLE_FILES
    list_display = ("name", "parent", "order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name",)


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    fields = ("name", "logo", "image", "is_active")
    formfield_overrides = REMOVABLE_FILES
    list_display = ("name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


class ImageInline(admin.StackedInline):
    model = ProductImage
    fields = ("image",)
    formfield_overrides = REMOVABLE_FILES
    extra = 1
    max_num = 1  # single image: hides the "Add another" button


class CollapsibleTextarea(forms.Textarea):
    """A textarea tucked behind a Show/Hide toggle (closed until the editor opens it)."""

    def render(self, name, value, attrs=None, renderer=None):
        return format_html(
            "<details><summary>Show / Hide</summary>{}</details>",
            mark_safe(super().render(name, value, attrs, renderer)),  # noqa: S308 - the widget's own escaped output
        )


class DocumentInlineForm(forms.ModelForm):
    class Meta:
        model = ProductDocument
        fields = ("file", "key_points")
        widgets = {"key_points": CollapsibleTextarea}


class DocumentInline(admin.StackedInline):
    model = ProductDocument
    form = DocumentInlineForm
    formfield_overrides = REMOVABLE_FILES
    extra = 1
    max_num = 1  # single document: hides the "Add another" button
    fields = ("file", "key_points", "html_preview")
    readonly_fields = ("html_preview",)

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
class ProductAdmin(admin.ModelAdmin):
    fields = ("name", "brand", "category", "sub_category", "short_description", "youtube_url",
              "is_ambiance", "is_featured", "is_active")
    list_display = ("name", "brand", "category", "sub_category", "is_ambiance", "is_active", "is_featured", "updated_at")
    list_filter = ("is_active", "is_featured", "is_ambiance", "brand", "category")
    search_fields = ("name", "short_description")
    inlines = [ImageInline, DocumentInline]
    actions = ["publish", "unpublish", "reindex_pdfs"]

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "youtube_url":
            kwargs["assume_scheme"] = "https"  # "youtu.be/x" typed without a scheme becomes https://youtu.be/x
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "brand" and field is not None:
            # Required for staff here; the column stays nullable so older products, the CSV import
            # and the API keep working without a brand.
            field.required = True
        return field

    @admin.action(description="Re-read text from PDFs of selected products")
    def reindex_pdfs(self, request, queryset):
        for doc in ProductDocument.objects.filter(product__in=queryset):
            index_document(doc.pk, force=True)

    @admin.action(description="Publish selected products")
    def publish(self, request, queryset):
        for product in queryset:
            product.is_active = True
            product.save()

    @admin.action(description="Unpublish selected products")
    def unpublish(self, request, queryset):
        queryset.update(is_active=False)
