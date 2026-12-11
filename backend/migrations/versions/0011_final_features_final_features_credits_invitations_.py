"""Final features: credits invitations recovery and imports

Revision ID: 0011_final_features
Revises: 0010_notifications
Create Date: 2026-12-10 21:51:47.057467

"""
from alembic import op, context
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0011_final_features'
down_revision = '0010_notifications'
branch_labels = None
depends_on = None


def upgrade():

    op.create_table('import_batches',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('created_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('headers', sa.JSON(), nullable=False),
    sa.Column('records', sa.JSON(), nullable=False),
    sa.Column('preview', sa.JSON(), nullable=True),
    sa.Column('preview_hash', sa.String(length=64), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('summary', sa.JSON(), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('import_batches', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_import_batches_organization_id'), ['organization_id'], unique=False)

    op.create_table('invitations',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('created_by_user_id', sa.String(length=36), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('label', sa.String(length=200), nullable=False),
    sa.Column('profile_ids', sa.JSON(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['accepted_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    with op.batch_alter_table('invitations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_invitations_organization_id'), ['organization_id'], unique=False)

    op.create_table('recovery_codes',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code_hash')
    )
    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recovery_codes_user_id'), ['user_id'], unique=False)

    op.create_table('credit_outcomes',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('outcome', sa.String(length=12), nullable=False),
    sa.Column('applied_delta', sa.Integer(), nullable=False),
    sa.Column('eligibility', sa.JSON(), nullable=False),
    sa.Column('source_draft_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint("outcome IN ('earned','assigned','void')", name='ck_credit_outcome'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_draft_id'], ['schedule_drafts.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'event_id', 'volunteer_id', name='uq_credit_event_volunteer')
    )
    with op.batch_alter_table('credit_outcomes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_credit_outcomes_organization_id'), ['organization_id'], unique=False)

    op.create_table('credit_transactions',
    sa.Column('organization_id', sa.String(length=36), nullable=False),
    sa.Column('volunteer_id', sa.String(length=36), nullable=False),
    sa.Column('event_id', sa.String(length=36), nullable=False),
    sa.Column('delta', sa.Integer(), nullable=False),
    sa.Column('balance_after', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('source_draft_id', sa.String(length=36), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('balance_after >= 0', name='ck_credit_nonnegative'),
    sa.ForeignKeyConstraint(['organization_id', 'event_id'], ['events.organization_id', 'events.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id', 'volunteer_id'], ['volunteer_profiles.organization_id', 'volunteer_profiles.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_draft_id'], ['schedule_drafts.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('credit_transactions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_credit_transactions_organization_id'), ['organization_id'], unique=False)

    # Direct additive ALTERs avoid SQLite's batch table-copy strategy, which
    # cannot drop referenced parent tables when existing records have FKs.
    op.add_column('organizations',sa.Column('fairness_enabled',sa.Boolean(),server_default=sa.false(),nullable=False))
    op.add_column('schedule_drafts',sa.Column('optimizer_metadata',sa.JSON(),nullable=True))
    op.add_column('volunteer_profiles',sa.Column('notes',sa.Text(),nullable=True))
    op.add_column('volunteer_profiles',sa.Column('preferred_roles',sa.JSON(),server_default='[]',nullable=False))


def downgrade():
    if not context.is_offline_mode():
        connection=op.get_bind()
        populated=any(connection.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first()
                      for table in ['organizations','users','volunteer_profiles','credit_transactions','credit_outcomes','recovery_codes','invitations','import_batches'])
        if populated and context.get_x_argument(as_dictionary=True).get('allow_feature_data_loss') != 'true':
            raise RuntimeError('Refusing to downgrade populated feature or organization data. Back up first; explicitly set -x allow_feature_data_loss=true to proceed.')

    with op.batch_alter_table('volunteer_profiles', schema=None) as batch_op:
        batch_op.drop_column('preferred_roles')
        batch_op.drop_column('notes')

    with op.batch_alter_table('schedule_drafts', schema=None) as batch_op:
        batch_op.drop_column('optimizer_metadata')

    with op.batch_alter_table('organizations', schema=None) as batch_op:
        batch_op.drop_column('fairness_enabled')

    with op.batch_alter_table('credit_transactions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_credit_transactions_organization_id'))

    op.drop_table('credit_transactions')
    with op.batch_alter_table('credit_outcomes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_credit_outcomes_organization_id'))

    op.drop_table('credit_outcomes')
    with op.batch_alter_table('recovery_codes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recovery_codes_user_id'))

    op.drop_table('recovery_codes')
    with op.batch_alter_table('invitations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_invitations_organization_id'))

    op.drop_table('invitations')
    with op.batch_alter_table('import_batches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_import_batches_organization_id'))

    op.drop_table('import_batches')

