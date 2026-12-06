"""Documents, their pages (extraction provenance), retrieval chunks, embeddings and stored RAG answers.

Embeddings live in ``chunk_embeddings`` keyed by (chunk, model) with the vector dimension recorded per row, so
vectors from different models are never mixed: retrieval only compares the query with vectors of the *active*
model, and each model gets its own partial HNSW index (created on first use, see ``app.rag.retrieval``).
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    literal_column,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator, TypeEngine

from app.db.base import Base, JSONType, UTCDateTime, _now, str_enum

EMBEDDING_DIM = 384  # dimension of the default model (BAAI/bge-small-en-v1.5); other models record their own


class EmbeddingType(TypeDecorator[list[float]]):
    """pgvector ``vector`` (dimension stored per row, checked on insert) on PostgreSQL; JSON elsewhere."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector())
        return dialect.type_descriptor(JSON())

    def process_result_value(self, value: Any, dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        return [float(x) for x in value]


class Visibility(enum.StrEnum):
    PRIVATE = "private"  # a patient's own document: the patient and their care team
    LIBRARY = "library"  # shared reference library, readable by every signed-in user


class DocumentCategory(enum.StrEnum):
    RESEARCH_PAPER = "research_paper"
    GUIDELINE = "guideline"
    PUBLIC_HEALTH = "public_health"
    MEDICAL_REPORT = "medical_report"
    EDUCATIONAL = "educational"


class DocumentStatus(enum.StrEnum):
    PENDING = "pending"  # stored, waiting for a worker
    PROCESSING = "processing"  # extraction / OCR / chunking / embedding in progress
    COMPLETED = "completed"  # indexed and searchable
    FAILED = "failed"
    DELETING = "deleting"  # file and index being removed
    DELETED = "deleted"  # tombstone: metadata only, no file, text or vectors


ACTIVE_STATUSES = (DocumentStatus.PENDING, DocumentStatus.PROCESSING, DocumentStatus.COMPLETED, DocumentStatus.FAILED)


class ExtractionStatus(enum.StrEnum):
    PENDING = "pending"
    TEXT = "text"  # every page had a usable text layer
    OCR = "ocr"  # every page with content was read by OCR
    MIXED = "mixed"  # some pages text layer, some OCR
    FAILED = "failed"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_visibility_status", "visibility", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[DocumentCategory] = mapped_column(str_enum(DocumentCategory, "document_category"), nullable=False)
    visibility: Mapped[Visibility] = mapped_column(str_enum(Visibility, "document_visibility"), nullable=False)
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )  # owner of a private document
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    source_note: Mapped[str | None] = mapped_column(String(500))  # publisher / year / URL, as entered
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str | None] = mapped_column(String(300))  # cleared once deleted
    status: Mapped[DocumentStatus] = mapped_column(str_enum(DocumentStatus, "document_status"), nullable=False)
    extraction_status: Mapped[ExtractionStatus] = mapped_column(
        str_enum(ExtractionStatus, "extraction_status"), default=ExtractionStatus.PENDING, nullable=False
    )
    error: Mapped[str | None] = mapped_column(String(500))
    error_code: Mapped[str | None] = mapped_column(String(64))
    page_count: Mapped[int | None] = mapped_column(Integer)
    ocr_page_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int | None] = mapped_column(Integer)
    table_count: Mapped[int | None] = mapped_column(Integer)
    flagged_chunk_count: Mapped[int | None] = mapped_column(Integer)  # passages with instruction-like text
    embedding_model: Mapped[str | None] = mapped_column(String(120))
    embedding_dim: Mapped[int | None] = mapped_column(Integer)
    pdf_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONType)  # title/author/dates (sanitised)
    # Job tracking
    processing_stage: Mapped[str | None] = mapped_column(String(32))  # queued|extracting|ocr|chunking|embedding|...
    pages_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processing_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Which API process owns the processing/deletion job, until when (app.core.leases; P7-19 / P7-23).
    lease_owner: Mapped[str | None] = mapped_column(String(96))
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    indexed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True, lazy="noload"
    )

    @property
    def owner_id(self) -> uuid.UUID | None:
        return self.patient_id if self.visibility is Visibility.PRIVATE else self.uploaded_by_id


class DocumentPage(Base):
    """Per-page extraction provenance (how the text was obtained, how reliable it is) and the page text."""

    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number", name="uq_document_pages_doc_page"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)  # text | ocr | empty | ocr_unavailable
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)  # mean Tesseract word confidence, 0-100
    has_images: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    headings: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    table_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    width: Mapped[float | None] = mapped_column(Float)
    height: Mapped[float | None] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)  # patient (private) or uploader (library)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)  # chunks never span pages: == page
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # text | table
    section_heading: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(16), nullable=False, default="text")  # text | ocr
    injection_suspected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    document: Mapped[Document] = relationship(back_populates="chunks")


# Full-text index (PostgreSQL only). Keyword retrieval uses exactly this expression so the index applies.
FTS_CONFIG = "english"
fts_vector = func.to_tsvector(literal_column(f"'{FTS_CONFIG}'::regconfig"), DocumentChunk.__table__.c.text)
# A functional index is not attached to a table by its expression alone; bind it explicitly so create_all and
# Alembic see it.
Index("ix_document_chunks_fts", fts_vector, postgresql_using="gin", _table=cast(Table, DocumentChunk.__table__)).ddl_if(
    dialect="postgresql"
)


class ChunkEmbedding(Base):
    """One vector per (chunk, embedding model). The dimension is validated against the model before insert."""

    __tablename__ = "chunk_embeddings"

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dim: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingType(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)


class RagQuery(Base):
    """A question and the grounded answer returned (kept for history; erased with the account)."""

    __tablename__ = "rag_queries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    task: Mapped[str] = mapped_column(String(16), nullable=False, default="answer")  # answer | summary | compare
    question: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    answer: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    retrieval: Mapped[dict[str, Any] | None] = mapped_column(JSONType)  # chunk ids, scores, ranks, method
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)
