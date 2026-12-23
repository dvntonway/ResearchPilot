"""RAG semantic search and grounded Q&A endpoints with slowapi rate limiting."""

from fastapi import APIRouter, Depends, Request, Response, status
from slowapi import Limiter
from sqlalchemy.orm import Session

from app.ai.base import EmbeddingProvider, LLMProvider
from app.api.deps import get_current_user, get_embedding_provider, get_llm_provider
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.rag import (
    AskRequest,
    AskResponse,
    Citation,
    SearchChunkResult,
    SearchRequest,
    SearchResponse,
)
from app.services.rag_service import answer_question, search_chunks


def create_rag_router(limiter: Limiter, settings: Settings) -> APIRouter:
    """Build the ``/rag`` router bound to an app-scoped rate limiter."""
    router = APIRouter(prefix="/rag", tags=["rag"])

    @router.post("/search", response_model=SearchResponse, status_code=status.HTTP_200_OK)
    @limiter.limit(settings.rag_rate_limit_search)
    def semantic_search(
        request: Request,  # noqa: ARG001 — required by slowapi
        response: Response,  # noqa: ARG001 — allows slowapi to attach rate-limit headers
        payload: SearchRequest,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
        cfg: Settings = Depends(get_settings),
    ) -> SearchResponse:
        """Search the authenticated user's indexed document chunks by cosine similarity."""
        threshold = (
            payload.min_score if payload.min_score is not None else cfg.rag_min_similarity_score
        )
        hits = search_chunks(
            db,
            user_id=current_user.id,
            query=payload.query,
            top_k=payload.top_k,
            min_score=threshold,
            embedding_provider=embedding_provider,
            document_ids=payload.document_ids,
            timeout_seconds=cfg.rag_request_timeout_seconds,
        )
        return SearchResponse(
            query=payload.query,
            embedding_model=embedding_provider.model_name,
            results=[
                SearchChunkResult(
                    chunk_id=hit.chunk_id,
                    document_id=hit.document_id,
                    filename=hit.filename,
                    chunk_index=hit.chunk_index,
                    page_number=hit.page_number,
                    score=hit.score,
                    content=hit.content,
                    excerpt=hit.excerpt,
                )
                for hit in hits
            ],
        )

    @router.post("/ask", response_model=AskResponse, status_code=status.HTTP_200_OK)
    @limiter.limit(settings.rag_rate_limit_ask)
    def ask_question(
        request: Request,  # noqa: ARG001 — required by slowapi
        response: Response,  # noqa: ARG001 — allows slowapi to attach rate-limit headers
        payload: AskRequest,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
        llm_provider: LLMProvider = Depends(get_llm_provider),
        cfg: Settings = Depends(get_settings),
    ) -> AskResponse:
        """Answer a research question strictly grounded in retrieved document chunks."""
        threshold = (
            payload.min_score if payload.min_score is not None else cfg.rag_min_similarity_score
        )
        result = answer_question(
            db,
            user_id=current_user.id,
            question=payload.question,
            top_k=payload.top_k,
            min_score=threshold,
            max_context_chars=cfg.rag_max_context_chars,
            embedding_provider=embedding_provider,
            llm_provider=llm_provider,
            document_ids=payload.document_ids,
            timeout_seconds=cfg.rag_request_timeout_seconds,
        )
        return AskResponse(
            question=payload.question,
            answer=result.answer,
            model_used=result.model_used,
            citations=[
                Citation(
                    source_number=c.source_number,
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    filename=c.filename,
                    chunk_index=c.chunk_index,
                    page_number=c.page_number,
                    score=c.score,
                    excerpt=c.excerpt,
                )
                for c in result.citations
            ],
        )

    return router
