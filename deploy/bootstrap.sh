#!/usr/bin/env bash
# Prepares the app for running: static files, database tables, starter data, first admin user.
# Used by render-build.sh (Render's Python runtime) and docker-entrypoint.sh (Docker). Every step is
# safe to repeat on each deploy or container start. Stops at the first error.
set -o errexit

python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Read text from any product PDF whose extraction never finished (e.g. the server restarted mid-way).
python manage.py reindex_product_pdfs || echo "PDF reindex skipped (will retry on the next deploy)."

# Starter categories (safe to repeat).
if [ "${SEED_CATEGORIES:-true}" = "true" ]; then
  python manage.py seed_categories
fi

# Create the first admin from environment variables (free hosting plans have no shell).
# Skipped once that user exists, so a redeploy never changes the password.
if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  if python manage.py shell -c "import sys; from django.contrib.auth import get_user_model as g; sys.exit(0 if g().objects.filter(username='${DJANGO_SUPERUSER_USERNAME}').exists() else 1)"; then
    echo "Admin user '${DJANGO_SUPERUSER_USERNAME}' already exists, leaving it unchanged."
  else
    python manage.py createsuperuser --noinput
  fi
fi
