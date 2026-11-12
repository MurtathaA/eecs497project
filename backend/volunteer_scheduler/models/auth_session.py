"""Revocable login sessions; only a digest of the random cookie token is stored."""

from ..extensions import db
from .common import UTCDateTime, utc_now


class AuthSession(db.Model):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        db.CheckConstraint("expires_at > created_at", name="ck_auth_sessions_expiry"),
    )

    token_hash = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False, index=True,
    )
    created_at = db.Column(UTCDateTime(), nullable=False, default=utc_now,
                           server_default=db.func.current_timestamp())
    expires_at = db.Column(UTCDateTime(), nullable=False, index=True)
