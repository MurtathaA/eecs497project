"""Add password hashes and revocable login sessions.

Revision ID: 0002_auth
Revises: 0001_core
"""

from alembic import context, op
import sqlalchemy as sa

revision = "0002_auth"
down_revision = "0001_core"
branch_labels = None
depends_on = None


def upgrade():
    # Nullable: existing users are preserved and cannot authenticate until provisioned.
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.current_timestamp()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT", onupdate="RESTRICT"),
        sa.CheckConstraint("expires_at > created_at", name="ck_auth_sessions_expiry"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Downgrade requires an online empty-database check")
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT id FROM users LIMIT 1")).first():
        raise RuntimeError("Refusing to downgrade authentication schema containing users")
    op.drop_index("ix_auth_sessions_expires_at", "auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", "auth_sessions")
    op.drop_table("auth_sessions")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("password_hash")
