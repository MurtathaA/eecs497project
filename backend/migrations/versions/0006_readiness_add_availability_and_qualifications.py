"""Add availability and qualifications

Revision ID: 0006_readiness
Revises: 0005_events
Create Date: 2026-11-12 22:38:11.130270

"""
from alembic import context, op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0006_readiness'
down_revision = '0005_events'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('qualifications',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('normalized_name', sa.String(length=600), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('creation_key', sa.String(length=64), nullable=True),
    sa.Column('creation_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0 AND length(trim(normalized_name)) > 0', name='ck_qualification_name'),
    sa.CheckConstraint('revision > 0', name='ck_qualification_revision'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_qualifications_scope'),
    sa.UniqueConstraint('organization_id', 'normalized_name', name='uq_qualifications_name')
    )
    with op.batch_alter_table('qualifications', schema=None) as batch_op:
        batch_op.create_index('uq_qualifications_creation_key', ['organization_id', 'creation_key'], unique=True)

    op.create_table('availability_days',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('weekday', sa.Integer(), nullable=True),
    sa.Column('date', sa.Date(), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('(weekday IS NOT NULL AND date IS NULL AND weekday BETWEEN 0 AND 6 AND weekday = CAST(weekday AS INTEGER)) OR (weekday IS NULL AND date IS NOT NULL)', name='ck_availability_day_kind'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_availability_day_scope'),
    sa.UniqueConstraint('organization_id', 'volunteer_id', 'date', name='uq_availability_date'),
    sa.UniqueConstraint('organization_id', 'volunteer_id', 'weekday', name='uq_availability_weekday')
    )
    op.create_table('role_qualifications',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('role_id', sa.String(length=36), nullable=False),
    sa.Column('qualification_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'qualification_id'], ['qualifications.organization_id', 'qualifications.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'role_id'], ['event_roles.organization_id', 'event_roles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'role_id', 'qualification_id', name='uq_role_qualification')
    )
    op.create_table('volunteer_qualifications',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('qualification_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'qualification_id'], ['qualifications.organization_id', 'qualifications.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'volunteer_id', 'qualification_id', name='uq_volunteer_qualification')
    )
    op.create_table('availability_intervals',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('day_id', sa.String(length=36), nullable=False),
    sa.Column('start_time', sa.Time(), nullable=False),
    sa.Column('end_time', sa.Time(), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('end_time > start_time', name='ck_availability_interval_order'),
    sa.ForeignKeyConstraint(['organization_id', 'day_id'], ['availability_days.organization_id', 'availability_days.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'day_id', 'start_time', 'end_time', name='uq_availability_interval')
    )
    with op.batch_alter_table('event_roles', schema=None) as batch_op:
        batch_op.add_column(sa.Column('eligibility_description', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('eligibility_reviewed', sa.Boolean(), server_default=sa.false(), nullable=False))



def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online readiness-data check")
    for table in ("availability_days", "availability_intervals", "qualifications", "volunteer_qualifications", "role_qualifications"):
        if op.get_bind().execute(sa.text(f'SELECT id FROM "{table}" LIMIT 1')).first():
            raise RuntimeError("Refusing to downgrade populated availability or qualifications")
    if op.get_bind().execute(sa.text("SELECT id FROM event_roles LIMIT 1")).first():
        raise RuntimeError("Refusing to downgrade existing event role data")
    with op.batch_alter_table('event_roles', schema=None) as batch_op:
        batch_op.drop_column('eligibility_reviewed')
        batch_op.drop_column('eligibility_description')

    op.drop_table('availability_intervals')
    op.drop_table('volunteer_qualifications')
    op.drop_table('role_qualifications')
    op.drop_table('availability_days')
    with op.batch_alter_table('qualifications', schema=None) as batch_op:
        batch_op.drop_index('uq_qualifications_creation_key')

    op.drop_table('qualifications')
