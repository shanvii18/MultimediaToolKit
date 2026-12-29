"""Lecture to Notes: lectures, their saved sections, doubts and daily AI usage.

Revision ID: 0008_lectures
Revises: 0007_guests_visitors
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_lectures"
down_revision = "0007_guests_visitors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "lectures" not in tables:
        op.create_table(
            "lectures",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("source", sa.String(16), nullable=False),
            sa.Column("video_id", sa.String(32), nullable=True),
            sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=True),
            sa.Column("title", sa.String(300), nullable=True),
            sa.Column("duration_seconds", sa.Integer(), nullable=True),
            sa.Column("language", sa.String(16), nullable=False),
            sa.Column("subject", sa.String(120), nullable=True),
            sa.Column("prompt_version", sa.String(16), nullable=False),
            sa.Column("cache_key", sa.String(64), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
            sa.Column("step", sa.String(120), nullable=True),
            sa.Column("error_code", sa.String(64), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("job_id", sa.String(36), nullable=True),
            sa.Column("notes", sa.JSON(), nullable=True),
            sa.Column("video_seconds_used", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        for col in ("user_id", "video_id", "cache_key", "status", "created_at"):
            op.create_index(f"ix_lectures_{col}", "lectures", [col])
    if "lecture_sections" not in tables:
        op.create_table(
            "lecture_sections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("lecture_id", sa.String(36), sa.ForeignKey("lectures.id"), nullable=False),
            sa.Column("idx", sa.Integer(), nullable=False),
            sa.Column("start_seconds", sa.Integer(), nullable=False),
            sa.Column("end_seconds", sa.Integer(), nullable=False),
            sa.Column("transcript", sa.JSON(), nullable=True),
            sa.Column("notes", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_lecture_sections_lecture_id", "lecture_sections", ["lecture_id"])
        op.create_index("ix_lecture_sections_lecture_idx", "lecture_sections", ["lecture_id", "idx"], unique=True)
    if "lecture_doubts" not in tables:
        op.create_table(
            "lecture_doubts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("lecture_id", sa.String(36), sa.ForeignKey("lectures.id"), nullable=False),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("question", sa.Text(), nullable=False),
            sa.Column("answer", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        for col in ("lecture_id", "user_id", "created_at"):
            op.create_index(f"ix_lecture_doubts_{col}", "lecture_doubts", [col])
    if "ai_usage" not in tables:
        op.create_table(
            "ai_usage",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("day", sa.String(10), nullable=False),
            sa.Column("user_id", sa.String(36), nullable=False),
            sa.Column("kind", sa.String(32), nullable=False),
            sa.Column("amount", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index("ix_ai_usage_day_user_kind", "ai_usage", ["day", "user_id", "kind"], unique=True)


def downgrade() -> None:
    for table in ("ai_usage", "lecture_doubts", "lecture_sections", "lectures"):
        op.drop_table(table)
