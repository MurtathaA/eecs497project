"""Add roster revisions and scoped create-request deduplication.

Revision ID: 0004_roster
Revises: 0003_org_revision
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0004_roster"
down_revision = "0003_org_revision"
branch_labels = None
depends_on = None
TABLES = [("contact_accounts", "contacts"), ("volunteer_profiles", "profiles")]


def upgrade():
    for table, prefix in TABLES:
        op.add_column(table, sa.Column("revision", sa.Integer(), sa.CheckConstraint("revision > 0", name=f"ck_{prefix}_revision"), nullable=False, server_default="1"))
        op.add_column(table, sa.Column("creation_key", sa.String(36), nullable=True))
        op.add_column(table, sa.Column("creation_fingerprint", sa.String(64), nullable=True))
        op.create_index(f"uq_{prefix}_creation_key", table, ["organization_id", "creation_key"], unique=True)


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-roster check")
    for table, _ in TABLES:
        if op.get_bind().execute(sa.text(f'SELECT id FROM "{table}" LIMIT 1')).first():
            raise RuntimeError("Refusing to downgrade a populated roster")
    for table, prefix in reversed(TABLES):
        op.drop_index(f"uq_{prefix}_creation_key", table)
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"ck_{prefix}_revision", type_="check")
            batch.drop_column("revision")
            batch.drop_column("creation_key")
            batch.drop_column("creation_fingerprint")
