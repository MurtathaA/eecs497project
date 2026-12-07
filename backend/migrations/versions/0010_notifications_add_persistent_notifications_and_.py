"""Add persistent notifications and communication preferences

Revision ID: 0010_notifications
Revises: 0009_portal
Create Date: 2026-12-07 01:43:44.830675

"""
from alembic import op, context
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0010_notifications'
down_revision = '0009_portal'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('notification_contexts',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('type', sa.String(length=40), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('entries', sa.JSON(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_notification_context_scope')
    )
    with op.batch_alter_table('notification_contexts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notification_contexts_organization_id'), ['organization_id'], unique=False)

    op.create_table('notification_settings',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('preferences', sa.JSON(), nullable=False),
    sa.CheckConstraint('revision > 0', name='ck_notification_settings_revision'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.create_table('notification_templates',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('type', sa.String(length=40), nullable=False),
    sa.Column('subject', sa.String(length=200), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('revision > 0', name='ck_notification_template_revision'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_notification_template_scope')
    )
    with op.batch_alter_table('notification_templates', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notification_templates_organization_id'), ['organization_id'], unique=False)

    op.create_table('notifications',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('created_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('authorized_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('authorized_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('type', sa.String(length=40), nullable=False),
    sa.Column('subject', sa.String(length=200), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('related_event_ids', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=25), server_default='draft', nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('creation_key', sa.String(length=36), nullable=False),
    sa.Column('creation_fingerprint', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("status IN ('draft','pending','sending','accepted','delivered','partially_failed','failed','simulated','cancelled','uncertain')", name='ck_notification_status'),
    sa.CheckConstraint('revision > 0', name='ck_notification_revision'),
    sa.ForeignKeyConstraint(['organization_id', 'authorized_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'created_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'creation_key', name='uq_notification_creation_key'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_notification_scope')
    )
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_notifications_organization_id'), ['organization_id'], unique=False)

    op.create_table('notification_actions',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('notification_id', sa.String(length=36), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'notification_id'], ['notifications.organization_id', 'notifications.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('notification_deliveries',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('notification_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_name', sa.String(length=200), nullable=False),
    sa.Column('channel', sa.String(length=10), nullable=False),
    sa.Column('destination', sa.String(length=320), nullable=True),
    sa.Column('subject', sa.Text(), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('mode', sa.String(length=15), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('detail', sa.String(length=300), nullable=True),
    sa.Column('provider_id', sa.String(length=100), nullable=True),
    sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("channel IN ('email','sms')", name='ck_notification_channel'),
    sa.CheckConstraint("mode IN ('simulation','live')", name='ck_notification_mode'),
    sa.CheckConstraint("status IN ('pending','sending','accepted','delivered','failed','blocked','simulated','cancelled','uncertain')", name='ck_notification_delivery_status'),
    sa.ForeignKeyConstraint(['organization_id', 'notification_id'], ['notifications.organization_id', 'notifications.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('notification_id', 'volunteer_id', 'channel', name='uq_notification_recipient_channel'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_notification_delivery_scope')
    )
    with op.batch_alter_table('notification_deliveries', schema=None) as batch_op:
        batch_op.create_index('ix_notification_delivery_queue', ['status', 'notification_id'], unique=False)

    op.create_table('notification_attempts',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('delivery_id', sa.String(length=36), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('detail', sa.String(length=300), nullable=True),
    sa.Column('provider_id', sa.String(length=100), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'delivery_id'], ['notification_deliveries.organization_id', 'notification_deliveries.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    # Native ADD COLUMN avoids rebuilding this referenced parent table on SQLite.
    op.add_column('volunteer_profiles', sa.Column('email_notifications', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column('volunteer_profiles', sa.Column('sms_notifications', sa.Boolean(), server_default=sa.false(), nullable=False))



def downgrade():
    tables = ('organizations', 'users', 'volunteer_profiles', 'notifications',
              'notification_contexts', 'notification_templates', 'notification_settings')
    if context.is_offline_mode() or any(op.get_bind().execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first() for table in tables):
        raise RuntimeError('Refusing to downgrade populated notification or organization data')
    with op.batch_alter_table('volunteer_profiles', schema=None) as batch_op:
        batch_op.drop_column('sms_notifications')
        batch_op.drop_column('email_notifications')

    op.drop_table('notification_attempts')
    with op.batch_alter_table('notification_deliveries', schema=None) as batch_op:
        batch_op.drop_index('ix_notification_delivery_queue')

    op.drop_table('notification_deliveries')
    op.drop_table('notification_actions')
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_notifications_organization_id'))

    op.drop_table('notifications')
    with op.batch_alter_table('notification_templates', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_notification_templates_organization_id'))

    op.drop_table('notification_templates')
    op.drop_table('notification_settings')
    with op.batch_alter_table('notification_contexts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_notification_contexts_organization_id'))

    op.drop_table('notification_contexts')
