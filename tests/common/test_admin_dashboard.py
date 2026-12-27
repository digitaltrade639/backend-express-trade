"""Admin home page dashboard (apps/common/dashboard.py, templates/admin/index.html)."""
import re
from datetime import timedelta
from html import unescape

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.catalog.models import Brand, Category, Product, ProductImage
from apps.common.dashboard import build_dashboard
from apps.enquiries.models import ContactEnquiry, MeetingRequest, ProductEnquiry
from apps.newsletter.models import Subscriber
from tests.helpers import PNG

pytestmark = pytest.mark.django_db


@pytest.fixture
def data(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    cat = Category.objects.create(name="Fans")
    brand = Brand.objects.create(name="Havells")
    with_images = Product.objects.create(name="Aura", category=cat, brand=brand, is_featured=True)
    for _ in range(3):  # several images must not inflate the counts
        ProductImage.objects.create(product=with_images, image=SimpleUploadedFile("a.png", PNG, "image/png"))
    Product.objects.create(name="No Brand", category=cat, is_ambiance=True)
    Product.objects.create(name="Hidden", category=cat, brand=brand, is_active=False)
    ProductEnquiry.objects.create(product=with_images, product_name="Aura", name="Rajesh Sharma",
                                  email="r@example.com", phone="9876543210")
    ContactEnquiry.objects.create(name="Priya Verma", email="p@example.com", message="Bulk order",
                                  status="contacted")
    MeetingRequest.objects.create(name="Amit Agrawal", email="a@example.com", phone="9876543211",
                                  meeting_type="scheduled", preferred_at=timezone.now() + timedelta(days=1),
                                  last_error="535 login refused")
    Subscriber.objects.create(email="fan@example.com", confirmed_at=timezone.now())
    Subscriber.objects.create(email="waiting@example.com")


def text(client):
    html = client.get("/admin/").content.decode()
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split()), html


def test_dashboard_shows_counts_and_latest(admin_client, data):
    page, _ = text(admin_client)
    assert "Products 3 2 active 1 featured 1 ambiance" in page
    assert "New enquiries & requests 2" in page  # product enquiry + meeting (contact one is handled)
    assert "Needs attention" not in page  # removed: meetings are announced by the bell instead
    assert "Subscribers 1 1 waiting to confirm" in page
    assert "Upcoming meetings 1" in page
    for name in ("Rajesh Sharma", "Priya Verma", "Amit Agrawal"):
        assert name in page
    _, html = text(admin_client)
    # the left navigation is shown on the home page too, and carries every section
    assert 'id="nav-sidebar"' in html and 'href="/admin/catalog/product/"' in html


def test_latest_enquiries_show_location_and_sqft(admin_client, data):
    ProductEnquiry.objects.filter(name="Rajesh Sharma").update(location="Ranchi, Jharkhand", sqft="1200 sq ft")
    html = admin_client.get("/admin/").content.decode()
    assert "<th>Location</th><th>Area (sq ft)</th>" in html
    row = re.search(r"<tr>(?:(?!</tr>).)*Rajesh Sharma(?:(?!</tr>).)*</tr>", html, re.S).group(0)
    assert "Ranchi, Jharkhand" in row and "1200 sq ft" in row
    meeting = re.search(r"<tr>(?:(?!</tr>).)*Amit Agrawal(?:(?!</tr>).)*</tr>", html, re.S).group(0)
    assert meeting.count('<td class="et-detail">-</td>') == 2  # meetings have neither


def test_every_dashboard_link_opens(admin_client, data):
    """Filter links must use lookups the admin allows, or Django bounces them to ?e=1."""
    _, html = text(admin_client)
    links = {unescape(h) for h in re.findall(r'href="(/admin/[^"#]+)"', html)}
    assert any("?" in link for link in links)
    for link in links:
        if "/logout" in link:
            continue
        res = admin_client.get(link)
        assert res.status_code == 200, link
        assert "e=1" not in res.request.get("QUERY_STRING", ""), link


class OnlyCanView:
    """A user who may view products and brands and nothing else (roles cannot express this, and
    logging in re-syncs the role group, so the permission check is stubbed)."""

    def has_perm(self, perm):
        return perm in {"catalog.view_product", "catalog.view_brand"}


def test_users_only_see_what_they_may_view(data):
    dash = build_dashboard(OnlyCanView())
    labels = [t["label"] for t in dash["tiles"]]
    assert labels == ["Products", "Catalogue"]
    assert dash["recent"] == [] and not dash["show_recent"]
    assert "attention" not in dash


