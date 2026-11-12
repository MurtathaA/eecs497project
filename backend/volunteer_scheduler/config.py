"""Configuration evaluated for each app so environment overrides stay isolated."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_URI = f"sqlite:///{PROJECT_ROOT / 'var' / 'volunteer_desk.sqlite3'}"


def load_config():
    """Read deployment settings without embedding production credentials."""
    return {
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev"),
        "SQLALCHEMY_DATABASE_URI": os.environ.get(
            "SQLALCHEMY_DATABASE_URI", DEFAULT_DATABASE_URI
        ),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("SESSION_COOKIE_SECURE", "false").lower()
        == "true",
    }
