import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.catalog.models import Category, Product

User = get_user_model()
pytestmark = pytest.mark.django_db


def make_user(role, username=None):
    return User.objects.create_user(username or role, password="s3cret-pass-123", role=role)


def login(client, user):
    assert client.login(username=user.username, password="s3cret-pass-123")
    return client


@pytest.fixture
def product():
    return Product.objects.create(name="P", category=Category.objects.create(name="C"), is_published=True)


def test_custom_user_defaults_to_least_privilege():
    assert User.objects.create_user("x", password="y").role == "viewer"


def test_health(client):
    assert client.get("/health/").json() == {"status": "ok"}


def test_role_groups_exist_after_migrate():
    assert set(Group.objects.values_list("name", flat=True)) >= {"Admin", "Editor", "Viewer"}


def test_all_users_are_staff_and_role_sets_group():
    user = make_user("editor")
    assert user.is_staff and list(user.groups.values_list("name", flat=True)) == ["Editor"]
    user.role = "viewer"
    user.save()
    assert list(user.groups.values_list("name", flat=True)) == ["Viewer"]  # old group removed


def test_superuser_is_admin_role():
    su = User.objects.create_superuser("root", password="x")
    assert su.role == "admin"


def test_role_permissions_matrix():
    viewer, editor, admin = make_user("viewer"), make_user("editor"), make_user("admin")
    perm = lambda u, p: User.objects.get(pk=u.pk).has_perm(p)  # noqa: E731  fresh instance, no perm cache
    # viewer: read only
    assert perm(viewer, "catalog.view_product")
    assert not perm(viewer, "catalog.change_product") and not perm(viewer, "enquiries.change_productenquiry")
    # editor: add + change, never delete, no user management
    assert perm(editor, "catalog.add_product") and perm(editor, "catalog.change_product")
    assert perm(editor, "enquiries.change_productenquiry") and perm(editor, "newsletter.add_campaign")
    assert not perm(editor, "catalog.delete_product") and not perm(editor, "accounts.view_user")
    assert not perm(editor, "accounts.add_user")
    # admin: everything including delete and users
    assert perm(admin, "catalog.delete_product") and perm(admin, "accounts.add_user")
    assert perm(admin, "careers.view_careerapplication")


def test_viewer_http_access(client, product):
    login(client, make_user("viewer"))
    assert client.get("/admin/catalog/product/").status_code == 200
    assert client.get(f"/admin/catalog/product/{product.pk}/change/").status_code == 200  # view-only page
    assert client.post(f"/admin/catalog/product/{product.pk}/change/", {"name": "Hacked"}).status_code == 403
    assert client.get("/admin/catalog/product/add/").status_code == 403
    assert client.post(f"/admin/catalog/product/{product.pk}/delete/", {"post": "yes"}).status_code == 403
    assert client.get("/admin/accounts/user/").status_code == 403
    product.refresh_from_db()
    assert product.name == "P"


def test_editor_http_access(client, product):
    login(client, make_user("editor"))
    assert client.get("/admin/catalog/product/add/").status_code == 200
    assert client.get(f"/admin/catalog/product/{product.pk}/change/").status_code == 200
    assert client.post(f"/admin/catalog/product/{product.pk}/delete/", {"post": "yes"}).status_code == 403
    assert Product.objects.filter(pk=product.pk).exists()
    assert client.get("/admin/accounts/user/").status_code == 403
    assert client.get("/admin/accounts/user/add/").status_code == 403


def test_editor_cannot_escalate_via_password_or_role(client):
    editor = make_user("editor")
    login(client, editor)
    assert client.post(f"/admin/accounts/user/{editor.pk}/change/", {"role": "admin"}).status_code == 403
    editor.refresh_from_db()
    assert editor.role == "editor" and not editor.has_perm("accounts.add_user")


def test_admin_role_manages_users_but_cannot_touch_superusers(client):
    superuser = User.objects.create_superuser("root", password="x")
    admin = make_user("admin")
    login(client, admin)
    res = client.get("/admin/accounts/user/")
    assert res.status_code == 200 and b"root" not in res.content
    assert client.get(f"/admin/accounts/user/{superuser.pk}/change/").status_code in (302, 404)
    assert client.get("/admin/accounts/user/add/").status_code == 200


def test_user_form_has_no_raw_permission_controls(admin_client):
    page = admin_client.get("/admin/accounts/user/add/").content.decode()
    for hidden in ("is_superuser", "user_permissions", 'name="groups"', "is_staff"):
        assert hidden not in page
    assert 'name="role"' in page


def test_inactive_user_cannot_log_in(client):
    user = make_user("editor")
    user.is_active = False
    user.save()
    assert not client.login(username=user.username, password="s3cret-pass-123")
