import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from PIL import Image

from apps.catalog.models import Category, Product, ProductImage

pytestmark = pytest.mark.django_db


@pytest.fixture
def tree():
    lighting = Category.objects.create(name="Lighting")
    pendant = Category.objects.create(name="Pendant", parent=lighting)
    fans = Category.objects.create(name="Fans")
    return lighting, pendant, fans


def make_product(category, name="P", **kw):
    kw.setdefault("is_active", True)
    if category.parent_id:
        kw["sub_category"], category = category, category.parent
    return Product.objects.create(name=name, category=category, **kw)


def png_upload(size=(3000, 2000)):
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, format="PNG")
    return SimpleUploadedFile("pic.png", buf.getvalue(), content_type="image/png")


def test_slugs_are_unique_and_auto():
    cat = Category.objects.create(name="Fans")
    a, b = make_product(cat, "Same Name"), make_product(cat, "Same Name")
    assert a.slug == "same-name" and b.slug == "same-name-2"


def test_only_two_category_levels(tree):
    _, pendant, _ = tree
    with pytest.raises(ValidationError):
        Category(name="Deep", parent=pendant).clean()


def test_product_cannot_use_category_with_children(tree):
    lighting, _, _ = tree
    with pytest.raises(ValidationError):
        Product(name="x", category=lighting).clean()


def test_published_at_set_on_publish(tree):
    _, pendant, _ = tree
    p = make_product(pendant, is_active=False)
    assert p.published_at is None
    p.is_active = True
    p.save()
    assert p.published_at is not None


def test_image_converted_to_webp_and_downscaled(tree, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _, pendant, _ = tree
    img = ProductImage.objects.create(product=make_product(pendant), image=png_upload())
    assert img.image.name.endswith(".webp")
    assert max(Image.open(img.image.path).size) == 1600
    assert img.alt == "P"


def test_invalid_image_rejected(tree, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _, pendant, _ = tree
    bad = SimpleUploadedFile("x.png", b"not an image", content_type="image/png")
    with pytest.raises(ValueError):
        ProductImage.objects.create(product=make_product(pendant), image=bad)


def test_category_tree_api(client, tree):
    data = client.get("/api/v1/categories/").json()["data"]
    names = {c["name"]: [k["name"] for k in c["children"]] for c in data}
    assert names == {"Lighting": ["Pendant"], "Fans": []}


def test_product_list_hides_unpublished_and_filters(client, tree):
    lighting, pendant, fans = tree
    make_product(pendant, "Ring Light", is_featured=True)
    make_product(fans, "Ceiling Fan")
    make_product(fans, "Hidden", is_active=False)
    res = client.get("/api/v1/products/").json()["data"]
    assert res["count"] == 2
    parent = client.get("/api/v1/products/?category=lighting").json()["data"]
    assert [p["name"] for p in parent["results"]] == ["Ring Light"]
    sub = client.get("/api/v1/products/?category=pendant").json()["data"]
    assert sub["count"] == 1
    assert client.get("/api/v1/products/?search=fan").json()["data"]["count"] == 1
    # new products are not Ambiance unless ticked, so both active ones are on the main site
    assert client.get("/api/v1/products/?vertical=main").json()["data"]["count"] == 2
    assert client.get("/api/v1/products/?vertical=ambiance").json()["data"]["count"] == 0


def test_product_detail_and_related(client, tree):
    _, pendant, _ = tree
    main = make_product(pendant, "Main")
    make_product(pendant, "Other")
    main.specs.create(group="Physical", key="Material", value="Aluminium")
    main.variants.create(name="12W")
    data = client.get(f"/api/v1/products/{main.slug}/").json()["data"]
    assert data["specs"][0]["value"] == "Aluminium"
    assert data["variants"][0]["name"] == "12W"
    assert [r["name"] for r in data["related_products"]] == ["Other"]


def test_unpublished_detail_404(client, tree):
    _, pendant, _ = tree
    p = make_product(pendant, is_active=False)
    assert client.get(f"/api/v1/products/{p.slug}/").status_code == 404


def test_list_query_count_is_flat(client, tree, django_assert_max_num_queries):
    _, pendant, _ = tree
    for i in range(15):
        make_product(pendant, f"P{i}")
    with django_assert_max_num_queries(5):
        client.get("/api/v1/products/")


def test_seed_and_import(tmp_path):
    call_command("seed_categories")
    call_command("seed_categories")  # idempotent
    assert Category.objects.count() == 6
    csv_file = tmp_path / "p.csv"
    csv_file.write_text(
        "name,category,subcategory,brand,short_description,key_features,published,specs\n"
        "Ring Light,Lighting,Pendant,Philips,Nice,LED|Easy install,true,Physical:Material=Aluminium|Wattage=12W\n"
    )
    call_command("import_products", str(csv_file))
    p = Product.objects.get(name="Ring Light")
    assert (p.category.name, p.sub_category.name, p.brand.name) == ("Lighting", "Pendant", "Philips")
    assert p.is_active
    assert p.key_features == ["LED", "Easy install"]
    assert {(s.group, s.key) for s in p.specs.all()} == {("Physical", "Material"), ("", "Wattage")}


def test_brand_and_subcategory_on_product(client, tree):
    from django.core.exceptions import ValidationError

    from apps.catalog.models import Brand
    lighting, pendant, fans = tree
    brand = Brand.objects.create(name="Philips")
    assert brand.slug == "philips"
    p = make_product(pendant, "Ring Light", brand=brand)
    assert (p.category, p.sub_category) == (lighting, pendant)
    item = client.get("/api/v1/products/?brand=philips").json()["data"]["results"][0]
    assert (item["brand"], item["sub_category"], item["category"]) == ("Philips", "Pendant", "Lighting")
    with pytest.raises(ValidationError):  # category has subcategories, so one is required
        Product(name="x", category=lighting).full_clean()
    with pytest.raises(ValidationError):  # sub_category must belong to the chosen category
        Product(name="x", category=fans, sub_category=pendant).full_clean()


def test_brand_list_and_detail(client):
    from apps.catalog.models import Brand
    Brand.objects.create(name="Usha", description="<p>Appliances</p>")
    Brand.objects.create(name="Havells")
    Brand.objects.create(name="Hidden", is_active=False)
    data = client.get("/api/v1/brands/").json()["data"]
    assert [b["name"] for b in data] == ["Havells", "Usha"]
    assert set(data[0]) == {"id", "name", "slug", "logo", "image", "description"}
    assert client.get("/api/v1/brands/usha/").json()["data"]["name"] == "Usha"
    assert client.get("/api/v1/brands/hidden/").status_code == 404


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc123XYZ00",
    "https://youtu.be/abc123XYZ00",
    "https://m.youtube.com/watch?v=abc123XYZ00",
])
def test_youtube_link_accepts_youtube_addresses(tree, url):
    product = make_product(tree[1], youtube_url=url)
    product.full_clean()


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123",
    "https://youtube.com.evil.example/watch?v=x",
    "javascript:alert(1)",
    "youtube.com/watch?v=x",
])
def test_youtube_link_rejects_other_sites(tree, url):
    product = make_product(tree[1], youtube_url=url)
    with pytest.raises(ValidationError) as err:
        product.full_clean()
    assert "youtube_url" in err.value.message_dict


