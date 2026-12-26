"""Guest conversions (per-IP limit) and anonymous visitor counts.

Revision ID: 0007_guests_visitors
Revises: 0006_auth_sessions
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_guests_visitors"
down_revision = "0006_auth_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "client_ip_hash" not in {c["name"] for c in inspector.get_columns("jobs")}:
        with op.batch_alter_table("jobs") as batch:
            batch.add_column(sa.Column("client_ip_hash", sa.String(64), nullable=True))
        op.create_index("ix_jobs_client_ip_hash", "jobs", ["client_ip_hash"])
    if "visitors" not in set(inspector.get_table_names()):
        op.create_table(
            "visitors",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("first_seen", sa.DateTime(), nullable=False),
            sa.Column("last_seen", sa.DateTime(), nullable=False),
            sa.Column("visits", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("ip_hash", sa.String(64), nullable=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        )
        op.create_index("ix_visitors_first_seen", "visitors", ["first_seen"])
        op.create_index("ix_visitors_last_seen", "visitors", ["last_seen"])
        op.create_index("ix_visitors_user_id", "visitors", ["user_id"])


def downgrade() -> None:
    op.drop_table("visitors")
    op.drop_index("ix_jobs_client_ip_hash", table_name="jobs")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("client_ip_hash")
