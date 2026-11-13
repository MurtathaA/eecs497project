"""Add volunteer requests and access decisions

Revision ID: 0009_portal
Revises: 0008_workflow
Create Date: 2026-11-12 23:45:40.674254

"""
from alembic import op, context
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0009_portal'
down_revision = '0008_workflow'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('profile_access_decisions',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('actor_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('action', sa.String(length=10), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("action IN ('grant','revoke')", name='ck_access_decision_action'),
    sa.ForeignKeyConstraint(['organization_id', 'actor_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('volunteer_requests',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('role_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('requested_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('withdrawn_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('creation_key', sa.String(length=64), nullable=False),
    sa.Column('creation_fingerprint', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=12), server_default='requested', nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('withdrawn_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("status IN ('requested','withdrawn')", name='ck_request_status'),
    sa.CheckConstraint('revision > 0', name='ck_request_revision'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id', 'role_id'], ['event_roles.organization_id', 'event_roles.event_id', 'event_roles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'requested_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'withdrawn_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'creation_key', name='uq_volunteer_request_key')
    )
    with op.batch_alter_table('volunteer_requests', schema=None) as batch_op:
        batch_op.create_index('uq_active_volunteer_request', ['organization_id', 'event_id', 'role_id', 'volunteer_id'], unique=True, sqlite_where=sa.text("status = 'requested'"), postgresql_where=sa.text("status = 'requested'"))



def downgrade():
    if context.is_offline_mode() or any(op.get_bind().execute(sa.text(f'SELECT id FROM {table} LIMIT 1')).first() for table in ('volunteer_requests','profile_access_decisions','schedule_drafts','scheduling_groups','event_roles')):
        raise RuntimeError('Refusing to downgrade populated volunteer or scheduling data')
    op.drop_table('volunteer_requests')
    op.drop_table('profile_access_decisions')
