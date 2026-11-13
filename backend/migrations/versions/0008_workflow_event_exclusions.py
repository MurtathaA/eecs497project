"""Persist explicit pairwise event exclusions without changing existing schedules."""
from alembic import op, context
import sqlalchemy as sa
revision='0008_workflow'
down_revision='0007_scheduling'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('event_exclusions',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('organization_id',sa.String(36),nullable=False),
        sa.Column('event_id',sa.String(36),nullable=False),
        sa.Column('other_event_id',sa.String(36),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.current_timestamp()),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.current_timestamp()),
        sa.ForeignKeyConstraint(['organization_id','event_id'],['events.organization_id','events.id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id','other_event_id'],['events.organization_id','events.id'],ondelete='RESTRICT',onupdate='RESTRICT'),
        sa.UniqueConstraint('organization_id','event_id','other_event_id',name='uq_event_exclusion'),
        sa.CheckConstraint('event_id < other_event_id',name='ck_exclusion_order'))


def downgrade():
    if context.is_offline_mode() or any(op.get_bind().execute(sa.text(f'SELECT id FROM {table} LIMIT 1')).first() for table in ('event_exclusions','scheduling_groups','schedule_drafts','event_roles')):
        raise RuntimeError('Refusing to downgrade populated scheduling data')
    op.drop_table('event_exclusions')