def test_dashboard_has_no_add_buttons(admin_client, data):
    _, html = text(admin_client)
    assert "et-action" not in html and "+ Add product" not in html


def test_empty_site_dashboard(admin_client):
    page, _ = text(admin_client)
    assert "Products 0" in page and "Needs attention" not in page
    assert "Nothing yet." in page


# ---- graphs ---------------------------------------------------------------------------------

def test_graphs_are_drawn_in_the_centre(admin_client, data):
    page, html = text(admin_client)
    assert html.count('class="et-chart-svg"') == 2  # area charts: requests per day + subscribers
    assert html.count('class="et-chart-svg et-donut"') == 2  # donuts: request status + products by category
    assert "common/admin/dashboard.js" in html  # hover tooltips
    for heading in ("Enquiries & requests · last 30 days", "Active products by category",
                    "Active products by brand", "Request status", "Confirmed subscribers · 12 weeks"):
        assert heading in page
    assert 'id="content-related"' not in html  # no right-hand column: the graphs use the width
    assert "Product enquiries 1" in page and "Meeting requests 1" in page  # legend totals


def test_requests_per_day_counts_each_day(data):
    from apps.enquiries.models import ProductEnquiry

    old = ProductEnquiry.objects.create(product_name="Aura", name="Old", email="o@example.com", phone="9876543210")
    ProductEnquiry.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=3))
    ProductEnquiry.objects.create(product_name="Aura", name="Gone", email="g@example.com", phone="9876543210")
    ProductEnquiry.objects.filter(name="Gone").update(created_at=timezone.now() - timedelta(days=45))

    from apps.common.dashboard import CHART_DAYS, _per_day
    days = [timezone.localdate() - timedelta(days=CHART_DAYS - 1 - i) for i in range(CHART_DAYS)]
    values = _per_day(ProductEnquiry.objects.all(), days)
    assert len(values) == CHART_DAYS and values[-1] == 1 and values[-4] == 1 and sum(values) == 2


def test_graphs_follow_permissions(data):
    charts = build_dashboard(OnlyCanView())["charts"]
    assert set(charts) == {"by_category", "by_brand"}  # no enquiries, statuses or subscribers


def test_product_bars_link_to_filtered_lists(admin_client, data):
    charts = build_dashboard(get_user_model().objects.get(username="admin"))["charts"]
    rows = {r["label"]: r for r in charts["by_brand"]}
    assert set(rows) == {"Havells", "No brand"} and rows["Havells"]["pct"] == rows["No brand"]["pct"] == 100
    assert "brand__isnull=True" in rows["No brand"]["url"]


def test_chart_labels_are_escaped():
    from apps.common.charts import area_chart, donut, nice_max

    svg = area_chart(["<b>x</b>", "y"], [3, 1], tips=["<script>a</script>", "ok"])
    assert "<script>" not in svg and "&lt;script&gt;" in svg and "&lt;b&gt;" in svg
    ring = donut([{"label": "<img src=x>", "value": 2, "color": "#000", "url": "/a?b=1&c=2"}], 2, "<i>items</i>")
    assert "<img" not in ring and "<i>" not in ring and "&amp;c=2" in ring
    assert [nice_max(v) for v in (0, 3, 7, 8, 9, 41, 250)] == [4, 4, 8, 8, 12, 80, 400]


def test_status_donut_groups_every_kind_of_request(admin_client, data):
    charts = build_dashboard(get_user_model().objects.get(username="admin"))["charts"]
    legend = {s["label"]: s["value"] for s in charts["status"]["legend"]}
    # product enquiry: new; contact enquiry: contacted; meeting: new
    assert legend == {"New": 2, "In progress": 1, "Done": 0, "Cancelled": 0}
    kinds = [row["name"] for row in charts["status"]["breakdown"]]
    assert kinds == ["Product enquiries", "Contact enquiries", "Meeting requests", "Job applications"]


def test_category_donut_folds_small_categories_into_other(data):
    from apps.common.charts import with_colors

    rows = [{"label": f"C{i}", "value": 10 - i, "url": f"/c{i}"} for i in range(8)]
    slices = with_colors(rows, limit=5)
    assert [s["label"] for s in slices] == ["C0", "C1", "C2", "C3", "C4", "Other"]
    assert slices[-1]["value"] == 5 + 4 + 3 and slices[-1]["url"] is None
    assert len({s["color"] for s in slices}) == 6
