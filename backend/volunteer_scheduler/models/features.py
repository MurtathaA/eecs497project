"""Auditable, organization-scoped final-project feature records."""
from ..extensions import db
from .common import RecordMixin, UTCDateTime


class RecoveryCode(RecordMixin, db.Model):
    __tablename__ = 'recovery_codes'
    user_id = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False, index=True)
    code_hash = db.Column(db.String(64), nullable=False, unique=True)
    used_at = db.Column(UTCDateTime())


class Invitation(RecordMixin, db.Model):
    __tablename__ = 'invitations'
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='RESTRICT'), nullable=False, index=True)
    created_by_user_id = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    label = db.Column(db.String(200), nullable=False)
    profile_ids = db.Column(db.JSON, nullable=False)
    expires_at = db.Column(UTCDateTime(), nullable=False)
    revoked_at = db.Column(UTCDateTime())
    accepted_at = db.Column(UTCDateTime())
    accepted_by_user_id = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='RESTRICT'))


class ImportBatch(RecordMixin, db.Model):
    __tablename__ = 'import_batches'
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='RESTRICT'), nullable=False, index=True)
    created_by_user_id = db.Column(db.String(36), db.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    headers = db.Column(db.JSON, nullable=False)
    records = db.Column(db.JSON, nullable=False)
    preview = db.Column(db.JSON)
    preview_hash = db.Column(db.String(64))
    expires_at = db.Column(UTCDateTime(), nullable=False)
    completed_at = db.Column(UTCDateTime())
    summary = db.Column(db.JSON)


class CreditOutcome(RecordMixin, db.Model):
    __tablename__ = 'credit_outcomes'
    __table_args__ = (
        db.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], ondelete='RESTRICT'),
        db.UniqueConstraint('organization_id', 'event_id', 'volunteer_id', name='uq_credit_event_volunteer'),
        db.CheckConstraint("outcome IN ('earned','assigned','void')", name='ck_credit_outcome'),
    )
    organization_id = db.Column(db.String(36), nullable=False, index=True)
    event_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)
    outcome = db.Column(db.String(12), nullable=False)
    applied_delta = db.Column(db.Integer, nullable=False, default=0)
    eligibility = db.Column(db.JSON, nullable=False)
    source_draft_id = db.Column(db.String(36), db.ForeignKey('schedule_drafts.id', ondelete='RESTRICT'), nullable=False)


class CreditTransaction(RecordMixin, db.Model):
    __tablename__ = 'credit_transactions'
    __table_args__ = (
        db.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], ondelete='RESTRICT'),
        db.CheckConstraint('balance_after >= 0', name='ck_credit_nonnegative'),
    )
    organization_id = db.Column(db.String(36), nullable=False, index=True)
    volunteer_id = db.Column(db.String(36), nullable=False)
    event_id = db.Column(db.String(36), nullable=False)
    delta = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(500), nullable=False)
    source_draft_id = db.Column(db.String(36), db.ForeignKey('schedule_drafts.id', ondelete='RESTRICT'), nullable=False)