def test_youtube_link_is_in_the_product_api(client, tree):
    product = make_product(tree[1], youtube_url="https://youtu.be/abc123XYZ00")
    data = client.get(f"/api/v1/products/{product.slug}/").json()["data"]
    assert data["youtube_url"] == "https://youtu.be/abc123XYZ00"


def test_admin_saves_the_youtube_link_after_short_description(admin_client, tree, settings, tmp_path):
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert page.index('name="short_description"') < page.index('name="youtube_url"') < page.index('name="is_ambiance"')

    data = product_form(tree[0].pk, "Video Lamp", sub_category=tree[1].pk,
                        youtube_url="https://www.youtube.com/watch?v=abc123XYZ00")
    assert admin_client.post("/admin/catalog/product/add/", data).status_code == 302
    assert Product.objects.get(name="Video Lamp").youtube_url == "https://www.youtube.com/watch?v=abc123XYZ00"

    bad = product_form(tree[0].pk, "Bad Lamp", sub_category=tree[1].pk, youtube_url="https://vimeo.com/123")
    res = admin_client.post("/admin/catalog/product/add/", bad)
    assert res.status_code == 200 and "Enter a YouTube link" in res.content.decode()
    assert not Product.objects.filter(name="Bad Lamp").exists()


def test_admin_requires_a_brand(admin_client, tree, settings, tmp_path):
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert '<label class="required" for="id_brand">' in page  # red star

    data = product_form(tree[0].pk, "No Brand Lamp", sub_category=tree[1].pk)
    data["brand"] = ""
    res = admin_client.post("/admin/catalog/product/add/", data)
    assert res.status_code == 200 and "This field is required." in res.content.decode()
    assert not Product.objects.filter(name="No Brand Lamp").exists()


