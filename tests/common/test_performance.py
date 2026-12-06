"""Query-count budgets: list/detail endpoints must not do per-row queries (N+1)."""
import pytest

from apps.catalog.models import Category, Product

pytestmark = pytest.mark.django_db


@pytest.fixture
def big_catalogue():
    cats = []
    for c in range(5):
        parent = Category.objects.create(name=f"Cat {c}")
        for s in range(3):
            cats.append(Category.objects.create(name=f"Sub {c}-{s}", parent=parent))
    for i in range(60):
        sub = cats[i % len(cats)]
        p = Product.objects.create(name=f"Product {i}", category=sub.parent, sub_category=sub,
                                   is_published=True, is_featured=i % 7 == 0)
        for n in range(3):
            p.specs.create(key=f"k{n}", value="v")
            p.variants.create(name=f"v{n}")
    return cats


def test_category_tree_query_budget(client, big_catalogue, django_assert_max_num_queries):
    with django_assert_max_num_queries(3):
        data = client.get("/api/v1/categories/").json()["data"]
    assert len(data) == 5 and all(len(c["children"]) == 3 for c in data)


def test_product_list_query_budget_is_independent_of_page_size(client, big_catalogue,
                                                                django_assert_max_num_queries):
    with django_assert_max_num_queries(5):
        res = client.get("/api/v1/products/?category=cat-1&search=product").json()["data"]
    assert res["count"] > 0
    with django_assert_max_num_queries(5):
        client.get("/api/v1/products/?ordering=-published_at&vertical=main&featured=true")


def test_product_detail_query_budget(client, big_catalogue, django_assert_max_num_queries):
    slug = Product.objects.first().slug
    with django_assert_max_num_queries(9):
        data = client.get(f"/api/v1/products/{slug}/").json()["data"]
    assert len(data["specs"]) == 3 and len(data["related_products"]) == 3  # same category only


def test_small_content_endpoints_query_budget(client, django_assert_max_num_queries):
    for url, budget in [("/api/v1/banners/", 2), ("/api/v1/testimonials/", 2), ("/api/v1/brands/", 2), ("/api/v1/pages/", 2),
                        ("/api/v1/site-settings/", 3), ("/api/v1/visitor-types/", 1)]:
        with django_assert_max_num_queries(budget):
            assert client.get(url).status_code == 200, url


def test_list_is_paginated_and_page_size_cannot_be_inflated(client, big_catalogue):
    res = client.get("/api/v1/products/?page_size=10000&limit=10000").json()["data"]
    assert len(res["results"]) == 20 and res["count"] == 60
