"""SQLAlchemy 2.0 async ORM models for MergeGuard AI core tables."""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy ORM models."""


class Review(Base):
    """Pull request review execution record."""

    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repo_url: Mapped[str] = mapped_column(String(512), nullable=False)
    pr_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    model_tier: Mapped[str] = mapped_column(String(64), nullable=False)
    resolved_model_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    mongo_diff_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    total_findings: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hallucination_flags: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    eval_runs: Mapped[list["EvalRun"]] = relationship(back_populates="review")
    hitl_items: Mapped[list["HitlQueueItem"]] = relationship(
        back_populates="review", cascade="all, delete-orphan"
    )


class DocChunk(Base):
    """Indexed repository documentation chunk with vector embedding and full-text tsvector."""

    __tablename__ = "doc_chunks"
    __table_args__ = (
        Index("ix_doc_chunks_content_tsv_gin", "content_tsv", postgresql_using="gin"),
        Index(
            "ix_doc_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doc_key: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(256), nullable=False)
    section_heading: Mapped[str | None] = mapped_column(String(256), nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', coalesce(section_heading, '') || ' ' || content)",
            persisted=True,
        ),
        nullable=True,
    )
    embedding: Mapped[list[float]] = mapped_column(
        Vector(get_settings().embedding_dimension),
        nullable=False,
    )
    embedding_model_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    mongo_raw_doc_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvalRun(Base):
    """Automated evaluation run metrics (Ragas / Promptfoo / MLflow)."""

    __tablename__ = "eval_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    review_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reviews.id", ondelete="SET NULL"),
        nullable=True,
    )
    suite_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_tier: Mapped[str] = mapped_column(String(64), nullable=False)
    resolved_model_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    faithfulness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    context_precision: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    hallucination_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mlflow_run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    review: Mapped[Review | None] = relationship(back_populates="eval_runs")


class HitlQueueItem(Base):
    """Human-in-the-Loop approval gate item bound to a LangGraph thread."""

    __tablename__ = "hitl_queue_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    thread_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    approval_token: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True
    )
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    review: Mapped[Review] = relationship(back_populates="hitl_items")
