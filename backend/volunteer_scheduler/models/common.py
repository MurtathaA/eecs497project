"""Shared persistence conventions and small domain validators."""

from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import DateTime
from sqlalchemy.orm import validates
from sqlalchemy.types import TypeDecorator

from ..extensions import db


def utc_now():
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Return aware UTC timestamps, including when SQLite drops timezone data."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must be timezone-aware")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def required_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A nonblank name is required")
    return value.strip()


def normalized_email(value):
    if not isinstance(value, str):
        raise ValueError("An email address is required")
    value = value.strip().lower()
    if not value.isascii() or value.count("@") != 1 or any(c.isspace() for c in value):
        raise ValueError("Use an ASCII email address")
    if not all(value.split("@")) or len(value) > 320:
        raise ValueError("Invalid email address")
    return value


def timezone_name(value):
    if not isinstance(value, str) or value in {"localtime", "posixrules"} or value.startswith(("posix/", "right/")):
        raise ValueError("Use a valid IANA timezone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise ValueError("Use a valid IANA timezone") from error
    return value


class RecordMixin:
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid4()))
    created_at = db.Column(UTCDateTime(), nullable=False, default=utc_now,
                           server_default=db.func.current_timestamp())
    updated_at = db.Column(UTCDateTime(), nullable=False, default=utc_now,
                           onupdate=utc_now, server_default=db.func.current_timestamp())


class NameMixin:
    name = db.Column(db.String(200), nullable=False)

    @validates("name")
    def validate_name(self, key, value):
        return required_text(value)
