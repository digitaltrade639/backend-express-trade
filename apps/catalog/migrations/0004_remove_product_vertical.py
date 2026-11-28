from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 2 of 2: drop the old `vertical` column (its data now lives in `is_ambiance`) and move the
    listing index onto the new field."""

    dependencies = [
        ("catalog", "0003_product_is_ambiance"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="product",
            name="catalog_pro_is_publ_43d384_idx",
        ),
        migrations.RemoveField(
            model_name="product",
            name="vertical",
        ),
        migrations.AddIndex(
            model_name="product",
            index=models.Index(fields=["is_published", "is_ambiance", "category"], name="catalog_pro_is_publ_6698a7_idx"),
        ),
    ]
