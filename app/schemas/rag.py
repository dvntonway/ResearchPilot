"""Semantic search and grounded RAG Q&A API schemas."""

from uuid import UUID

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    document_ids: list[UUID] | None = None
    min_score: float | None = Field(default=None, ge=-1.0, le=1.0)


class SearchChunkResult(BaseModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_number: int | None = None
    score: float
    content: str
    excerpt: str


class SearchResponse(BaseModel):
    query: str
    results: list[SearchChunkResult]
    embedding_model: str


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    document_ids: list[UUID] | None = None
    min_score: float | None = Field(default=None, ge=-1.0, le=1.0)


class Citation(BaseModel):
    source_number: int
    chunk_id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_number: int | None = None
    score: float
    excerpt: str


class AskResponse(BaseModel):
    question: str
    answer: str
    citations: list[Citation]
    model_used: str
