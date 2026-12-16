"""/subcategories/?category=, /brands/?category= and ?subcategory=, and /products/?category=&brand=."""
import pytest

from apps.catalog.models import Brand, Category, Product

pytestmark = pytest.mark.django_db


@pytest.fixture
def catalogue():
    fans = Category.objects.create(name="Fans")
    ceiling = Category.objects.create(name="Ceiling Fans", parent=fans)
    exhaust = Category.objects.create(name="Exhaust Fans", parent=fans)
    Category.objects.create(name="Old Fans", parent=fans, is_active=False)
    lighting = Category.objects.create(name="Lighting")
    Category.objects.create(name="Panels", parent=lighting)
    b = {n: Brand.objects.create(name=n) for n in ("Usha", "Bajaj", "Havells", "Philips", "Hidden")}
    Product.objects.create(name="Usha Fontana", category=fans, sub_category=ceiling, brand=b["Usha"])
    Product.objects.create(name="Bajaj Exhaust", category=fans, sub_category=exhaust, brand=b["Bajaj"])
    Product.objects.create(name="Havells Fan", category=fans, brand=b["Havells"])  # no subcategory
    Product.objects.create(name="Philips Panel", category=lighting, brand=b["Philips"])
    Product.objects.create(name="Draft", category=fans, sub_category=ceiling, brand=b["Hidden"], is_active=False)
    return {"fans": fans, "ceiling": ceiling, "brands": b}


def names(client, url):
    res = client.get(url)
    assert res.status_code == 200 and res.json()["status"] == "success"
    data = res.json()["data"]
    return [item["name"] for item in (data["results"] if isinstance(data, dict) else data)]  # /products/ is paged


def test_subcategories_of_a_category(client, catalogue):
    res = client.get("/api/v1/subcategories/?category=fans").json()["data"]
    assert [s["name"] for s in res] == ["Ceiling Fans", "Exhaust Fans"]  # the inactive one is left out
    assert res[0]["category"] == "fans" and res[0]["category_name"] == "Fans" and res[0]["slug"] == "ceiling-fans"
    assert names(client, "/api/v1/subcategories/?category=lighting") == ["Panels"]
    assert names(client, "/api/v1/subcategories/?category=nope") == []
    assert len(names(client, "/api/v1/subcategories/")) == 3  # all active subcategories
    assert client.get("/api/v1/subcategories/ceiling-fans/").json()["data"]["category"] == "fans"
    assert client.get("/api/v1/subcategories/fans/").status_code == 404  # a top-level category is not one


def test_brands_of_a_subcategory(client, catalogue):
    assert names(client, "/api/v1/brands/?subcategory=ceiling-fans") == ["Usha"]  # not the inactive product's brand
    assert names(client, "/api/v1/brands/?subcategory=exhaust-fans") == ["Bajaj"]
    assert names(client, "/api/v1/brands/?subcategory=nope") == []


def test_brands_of_a_category_include_its_subcategories(client, catalogue):
    assert names(client, "/api/v1/brands/?category=fans") == ["Bajaj", "Havells", "Usha"]
    assert names(client, "/api/v1/brands/?category=lighting") == ["Philips"]
    assert names(client, "/api/v1/brands/?category=ceiling-fans") == ["Usha"]  # a subcategory slug works too
    assert len(names(client, "/api/v1/brands/")) == 5  # unfiltered: every active brand


def test_brands_of_a_category_and_subcategory_together(client, catalogue):
    assert names(client, "/api/v1/brands/?category=fans&subcategory=ceiling-fans") == ["Usha"]
    assert names(client, "/api/v1/brands/?category=fans&subcategory=exhaust-fans") == ["Bajaj"]
    assert names(client, "/api/v1/brands/?category=lighting&subcategory=ceiling-fans") == []  # not in Lighting
    # Both conditions must hold for the same product: Philips (Lighting) does not qualify through
    # another brand's ceiling fan.
    Product.objects.create(name="Usha Panel", category=Category.objects.get(name="Lighting"),
                           brand=catalogue["brands"]["Usha"])
    assert names(client, "/api/v1/brands/?category=lighting&subcategory=ceiling-fans") == []


def test_brands_of_a_hidden_category_are_not_listed(client, catalogue):
    Category.objects.filter(name="Fans").update(is_active=False)
    assert names(client, "/api/v1/brands/?category=fans") == []
    assert names(client, "/api/v1/brands/?subcategory=ceiling-fans") == []


def test_products_of_a_brand_in_a_category(client, catalogue):
    assert names(client, "/api/v1/products/?category=fans&brand=usha") == ["Usha Fontana"]
    assert names(client, "/api/v1/products/?category=ceiling-fans&brand=usha") == ["Usha Fontana"]
    assert names(client, "/api/v1/products/?category=lighting&brand=usha") == []


def test_products_by_category_subcategory_and_brands_together(client, catalogue):
    assert names(client, "/api/v1/products/?subcategory=ceiling-fans") == ["Usha Fontana"]  # not the inactive one
    assert names(client, "/api/v1/products/?category=fans&subcategory=exhaust-fans") == ["Bajaj Exhaust"]
    assert names(client, "/api/v1/products/?category=lighting&subcategory=ceiling-fans") == []
    assert sorted(names(client, "/api/v1/products/?category=fans&brand=usha,bajaj")) == ["Bajaj Exhaust", "Usha Fontana"]
    assert names(client, "/api/v1/products/?category=fans&subcategory=ceiling-fans&brand=usha,bajaj") == ["Usha Fontana"]
    assert names(client, "/api/v1/products/?brand=havells, philips&ordering=name") == ["Havells Fan", "Philips Panel"]
    assert names(client, "/api/v1/products/?subcategory=nope") == []


def test_categories_have_header_and_footer_images(client, catalogue, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    from apps.catalog.models import CategoryImage

    settings.MEDIA_ROOT = str(tmp_path)

    def png(name):
        buf = tmp_path / name
        Image.new("RGB", (40, 20), "red").save(buf)
        return SimpleUploadedFile(name, buf.read_bytes(), content_type="image/png")

    fans = catalogue["fans"]
    CategoryImage.objects.create(category=fans, placement="header", image=png("h2.png"), order=2)
    CategoryImage.objects.create(category=fans, placement="header", image=png("h1.png"), order=1)
    CategoryImage.objects.create(category=fans, placement="footer", image=png("f.png"))
    CategoryImage.objects.create(category=catalogue["ceiling"], placement="footer", image=png("s.png"))

    data = {c["slug"]: c for c in client.get("/api/v1/categories/").json()["data"]}["fans"]
    assert [i["order"] for i in data["header_images"]] == [1, 2]
    assert len(data["footer_images"]) == 1 and data["footer_images"][0]["image"].endswith(".webp")
    assert data["header_images"][0]["alt"] == "Fans"
    assert client.get("/api/v1/categories/fans/").json()["data"]["header_images"] == data["header_images"]
    sub = client.get("/api/v1/subcategories/ceiling-fans/").json()["data"]
    assert sub["header_images"] == [] and len(sub["footer_images"]) == 1
