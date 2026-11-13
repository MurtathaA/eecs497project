"""Same-day local events interpreted only in their organization's timezone."""

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import event as sqlalchemy_event, select
from sqlalchemy.orm import validates

from ..extensions import db
from .common import NameMixin, RecordMixin


def local_to_utc(value, timezone_name):
    """Reject DST gaps and overlaps instead of silently choosing an offset."""
    zone = ZoneInfo(timezone_name)
    candidates = set()
    for fold in (0, 1):
        candidate = value.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if candidate.astimezone(zone).replace(tzinfo=None) == value:
            candidates.add(candidate)
    if len(candidates) != 1:
        raise ValueError("Event time is nonexistent or ambiguous in the organization timezone")
    return candidates.pop()


class Event(NameMixin, RecordMixin, db.Model):
    __tablename__ = "events"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "id", name="uq_events_organization_id"),
        db.CheckConstraint("revision > 0", name="ck_events_revision"),
        db.Index("uq_events_creation_key", "organization_id", "creation_key", unique=True),
        db.CheckConstraint("length(trim(name)) > 0", name="ck_events_name"),
        db.CheckConstraint("status IN ('draft', 'open', 'cancelled')", name="ck_events_status"),
        db.CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_events_priority"),
        db.CheckConstraint("end_time > start_time", name="ck_events_time_order"),
        db.Index("ix_events_organization_date", "organization_id", "date"),
    )

    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    creation_key = db.Column(db.String(64), nullable=True)
    creation_fingerprint = db.Column(db.String(64), nullable=True)
    __mapper_args__ = {"version_id_col": revision}

    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="RESTRICT", onupdate="RESTRICT"), nullable=False)
    description = db.Column(db.Text)
    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    location = db.Column(db.String(300))
    status = db.Column(db.String(20), nullable=False, default="draft", server_default="draft")
    priority = db.Column(db.String(20), nullable=False, default="medium", server_default="medium")
    organization = db.relationship("Organization", viewonly=True)
    roles = db.relationship("EventRole", viewonly=True)

    @validates("date")
    def validate_date(self, key, value):
        if not isinstance(value, date) or isinstance(value, datetime):
            raise ValueError("Event date must be a calendar date")
        return value

    @validates("start_time", "end_time")
    def validate_time(self, key, value):
        if not isinstance(value, time) or value.tzinfo is not None:
            raise ValueError("Event time must be a local time without a timezone offset")
        return value

    def utc_interval(self):
        """Resolve a persisted event using its organization, never the host timezone."""
        if self.end_time <= self.start_time:
            raise ValueError("Event end must follow start on the same local date")
        return tuple(local_to_utc(datetime.combine(self.date, value), self.organization.timezone)
                     for value in (self.start_time, self.end_time))


class EventRole(NameMixin, RecordMixin, db.Model):
    __tablename__ = "event_roles"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "id", name="uq_roles_organization_id"),
        db.Index("uq_roles_event_identity", "organization_id", "event_id", "id", unique=True),
        db.ForeignKeyConstraint(["organization_id", "event_id"],
                                ["events.organization_id", "events.id"],
                                name="fk_roles_scoped_event", ondelete="RESTRICT", onupdate="RESTRICT"),
        db.CheckConstraint("length(trim(name)) > 0", name="ck_roles_name"),
        db.CheckConstraint("required_count > 0 AND required_count = CAST(required_count AS INTEGER)", name="ck_roles_positive_count"),
        db.Index("ix_roles_organization_event", "organization_id", "event_id"),
    )

    organization_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)
    required_count = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text)
    eligibility_description = db.Column(db.Text, nullable=True)
    eligibility_reviewed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    event = db.relationship("Event", viewonly=True)

    @validates("required_count")
    def validate_required_count(self, key, value):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError("Required count must be a positive integer")
        return value


# ORM writes validate DST semantics; raw SQL still receives the portable DB checks.


@sqlalchemy_event.listens_for(Event, "before_insert")
@sqlalchemy_event.listens_for(Event, "before_update")
def validate_local_event(mapper, connection, target):
    from .organization import Organization

    zone = connection.execute(
        select(Organization.timezone).where(Organization.id == target.organization_id)
    ).scalar_one_or_none()
    if zone is not None and target.date is not None:
        for value in (target.start_time, target.end_time):
            if value is not None:
                local_to_utc(datetime.combine(target.date, value), zone)
