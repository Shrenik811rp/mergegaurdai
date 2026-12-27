"""Create core tables: reviews, doc_chunks, eval_runs, hitl_queue_items.

Revision ID: 0002_core_tables
Revises: 0001_enable_pgvector
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import get_settings

revision: str = "0002_core_tables"
down_revision: str | Sequence[str] | None = "0001_enable_pgvector"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create core relational, vector, eval, and HITL tables."""
    emb_dim = get_settings().embedding_dimension

    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("repo_url", sa.String(length=512), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("model_tier", sa.String(length=64), nullable=False),
        sa.Column("resolved_model_id", sa.String(length=256), nullable=True),
        sa.Column("mongo_diff_id", sa.String(length=128), nullable=True),
        sa.Column("total_findings", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hallucination_flags", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.create_table(
        "doc_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("doc_key", sa.String(length=256), nullable=False),
        sa.Column("file_name", sa.String(length=256), nullable=False),
        sa.Column("section_heading", sa.String(length=256), nullable=True),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("end_line", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('english', coalesce(section_heading, '') || ' ' || content)",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.Column("embedding", Vector(emb_dim), nullable=False),
        sa.Column("embedding_model_id", sa.String(length=256), nullable=True),
        sa.Column("mongo_raw_doc_id", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_doc_chunks_doc_key", "doc_chunks", ["doc_key"], unique=False)
    op.create_index("ix_doc_chunks_content_hash", "doc_chunks", ["content_hash"], unique=False)
    op.create_index(
        "ix_doc_chunks_content_tsv_gin",
        "doc_chunks",
        ["content_tsv"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "ix_doc_chunks_embedding_hnsw",
        "doc_chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "eval_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reviews.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("suite_name", sa.String(length=128), nullable=False),
        sa.Column("model_tier", sa.String(length=64), nullable=False),
        sa.Column("resolved_model_id", sa.String(length=256), nullable=True),
        sa.Column("faithfulness_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("context_precision", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("hallucination_rate", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("mlflow_run_id", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.create_table(
        "hitl_queue_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reviews.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("thread_id", sa.String(length=128), nullable=False, unique=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("approval_token", sa.String(length=128), nullable=True, unique=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Drop all core tables in reverse dependency order."""
    op.drop_table("hitl_queue_items")
    op.drop_table("eval_runs")
    op.drop_index("ix_doc_chunks_embedding_hnsw", table_name="doc_chunks")
    op.drop_index("ix_doc_chunks_content_tsv_gin", table_name="doc_chunks")
    op.drop_index("ix_doc_chunks_content_hash", table_name="doc_chunks")
    op.drop_index("ix_doc_chunks_doc_key", table_name="doc_chunks")
    op.drop_table("doc_chunks")
    op.drop_table("reviews")
