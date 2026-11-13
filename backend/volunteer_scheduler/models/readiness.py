"""Relational availability and coordinator-attested qualifications."""
from ..extensions import db
from .common import NameMixin, RecordMixin


class AvailabilityDay(RecordMixin, db.Model):
    __tablename__ = "availability_days"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "volunteer_id"], ["volunteer_profiles.organization_id", "volunteer_profiles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "id", name="uq_availability_day_scope"),
        db.UniqueConstraint("organization_id", "volunteer_id", "weekday", name="uq_availability_weekday"),
        db.UniqueConstraint("organization_id", "volunteer_id", "date", name="uq_availability_date"),
        db.CheckConstraint("(weekday IS NOT NULL AND date IS NULL AND weekday BETWEEN 0 AND 6 AND weekday = CAST(weekday AS INTEGER)) OR (weekday IS NULL AND date IS NOT NULL)", name="ck_availability_day_kind"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)
    weekday = db.Column(db.Integer)
    date = db.Column(db.Date)
    intervals = db.relationship("AvailabilityInterval", viewonly=True)


class AvailabilityInterval(RecordMixin, db.Model):
    __tablename__ = "availability_intervals"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "day_id"], ["availability_days.organization_id", "availability_days.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.CheckConstraint("end_time > start_time", name="ck_availability_interval_order"),
        db.UniqueConstraint("organization_id", "day_id", "start_time", "end_time", name="uq_availability_interval"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    day_id = db.Column(db.String(36), nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)


class Qualification(NameMixin, RecordMixin, db.Model):
    __tablename__ = "qualifications"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "id", name="uq_qualifications_scope"),
        db.UniqueConstraint("organization_id", "normalized_name", name="uq_qualifications_name"),
        db.Index("uq_qualifications_creation_key", "organization_id", "creation_key", unique=True),
        db.CheckConstraint("length(trim(name)) > 0 AND length(trim(normalized_name)) > 0", name="ck_qualification_name"),
        db.CheckConstraint("revision > 0", name="ck_qualification_revision"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    normalized_name = db.Column(db.String(600), nullable=False)
    description = db.Column(db.Text)
    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    creation_key = db.Column(db.String(64))
    creation_fingerprint = db.Column(db.String(64))
    __mapper_args__ = {"version_id_col": revision}


class VolunteerQualification(RecordMixin, db.Model):
    __tablename__ = "volunteer_qualifications"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "volunteer_id"], ["volunteer_profiles.organization_id", "volunteer_profiles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "qualification_id"], ["qualifications.organization_id", "qualifications.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "volunteer_id", "qualification_id", name="uq_volunteer_qualification"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)
    qualification_id = db.Column(db.String(36), nullable=False)


class RoleQualification(RecordMixin, db.Model):
    __tablename__ = "role_qualifications"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "role_id"], ["event_roles.organization_id", "event_roles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "qualification_id"], ["qualifications.organization_id", "qualifications.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "role_id", "qualification_id", name="uq_role_qualification"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    role_id = db.Column(db.String(36), nullable=False)
    qualification_id = db.Column(db.String(36), nullable=False)
