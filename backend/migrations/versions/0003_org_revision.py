"""Add an explicit optimistic revision to organizations.

Revision ID: 0003_org_revision
Revises: 0002_auth
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0003_org_revision"
down_revision = "0002_auth"
branch_labels = None
depends_on = None


def upgrade():
    # ADD COLUMN preserves populated SQLite parent tables and their foreign keys.
    op.add_column("organizations", sa.Column(
        "revision", sa.Integer(), sa.CheckConstraint("revision > 0", name="ck_organizations_revision"),
        nullable=False, server_default="1",
    ))


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-database check")
    if op.get_bind().execute(sa.text("SELECT id FROM organizations LIMIT 1")).first():
        raise RuntimeError("Refusing to downgrade organization revisions with existing organizations")
    with op.batch_alter_table("organizations") as batch_op:
        batch_op.drop_constraint("ck_organizations_revision", type_="check")
        batch_op.drop_column("revision")
