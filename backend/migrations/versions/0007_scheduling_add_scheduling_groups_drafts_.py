"""Add scheduling groups drafts assignments and decisions

Revision ID: 0007_scheduling
Revises: 0006_readiness
Create Date: 2026-11-12 23:06:41.666212

"""
from alembic import op, context
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0007_scheduling'
down_revision = '0006_readiness'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('event_roles', schema=None) as batch_op:
        batch_op.create_index('uq_roles_event_identity', ['organization_id', 'event_id', 'id'], unique=True)

    op.create_table('scheduling_groups',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('creation_key', sa.String(length=64), nullable=True),
    sa.Column('creation_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('archived_member_ids', sa.JSON(), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_groups_name'),
    sa.CheckConstraint('revision > 0', name='ck_groups_revision'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_groups_scope')
    )
    with op.batch_alter_table('scheduling_groups', schema=None) as batch_op:
        batch_op.create_index('uq_groups_creation_key', ['organization_id', 'creation_key'], unique=True)

    op.create_table('schedule_drafts',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('created_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('input_snapshot', sa.JSON(), nullable=False),
    sa.Column('input_fingerprint', sa.String(length=64), nullable=False),
    sa.Column('reviewed_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("status IN ('draft', 'superseded', 'published')", name='ck_draft_status'),
    sa.CheckConstraint('revision > 0', name='ck_draft_revision'),
    sa.ForeignKeyConstraint(['organization_id', 'created_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'reviewed_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_drafts_scope')
    )
    op.create_table('schedule_draft_events',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('draft_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'draft_id'], ['schedule_drafts.organization_id', 'schedule_drafts.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'draft_id', 'event_id', name='uq_draft_event')
    )
    op.create_table('scheduling_group_members',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('group_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'group_id'], ['scheduling_groups.organization_id', 'scheduling_groups.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'volunteer_id', name='uq_group_one_per_volunteer')
    )
    with op.batch_alter_table('scheduling_group_members', schema=None) as batch_op:
        batch_op.create_index('ix_group_members_scope', ['organization_id', 'group_id'], unique=False)

    op.create_table('group_separation_overrides',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('draft_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('group_id', sa.String(length=36), nullable=False),
    sa.Column('stage', sa.String(length=20), nullable=False),
    sa.Column('group_revision', sa.Integer(), nullable=False),
    sa.Column('member_ids', sa.JSON(), nullable=False),
    sa.Column('present_volunteer_ids', sa.JSON(), nullable=False),
    sa.Column('acknowledged_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("stage IN ('draft', 'published')", name='ck_override_stage'),
    sa.CheckConstraint('group_revision > 0', name='ck_override_group_revision'),
    sa.CheckConstraint('length(trim(reason)) > 0', name='ck_override_reason'),
    sa.ForeignKeyConstraint(['organization_id', 'acknowledged_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'draft_id', 'event_id'], ['schedule_draft_events.organization_id', 'schedule_draft_events.draft_id', 'schedule_draft_events.event_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'group_id'], ['scheduling_groups.organization_id', 'scheduling_groups.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('group_separation_overrides', schema=None) as batch_op:
        batch_op.create_index('uq_active_draft_override', ['organization_id', 'draft_id', 'group_id', 'event_id'], unique=True, sqlite_where=sa.text("stage = 'draft' AND revoked_at IS NULL"), postgresql_where=sa.text("stage = 'draft' AND revoked_at IS NULL"))
        batch_op.create_index('uq_active_published_override', ['organization_id', 'group_id', 'event_id'], unique=True, sqlite_where=sa.text("stage = 'published' AND revoked_at IS NULL"), postgresql_where=sa.text("stage = 'published' AND revoked_at IS NULL"))

    op.create_table('proposed_assignments',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('draft_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('role_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'draft_id', 'event_id'], ['schedule_draft_events.organization_id', 'schedule_draft_events.draft_id', 'schedule_draft_events.event_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id', 'role_id'], ['event_roles.organization_id', 'event_roles.event_id', 'event_roles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'draft_id', 'event_id', 'volunteer_id', name='uq_proposed_person_event')
    )
    op.create_table('published_assignments',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('source_draft_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('role_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('published_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('published_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'event_id', 'role_id'], ['event_roles.organization_id', 'event_roles.event_id', 'event_roles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'published_by_user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'source_draft_id', 'event_id'], ['schedule_draft_events.organization_id', 'schedule_draft_events.draft_id', 'schedule_draft_events.event_id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'event_id', 'volunteer_id', name='uq_published_person_event')
    )



def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online scheduling-data check")
    tables = ("published_assignments", "proposed_assignments", "group_separation_overrides",
              "scheduling_group_members", "schedule_draft_events", "schedule_drafts", "scheduling_groups")
    for table in (*tables, "event_roles"):
        if op.get_bind().execute(sa.text(f'SELECT id FROM "{table}" LIMIT 1')).first():
            raise RuntimeError("Refusing to downgrade populated scheduling data")
    for table in tables:
        op.drop_table(table)
    op.drop_index("uq_roles_event_identity", table_name="event_roles")
