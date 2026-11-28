#!/usr/bin/env bash
# Run on the VPS as user `etpl` from /srv/etpl/app after `git pull`.
set -euo pipefail
export DJANGO_SETTINGS_MODULE=config.settings.prod
set -a; . /srv/etpl/.env; set +a
/srv/etpl/venv/bin/pip install -r requirements.txt
/srv/etpl/venv/bin/python manage.py migrate --noinput
/srv/etpl/venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart etpl
