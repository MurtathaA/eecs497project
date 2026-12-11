"""Scheduling inputs and distinct proposed/published decisions; no scheduling engine."""
from ..extensions import db
from .common import NameMixin, RecordMixin, UTCDateTime, utc_now


class SchedulingGroup(NameMixin, RecordMixin, db.Model):
    __tablename__ = "scheduling_groups"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "id", name="uq_groups_scope"),
        db.CheckConstraint("length(trim(name)) > 0", name="ck_groups_name"),
        db.CheckConstraint("revision > 0", name="ck_groups_revision"),
        db.Index("uq_groups_creation_key", "organization_id", "creation_key", unique=True),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    description = db.Column(db.Text)
    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    creation_key = db.Column(db.String(64))
    creation_fingerprint = db.Column(db.String(64))
    archived_at = db.Column(UTCDateTime())
    archived_member_ids = db.Column(db.JSON)
    __mapper_args__ = {"version_id_col": revision}


class SchedulingGroupMember(RecordMixin, db.Model):
    __tablename__ = "scheduling_group_members"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "group_id"], ["scheduling_groups.organization_id", "scheduling_groups.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "volunteer_id"], ["volunteer_profiles.organization_id", "volunteer_profiles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "volunteer_id", name="uq_group_one_per_volunteer"),
        db.Index("ix_group_members_scope", "organization_id", "group_id"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    group_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)


class ScheduleDraft(RecordMixin, db.Model):
    __tablename__ = "schedule_drafts"
    __table_args__ = (
        db.UniqueConstraint("organization_id", "id", name="uq_drafts_scope"),
        db.ForeignKeyConstraint(["organization_id", "created_by_user_id"], ["organization_memberships.organization_id", "organization_memberships.user_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "reviewed_by_user_id"], ["organization_memberships.organization_id", "organization_memberships.user_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.CheckConstraint("status IN ('draft', 'superseded', 'published')", name="ck_draft_status"),
        db.CheckConstraint("revision > 0", name="ck_draft_revision"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    created_by_user_id = db.Column(db.String(36), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft", server_default="draft")
    revision = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    optimizer_metadata = db.Column(db.JSON)
    input_snapshot = db.Column(db.JSON, nullable=False)
    input_fingerprint = db.Column(db.String(64), nullable=False)
    reviewed_by_user_id = db.Column(db.String(36))
    reviewed_at = db.Column(UTCDateTime())
    published_at = db.Column(UTCDateTime())
    __mapper_args__ = {"version_id_col": revision}


class ScheduleDraftEvent(RecordMixin, db.Model):
    __tablename__ = "schedule_draft_events"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "draft_id"], ["schedule_drafts.organization_id", "schedule_drafts.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "event_id"], ["events.organization_id", "events.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "draft_id", "event_id", name="uq_draft_event"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    draft_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)


class ProposedAssignment(RecordMixin, db.Model):
    __tablename__ = "proposed_assignments"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "draft_id", "event_id"], ["schedule_draft_events.organization_id", "schedule_draft_events.draft_id", "schedule_draft_events.event_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "event_id", "role_id"], ["event_roles.organization_id", "event_roles.event_id", "event_roles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "volunteer_id"], ["volunteer_profiles.organization_id", "volunteer_profiles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "draft_id", "event_id", "volunteer_id", name="uq_proposed_person_event"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    draft_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)
    role_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)


class PublishedAssignment(RecordMixin, db.Model):
    __tablename__ = "published_assignments"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "source_draft_id", "event_id"], ["schedule_draft_events.organization_id", "schedule_draft_events.draft_id", "schedule_draft_events.event_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "event_id", "role_id"], ["event_roles.organization_id", "event_roles.event_id", "event_roles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "volunteer_id"], ["volunteer_profiles.organization_id", "volunteer_profiles.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "published_by_user_id"], ["organization_memberships.organization_id", "organization_memberships.user_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.UniqueConstraint("organization_id", "event_id", "volunteer_id", name="uq_published_person_event"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    source_draft_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)
    role_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)
    published_by_user_id = db.Column(db.String(36), nullable=False)
    published_at = db.Column(UTCDateTime(), nullable=False, default=utc_now, server_default=db.func.current_timestamp())


class GroupSeparationOverride(RecordMixin, db.Model):
    __tablename__ = "group_separation_overrides"
    __table_args__ = (
        db.ForeignKeyConstraint(["organization_id", "draft_id", "event_id"], ["schedule_draft_events.organization_id", "schedule_draft_events.draft_id", "schedule_draft_events.event_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "group_id"], ["scheduling_groups.organization_id", "scheduling_groups.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.ForeignKeyConstraint(["organization_id", "acknowledged_by_user_id"], ["organization_memberships.organization_id", "organization_memberships.user_id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        db.CheckConstraint("stage IN ('draft', 'published')", name="ck_override_stage"),
        db.CheckConstraint("length(trim(reason)) > 0", name="ck_override_reason"),
        db.CheckConstraint("group_revision > 0", name="ck_override_group_revision"),
    )
    organization_id = db.Column(db.String(36), nullable=False)
    draft_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)
    group_id = db.Column(db.String(36), nullable=False)
    stage = db.Column(db.String(20), nullable=False)
    group_revision = db.Column(db.Integer, nullable=False)
    member_ids = db.Column(db.JSON, nullable=False)
    present_volunteer_ids = db.Column(db.JSON, nullable=False)
    acknowledged_by_user_id = db.Column(db.String(36), nullable=False)
    acknowledged_at = db.Column(UTCDateTime(), nullable=False, default=utc_now, server_default=db.func.current_timestamp())
    reason = db.Column(db.Text, nullable=False)
    revoked_at = db.Column(UTCDateTime())


db.Index("uq_active_draft_override", GroupSeparationOverride.organization_id, GroupSeparationOverride.draft_id, GroupSeparationOverride.group_id, GroupSeparationOverride.event_id, unique=True,
    sqlite_where=db.and_(GroupSeparationOverride.stage == "draft", GroupSeparationOverride.revoked_at.is_(None)), postgresql_where=db.and_(GroupSeparationOverride.stage == "draft", GroupSeparationOverride.revoked_at.is_(None)))
db.Index("uq_active_published_override", GroupSeparationOverride.organization_id, GroupSeparationOverride.group_id, GroupSeparationOverride.event_id, unique=True,
    sqlite_where=db.and_(GroupSeparationOverride.stage == "published", GroupSeparationOverride.revoked_at.is_(None)), postgresql_where=db.and_(GroupSeparationOverride.stage == "published", GroupSeparationOverride.revoked_at.is_(None)))


class EventExclusion(RecordMixin, db.Model):
    __tablename__ = 'event_exclusions'
    __table_args__ = (
        db.ForeignKeyConstraint(['organization_id','event_id'], ['events.organization_id','events.id'], ondelete='RESTRICT', onupdate='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id','other_event_id'], ['events.organization_id','events.id'], ondelete='RESTRICT', onupdate='RESTRICT'),
        db.UniqueConstraint('organization_id','event_id','other_event_id',name='uq_event_exclusion'),
        db.CheckConstraint('event_id < other_event_id',name='ck_exclusion_order'),
    )
    organization_id = db.Column(db.String(36),nullable=False)
    event_id = db.Column(db.String(36),nullable=False)
    other_event_id = db.Column(db.String(36),nullable=False)
