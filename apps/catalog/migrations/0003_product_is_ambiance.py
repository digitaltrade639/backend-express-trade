from django.db import migrations, models


def vertical_to_flag(apps, schema_editor):
    """Every product that was on the Ambiance vertical gets is_ambiance = True."""
    Product = apps.get_model("catalog", "Product")
    Product.objects.filter(vertical="ambiance").update(is_ambiance=True)


def flag_to_vertical(apps, schema_editor):
    """Reverse: write the flag back into the old two-value field."""
    Product = apps.get_model("catalog", "Product")
    Product.objects.filter(is_ambiance=True).update(vertical="ambiance")


class Migration(migrations.Migration):
    """Step 1 of 2: add the boolean and copy the data. The old `vertical` column is removed in 0004,
    after the copy, so no information is lost."""

    dependencies = [
        ("catalog", "0002_productimage_thumbnail_alter_productdocument_file"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="is_ambiance",
            field=models.BooleanField(
                default=False,
                help_text="Tick for products of the Ambiance vertical (shown on the Ambiance page)",
            ),
        ),
        migrations.RunPython(vertical_to_flag, flag_to_vertical),
    ]
