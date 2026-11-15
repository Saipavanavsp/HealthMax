"""Documents (upload, status, pages, viewer images, reindex, delete) and retrieval-augmented Q&A / search."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile, status
from fastapi.responses import Response

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.rate_limit import rate_limit
from app.models.documents import Document, DocumentCategory, DocumentStatus, Visibility
from app.schemas.common import ErrorResponse, Page, PageParams
from app.schemas.documents import (
    DocumentPageRead,
    DocumentRead,
    DocumentStatusRead,
    DownloadLink,
    RagAnswer,
    RagHistoryItem,
    RagQueryRequest,
    SearchRequest,
    SearchResponse,
    SourceDetail,
)
from app.services import document_service, rag_service
from app.services.document_service import UploadError
from app.storage import get_storage

_errors: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}
documents = APIRouter(prefix="/documents", tags=["documents"], responses=_errors)
rag = APIRouter(prefix="/rag", tags=["document Q&A (RAG)"], responses=_errors)

_JOB = {
    DocumentStatus.PENDING: "queued",
    DocumentStatus.PROCESSING: "running",
    DocumentStatus.COMPLETED: "completed",
    DocumentStatus.FAILED: "failed",
    DocumentStatus.DELETING: "deleting",
    DocumentStatus.DELETED: "deleted",
}


def _read(doc: Document) -> DocumentRead:
    out = DocumentRead.model_validate(doc)
    out.needs_reindex = document_service.needs_reindex(doc)
    return out


@documents.post(
    "/upload",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("documents:upload", 20, 60))],
)
async def upload_document(
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    file: Annotated[UploadFile, File(description="PDF, up to DOCUMENT_MAX_MB")],
    title: Annotated[str, Form(min_length=1, max_length=300)],
    category: Annotated[DocumentCategory, Form()],
    visibility: Annotated[Visibility, Form()] = Visibility.PRIVATE,
    source_note: Annotated[str | None, Form(max_length=500)] = None,
    patient_id: Annotated[uuid.UUID | None, Form()] = None,
) -> DocumentRead:
    """Upload a PDF (content is checked, not just the extension). Private documents belong to a patient (default:
    yourself); library documents are shared reference material (administrators and verified professionals).
    Returns at once with `status = pending`; a worker extracts, OCRs (if needed), chunks and indexes it. Poll
    `GET /documents/{id}/status`. A file already uploaded to the same place is rejected (409)."""
    limit = get_settings().document_max_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise UploadError(f"The file is larger than {get_settings().document_max_mb} MB.")
    doc = document_service.upload(
        db, user, data, file.filename or "document.pdf", title, category, visibility, patient_id, source_note, ctx
    )
    return _read(doc)


@documents.get("", response_model=Page[DocumentRead])
def list_documents(
    user: CurrentUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    scope: Literal["all", "library", "patient"] = "all",
    patient_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=100, description="Title or filename contains")] = None,
) -> Page[DocumentRead]:
    items, total = document_service.list_documents(db, user, params, scope, patient_id, status_filter, q)
    return Page(items=[_read(d) for d in items], total=total, page=params.page, page_size=params.page_size)


@documents.get("/{document_id}", response_model=DocumentRead)
def get_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocumentRead:
    return _read(document_service.get_visible(db, user, document_id))


@documents.get("/{document_id}/status", response_model=DocumentStatusRead)
def document_status(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocumentStatusRead:
    """Processing job state: queued, running (with stage and pages processed), completed or failed (with reason)."""
    d = document_service.get_visible(db, user, document_id)
    return DocumentStatusRead(
        id=d.id,
        status=d.status,
        job=_JOB[d.status],
        stage=d.processing_stage,  # type: ignore[arg-type]
        pages_processed=d.pages_processed,
        page_count=d.page_count,
        attempts=d.attempts,
        extraction_status=d.extraction_status,
        ocr_page_count=d.ocr_page_count,
        error=d.error,
        error_code=d.error_code,
        processing_started_at=d.processing_started_at,
        processed_at=d.processed_at,
        indexed_at=d.indexed_at,
        embedding_model=d.embedding_model,
        needs_reindex=document_service.needs_reindex(d),
    )


@documents.get("/{document_id}/pages/{page_number}", response_model=DocumentPageRead)
def document_page(
    document_id: uuid.UUID,
    page_number: Annotated[int, Path(ge=1, le=5000)],
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    highlight: Annotated[uuid.UUID | None, Query(description="A source_id on this page to locate")] = None,
) -> DocumentPageRead:
    """Extracted text and provenance of one page (text layer or OCR, OCR confidence, headings), its indexed
    passages with character offsets, and - with `highlight` - normalised boxes locating that passage."""
    return DocumentPageRead.model_validate(
        document_service.get_page(db, user, document_id, page_number, highlight, ctx)
    )


@documents.get("/{document_id}/pages/{page_number}/image", response_class=Response)
def document_page_image(
    document_id: uuid.UUID,
    page_number: Annotated[int, Path(ge=1, le=5000)],
    user: CurrentUser,
    db: DbSession,
    scale: Annotated[float, Query(ge=0.5, le=3.0)] = 1.5,
) -> Response:
    """The page rendered as PNG for the in-app viewer (authenticated; the PDF itself is never exposed)."""
    png = document_service.render_page(db, user, document_id, page_number, scale)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@documents.post("/{document_id}/reindex", response_model=DocumentRead, status_code=status.HTTP_202_ACCEPTED)
def reindex_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> DocumentRead:
    """Re-extract, re-chunk and re-embed with the current embedding model (e.g. after changing EMBEDDING_MODEL)."""
    return _read(document_service.reindex(db, user, document_id, ctx))


@documents.delete("/{document_id}", response_model=DocumentRead)
def delete_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> DocumentRead:
    """Delete the file and everything indexed from it (pages, passages, vectors). The document goes through
    `deleting` to `deleted`; a metadata-only record remains for the audit trail."""
    return _read(document_service.delete_document(db, user, document_id, ctx))


@documents.get("/{document_id}/download", response_model=DownloadLink)
def download_link(document_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> DownloadLink:
    """A short-lived signed URL (S3 storage) or the authenticated file endpoint (local storage)."""
    doc, url = document_service.download(db, user, document_id, ctx)
    if url:
        return DownloadLink(url=url, expires_in_seconds=get_settings().s3_presign_seconds)
    return DownloadLink(url=f"{get_settings().api_v1_prefix}/documents/{doc.id}/file", expires_in_seconds=None)


@documents.get("/{document_id}/file", response_class=Response)
def download_file(document_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> Response:
    doc, _ = document_service.download(db, user, document_id, ctx)
    if not doc.storage_key:
        raise NotFoundError("Document not found.")
    safe = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in doc.filename)[:120] or "document.pdf"
    return Response(
        get_storage().get(doc.storage_key),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "no-store"},
    )


# ------------------------------------------------------------------ RAG


@rag.post("/query", response_model=RagAnswer, dependencies=[Depends(rate_limit("rag:query", 30, 60))])
def rag_query(req: RagQueryRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> RagAnswer:
    """Answer a question (or `task = summary | compare`) from the documents you can access. Every fact cites a
    retrieved passage (document and verified page) and is checked against it; unsupported statements are removed;
    when the documents don't contain the answer, `mode = insufficient_evidence` with a fixed message. Pass the
    returned `conversation_id` to ask a follow-up."""
    return rag_service.query(db, user, req, ctx)


@rag.post("/search", response_model=SearchResponse, dependencies=[Depends(rate_limit("rag:search", 60, 60))])
def rag_search(req: SearchRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> SearchResponse:
    """Passage search (semantic, keyword or hybrid) with per-stage scores and ranks. No answer is generated."""
    return rag_service.search(db, user, req, ctx)


@rag.get("/sources/{source_id}", response_model=SourceDetail)
def rag_source(source_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SourceDetail:
    """A cited passage with its page text and position, for the source explorer and viewer."""
    return rag_service.get_source(db, user, source_id)


@rag.get("/options")
def rag_options(_: CurrentUser) -> dict[str, Any]:
    """What the question-answering service is configured with (answer models a user may choose, retrieval)."""
    from app.rag import llm as llm_mod
    from app.rag.embeddings import active_model_id

    s = get_settings()
    info = llm_mod.provider_info()
    return {
        "answer_models": s.llm_models if info else [],
        "default_model": s.llm_model if info else None,
        "provider": info.provider if info else None,
        "external": info.external if info else False,
        "retrieval_mode": s.rag_retrieval_mode,
        "rerank": s.rag_rerank,
        "embedding_model": active_model_id(),
        "max_upload_mb": s.document_max_mb,
        "ocr_enabled": s.ocr_enabled,
    }


@rag.get("/history", response_model=Page[RagHistoryItem])
def rag_history(
    user: CurrentUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
) -> Page[RagHistoryItem]:
    items, total = rag_service.history(db, user, params, conversation_id)
    return Page(
        items=[RagHistoryItem.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@rag.get("/history/{query_id}", response_model=RagAnswer)
def rag_answer(query_id: uuid.UUID, user: CurrentUser, db: DbSession) -> RagAnswer:
    return rag_service.get_answer(db, user, query_id)
