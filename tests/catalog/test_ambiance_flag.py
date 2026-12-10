"""Products have an `is_ambiance` checkbox; `vertical` (main/ambiance) is derived from it for the API."""
import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.catalog.models import Category, Product
from tests.helpers import product_form

pytestmark = pytest.mark.django_db


@pytest.fixture
def category():
    return Category.objects.create(name="Lighting")


def make(category, name, **kw):
    kw = {"is_ambiance": False, "is_featured": False, **kw}  # each test ticks only what it is about
    return Product.objects.create(name=name, category=category, is_active=True, **kw)


# ---- the model ------------------------------------------------------------------------------------------

def test_new_products_are_active_but_not_ambiance_or_featured_by_default(category):
    p = Product.objects.create(name="New", category=category)
    assert not p.is_ambiance and not p.is_featured and p.is_active
    assert p.vertical == "main" and p.published_at is not None


def test_the_derived_vertical_follows_the_flag(category):
    p = make(category, "Amber", is_ambiance=True)
    assert p.vertical == "ambiance"
    p.is_ambiance = False
    assert p.vertical == "main"


# ---- the API --------------------------------------------------------------------------------------------

def test_list_and_detail_return_both_the_flag_and_the_vertical(client, category):
    make(category, "Plain")
    amber = make(category, "Amber", is_ambiance=True)
    cards = {p["name"]: p for p in client.get("/api/v1/products/").json()["data"]["results"]}
    assert (cards["Plain"]["is_ambiance"], cards["Plain"]["vertical"]) == (False, "main")
    assert (cards["Amber"]["is_ambiance"], cards["Amber"]["vertical"]) == (True, "ambiance")
    detail = client.get(f"/api/v1/products/{amber.slug}/").json()["data"]
    assert detail["is_ambiance"] is True and detail["vertical"] == "ambiance"


def test_filter_by_the_new_flag(client, category):
    make(category, "Plain")
    make(category, "Amber", is_ambiance=True)
    names = lambda q: sorted(p["name"] for p in client.get(f"/api/v1/products/?{q}").json()["data"]["results"])  # noqa: E731
    assert names("is_ambiance=true") == ["Amber"]
    assert names("is_ambiance=false") == ["Plain"]
    assert names("") == ["Amber", "Plain"]


def test_the_older_vertical_filter_keeps_working(client, category):
    make(category, "Plain")
    make(category, "Amber", is_ambiance=True)
    names = lambda q: sorted(p["name"] for p in client.get(f"/api/v1/products/?{q}").json()["data"]["results"])  # noqa: E731
    assert names("vertical=ambiance") == ["Amber"]
    assert names("vertical=main") == ["Plain"]
    assert client.get("/api/v1/products/?vertical=nonsense").status_code == 400  # still a validated choice


def test_filters_combine_with_the_others(client, category):
    other = Category.objects.create(name="Fans")
    make(category, "Amber Light", is_ambiance=True, is_featured=True)
    make(other, "Amber Fan", is_ambiance=True)
    make(category, "Plain Light")
    res = client.get("/api/v1/products/?is_ambiance=true&category=lighting&featured=true").json()["data"]
    assert [p["name"] for p in res["results"]] == ["Amber Light"]


# ---- the admin -------------------------------------------------------------------------------------------

def test_staff_tick_the_checkbox_in_the_admin(admin_client, category, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    form = product_form(category.pk, "Amber Pendant", is_ambiance="on")
    form["images-TOTAL_FORMS"] = "0"
    form["documents-TOTAL_FORMS"] = "0"
    form.pop("images-0-image", None)
    form.pop("documents-0-file", None)
    assert admin_client.post("/admin/catalog/product/add/", form).status_code == 302
    assert Product.objects.get(name="Amber Pendant").is_ambiance is True
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert 'name="is_ambiance"' in page and 'name="vertical"' not in page


def test_the_product_list_shows_and_filters_the_flag(admin_client, category):
    make(category, "Plain")
    make(category, "Amber", is_ambiance=True)
    page = admin_client.get("/admin/catalog/product/?is_ambiance__exact=1").content.decode()
    assert "Amber" in page and ">Plain<" not in page


# ---- the bulk import -----------------------------------------------------------------------------------------

def write_csv(tmp_path, header, *rows):
    path = tmp_path / "p.csv"
    path.write_text(header + "\n" + "\n".join(rows) + "\n")
    return str(path)


def test_import_understands_the_new_column(tmp_path):
    call_command("import_products", write_csv(tmp_path, "name,category,is_ambiance,published",
                                              "Amber,Lighting,true,true", "Plain,Lighting,false,true", "Unset,Lighting,,true"))
    assert dict(Product.objects.values_list("name", "is_ambiance")) == {"Amber": True, "Plain": False, "Unset": False}


def test_import_still_understands_the_older_vertical_column(tmp_path):
    call_command("import_products", write_csv(tmp_path, "name,category,vertical,published",
                                              "Amber,Lighting,ambiance,true", "Plain,Lighting,main,true", "Unset,Lighting,,true"))
    assert dict(Product.objects.values_list("name", "is_ambiance")) == {"Amber": True, "Plain": False, "Unset": False}


def test_the_new_column_wins_when_both_are_given(tmp_path):
    call_command("import_products", write_csv(tmp_path, "name,category,vertical,is_ambiance,published",
                                              "A,Lighting,main,true,true", "B,Lighting,ambiance,false,true"))
    assert dict(Product.objects.values_list("name", "is_ambiance")) == {"A": True, "B": False}


# ---- the data migration ----------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
def test_existing_ambiance_products_keep_their_vertical_through_the_migration_and_back():
    """Build rows the old way (vertical = main / ambiance), migrate forward, then back again."""
    before = [("catalog", "0002_productimage_thumbnail_alter_productdocument_file")]
    latest = [("catalog", "0004_remove_product_vertical")]

    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    cat = old.get_model("catalog", "Category").objects.create(name="Lighting", slug="lighting")
    Old = old.get_model("catalog", "Product")
    Old.objects.create(name="Amber", slug="amber", category=cat, vertical="ambiance")
    Old.objects.create(name="Plain", slug="plain", category=cat, vertical="main")

    try:
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        new = executor.loader.project_state(latest).apps
        assert dict(new.get_model("catalog", "Product").objects.values_list("name", "is_ambiance")) == {
            "Amber": True, "Plain": False}
        with connection.cursor() as cursor:
            columns = [c.name for c in connection.introspection.get_table_description(cursor, "catalog_product")]
        assert "vertical" not in columns and "is_ambiance" in columns

        executor = MigrationExecutor(connection)  # and the reverse: the flag is written back
        executor.migrate(before)
        back = executor.loader.project_state(before).apps.get_model("catalog", "Product")
        assert dict(back.objects.values_list("name", "vertical")) == {"Amber": "ambiance", "Plain": "main"}
    finally:
        executor = MigrationExecutor(connection)  # leave the test database at the latest schema for other tests
        executor.migrate(executor.loader.graph.leaf_nodes())
