"""Hybrid semantic (pgvector) + lexical (tsvector) retriever with RRF fusion."""

from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.db.models import DocChunk
from app.db.postgres import get_session_factory
from app.rag.embeddings import EmbeddingService


class RetrievedChunk(BaseModel):
    """Ranked chunk returned by hybrid retrieval with deterministic citation ID."""

    chunk_id: str
    doc_key: str
    file_name: str
    section_heading: str
    chunk_index: int
    start_line: int
    end_line: int
    content: str
    citation_id: str
    rrf_score: float
    vector_rank: int | None = None
    lexical_rank: int | None = None


def format_citation_id(
    file_name: str, section_heading: str | None, chunk_index: int
) -> str:
    """Format deterministic citation tag matching [filename §section, chunk_N]."""
    section = section_heading or "Document"
    return f"[{file_name} §{section}, chunk_{chunk_index}]"


class HybridRetriever:
    """Executes semantic + lexical search against Postgres and merges via RRF."""

    def __init__(
        self,
        settings: Settings | None = None,
        embedder: EmbeddingService | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._embedder = embedder or EmbeddingService(settings=self._settings)

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        doc_key_filter: str | None = None,
    ) -> list[RetrievedChunk]:
        """Run semantic + lexical searches and fuse rankings via RRF."""
        k = top_k if top_k is not None else self._settings.rag_top_k
        candidate_limit = max(k * 3, 15)
        rrf_k = self._settings.rag_rrf_k
        vec_weight = self._settings.rag_vector_weight
        lex_weight = self._settings.rag_lexical_weight

        vectors, _ = await self._embedder.embed_texts([query])
        query_vec = vectors[0]

        factory = get_session_factory()
        async with factory() as session:
            # 1. Semantic vector search
            vec_stmt = select(DocChunk).order_by(DocChunk.embedding.cosine_distance(query_vec))
            if doc_key_filter:
                vec_stmt = vec_stmt.where(DocChunk.doc_key == doc_key_filter)
            vec_stmt = vec_stmt.limit(candidate_limit)
            vec_rows = list((await session.execute(vec_stmt)).scalars().all())

            # 2. Lexical full-text search
            ts_query = func.websearch_to_tsquery("english", query)
            lex_stmt = (
                select(DocChunk)
                .where(DocChunk.content_tsv.op("@@")(ts_query))
                .order_by(func.ts_rank_cd(DocChunk.content_tsv, ts_query).desc())
            )
            if doc_key_filter:
                lex_stmt = lex_stmt.where(DocChunk.doc_key == doc_key_filter)
            lex_stmt = lex_stmt.limit(candidate_limit)
            lex_rows = list((await session.execute(lex_stmt)).scalars().all())

        # Merge via Reciprocal Rank Fusion
        by_id: dict[str, DocChunk] = {}
        vec_ranks: dict[str, int] = {}
        lex_ranks: dict[str, int] = {}

        for rank, row in enumerate(vec_rows, start=1):
            cid = str(row.id)
            by_id[cid] = row
            vec_ranks[cid] = rank

        for rank, row in enumerate(lex_rows, start=1):
            cid = str(row.id)
            by_id[cid] = row
            lex_ranks[cid] = rank

        fused: list[RetrievedChunk] = []
        for cid, row in by_id.items():
            v_rank = vec_ranks.get(cid)
            l_rank = lex_ranks.get(cid)
            score = 0.0
            if v_rank is not None:
                score += vec_weight / (rrf_k + v_rank)
            if l_rank is not None:
                score += lex_weight / (rrf_k + l_rank)

            fused.append(
                RetrievedChunk(
                    chunk_id=cid,
                    doc_key=row.doc_key,
                    file_name=row.file_name,
                    section_heading=row.section_heading or "Document",
                    chunk_index=row.chunk_index,
                    start_line=row.start_line,
                    end_line=row.end_line,
                    content=row.content,
                    citation_id=format_citation_id(
                        row.file_name, row.section_heading, row.chunk_index
                    ),
                    rrf_score=round(score, 8),
                    vector_rank=v_rank,
                    lexical_rank=l_rank,
                )
            )

        fused.sort(key=lambda c: c.rrf_score, reverse=True)
        return fused[:k]
