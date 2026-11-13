"""Event revisions and actor-scoped idempotent creation.

Revision ID: 0005_events
Revises: 0004_roster
"""
from alembic import context, op
import sqlalchemy as sa
revision = "0005_events"
down_revision = "0004_roster"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("events", sa.Column("revision", sa.Integer(), sa.CheckConstraint("revision > 0", name="ck_events_revision"), nullable=False, server_default="1"))
    op.add_column("events", sa.Column("creation_key", sa.String(64), nullable=True))
    op.add_column("events", sa.Column("creation_fingerprint", sa.String(64), nullable=True))
    op.create_index("uq_events_creation_key", "events", ["organization_id", "creation_key"], unique=True)


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-event check")
    if op.get_bind().execute(sa.text("SELECT id FROM events LIMIT 1")).first():
        raise RuntimeError("Refusing to downgrade populated events")
    op.drop_index("uq_events_creation_key", "events")
    with op.batch_alter_table("events") as batch:
        batch.drop_constraint("ck_events_revision", type_="check")
        batch.drop_column("revision")
        batch.drop_column("creation_key")
        batch.drop_column("creation_fingerprint")
