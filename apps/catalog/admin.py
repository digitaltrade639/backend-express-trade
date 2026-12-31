from django import forms
from django.contrib import admin
from django.core.exceptions import NON_FIELD_ERRORS
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from apps.common.admin import REMOVABLE_FILES, CharLimitAdminMixin, RemovableFileInput

from .models import (
    Brand,
    Category,
    CategoryImage,
    Product,
    ProductDocument,
    ProductImage,
)
from .pdf_text import index_document


class ListEditForm(forms.ModelForm):
    """The product list's inline edit (Featured order) checks only the fields it edits. Whole-product
    rules, such as "choose a subcategory", belong to the product page: here they would refer to a
    field the row does not have, which Django cannot show (ValueError: no field named ...)."""

    def _update_errors(self, errors):
        if hasattr(errors, "error_dict"):
            errors.error_dict = {field: msgs for field, msgs in errors.error_dict.items()
                                 if field in self.fields or field == NON_FIELD_ERRORS}
            if not errors.error_dict:
                return
        super()._update_errors(errors)


class SubcategorySelect(forms.Select):
    """Each option carries its parent category (data-parent), so catalog/admin/subcategory_filter.js
    can show only the subcategories of the category picked in the form."""

    class Media:
        js = ("catalog/admin/subcategory_filter.js",)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if instance is not None and instance.parent_id:
            option["attrs"]["data-parent"] = str(instance.parent_id)
        return option


class HintedFileInput(RemovableFileInput):
    """File input that prints its help text under it. In a table of inline rows Django shows help
    text only as a small tooltip on the column heading, which is easy to miss."""

    def __init__(self, hint="", attrs=None):
        super().__init__(attrs)
        self.hint = hint

    def render(self, name, value, attrs=None, renderer=None):
        html = super().render(name, value, attrs, renderer)
        return format_html('{}<div class="help">{}</div>', html, self.hint) if self.hint else html


class CategoryImageInline(admin.TabularInline):
    model = CategoryImage
    fields = ("placement", "image", "alt", "order")
    formfield_overrides = REMOVABLE_FILES
    extra = 1
    verbose_name, verbose_name_plural = "Header / footer image", "Header and footer images"

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "image":
            field.widget = HintedFileInput(hint=db_field.help_text)
        return field


@admin.register(Category)
class CategoryAdmin(CharLimitAdminMixin, admin.ModelAdmin):
    inlines = [CategoryImageInline]
    exclude = ("slug", "description", "seo_title", "seo_description")  # slug is built from the name on save
    formfield_overrides = REMOVABLE_FILES
    list_display = ("name", "parent", "order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name",)


@admin.register(Brand)
class BrandAdmin(CharLimitAdminMixin, admin.ModelAdmin):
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
        fields = ("file", "orientation", "key_points")
        # The file picker offers only PDFs; validate_pdf still checks the content on save.
        widgets = {"key_points": CollapsibleTextarea,
                   "file": RemovableFileInput(attrs={"accept": ".pdf,application/pdf"})}


class DocumentInline(admin.StackedInline):
    model = ProductDocument
    form = DocumentInlineForm
    formfield_overrides = REMOVABLE_FILES
    extra = 1
    max_num = 1  # single document: hides the "Add another" button
    fields = ("file", "orientation", "key_points", "html_preview")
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


class ProductAdminForm(forms.ModelForm):
    """Expiry date: the browser's own date picker, with days before today disabled (Django's admin
    calendar cannot disable dates). The server refuses a past date too, unless it is the date
    the product already had (an expired product can still be edited without changing it)."""

    class Meta:
        model = Product
        fields = ("expiry_date",)  # the admin adds the rest (ProductAdmin.fields)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get("expiry_date")
        if field is None:
            return
        today = timezone.localdate()
        saved = self.instance.expiry_date if self.instance.pk else None
        earliest = min(today, saved) if saved else today
        field.widget = forms.DateInput(attrs={"type": "date", "min": earliest.isoformat()}, format="%Y-%m-%d")

    def clean_expiry_date(self):
        value = self.cleaned_data.get("expiry_date")
        saved = self.instance.expiry_date if self.instance.pk else None
        if value and value < timezone.localdate() and value != saved:
            raise forms.ValidationError("Choose today or a later date.")
        return value


class ExpiryFilter(admin.SimpleListFilter):
    title, parameter_name = "expiry", "expiry"

    def lookups(self, request, model_admin):
        return [("expired", "Expired (hidden on the website)"), ("dated", "Has an expiry date, still showing"),
                ("none", "No expiry date")]

    def queryset(self, request, queryset):
        today = timezone.localdate()
        if self.value() == "expired":
            return queryset.filter(expiry_date__lt=today)
        if self.value() == "dated":
            return queryset.filter(expiry_date__gte=today)
        if self.value() == "none":
            return queryset.filter(expiry_date__isnull=True)
        return queryset


@admin.register(Product)
class ProductAdmin(CharLimitAdminMixin, admin.ModelAdmin):
    form = ProductAdminForm
    fields = ("name", "brand", "category", "sub_category", "short_description", "youtube_url",
              "is_ambiance", "is_featured", "featured_order", "is_active", "expiry_date")
    list_display = ("name", "brand", "category", "sub_category", "is_ambiance", "is_active", "expiry_state",
                    "is_featured", "featured_order", "updated_at")
    list_editable = ("featured_order",)  # set the featured order straight from the list

    def get_changelist_form(self, request, **kwargs):
        kwargs.setdefault("form", ListEditForm)
        return super().get_changelist_form(request, **kwargs)
    list_filter = ("is_active", ExpiryFilter, "is_featured", "is_ambiance", "brand", "category")

    @admin.display(description="Expiry date", ordering="expiry_date")
    def expiry_state(self, obj):
        if not obj.expiry_date:
            return "-"
        return f"{obj.expiry_date:%d %b %Y}" + (" (expired, hidden)" if obj.is_expired else "")
    search_fields = ("name", "short_description")
    inlines = [ImageInline, DocumentInline]
    actions = ["publish", "unpublish", "reindex_pdfs"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "category":
            kwargs["queryset"] = Category.objects.filter(parent__isnull=True)
        elif db_field.name == "sub_category":
            kwargs["queryset"] = Category.objects.filter(parent__isnull=False).select_related("parent")
            kwargs["widget"] = SubcategorySelect()
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if db_field.name == "sub_category":
            field.label_from_instance = lambda obj: obj.name  # the category is already chosen above it
        return field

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
