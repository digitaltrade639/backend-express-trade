import pytest

pytestmark = pytest.mark.django_db


def test_pages_and_site_settings_are_hidden_from_the_admin_menu(admin_client):
    home = admin_client.get("/admin/").content.decode()
    assert "/admin/content/page/" not in home and "/admin/content/sitesetting/" not in home
    assert "/admin/content/banner/" in home  # other content stays visible
    assert admin_client.get("/admin/content/page/").status_code == 200  # still reachable by URL
