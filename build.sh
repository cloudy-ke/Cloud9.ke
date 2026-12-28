#!/usr/bin/env bash
# Render build step: install dependencies, collect static files, run migrations.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py bootstrap_prod_admin
