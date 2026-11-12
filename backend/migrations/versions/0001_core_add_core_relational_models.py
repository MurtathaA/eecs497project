"""Add core relational models

Revision ID: 0001_core
Revises: 
Create Date: 2026-11-12 01:47:39.872954

"""
from alembic import context, op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0001_core'
down_revision = None
branch_labels = None
depends_on = None


CORE_TABLES = {
    "organizations", "users", "contact_accounts", "organization_memberships",
    "volunteer_profiles", "profile_access", "events", "event_roles",
}


def upgrade():
    # Refuse an unversioned/conflicting schema before creating any domain tables.
    if not context.is_offline_mode():
        existing = CORE_TABLES.intersection(sa.inspect(op.get_bind()).get_table_names())
        if existing:
            raise RuntimeError(f"Existing core tables require explicit baseline review: {sorted(existing)}")
    op.create_table('organizations',
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('email', sa.String(length=320), nullable=True),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('location', sa.String(length=300), nullable=True),
    sa.Column('timezone', sa.String(length=100), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_organizations_name'),
    sa.CheckConstraint('length(trim(timezone)) > 0', name='ck_organizations_timezone'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('users',
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('display_name', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='active', nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("status IN ('active', 'inactive')", name='ck_users_status'),
    sa.CheckConstraint('length(trim(display_name)) > 0', name='ck_users_display_name'),
    sa.CheckConstraint('length(trim(email)) > 0 AND email = lower(trim(email))', name='ck_users_normalized_email'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email', name='uq_users_email')
    )
    op.create_table('contact_accounts',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=True),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_contacts_name'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_contacts_organization_id')
    )
    with op.batch_alter_table('contact_accounts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_accounts_organization_id'), ['organization_id'], unique=False)

    op.create_table('events',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('start_time', sa.Time(), nullable=False),
    sa.Column('end_time', sa.Time(), nullable=False),
    sa.Column('location', sa.String(length=300), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
    sa.Column('priority', sa.String(length=20), server_default='medium', nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name='ck_events_priority'),
    sa.CheckConstraint("status IN ('draft', 'open', 'cancelled')", name='ck_events_status'),
    sa.CheckConstraint('end_time > start_time', name='ck_events_time_order'),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_events_name'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_events_organization_id')
    )
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.create_index('ix_events_organization_date', ['organization_id', 'date'], unique=False)

    op.create_table('organization_memberships',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='active', nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("role IN ('coordinator', 'volunteer')", name='ck_memberships_role'),
    sa.CheckConstraint("status IN ('active', 'inactive')", name='ck_memberships_status'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'user_id', name='uq_memberships_organization_user')
    )
    with op.batch_alter_table('organization_memberships', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_organization_memberships_user_id'), ['user_id'], unique=False)

    op.create_table('event_roles',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('required_count', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_roles_name'),
    sa.CheckConstraint('required_count > 0 AND required_count = CAST(required_count AS INTEGER)', name='ck_roles_positive_count'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], name='fk_roles_scoped_event', onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_roles_organization_id')
    )
    with op.batch_alter_table('event_roles', schema=None) as batch_op:
        batch_op.create_index('ix_roles_organization_event', ['organization_id', 'event_id'], unique=False)

    op.create_table('volunteer_profiles',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('contact_account_id', sa.String(length=36), nullable=True),
    sa.Column('email', sa.String(length=320), nullable=True),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='active', nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("status IN ('active', 'inactive')", name='ck_profiles_status'),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_profiles_name'),
    sa.ForeignKeyConstraint(['organization_id', 'contact_account_id'], ['contact_accounts.organization_id', 'contact_accounts.id'], name='fk_profiles_scoped_contact', onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='uq_profiles_organization_id')
    )
    with op.batch_alter_table('volunteer_profiles', schema=None) as batch_op:
        batch_op.create_index('ix_profiles_organization_contact', ['organization_id', 'contact_account_id'], unique=False)

    op.create_table('profile_access',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_profile_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'user_id'], ['organization_memberships.organization_id', 'organization_memberships.user_id'], name='fk_access_scoped_membership', onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_profile_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], name='fk_access_scoped_profile', onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], onupdate='RESTRICT', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'volunteer_profile_id', name='uq_access_user_profile')
    )
    with op.batch_alter_table('profile_access', schema=None) as batch_op:
        batch_op.create_index('ix_access_organization_profile', ['organization_id', 'volunteer_profile_id'], unique=False)
        batch_op.create_index('ix_access_organization_user', ['organization_id', 'user_id'], unique=False)



def downgrade():
    # Rollback is supported only for an empty schema; never discard user records.
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-database check")
    connection = op.get_bind()
    for table in sorted(CORE_TABLES):
        if connection.execute(sa.text(f'SELECT id FROM "{table}" LIMIT 1')).first():
            raise RuntimeError("Refusing to downgrade a populated core schema")
    with op.batch_alter_table('profile_access', schema=None) as batch_op:
        batch_op.drop_index('ix_access_organization_user')
        batch_op.drop_index('ix_access_organization_profile')

    op.drop_table('profile_access')
    with op.batch_alter_table('volunteer_profiles', schema=None) as batch_op:
        batch_op.drop_index('ix_profiles_organization_contact')

    op.drop_table('volunteer_profiles')
    with op.batch_alter_table('event_roles', schema=None) as batch_op:
        batch_op.drop_index('ix_roles_organization_event')

    op.drop_table('event_roles')
    with op.batch_alter_table('organization_memberships', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_organization_memberships_user_id'))

    op.drop_table('organization_memberships')
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.drop_index('ix_events_organization_date')

    op.drop_table('events')
    with op.batch_alter_table('contact_accounts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_contact_accounts_organization_id'))

    op.drop_table('contact_accounts')
    op.drop_table('users')
    op.drop_table('organizations')
