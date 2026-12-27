"""Idempotent dual-store (MongoDB + PostgreSQL pgvector) document ingestion."""

import hashlib
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.models import DocChunk
from app.db.mongodb import get_raw_docs_collection
from app.db.postgres import get_session_factory
from app.db.redis import RedisCache, get_redis_client
from app.rag.chunker import chunk_markdown
from app.rag.embeddings import EmbeddingService

RAG_CACHE_VERSION_KEY = "rag:cache_version"


class IngestResult(BaseModel):
    """Result summary for an idempotent document ingestion."""

    doc_key: str
    file_name: str
    status: Literal["inserted", "updated", "unchanged"]
    chunk_count: int
    content_hash: str
    embedding_model_id: str
    mongo_raw_doc_id: str


class DocumentIngestor:
    """Ingests Markdown/text technical docs into MongoDB raw_docs and Postgres doc_chunks."""

    def __init__(
        self,
        settings: Settings | None = None,
        embedder: EmbeddingService | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._embedder = embedder or EmbeddingService(settings=self._settings)
        self._logger = get_logger("app.rag.ingest")

    async def ingest_document(
        self, doc_key: str, file_name: str, content: str
    ) -> IngestResult:
        """Ingest a document idempotently using SHA-256 content_hash deduplication."""
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        factory = get_session_factory()

        async with factory() as session:
            existing_rows = (
                await session.execute(
                    select(
                        DocChunk.content_hash,
                        DocChunk.embedding_model_id,
                        DocChunk.mongo_raw_doc_id,
                    ).where(DocChunk.doc_key == doc_key)
                )
            ).all()

            if existing_rows and existing_rows[0][0] == content_hash:
                return IngestResult(
                    doc_key=doc_key,
                    file_name=file_name,
                    status="unchanged",
                    chunk_count=len(existing_rows),
                    content_hash=content_hash,
                    embedding_model_id=str(existing_rows[0][1] or ""),
                    mongo_raw_doc_id=str(existing_rows[0][2] or ""),
                )

            had_existing = bool(existing_rows)

        # Upsert raw document in MongoDB raw_docs
        raw_docs_coll = get_raw_docs_collection(self._settings)
        now = datetime.now(UTC)
        await raw_docs_coll.update_one(
            {"doc_key": doc_key},
            {
                "$set": {
                    "doc_key": doc_key,
                    "file_name": file_name,
                    "content": content,
                    "content_hash": content_hash,
                    "updated_at": now,
                }
            },
            upsert=True,
        )
        mongo_doc = await raw_docs_coll.find_one({"doc_key": doc_key}, {"_id": 1})
        mongo_raw_doc_id = str(mongo_doc["_id"]) if mongo_doc else ""

        # Chunk and embed
        chunks = chunk_markdown(
            file_name=file_name,
            text=content,
            max_chars=self._settings.rag_chunk_max_chars,
            overlap_chars=self._settings.rag_chunk_overlap_chars,
        )
        vectors, embedding_model_id = await self._embedder.embed_texts(
            [c.content for c in chunks]
        )

        # Atomic replace in Postgres
        async with factory() as session, session.begin():
            await session.execute(delete(DocChunk).where(DocChunk.doc_key == doc_key))
            orm_chunks = [
                DocChunk(
                    doc_key=doc_key,
                    file_name=chunk.file_name,
                    section_heading=chunk.section_heading,
                    chunk_index=chunk.chunk_index,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    content_hash=content_hash,
                    content=chunk.content,
                    embedding=vec,
                    embedding_model_id=embedding_model_id,
                    mongo_raw_doc_id=mongo_raw_doc_id,
                )
                for chunk, vec in zip(chunks, vectors, strict=True)
            ]
            session.add_all(orm_chunks)

        await self._invalidate_rag_cache()

        status: Literal["inserted", "updated"] = "updated" if had_existing else "inserted"
        self._logger.info(
            "rag_document_ingested",
            doc_key=doc_key,
            file_name=file_name,
            status=status,
            chunk_count=len(chunks),
            embedding_model_id=embedding_model_id,
        )
        return IngestResult(
            doc_key=doc_key,
            file_name=file_name,
            status=status,
            chunk_count=len(chunks),
            content_hash=content_hash,
            embedding_model_id=embedding_model_id,
            mongo_raw_doc_id=mongo_raw_doc_id,
        )

    async def _invalidate_rag_cache(self) -> None:
        try:
            redis = get_redis_client()
            await redis.incr(RAG_CACHE_VERSION_KEY)
            await RedisCache(namespace="rag_query", client=redis).invalidate_prefix()
        except Exception as exc:
            self._logger.warning("rag_cache_invalidation_failed", error=str(exc))

    async def list_documents(self) -> list[dict[str, Any]]:
        """Return distinct ingested documents with chunk counts and metadata."""
        factory = get_session_factory()
        async with factory() as session:
            stmt = (
                select(
                    DocChunk.doc_key,
                    DocChunk.file_name,
                    DocChunk.content_hash,
                    DocChunk.embedding_model_id,
                    func.count(DocChunk.id).label("chunk_count"),
                )
                .group_by(
                    DocChunk.doc_key,
                    DocChunk.file_name,
                    DocChunk.content_hash,
                    DocChunk.embedding_model_id,
                )
                .order_by(DocChunk.doc_key)
            )
            rows = (await session.execute(stmt)).all()
            return [
                {
                    "doc_key": row.doc_key,
                    "file_name": row.file_name,
                    "content_hash": row.content_hash,
                    "embedding_model_id": row.embedding_model_id,
                    "chunk_count": int(row.chunk_count),
                }
                for row in rows
            ]
