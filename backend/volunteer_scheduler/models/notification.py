"""Persistent communications, recipient outbox, attempts and workflow snapshots."""
from ..extensions import db
from .common import RecordMixin, UTCDateTime


class NotificationSettings(db.Model):
    __tablename__ = 'notification_settings'
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='RESTRICT'), primary_key=True)
    revision = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    preferences = db.Column(db.JSON, nullable=False)
    __table_args__ = (db.CheckConstraint('revision > 0', name='ck_notification_settings_revision'),)


class NotificationTemplate(RecordMixin, db.Model):
    __tablename__ = 'notification_templates'
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='RESTRICT'), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    type = db.Column(db.String(40), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    revision = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    __table_args__ = (db.UniqueConstraint('organization_id', 'id', name='uq_notification_template_scope'),
                     db.CheckConstraint('revision > 0', name='ck_notification_template_revision'))


class NotificationContext(RecordMixin, db.Model):
    __tablename__ = 'notification_contexts'
    organization_id = db.Column(db.String(36), db.ForeignKey('organizations.id', ondelete='RESTRICT'), nullable=False, index=True)
    type = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(300), nullable=False)
    entries = db.Column(db.JSON, nullable=False)
    __table_args__ = (db.UniqueConstraint('organization_id', 'id', name='uq_notification_context_scope'),)


class Notification(RecordMixin, db.Model):
    __tablename__ = 'notifications'
    organization_id = db.Column(db.String(36), nullable=False, index=True)
    created_by_user_id = db.Column(db.String(36), nullable=False)
    authorized_by_user_id = db.Column(db.String(36))
    authorized_at = db.Column(UTCDateTime())
    type = db.Column(db.String(40), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    payload = db.Column(db.JSON, nullable=False)
    related_event_ids = db.Column(db.JSON, nullable=False, default=list)
    status = db.Column(db.String(25), nullable=False, default='draft', server_default='draft')
    revision = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    creation_key = db.Column(db.String(36), nullable=False)
    creation_fingerprint = db.Column(db.String(64), nullable=False)
    __table_args__ = (
        db.UniqueConstraint('organization_id', 'id', name='uq_notification_scope'),
        db.UniqueConstraint('organization_id', 'creation_key', name='uq_notification_creation_key'),
        db.ForeignKeyConstraint(['organization_id', 'created_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], ondelete='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id', 'authorized_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], ondelete='RESTRICT'),
        db.CheckConstraint("status IN ('draft','pending','sending','accepted','delivered','partially_failed','failed','simulated','cancelled','uncertain')", name='ck_notification_status'),
        db.CheckConstraint('revision > 0', name='ck_notification_revision'),
    )


class NotificationDelivery(RecordMixin, db.Model):
    __tablename__ = 'notification_deliveries'
    organization_id = db.Column(db.String(36), nullable=False)
    notification_id = db.Column(db.String(36), nullable=False)
    volunteer_id = db.Column(db.String(36), nullable=False)
    volunteer_name = db.Column(db.String(200), nullable=False)
    channel = db.Column(db.String(10), nullable=False)
    destination = db.Column(db.String(320))
    subject = db.Column(db.Text, nullable=False)
    message = db.Column(db.Text, nullable=False)
    mode = db.Column(db.String(15), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    detail = db.Column(db.String(300))
    provider_id = db.Column(db.String(100))
    claimed_at = db.Column(UTCDateTime())
    completed_at = db.Column(UTCDateTime())
    __table_args__ = (
        db.UniqueConstraint('organization_id', 'id', name='uq_notification_delivery_scope'),
        db.UniqueConstraint('notification_id', 'volunteer_id', 'channel', name='uq_notification_recipient_channel'),
        db.ForeignKeyConstraint(['organization_id', 'notification_id'], ['notifications.organization_id', 'notifications.id'], ondelete='RESTRICT'),
        db.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
        db.CheckConstraint("channel IN ('email','sms')", name='ck_notification_channel'),
        db.CheckConstraint("mode IN ('simulation','live')", name='ck_notification_mode'),
        db.CheckConstraint("status IN ('pending','sending','accepted','delivered','failed','blocked','simulated','cancelled','uncertain')", name='ck_notification_delivery_status'),
        db.Index('ix_notification_delivery_queue', 'status', 'notification_id'),
    )


class NotificationAttempt(RecordMixin, db.Model):
    __tablename__ = 'notification_attempts'
    organization_id = db.Column(db.String(36), nullable=False)
    delivery_id = db.Column(db.String(36), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    detail = db.Column(db.String(300))
    provider_id = db.Column(db.String(100))
    completed_at = db.Column(UTCDateTime())
    __table_args__ = (db.ForeignKeyConstraint(['organization_id', 'delivery_id'], ['notification_deliveries.organization_id', 'notification_deliveries.id'], ondelete='RESTRICT'),)


class NotificationAction(RecordMixin, db.Model):
    __tablename__ = 'notification_actions'
    organization_id = db.Column(db.String(36), nullable=False)
    notification_id = db.Column(db.String(36), nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False)
    __table_args__ = (db.ForeignKeyConstraint(['organization_id', 'notification_id'], ['notifications.organization_id', 'notifications.id'], ondelete='RESTRICT'),)
