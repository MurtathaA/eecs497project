"""Configuration evaluated for each app so environment overrides stay isolated."""

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from limits import parse_many

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_URI = f"sqlite:///{PROJECT_ROOT / 'var' / 'volunteer_desk.sqlite3'}"


def load_config():
    environment = os.environ.get("APP_ENV", "development").lower()
    production = environment == "production"
    hosts = os.environ.get("TRUSTED_HOSTS", "")
    return {
        "APP_ENV": environment,
        "SECRET_KEY": os.environ.get("SECRET_KEY") if production else os.environ.get("SECRET_KEY", "dev"),
        "SQLALCHEMY_DATABASE_URI": os.environ.get("SQLALCHEMY_DATABASE_URI", DEFAULT_DATABASE_URI),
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
        "RATELIMIT_STORAGE_URI": os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
        "RATELIMIT_HEADERS_ENABLED": True,
        "RATELIMIT_SWALLOW_ERRORS": False,
        "RATELIMIT_IN_MEMORY_FALLBACK_ENABLED": False,
        "MAX_CONTENT_LENGTH": 1024 * 1024,
    }


def validate_config(app):
    if app.config["APP_ENV"] not in {"development", "testing", "production"}:
        raise ValueError("APP_ENV must be development, testing, or production")
    login_limits = parse_many(app.config["LOGIN_RATE_LIMIT"])
    if not login_limits or any(limit.amount <= 0 for limit in login_limits):
        raise ValueError("LOGIN_RATE_LIMIT must define a positive authentication limit")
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
