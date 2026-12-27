"""FastAPI endpoints for hybrid RAG ingestion, document listing, and cited Q&A."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.rag.ingest import DocumentIngestor, IngestResult
from app.rag.service import CitedRAGService, RAGQueryRequest, RAGQueryResponse

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


class IngestRequest(BaseModel):
    """Request payload for ingesting a technical document."""

    doc_key: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    content: str = Field(min_length=1)


def get_document_ingestor() -> DocumentIngestor:
    """Provide a DocumentIngestor instance (overridable in tests)."""
    return DocumentIngestor()


def get_rag_service() -> CitedRAGService:
    """Provide a CitedRAGService instance (overridable in tests)."""
    return CitedRAGService()


@router.post("/ingest", response_model=IngestResult)
async def ingest_document(
    req: IngestRequest,
    ingestor: DocumentIngestor = Depends(get_document_ingestor),  # noqa: B008
) -> IngestResult:
    """Idempotently ingest a technical document into MongoDB and Postgres pgvector."""
    return await ingestor.ingest_document(
        doc_key=req.doc_key,
        file_name=req.file_name,
        content=req.content,
    )


@router.get("/documents")
async def list_documents(
    ingestor: DocumentIngestor = Depends(get_document_ingestor),  # noqa: B008
) -> dict[str, Any]:
    """List distinct ingested documents with chunk counts and embedding metadata."""
    docs = await ingestor.list_documents()
    return {"count": len(docs), "documents": docs}


@router.post("/query", response_model=RAGQueryResponse)
async def query_rag(
    req: RAGQueryRequest,
    service: CitedRAGService = Depends(get_rag_service),  # noqa: B008
) -> RAGQueryResponse:
    """Run hybrid RRF retrieval + cited synthesis + grounding verification."""
    return await service.query(req)
