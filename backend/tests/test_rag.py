"""Phase 3 tests for hybrid RAG pipeline, citation grounding, caching, and seeding."""

import math
import uuid
from typing import Any

import httpx
from sqlalchemy import delete, select

from app.api.rag import get_rag_service
from app.core.config import get_settings
from app.db.models import DocChunk
from app.db.mongodb import get_raw_docs_collection
from app.db.postgres import get_session_factory
from app.main import app
from app.rag.chunker import chunk_markdown
from app.rag.embeddings import (
    LOCAL_FALLBACK_EMBEDDING_MODEL,
    EmbeddingService,
    normalize_vector,
)
from app.rag.ingest import DocumentIngestor
from app.rag.retriever import HybridRetriever
from app.rag.service import CitedRAGService
from app.services.llm_router import LLMCompletionRequest, LLMCompletionResponse


def test_markdown_chunker_preserves_headings_lines_and_code_blocks() -> None:
    """Verify Markdown chunker tracks headings, line ranges, and keeps code fences intact."""
    doc = (
        "# Service Guide\n"
        "Intro paragraph.\n\n"
        "## Code Example\n"
        "```python\n"
        "# This is a python comment, not a markdown heading\n"
        "def authenticate(token: str) -> bool:\n"
        "    return bool(token)\n"
        "```\n\n"
        "## Rate Limits\n"
        "Requests are capped at 100 rpm.\n"
    )
    chunks = chunk_markdown("GUIDE.md", doc, max_chars=500, overlap_chars=50)
    assert len(chunks) == 3

    assert chunks[0].section_heading == "Service Guide"
    assert chunks[0].start_line == 1

    assert chunks[1].section_heading == "Code Example"
    assert "```python" in chunks[1].content
    assert "def authenticate" in chunks[1].content
    assert "```" in chunks[1].content.splitlines()[-1]

    assert chunks[2].section_heading == "Rate Limits"
    assert chunks[2].end_line == len(doc.splitlines())


async def test_embedding_dimension_normalization_and_fallback() -> None:
    """Verify arbitrary vectors normalize to target dim and offline fallback works."""
    target_dim = get_settings().embedding_dimension

    for raw_len in (256, 1536):
        normed = normalize_vector([1.0] * raw_len, target_dim)
        assert len(normed) == target_dim
        l2 = math.sqrt(sum(v * v for v in normed))
        assert l2 == pytest_approx_one()

    offline_settings = get_settings().model_copy(
        update={
            "gemini_api_key": None,
            "openai_api_key": None,
            "anthropic_api_key": None,
            "openrouter_api_key": None,
        }
    )
    embedder = EmbeddingService(settings=offline_settings)
    vectors, model_id = await embedder.embed_texts(["ERR_AUTH_401 bearer token"])
    assert model_id == LOCAL_FALLBACK_EMBEDDING_MODEL
    assert len(vectors) == 1
    assert len(vectors[0]) == target_dim


def pytest_approx_one() -> Any:
    import pytest

    return pytest.approx(1.0, abs=1e-6)


async def test_dual_store_ingestion_and_sha256_idempotency() -> None:
    """Verify POST /api/v1/rag/ingest stores in MongoDB + Postgres and deduplicates via SHA-256."""
    doc_key = f"test:ingest:{uuid.uuid4().hex[:8]}"
    content = "# Auth Spec\n\n## Token Rules\nUse `ERR_AUTH_401` on invalid bearer tokens.\n"

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp1 = await client.post(
                "/api/v1/rag/ingest",
                json={"doc_key": doc_key, "file_name": "AUTH.md", "content": content},
            )
            assert resp1.status_code == 200
            data1 = resp1.json()
            assert data1["status"] == "inserted"
            assert data1["chunk_count"] >= 1

            # Verify MongoDB raw_docs and Postgres doc_chunks
            mongo_doc = await get_raw_docs_collection().find_one({"doc_key": doc_key})
            assert mongo_doc is not None
            assert mongo_doc["content"] == content

            factory = get_session_factory()
            async with factory() as session:
                rows = (
                    await session.execute(select(DocChunk).where(DocChunk.doc_key == doc_key))
                ).scalars().all()
                assert len(rows) == data1["chunk_count"]

            # Re-ingest identical content -> unchanged
            resp2 = await client.post(
                "/api/v1/rag/ingest",
                json={"doc_key": doc_key, "file_name": "AUTH.md", "content": content},
            )
            assert resp2.status_code == 200
            assert resp2.json()["status"] == "unchanged"
    finally:
        await get_raw_docs_collection().delete_many({"doc_key": doc_key})
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(delete(DocChunk).where(DocChunk.doc_key == doc_key))


async def test_hybrid_rrf_retrieval_and_citation_formatting() -> None:
    """Verify hybrid retrieval ranks exact error codes high and formats citations."""
    prefix = uuid.uuid4().hex[:8]
    doc_key_1 = f"test:rrf:{prefix}:api"
    doc_key_2 = f"test:rrf:{prefix}:readme"
    ingestor = DocumentIngestor()

    try:
        await ingestor.ingest_document(
            doc_key_1,
            "API_SPEC.md",
            "# API\n\n## Error Codes\nMissing bearer credentials return `ERR_AUTH_401`.\n",
        )
        await ingestor.ingest_document(
            doc_key_2,
            "README.md",
            "# Overview\n\n## Setup\nInstall Python 3.11 and run docker compose up -d.\n",
        )

        retriever = HybridRetriever()
        results = await retriever.retrieve("ERR_AUTH_401", top_k=3, doc_key_filter=doc_key_1)
        assert len(results) >= 1
        top = results[0]
        assert "ERR_AUTH_401" in top.content
        assert top.citation_id == "[API_SPEC.md §Error Codes, chunk_1]" or (
            top.citation_id.startswith("[API_SPEC.md §") and ", chunk_" in top.citation_id
        )
    finally:
        await get_raw_docs_collection().delete_many({"doc_key": {"$in": [doc_key_1, doc_key_2]}})
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(
                delete(DocChunk).where(DocChunk.doc_key.in_([doc_key_1, doc_key_2]))
            )


