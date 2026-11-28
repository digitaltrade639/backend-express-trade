from tinymce.widgets import TinyMCE


class RichTextAdminMixin:
    """Use the rich-text editor for the named fields. Only fields the public site renders as
    HTML belong here: the saved value is sanitised by apps/common/html.py."""

    rich_text_fields = ()

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in self.rich_text_fields:
            kwargs["widget"] = TinyMCE()
        return super().formfield_for_dbfield(db_field, request, **kwargs)
