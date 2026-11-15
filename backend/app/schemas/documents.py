from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.documents import DocumentCategory, DocumentStatus, ExtractionStatus, Visibility
from app.schemas.common import ORMModel

SCORE_NOTE = (
    "Relevance scores rank passages for retrieval. They are not probabilities that a passage or an answer is correct."
)


class DocumentRead(ORMModel):
    id: uuid.UUID
    title: str
    filename: str
    category: DocumentCategory
    visibility: Visibility
    patient_id: uuid.UUID | None
    owner_id: uuid.UUID | None
    uploaded_by_id: uuid.UUID | None
    source_note: str | None
    size_bytes: int
    sha256: str
    status: DocumentStatus
    extraction_status: ExtractionStatus
    processing_stage: str | None
    pages_processed: int
    attempts: int
    error: str | None
    error_code: str | None
    page_count: int | None
    ocr_page_count: int | None
    chunk_count: int | None
    table_count: int | None
    flagged_chunk_count: int | None
    embedding_model: str | None
    embedding_dim: int | None
    needs_reindex: bool = False
    created_at: datetime
    processed_at: datetime | None
    indexed_at: datetime | None


class DocumentStatusRead(BaseModel):
    id: uuid.UUID
    status: DocumentStatus
    job: Literal["queued", "running", "completed", "failed", "deleting", "deleted"]
    stage: str | None
    pages_processed: int
    page_count: int | None
    attempts: int
    extraction_status: ExtractionStatus
    ocr_page_count: int | None
    error: str | None
    error_code: str | None
    processing_started_at: datetime | None
    processed_at: datetime | None
    indexed_at: datetime | None
    embedding_model: str | None
    needs_reindex: bool


class PassageOnPage(BaseModel):
    id: uuid.UUID
    kind: str
    section_heading: str | None
    start: int | None  # character offsets of the passage in the page text (text passages)
    end: int | None
    extraction_method: str
    injection_suspected: bool
    text: str


class HighlightBox(BaseModel):
    x0: float  # normalised 0-1 page coordinates
    top: float
    x1: float
    bottom: float


class DocumentPageRead(BaseModel):
    document_id: uuid.UUID
    document_title: str
    page_number: int
    page_count: int | None
    method: str  # text | ocr | empty | ocr_unavailable
    ocr_confidence: float | None
    has_images: bool
    headings: list[str]
    table_count: int
    width: float | None
    height: float | None
    text: str
    passages: list[PassageOnPage]
    highlight_boxes: list[HighlightBox]


class DownloadLink(BaseModel):
    url: str
    expires_in_seconds: int | None


class RagQueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    scope: Literal["all", "library", "patient"] = "all"
    patient_id: uuid.UUID | None = Field(default=None, description="Whose private documents to include")
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=20, description="Restrict to these")
    task: Literal["answer", "summary", "compare"] = Field(
        default="answer", description="summary: one or more documents; compare: two or more documents"
    )
    conversation_id: uuid.UUID | None = Field(default=None, description="Continue an earlier conversation")
    model: str | None = Field(default=None, max_length=100, description="One of the configured answer models")

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Ask a question of at least 3 characters")
        return v

    @model_validator(mode="after")
    def _documents_for_task(self) -> RagQueryRequest:
        n = len(set(self.document_ids or []))
        if self.task == "summary" and n < 1:
            raise ValueError("Choose at least one document to summarise.")
        if self.task == "compare" and n < 2:
            raise ValueError("Choose at least two documents to compare.")
        return self


class RelevanceRead(BaseModel):
    method: str  # semantic | keyword | hybrid | (+rerank)
    rank: int
    semantic_score: float | None  # cosine similarity
    semantic_rank: int | None
    keyword_score: float | None
    keyword_rank: int | None
    rrf_score: float | None
    rerank_score: float | None


class SourceRead(BaseModel):
    id: str  # "S1"
    source_id: uuid.UUID  # the chunk; GET /rag/sources/{source_id}
    document_id: uuid.UUID
    document_title: str
    category: DocumentCategory
    visibility: Visibility
    source_note: str | None
    page: int
    page_verified: bool  # the page exists in the document's extraction record and holds this passage
    section_heading: str | None
    kind: str
    extraction_method: str  # text | ocr (OCR text may contain recognition errors)
    ocr_confidence: float | None
    injection_suspected: bool
    similarity: float
    relevance: RelevanceRead
    quote: str  # verbatim sentence from the passage most relevant to the answer
    text: str  # the full retrieved passage
    viewer_url: str


class FactRead(BaseModel):
    text: str
    citations: list[str]


class RemovedStatement(BaseModel):
    text: str
    reason: str


class ModelUsed(BaseModel):
    provider: str
    name: str
    external: bool


class RagAnswer(BaseModel):
    id: uuid.UUID
    question: str
    task: str = "answer"
    conversation_id: uuid.UUID | None = None
    mode: Literal["generated", "extractive", "insufficient_evidence"]
    message: str | None = None  # the fixed sentence shown when evidence is insufficient
    coverage: Literal["yes", "partly"] | None = None  # the answering model's own judgement (generated answers)
    facts: list[FactRead]
    explanation: str | None
    explanation_note: str | None
    sources: list[SourceRead]
    unsupported_removed: list[RemovedStatement]
    urgent_notice: str | None
    model: ModelUsed | None
    embedding_model: str
    retrieval_method: str | None = None
    stale_documents: int = 0
    score_note: str = SCORE_NOTE
    usage: dict[str, int] | None
    latency_ms: int
    notice: str
    created_at: datetime


class RagHistoryItem(ORMModel):
    id: uuid.UUID
    question: str
    task: str
    conversation_id: uuid.UUID | None
    mode: str
    model: str | None
    created_at: datetime


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    scope: Literal["all", "library", "patient"] = "all"
    patient_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    mode: Literal["semantic", "keyword", "hybrid"] | None = None
    rerank: bool | None = None
    k: int = Field(default=10, ge=1, le=50)


class SearchResult(BaseModel):
    source_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    category: DocumentCategory
    page: int
    section_heading: str | None
    kind: str
    extraction_method: str
    snippet: str
    relevant: bool  # passes the same sufficiency threshold the question answering uses
    relevance: RelevanceRead
    viewer_url: str


class SearchResponse(BaseModel):
    query: str
    method: str
    embedding_model: str
    results: list[SearchResult]
    stale_documents: int
    score_note: str = SCORE_NOTE
    notice: str | None = None


class SourceDetail(BaseModel):
    source_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    category: DocumentCategory
    page: int
    page_count: int | None
    page_verified: bool
    section_heading: str | None
    kind: str
    extraction_method: str
    ocr_confidence: float | None
    injection_suspected: bool
    text: str
    page_text: str
    start: int | None
    end: int | None
    viewer_url: str
