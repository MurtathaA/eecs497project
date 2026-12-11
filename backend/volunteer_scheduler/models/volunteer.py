"""Contact groupings, schedulable individuals, and explicit delegated access."""

from ..extensions import db
from .common import NameMixin, RecordMixin, UTCDateTime


class ContactAccount(NameMixin, RecordMixin, db.Model):
    __tablename__ = "contact_accounts"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "id", name="uq_contacts_organization_id"),
        db.CheckConstraint("length(trim(name)) > 0", name="ck_contacts_name"),
        db.CheckConstraint("revision > 0", name="ck_contacts_revision"),
        db.Index("uq_contacts_creation_key", "organization_id", "creation_key", unique=True),
    )

    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    creation_key = db.Column(db.String(36), nullable=True)
    creation_fingerprint = db.Column(db.String(64), nullable=True)
    __mapper_args__ = {"version_id_col": revision}

    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False, index=True)
    email = db.Column(db.String(320))
    phone = db.Column(db.String(40))
    organization = db.relationship("Organization", viewonly=True)
    volunteer_profiles = db.relationship("VolunteerProfile", viewonly=True)


class VolunteerProfile(NameMixin, RecordMixin, db.Model):
    __tablename__ = "volunteer_profiles"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "id", name="uq_profiles_organization_id"),
        db.ForeignKeyConstraint(["organization_id", "contact_account_id"],
                                ["contact_accounts.organization_id", "contact_accounts.id"],
                                name="fk_profiles_scoped_contact", ondelete="RESTRICT", onupdate="RESTRICT"),
        db.CheckConstraint("length(trim(name)) > 0", name="ck_profiles_name"),
        db.CheckConstraint("revision > 0", name="ck_profiles_revision"),
        db.Index("uq_profiles_creation_key", "organization_id", "creation_key", unique=True),
        db.CheckConstraint("status IN ('active', 'inactive')", name="ck_profiles_status"),
        db.Index("ix_profiles_organization_contact", "organization_id", "contact_account_id"),
    )

    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    creation_key = db.Column(db.String(36), nullable=True)
    creation_fingerprint = db.Column(db.String(64), nullable=True)
    __mapper_args__ = {"version_id_col": revision}

    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False)
    contact_account_id = db.Column(db.String(36), nullable=True)
    email = db.Column(db.String(320))
    phone = db.Column(db.String(40))
    notes = db.Column(db.Text)
    preferred_roles = db.Column(db.JSON, nullable=False, default=list, server_default="[]")
    email_notifications = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    sms_notifications = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    status = db.Column(db.String(20), nullable=False, default="active", server_default="active")
    organization = db.relationship("Organization", foreign_keys=[organization_id], viewonly=True)
    contact_account = db.relationship("ContactAccount", viewonly=True)
    profile_access = db.relationship("ProfileAccess", viewonly=True)


class ProfileAccess(RecordMixin, db.Model):
    __tablename__ = "profile_access"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "user_id"],
                                ["organization_memberships.organization_id", "organization_memberships.user_id"],
                                name="fk_access_scoped_membership", ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "volunteer_profile_id"],
                                ["volunteer_profiles.organization_id", "volunteer_profiles.id"],
                                name="fk_access_scoped_profile", ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("user_id", "volunteer_profile_id", name="uq_access_user_profile"),
        db.Index("ix_access_organization_user", "organization_id", "user_id"),
        db.Index("ix_access_organization_profile", "organization_id", "volunteer_profile_id"),
    )

    organization_id = db.Column(db.String(36), nullable=False)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False)
    volunteer_profile_id = db.Column(db.String(36), nullable=False)
    user = db.relationship("User", viewonly=True)
    membership = db.relationship("OrganizationMembership", viewonly=True)
    volunteer_profile = db.relationship("VolunteerProfile", viewonly=True)


class ProfileAccessDecision(RecordMixin, db.Model):
    __tablename__='profile_access_decisions'
    __table_args__=(
        db.ForeignKeyConstraint(['organization_id','user_id'],['organization_memberships.organization_id','organization_memberships.user_id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','actor_id'],['organization_memberships.organization_id','organization_memberships.user_id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','volunteer_id'],['volunteer_profiles.organization_id','volunteer_profiles.id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.CheckConstraint("action IN ('grant','revoke')",name='ck_access_decision_action'),
    )
    organization_id=db.Column(db.String(36),nullable=False)
    user_id=db.Column(db.String(36),nullable=False)
    actor_id=db.Column(db.String(36),nullable=False)
    volunteer_id=db.Column(db.String(36),nullable=False)
    action=db.Column(db.String(10),nullable=False)


class VolunteerRequest(RecordMixin, db.Model):
    __tablename__='volunteer_requests'
    __table_args__=(
        db.ForeignKeyConstraint(['organization_id','event_id','role_id'],['event_roles.organization_id','event_roles.event_id','event_roles.id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','volunteer_id'],['volunteer_profiles.organization_id','volunteer_profiles.id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','requested_by_user_id'],['organization_memberships.organization_id','organization_memberships.user_id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','withdrawn_by_user_id'],['organization_memberships.organization_id','organization_memberships.user_id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        db.UniqueConstraint('organization_id','creation_key',name='uq_volunteer_request_key'),
        db.CheckConstraint("status IN ('requested','withdrawn')",name='ck_request_status'),
        db.CheckConstraint('revision > 0',name='ck_request_revision'),
    )
    organization_id=db.Column(db.String(36),nullable=False)
    event_id=db.Column(db.String(36),nullable=False)
    role_id=db.Column(db.String(36),nullable=False)
    volunteer_id=db.Column(db.String(36),nullable=False)
    requested_by_user_id=db.Column(db.String(36),nullable=False)
    withdrawn_by_user_id=db.Column(db.String(36),nullable=True)
    creation_key=db.Column(db.String(64),nullable=False)
    creation_fingerprint=db.Column(db.String(64),nullable=False)
    status=db.Column(db.String(12),nullable=False,default='requested',server_default='requested')
    revision=db.Column(db.Integer,nullable=False,default=1,server_default='1')
    __mapper_args__={'version_id_col':revision}
    withdrawn_at=db.Column(UTCDateTime())


db.Index('uq_active_volunteer_request',VolunteerRequest.organization_id,VolunteerRequest.event_id,VolunteerRequest.role_id,VolunteerRequest.volunteer_id,unique=True,
    sqlite_where=VolunteerRequest.status=='requested',postgresql_where=VolunteerRequest.status=='requested')
