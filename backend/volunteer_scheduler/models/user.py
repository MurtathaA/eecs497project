"""Login identities, independent of volunteer/contact records."""

from flask_login import UserMixin
from sqlalchemy import event, inspect
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from .common import RecordMixin, normalized_email, required_text


PASSWORD_HASH_METHOD = "scrypt:32768:8:1"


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
    password_hash = db.Column(db.Text, nullable=True)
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

    def set_password(self, password):
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise ValueError("Password must contain 12 to 128 characters")
        self.password_hash = generate_password_hash(password, method=PASSWORD_HASH_METHOD)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


@event.listens_for(User, "after_update")
def revoke_sessions_on_credential_or_status_change(mapper, connection, target):
    from .auth_session import AuthSession

    state = inspect(target)
    if state.attrs.password_hash.history.has_changes() or (state.attrs.status.history.has_changes() and not target.is_active):
        connection.execute(db.delete(AuthSession).where(AuthSession.user_id == target.id))
