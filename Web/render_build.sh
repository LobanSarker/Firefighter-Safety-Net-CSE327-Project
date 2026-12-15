#!/usr/bin/env bash
# Build step on Render (see render.yaml). Runs from the repository root on every deploy.
#   1. install the Python packages
#   2. collect CSS/JS/images for WhiteNoise to serve
#   3. update the database tables
#   4. only when LOAD_DEMO_DATA=True: load the demo sites/alerts/incidents and the demo
#      accounts (both need --force, because Render runs with DEBUG=False).
#      This puts the demo records back to their starting state, so set
#      it to True for the first deploy (or before a demo) and back to False afterwards.
set -o errexit

pip install -r requirements.txt

cd Web
python manage.py collectstatic --noinput
python manage.py migrate --noinput

if [ "${LOAD_DEMO_DATA:-False}" = "True" ]; then
  python manage.py seed_demo_data --force
  python manage.py setup_demo_accounts --force
fi