def test_products_without_a_brand_still_work_outside_the_admin(client, tree):
    """Only the admin form insists on a brand: the column stays optional for imports and older rows."""
    product = make_product(tree[1], name="Old Lamp")
    assert product.brand is None
    assert client.get(f"/api/v1/products/{product.slug}/").status_code == 200


def test_youtube_url_is_in_the_product_list_and_detail(client, tree):
    make_product(tree[1], name="With video", youtube_url="https://youtu.be/abc123XYZ00")
    make_product(tree[1], name="No video")
    listing = {p["name"]: p for p in client.get("/api/v1/products/").json()["data"]["results"]}
    assert listing["With video"]["youtubeUrl"] == "https://youtu.be/abc123XYZ00"
    assert listing["No video"]["youtubeUrl"] == ""
    detail = client.get(f"/api/v1/products/{Product.objects.get(name='With video').slug}/").json()["data"]
    assert detail["youtubeUrl"] == detail["youtube_url"] == "https://youtu.be/abc123XYZ00"


def test_featured_products_come_first_in_their_set_order(client, tree, admin_client):
    make_product(tree[1], name="Apple")
    make_product(tree[1], name="Zeta", is_featured=True, featured_order=1)
    make_product(tree[1], name="Beta", is_featured=True, featured_order=2)
    make_product(tree[1], name="Alpha", is_featured=True)  # featured, no number: after the numbered ones
    plain = make_product(tree[1], name="Banana", featured_order=7)
    assert plain.featured_order is None  # the order only applies to featured products

    def names(url):
        return [p["name"] for p in client.get(url).json()["data"]["results"]]

    assert names("/api/v1/products/") == ["Zeta", "Beta", "Alpha", "Apple", "Banana"]
    assert names("/api/v1/products/?featured=true") == ["Zeta", "Beta", "Alpha"]
    assert "featured_order" in admin_client.get("/admin/catalog/product/").content.decode()


def test_admin_limits_product_name_to_50_and_short_description_to_150(admin_client, tree, settings, tmp_path):
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert "At most 50 characters" in page and "At most 150 characters" in page
    assert 'maxlength="50"' in page and 'maxlength="150"' in page
    assert 'data-char-limit="50"' in page and 'data-char-limit="150"' in page
    assert "common/admin/char_limit.js" in page and "common/admin/char_limit.css" in page

    res = admin_client.post("/admin/catalog/product/add/", product_form(tree[0].pk, "N" * 51, sub_category=tree[1].pk))
    assert res.status_code == 200 and "at most 50 characters" in res.content.decode()
    long_text = product_form(tree[0].pk, "Lamp", sub_category=tree[1].pk, short_description="d" * 151)
    res = admin_client.post("/admin/catalog/product/add/", long_text)
    assert res.status_code == 200 and "at most 150 characters" in res.content.decode()
    assert not Product.objects.exists()

    ok = product_form(tree[0].pk, "N" * 50, sub_category=tree[1].pk, short_description="d" * 150)
    assert admin_client.post("/admin/catalog/product/add/", ok).status_code == 302


@pytest.mark.parametrize("url,data,model", [
    ("/admin/catalog/brand/add/", {"is_active": "on"}, "Brand"),
    ("/admin/catalog/category/add/", {"order": "0", "is_active": "on", "images-TOTAL_FORMS": "0",
                                      "images-INITIAL_FORMS": "0"}, "Category"),
])
def test_admin_limits_brand_and_category_names_to_50(admin_client, settings, tmp_path, url, data, model):
    from apps.catalog import models

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get(url).content.decode()
    assert "At most 50 characters" in page and 'maxlength="50"' in page and 'data-char-limit="50"' in page
    assert "common/admin/char_limit.js" in page
    res = admin_client.post(url, {**data, "name": "N" * 51})
    assert res.status_code == 200 and "at most 50 characters" in res.content.decode()
    assert admin_client.post(url, {**data, "name": "N" * 50}).status_code == 302
    assert getattr(models, model).objects.get().name == "N" * 50


def test_imports_refuse_brand_and_category_names_over_50():
    from apps.catalog.importing import clean_row

    _, errors = clean_row({"name": "Fan", "category": "C" * 51, "brand": "B" * 51})
    assert "'category' is longer than 50 characters" in errors and "'brand' is longer than 50 characters" in errors
    assert clean_row({"name": "Fan", "category": "C" * 50, "brand": "B" * 50})[1] == []
