"""Small Render instance; never run migrations from worker lifecycle hooks."""
import os

bind = f"0.0.0.0:{int(os.environ.get('PORT', '10000'))}"
workers = 2
worker_class = 'gthread'
threads = 2
timeout = 120
graceful_timeout = 30
accesslog = '-'
errorlog = '-'
loglevel = 'info'
capture_output = True
# No query strings, headers, cookies, request bodies or credentials in access logs.
access_log_format = '%(m)s %(U)s %(s)s %(L)s'
# Werkzeug handles the explicitly configured proxy hop; ignore Gunicorn's defaults.
forwarded_allow_ips = ''
