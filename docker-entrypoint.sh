#!/usr/bin/env bash
# Container start: prepare the app (static files, migrations, first admin), then run the command
# (by default gunicorn, see the Dockerfile). Stops, and the container exits, if preparation fails.
set -o errexit

./deploy/bootstrap.sh
exec "$@"
