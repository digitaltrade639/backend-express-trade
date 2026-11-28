"""Role -> permission mapping. The `User.role` field drives a matching Django Group, so staff
access is controlled by one setting instead of hand-picked permissions.

  viewer  read-only access to site content, enquiries and newsletter data
  editor  viewer + add/change (products, banners, pages, enquiry status/notes, campaigns);
          no deleting, no user management
  admin   editor + delete + manage staff users

Whether a given admin screen allows adding or editing is also constrained by the admin
classes themselves (e.g. enquiries can never be added by hand, subscribers never edited).
"""
from django.contrib.auth.models import Group, Permission

CONTENT_APPS = ["catalog", "content", "enquiries", "careers", "newsletter"]
GROUP_NAMES = {"admin": "Admin", "editor": "Editor", "viewer": "Viewer"}


def _codenames(actions, app_labels):
    return Permission.objects.filter(
        content_type__app_label__in=app_labels,
        codename__regex=r"^(%s)_" % "|".join(actions),
    )


def role_permissions():
    return {
        "viewer": _codenames(["view"], CONTENT_APPS),
        "editor": _codenames(["view", "add", "change"], CONTENT_APPS),
        "admin": _codenames(["view", "add", "change", "delete"], [*CONTENT_APPS, "accounts"]),
    }


def sync_role_groups(**kwargs):
    """Create/refresh the three role groups. Safe to run repeatedly (post_migrate)."""
    for role, perms in role_permissions().items():
        group, _ = Group.objects.get_or_create(name=GROUP_NAMES[role])
        group.permissions.set(perms)


def sync_user_group(user):
    target = GROUP_NAMES.get(user.role)
    role_groups = Group.objects.filter(name__in=GROUP_NAMES.values())
    user.groups.remove(*role_groups.exclude(name=target))
    user.groups.add(*role_groups.filter(name=target))
