"""Login identities, independent of volunteer/contact records."""

from flask_login import UserMixin
from sqlalchemy.orm import validates

from ..extensions import db
from .common import RecordMixin, normalized_email, required_text


class User(UserMixin, RecordMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.UniqueConstraint("email", name="uq_users_email"),
        db.CheckConstraint("length(trim(email)) > 0 AND email = lower(trim(email))",
                           name="ck_users_normalized_email"),
        db.CheckConstraint("length(trim(display_name)) > 0", name="ck_users_display_name"),
        db.CheckConstraint("status IN ('active', 'inactive')", name="ck_users_status"),
    )

    email = db.Column(db.String(320), nullable=False)
    display_name = db.Column(db.String(200), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", server_default="active")
    memberships = db.relationship("OrganizationMembership", viewonly=True)
    profile_access = db.relationship("ProfileAccess", viewonly=True)

    @property
    def is_active(self):
        return self.status == "active"

    @validates("email")
    def validate_email(self, key, value):
        return normalized_email(value)

    @validates("display_name")
    def validate_display_name(self, key, value):
        return required_text(value)
