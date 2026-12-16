"""Product admin: the Sub-category list follows the chosen Category."""
import re

import pytest

from apps.catalog.models import Brand, Category, Product

pytestmark = pytest.mark.django_db
ADD = "/admin/catalog/product/add/"


@pytest.fixture
def cats():
    fans = Category.objects.create(name="Fans")
    lighting = Category.objects.create(name="Lighting")
    return {
        "fans": fans, "lighting": lighting,
        "ceiling": Category.objects.create(name="Ceiling Fans", parent=fans),
        "panels": Category.objects.create(name="Panels", parent=lighting),
    }


def select(html, name):
    return re.search(rf'<select name="{name}".*?</select>', html, re.S).group(0)


def test_subcategory_options_carry_their_category_for_the_filter_script(admin_client, cats):
    html = admin_client.get(ADD).content.decode()
    category, sub = select(html, "category"), select(html, "sub_category")
    assert "Fans" in category and "Ceiling Fans" not in category  # only top-level categories
    assert re.search(rf'value="{cats["ceiling"].pk}" data-parent="{cats["fans"].pk}"', sub)
    assert re.search(rf'value="{cats["panels"].pk}" data-parent="{cats["lighting"].pk}"', sub)
    assert ">Ceiling Fans<" in sub and "Fans / Ceiling Fans" not in sub  # just the subcategory's name
    assert "catalog/admin/subcategory_filter.js" in html


def test_editing_keeps_the_saved_subcategory_selected(admin_client, cats):
    product = Product.objects.create(name="Fan", category=cats["fans"], sub_category=cats["ceiling"],
                                     brand=Brand.objects.create(name="Usha"))
    sub = select(admin_client.get(f"/admin/catalog/product/{product.pk}/change/").content.decode(), "sub_category")
    option = re.search(rf'<option value="{cats["ceiling"].pk}"[^>]*>', sub).group(0)
    assert "selected" in option and f'data-parent="{cats["fans"].pk}"' in option


def test_a_subcategory_of_another_category_is_still_refused_on_save(admin_client, cats):
    brand = Brand.objects.create(name="Usha")
    data = {"name": "Fan", "brand": brand.pk, "category": cats["fans"].pk, "sub_category": cats["panels"].pk,
            "is_active": "on", "images-TOTAL_FORMS": 0, "images-INITIAL_FORMS": 0,
            "documents-TOTAL_FORMS": 0, "documents-INITIAL_FORMS": 0}
    res = admin_client.post(ADD, data)
    assert res.status_code == 200 and "Must be a subcategory of the chosen category." in res.content.decode()
    data["sub_category"] = cats["ceiling"].pk
    assert admin_client.post(ADD, data).status_code == 302
    assert Product.objects.get(name="Fan").sub_category == cats["ceiling"]


def test_featured_order_can_be_set_from_the_list_even_without_a_subcategory(admin_client, cats):
    # Fans has subcategories, but this (imported) product has none: the full form would ask for one.
    product = Product.objects.create(name="Usha Range", category=cats["fans"], is_featured=True,
                                     brand=Brand.objects.create(name="Usha"))
    data = {"form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1, "form-0-id": product.pk,
            "form-0-featured_order": 3, "_save": "Save"}
    res = admin_client.post("/admin/catalog/product/", data)
    assert res.status_code == 302
    product.refresh_from_db()
    assert product.featured_order == 3
