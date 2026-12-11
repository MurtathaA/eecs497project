"""Explicit organization ownership; conservatively backfill unambiguous coordinators."""
from alembic import op
import sqlalchemy as sa
revision='0012_ownership'
down_revision='0011_final_features'
branch_labels=None
depends_on=None

def upgrade():
    if op.get_bind().dialect.name=='sqlite':
        op.execute(sa.text('ALTER TABLE organizations ADD COLUMN owner_user_id VARCHAR(36) REFERENCES users(id)'))
    else:
        op.add_column('organizations',sa.Column('owner_user_id',sa.String(36),sa.ForeignKey('users.id'),nullable=True))
    op.execute(sa.text("""UPDATE organizations SET owner_user_id=(SELECT min(user_id) FROM organization_memberships m
        WHERE m.organization_id=organizations.id AND m.role='coordinator' AND m.status='active')
        WHERE (SELECT count(*) FROM organization_memberships m WHERE m.organization_id=organizations.id
        AND m.role='coordinator' AND m.status='active')=1"""))

def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM organizations LIMIT 1')).first():
        raise RuntimeError('Refusing to downgrade populated organization ownership')
    op.drop_column('organizations','owner_user_id')
