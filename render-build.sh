#!/usr/bin/env bash
# Build step for Render (see render.yaml). Stops at the first error.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Starter categories (safe to repeat).
if [ "${SEED_CATEGORIES:-true}" = "true" ]; then
  python manage.py seed_categories
fi

# The free plan has no shell, so create the first admin here from environment variables.
# Skipped once that user exists, so a redeploy never changes the password.
if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  if python manage.py shell -c "import sys; from django.contrib.auth import get_user_model as g; sys.exit(0 if g().objects.filter(username='${DJANGO_SUPERUSER_USERNAME}').exists() else 1)"; then
    echo "Admin user '${DJANGO_SUPERUSER_USERNAME}' already exists, leaving it unchanged."
  else
    python manage.py createsuperuser --noinput
  fi
fi