class _StubLLMRouter:
    """Deterministic stub LLMRouter for citation grounding and cache tests."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls = 0

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        self.calls += 1
        content = self._responses.pop(0) if self._responses else "Insufficient documentation"
        return LLMCompletionResponse(
            content=content,
            provider="stub",
            model_id="stub/test-model",
            tier_requested=request.model,
            latency_ms=1.5,
        )


async def test_rag_query_citation_grounding_and_cache_invalidation() -> None:
    """Verify grounding detects fabricated citations and ingestion invalidates Redis cache."""
    doc_key = f"test:ground:{uuid.uuid4().hex[:8]}"
    ingestor = DocumentIngestor()

    try:
        await ingestor.ingest_document(
            doc_key,
            "POLICY.md",
            "# Security\n\n## HITL Gate\nPosting requires a verified hitl_approval_token.\n",
        )
        retriever = HybridRetriever()
        retrieved = await retriever.retrieve("hitl_approval_token", top_k=2, doc_key_filter=doc_key)
        assert retrieved
        valid_cit = retrieved[0].citation_id

        # 1. Fabricated citation triggers grounding_passed=False
        stub_bad = _StubLLMRouter(
            [f"Token required {valid_cit}. Also see [BOGUS.md §Fake, chunk_99]."]
        )
        bad_service = CitedRAGService(retriever=retriever, llm_router=stub_bad)  # type: ignore[arg-type]
        app.dependency_overrides[get_rag_service] = lambda: bad_service

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_bad = await client.post(
                "/api/v1/rag/query",
                json={"query": "What token is required?", "doc_key_filter": doc_key},
            )
            assert r_bad.status_code == 200
            d_bad = r_bad.json()
            assert d_bad["grounding_passed"] is False
            assert "[BOGUS.md §Fake, chunk_99]" in d_bad["ungrounded_citations"]
            assert valid_cit in d_bad["verified_citations"]

            # 2. Clean grounded answer -> cached on second identical query
            stub_good = _StubLLMRouter(
                [f"Posting requires hitl_approval_token {valid_cit}.", f"Updated {valid_cit}."]
            )
            good_service = CitedRAGService(retriever=retriever, llm_router=stub_good)  # type: ignore[arg-type]
            app.dependency_overrides[get_rag_service] = lambda: good_service

            r_miss = await client.post(
                "/api/v1/rag/query",
                json={"query": "What does posting require?", "doc_key_filter": doc_key},
            )
            assert r_miss.status_code == 200
            assert r_miss.json()["grounding_passed"] is True
            assert r_miss.json()["cache_hit"] is False
            assert stub_good.calls == 1

            r_hit = await client.post(
                "/api/v1/rag/query",
                json={"query": "What does posting require?", "doc_key_filter": doc_key},
            )
            assert r_hit.status_code == 200
            assert r_hit.json()["cache_hit"] is True
            assert stub_good.calls == 1

            # 3. Re-ingesting updated doc invalidates cache
            await ingestor.ingest_document(
                doc_key,
                "POLICY.md",
                "# Security\n\n## HITL Gate\nPosting requires a signed hitl_approval_token.\n",
            )
            r_after = await client.post(
                "/api/v1/rag/query",
                json={"query": "What does posting require?", "doc_key_filter": doc_key},
            )
            assert r_after.status_code == 200
            assert r_after.json()["cache_hit"] is False
            assert stub_good.calls == 2
    finally:
        app.dependency_overrides.clear()
        await get_raw_docs_collection().delete_many({"doc_key": doc_key})
        factory = get_session_factory()
        async with factory() as session, session.begin():
            await session.execute(delete(DocChunk).where(DocChunk.doc_key == doc_key))


async def test_seed_docs_script_idempotent() -> None:
    """Verify seed_sample_docs seeds 3 docs on first run and reports unchanged on second."""
    import sys
    from pathlib import Path

    repo_root = str(Path(__file__).resolve().parents[2])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from scripts.seed_docs import SAMPLE_DOCS, seed_sample_docs

    doc_keys = [d[0] for d in SAMPLE_DOCS]
    await get_raw_docs_collection().delete_many({"doc_key": {"$in": doc_keys}})
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await session.execute(delete(DocChunk).where(DocChunk.doc_key.in_(doc_keys)))

    try:
        res1 = await seed_sample_docs()
        assert res1["summary"]["inserted"] == 3
        assert res1["summary"]["unchanged"] == 0

        res2 = await seed_sample_docs()
        assert res2["summary"]["inserted"] == 0
        assert res2["summary"]["unchanged"] == 3
    finally:
        await get_raw_docs_collection().delete_many({"doc_key": {"$in": doc_keys}})
        async with factory() as session, session.begin():
            await session.execute(delete(DocChunk).where(DocChunk.doc_key.in_(doc_keys)))
