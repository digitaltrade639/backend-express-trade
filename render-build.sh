#!/usr/bin/env bash
# Build step for Render's Python runtime (see render.yaml). Stops at the first error.
set -o errexit

pip install -r requirements.txt
./deploy/bootstrap.sh
