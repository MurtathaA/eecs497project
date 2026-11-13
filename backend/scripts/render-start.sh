#!/usr/bin/env bash
# Free Render services have no pre-deploy hook: migrate ONCE in the parent process.
set -euo pipefail
python -m flask --app volunteer_scheduler db upgrade
exec gunicorn --config gunicorn.conf.py 'volunteer_scheduler:create_app()'
