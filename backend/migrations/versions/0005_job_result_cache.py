"""Add jobs.cache_key and jobs.cached_from for the Redis result cache.

Revision ID: 0005_job_result_cache
Revises: 0004_job_idempotency_key
Create Date: 2026-12-05
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_job_result_cache"
down_revision = "0004_job_idempotency_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("jobs")}
    with op.batch_alter_table("jobs") as batch:
        if "cache_key" not in existing:
            batch.add_column(sa.Column("cache_key", sa.String(64), nullable=True))
        if "cached_from" not in existing:
            batch.add_column(sa.Column("cached_from", sa.String(36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("cached_from")
        batch.drop_column("cache_key")
