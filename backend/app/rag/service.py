"""Cited RAG synthesis service with deterministic grounding check and Redis caching."""

import hashlib
import re
import time

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.db.redis import RedisCache, get_redis_client
from app.rag.ingest import RAG_CACHE_VERSION_KEY
from app.rag.retriever import HybridRetriever, RetrievedChunk
from app.services.llm_router import LLMCompletionRequest, LLMMessage, LLMRouter

_CITATION_RE = re.compile(r"\[[^\[\]]+§[^\[\]]+,\s*chunk_\d+\]")


class RAGQueryRequest(BaseModel):
    """Request payload for cited RAG Q&A."""

    query: str = Field(min_length=1)
    top_k: int | None = None
    model_tier: str = "tier:lightweight"
    doc_key_filter: str | None = None


class RAGQueryResponse(BaseModel):
    """Grounded RAG response with verified vs. ungrounded citation diagnostics."""

    answer: str
    citations: list[RetrievedChunk] = Field(default_factory=list)
    verified_citations: list[str] = Field(default_factory=list)
    ungrounded_citations: list[str] = Field(default_factory=list)
    grounding_passed: bool = True
    cache_hit: bool = False
    model_id: str | None = None
    provider: str | None = None
    latency_ms: float = 0.0


def extract_bracketed_citations(answer: str) -> list[str]:
    """Extract all bracketed [filename §section, chunk_N] citations from an answer."""
    seen: list[str] = []
    for match in _CITATION_RE.findall(answer):
        normalized = match.strip()
        if normalized not in seen:
            seen.append(normalized)
    return seen


class CitedRAGService:
    """Orchestrates Redis-cached hybrid retrieval, LLM synthesis, and citation grounding."""

    def __init__(
        self,
        settings: Settings | None = None,
        retriever: HybridRetriever | None = None,
        llm_router: LLMRouter | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._retriever = retriever or HybridRetriever(settings=self._settings)
        self._llm_router = llm_router or LLMRouter(settings=self._settings)

    async def _build_cache_key(self, req: RAGQueryRequest) -> str:
        redis = get_redis_client()
        version = await redis.get(RAG_CACHE_VERSION_KEY) or "0"
        top_k = req.top_k if req.top_k is not None else self._settings.rag_top_k
        raw = (
            f"{version}|{req.query.strip().lower()}|{top_k}|"
            f"{req.model_tier}|{req.doc_key_filter or ''}"
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def query(self, req: RAGQueryRequest) -> RAGQueryResponse:
        """Answer a query using retrieved documentation with deterministic citation checks."""
        start = time.perf_counter()
        cache = RedisCache(
            namespace="rag_query",
            default_ttl_sec=self._settings.rag_cache_ttl_sec,
        )
        cache_key = await self._build_cache_key(req)
        cached = await cache.get_json(cache_key)
        if cached is not None:
            resp = RAGQueryResponse.model_validate(cached)
            resp.cache_hit = True
            return resp

        chunks = await self._retriever.retrieve(
            query=req.query,
            top_k=req.top_k,
            doc_key_filter=req.doc_key_filter,
        )
        if not chunks:
            return RAGQueryResponse(
                answer="Insufficient documentation found to answer this query.",
                citations=[],
                verified_citations=[],
                ungrounded_citations=[],
                grounding_passed=True,
                cache_hit=False,
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
            )

        context_blocks = "\n\n".join(
            f"{c.citation_id} (lines {c.start_line}-{c.end_line}):\n{c.content}"
            for c in chunks
        )
        system_prompt = (
            "You are MergeGuard AI's documentation assistant. Answer strictly from the "
            "provided context chunks. Cite every factual claim inline using the exact "
            "citation tag format `[filename §section, chunk_N]`. If the context does not "
            "support an answer, reply exactly: 'Insufficient documentation'."
        )
        user_prompt = f"Context:\n{context_blocks}\n\nQuestion: {req.query}"

        try:
            llm_resp = await self._llm_router.complete(
                LLMCompletionRequest(
                    model=req.model_tier,
                    messages=[
                        LLMMessage(role="system", content=system_prompt),
                        LLMMessage(role="user", content=user_prompt),
                    ],
                    temperature=0.0,
                    max_tokens=768,
                )
            )
            answer_text = llm_resp.content
            model_id = llm_resp.model_id
            provider = llm_resp.provider
        except (RuntimeError, httpx.HTTPError):
            snippets = [
                f"- {c.content.strip().splitlines()[0][:200]} {c.citation_id}"
                for c in chunks[:3]
                if c.content.strip()
            ]
            fallback_line = f"Matched context at {chunks[0].citation_id}."
            answer_text = (
                "Offline deterministic summary from indexed repository documentation:\n"
                + ("\n".join(snippets) if snippets else fallback_line)
            )
            model_id = "deterministic-rag"
            provider = "offline"

        allowed_citations = {c.citation_id for c in chunks}
        extracted = extract_bracketed_citations(answer_text)
        verified = [c for c in extracted if c in allowed_citations]
        ungrounded = [c for c in extracted if c not in allowed_citations]
        grounding_passed = len(ungrounded) == 0

        response = RAGQueryResponse(
            answer=answer_text,
            citations=chunks,
            verified_citations=verified,
            ungrounded_citations=ungrounded,
            grounding_passed=grounding_passed,
            cache_hit=False,
            model_id=model_id,
            provider=provider,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )
        await cache.set_json(cache_key, response.model_dump())
        return response
