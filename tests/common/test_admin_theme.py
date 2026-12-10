"""The admin is styled after the public website (templates/admin/base_site.html)."""
import pytest
from django.contrib.staticfiles import finders

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("url", ["/admin/", "/admin/catalog/product/", "/admin/catalog/product/add/"])
def test_admin_pages_use_the_website_theme(admin_client, url):
    page = admin_client.get(url).content.decode()
    assert "common/admin/theme.css" in page and "common/admin/logo.svg" in page
    assert "admin/css/dark_mode.css" not in page  # light only, like the website
    # The theme must load after Django's page CSS (forms.css, changelists.css) or those rules win.
    assert page.index("common/admin/theme.css") > max(page.find("admin/css/forms.css"),
                                                      page.find("admin/css/changelists.css"))


def test_login_page_is_branded(client):
    page = client.get("/admin/login/").content.decode()
    assert "common/admin/logo.svg" in page and "Express Tradecom admin" in page


def test_theme_files_are_served_from_this_server():
    for name in ("theme.css", "logo.svg", "favicon.svg"):
        assert finders.find(f"common/admin/{name}")
