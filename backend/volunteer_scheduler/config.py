"""Configuration evaluated for each app so environment overrides stay isolated."""

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from limits import parse_many

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_URI = f"sqlite:///{PROJECT_ROOT / 'var' / 'volunteer_desk.sqlite3'}"


def database_uri(value):
    """Render URLs use PostgreSQL's standard scheme; explicitly select psycopg 3."""
    for scheme in ("postgres://", "postgresql://"):
        if isinstance(value, str) and value.startswith(scheme):
            return "postgresql+psycopg://" + value[len(scheme):]
    return value


def load_config():
    environment = os.environ.get("APP_ENV", "development").lower()
    production = environment == "production"
    hosts = os.environ.get("TRUSTED_HOSTS", "")
    public_origin = os.environ.get("PUBLIC_ORIGIN", "").rstrip("/")
    if not hosts:
        hosts = ",".join(filter(None, [os.environ.get("RENDER_EXTERNAL_HOSTNAME"), urlsplit(public_origin).hostname]))
    return {
        "APP_ENV": environment,
        "SECRET_KEY": os.environ.get("SECRET_KEY") if production else os.environ.get("SECRET_KEY", "dev"),
        "SQLALCHEMY_DATABASE_URI": database_uri(os.environ.get("SQLALCHEMY_DATABASE_URI") or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URI),
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True, "hide_parameters": True},
        "PUBLIC_ORIGIN": public_origin,
        "TRUST_PROXY": os.environ.get("TRUST_PROXY", "false").lower() == "true",
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SESSION_COOKIE_NAME": "__Host-volunteer_desk_session" if production else "volunteer_desk_session",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": production or os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
        "SESSION_COOKIE_PATH": "/",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        "SESSION_REFRESH_EACH_REQUEST": False,
        "SESSION_PROTECTION": "strong",
        "WTF_CSRF_TIME_LIMIT": 3600,
        "WTF_CSRF_METHODS": {"POST", "PUT", "PATCH", "DELETE"},
        "WTF_CSRF_HEADERS": ["X-CSRFToken"],
        "TRUSTED_HOSTS": [host.strip() for host in hosts.split(",") if host.strip()] or None,
        "LOGIN_RATE_LIMIT": os.environ.get("LOGIN_RATE_LIMIT", "10 per minute;100 per hour"),
        "REGISTRATION_RATE_LIMIT": os.environ.get("REGISTRATION_RATE_LIMIT", "5 per minute;20 per hour"),
        "NOTIFICATION_RATE_LIMIT": os.environ.get("NOTIFICATION_RATE_LIMIT", "20 per minute;200 per hour"),
        "REPORT_RATE_LIMIT": os.environ.get("REPORT_RATE_LIMIT", "30 per minute;300 per hour"),
        "NOTIFICATION_MODE": os.environ.get("NOTIFICATION_MODE", "simulation"),
        "SMTP_HOST": os.environ.get("SMTP_HOST", ""),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "587")),
        "SMTP_USERNAME": os.environ.get("SMTP_USERNAME", ""),
        "SMTP_PASSWORD": os.environ.get("SMTP_PASSWORD", ""),
        "SMTP_FROM_EMAIL": os.environ.get("SMTP_FROM_EMAIL", ""),
        "SMTP_FROM_NAME": os.environ.get("SMTP_FROM_NAME", "Volunteer Desk"),
        "SMTP_TLS": os.environ.get("SMTP_TLS", "starttls"),
        "TWILIO_ACCOUNT_SID": os.environ.get("TWILIO_ACCOUNT_SID", ""),
        "TWILIO_AUTH_TOKEN": os.environ.get("TWILIO_AUTH_TOKEN", ""),
        "TWILIO_FROM_NUMBER": os.environ.get("TWILIO_FROM_NUMBER", ""),
        "RATELIMIT_STORAGE_URI": os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        "RATELIMIT_HEADERS_ENABLED": True,
        "RATELIMIT_SWALLOW_ERRORS": False,
        "RATELIMIT_IN_MEMORY_FALLBACK_ENABLED": False,
        "MAX_CONTENT_LENGTH": 1024 * 1024,
    }


def validate_config(app):
    if app.config["APP_ENV"] not in {"development", "testing", "production"}:
        raise ValueError("APP_ENV must be development, testing, or production")
    for setting in ("LOGIN_RATE_LIMIT", "REGISTRATION_RATE_LIMIT", "NOTIFICATION_RATE_LIMIT", "REPORT_RATE_LIMIT"):
        auth_limits = parse_many(app.config[setting])
        if not auth_limits or any(limit.amount <= 0 for limit in auth_limits):
            raise ValueError(f"{setting} must define a positive authentication limit")
    if app.config['NOTIFICATION_MODE'] not in {'simulation', 'live'}:
        raise ValueError('NOTIFICATION_MODE must be simulation or live')
    if app.config['SMTP_TLS'] not in {'starttls', 'ssl'}:
        raise ValueError('SMTP_TLS must be starttls or ssl')
    if app.config["APP_ENV"] == "production":
        secret = app.config.get("SECRET_KEY")
        if not isinstance(secret, (str, bytes)) or len(secret) < 32:
            raise ValueError("Production requires a securely generated SECRET_KEY of at least 32 characters")
        if app.debug or os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true"}:
            raise ValueError("Production must not enable Flask debug mode")
        if (not app.config["SESSION_COOKIE_SECURE"] or not app.config["SESSION_COOKIE_HTTPONLY"]
                or app.config["SESSION_COOKIE_DOMAIN"] is not None
                or app.config["SESSION_COOKIE_SAMESITE"] not in {"Lax", "Strict"}
                or not app.config.get("WTF_CSRF_ENABLED", True)
                or not app.config.get("WTF_CSRF_CHECK_DEFAULT", True)
                or not app.config.get("WTF_CSRF_SSL_STRICT", True)
                or not {"POST", "PUT", "PATCH", "DELETE"}.issubset(app.config["WTF_CSRF_METHODS"])):
            raise ValueError("Production requires secure host-only cookies and CSRF protection")

        storage = urlsplit(app.config["RATELIMIT_STORAGE_URI"])
        if (storage.scheme not in {"redis", "rediss"} or not storage.hostname
                or not app.config.get("RATELIMIT_ENABLED", True)
                or app.config["RATELIMIT_SWALLOW_ERRORS"]
                or app.config["RATELIMIT_IN_MEMORY_FALLBACK_ENABLED"]):
            raise ValueError("Production requires a shared Redis rate-limit store with fail-closed behavior")

        if not app.testing:
            uri = str(app.config["SQLALCHEMY_DATABASE_URI"])
            if not uri.startswith("postgresql+psycopg://"):
                raise ValueError("Production requires a PostgreSQL database using psycopg")
            if not app.config["TRUSTED_HOSTS"]:
                raise ValueError("Production requires explicit TRUSTED_HOSTS or Render's hostname")
        origin = app.config["PUBLIC_ORIGIN"]
        if origin:
            parsed = urlsplit(origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
                raise ValueError("PUBLIC_ORIGIN must be a single HTTPS origin without path or credentials")
            if not app.config["TRUSTED_HOSTS"] or parsed.hostname not in app.config["TRUSTED_HOSTS"]:
                raise ValueError("TRUSTED_HOSTS must include PUBLIC_ORIGIN's hostname")
