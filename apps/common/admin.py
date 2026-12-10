from django import forms
from django.db import models
from django.utils.html import format_html
from tinymce.widgets import TinyMCE


class RichTextAdminMixin:
    """Use the rich-text editor for the named fields. Only fields the public site renders as
    HTML belong here: the saved value is sanitised by apps/common/html.py."""

    rich_text_fields = ()

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in self.rich_text_fields:
            kwargs["widget"] = TinyMCE()
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class RemovableFileInput(forms.ClearableFileInput):
    """File input with a "Remove" button that drops a file chosen but not saved yet.

    A saved file keeps Django's own "Clear" checkbox on the edit page.
    """

    class Media:
        js = ("common/admin/file_remove.js",)

    def render(self, name, value, attrs=None, renderer=None):
        html = super().render(name, value, attrs, renderer)
        input_id = (attrs or {}).get("id") or f"id_{name}"
        return format_html(
            '{} <button type="button" class="button file-remove" data-for="{}" hidden>Remove</button>',
            html, input_id,
        )


# Use as `formfield_overrides = REMOVABLE_FILES` to give every file/image upload the "Remove" button.
REMOVABLE_FILES = {
    models.FileField: {"widget": RemovableFileInput},
    models.ImageField: {"widget": RemovableFileInput},  # admin has its own ImageField default, so name it too
}
