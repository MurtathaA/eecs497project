"""Organization boundaries and explicit membership records."""

from sqlalchemy.orm import validates

from ..extensions import db
from .common import NameMixin, RecordMixin, timezone_name


class Organization(NameMixin, RecordMixin, db.Model):
    __tablename__ = "organizations"
    __table_args__ = (
        db.CheckConstraint("length(trim(name)) > 0", name="ck_organizations_name"),
        db.CheckConstraint("length(trim(timezone)) > 0", name="ck_organizations_timezone"),
        db.CheckConstraint("revision > 0", name="ck_organizations_revision"),
    )

    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": revision}

    owner_user_id = db.Column(db.String(36), db.ForeignKey("users.id"))
    fairness_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    description = db.Column(db.Text)
    email = db.Column(db.String(320))
    phone = db.Column(db.String(40))
    location = db.Column(db.String(300))
    timezone = db.Column(db.String(100), nullable=False)
    memberships = db.relationship("OrganizationMembership", viewonly=True)
    contact_accounts = db.relationship("ContactAccount", viewonly=True)
    volunteer_profiles = db.relationship("VolunteerProfile", viewonly=True)
    events = db.relationship("Event", viewonly=True)

    @validates("timezone")
    def validate_timezone(self, key, value):
        return timezone_name(value)


class OrganizationMembership(RecordMixin, db.Model):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "user_id", name="uq_memberships_organization_user"),
        db.CheckConstraint("role IN ('coordinator', 'volunteer')", name="ck_memberships_role"),
        db.CheckConstraint("status IN ('active', 'inactive')", name="ck_memberships_status"),
    )

    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", server_default="active")
    organization = db.relationship("Organization", viewonly=True)
    user = db.relationship("User", viewonly=True)
