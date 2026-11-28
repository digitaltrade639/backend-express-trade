from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"

    def ready(self):
        from .roles import sync_role_groups

        # Runs after every app's migrations; permissions only all exist after the last one,
        # and the sync is idempotent, so running it for each app is harmless.
        post_migrate.connect(sync_role_groups, dispatch_uid="accounts.sync_role_groups")
