"""Document lifecycle: upload -> pending -> processing -> completed | failed; reindex; deleting -> deleted.

Processing (in a worker, see app.rag.jobs): extract (text layer, OCR fallback) -> structure-aware chunks ->
embeddings (active model, dimension-checked) -> one transaction replacing the document's pages, chunks and vectors.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import and_, delete, func, insert, or_, select
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.db.session import get_sessionmaker
from app.models.documents import (
    ACTIVE_STATUSES,
    ChunkEmbedding,
    Document,
    DocumentCategory,
    DocumentChunk,
    DocumentPage,
    DocumentStatus,
    ExtractionStatus,
    Visibility,
)
from app.models.user import Role, User, VerificationStatus
from app.rag import jobs
from app.rag.chunking import chunk_pages
from app.rag.embeddings import EmbeddingError, active_model_id, get_embeddings
from app.rag.pdf import PDFError, ProcessingTimeout, extract_document, find_text_boxes, render_page_png, validate_upload
from app.rag.retrieval import ensure_vector_index
from app.schemas.common import PageParams
from app.services import audit_service
from app.services.access_control import Access, accessible_patient_ids, can_access_patient
from app.services.activity_service import has_ai_consent
from app.services.context import RequestContext
from app.services.measurement_service import resolve_patient
from app.storage import StorageError, get_storage

log = get_logger(__name__)


class UploadError(AppError):
    status_code = 400
    code = "invalid_document"


def can_manage_library(user: User) -> bool:
    if user.role is Role.ADMIN:
        return True
    prof = user.professional_profile
    return (
        user.role is Role.PROFESSIONAL and prof is not None and prof.verification_status is VerificationStatus.VERIFIED
    )


def _consented_patient_ids(db: Session, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if not ids:
        return []
    return [u.id for u in db.scalars(select(User).where(User.id.in_(ids))) if has_ai_consent(u)]


def visibility_filter(
    db: Session, actor: User, include_library: bool, patient_ids: list[uuid.UUID] | None
) -> ColumnElement[bool]:
    """Documents ``actor`` may see. Private documents: only patients the actor may access (never admins).
    Deleted documents are never visible."""
    conds: list[ColumnElement[bool]] = []
    if include_library:
        conds.append(Document.visibility == Visibility.LIBRARY)
    if actor.role is not Role.ADMIN:
        allowed = set(accessible_patient_ids(db, actor))
        wanted = allowed if patient_ids is None else allowed & set(patient_ids)
        if wanted:
            conds.append(and_(Document.visibility == Visibility.PRIVATE, Document.patient_id.in_(wanted)))
    vis = or_(*conds) if conds else Document.id.is_(None)
    return and_(vis, Document.status.in_(ACTIVE_STATUSES))


def get_visible(db: Session, actor: User, document_id: uuid.UUID) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.status not in ACTIVE_STATUSES:
        raise NotFoundError("Document not found.")
    if doc.visibility is Visibility.LIBRARY:
        return doc
    if actor.role is Role.ADMIN or doc.patient_id is None or not can_access_patient(db, actor, doc.patient_id):
        raise NotFoundError("Document not found.")  # don't reveal private documents exist
    return doc


def _can_manage(actor: User, doc: Document) -> bool:
    return (doc.visibility is Visibility.LIBRARY and (actor.role is Role.ADMIN or doc.uploaded_by_id == actor.id)) or (
        doc.visibility is Visibility.PRIVATE and actor.id in (doc.patient_id, doc.uploaded_by_id)
    )


# ------------------------------------------------------------------ upload


def upload(
    db: Session,
    actor: User,
    data: bytes,
    filename: str,
    title: str,
    category: DocumentCategory,
    visibility: Visibility,
    patient_id: uuid.UUID | None,
    source_note: str | None,
    ctx: RequestContext,
    schedule: Callable[[uuid.UUID], None] | None = None,
) -> Document:
    try:
        validate_upload(data, filename)
    except PDFError as exc:
        raise UploadError(str(exc)) from exc

    owner: uuid.UUID | None = None
    if visibility is Visibility.LIBRARY:
        if not can_manage_library(actor):
            raise PermissionDeniedError("Only administrators and verified professionals can add to the shared library.")
        if category is DocumentCategory.MEDICAL_REPORT:
            raise UploadError("Personal medical reports cannot be added to the shared library. Upload them privately.")
    else:
        patient = resolve_patient(db, actor, patient_id, Access.WRITE)
        if not has_ai_consent(patient):
            who = "You have" if patient.id == actor.id else "This patient has"
            raise PermissionDeniedError(
                f"{who} not consented to AI analysis. Documents are indexed with an AI embedding model, so "
                "'Let AI features analyse my data' must be on in Settings."
            )
        owner = patient.id

    sha = hashlib.sha256(data).hexdigest()
    dup = db.scalar(
        select(Document.id).where(
            Document.sha256 == sha,
            Document.visibility == visibility,
            Document.patient_id.is_(None) if owner is None else Document.patient_id == owner,
            Document.status.in_(ACTIVE_STATUSES),
        )
    )
    if dup is not None:
        raise ConflictError("This file has already been uploaded here.", details={"document_id": str(dup)})

    doc_id = uuid.uuid4()
    key = f"documents/{doc_id}.pdf"  # server-generated: the client filename never reaches the storage path
    get_storage().put(key, data, "application/pdf")
    doc = Document(
        id=doc_id,
        title=title.strip()[:300] or filename,
        filename=filename[:255],
        category=category,
        visibility=visibility,
        patient_id=owner,
        uploaded_by_id=actor.id,
        source_note=(source_note or "").strip()[:500] or None,
        content_type="application/pdf",
        size_bytes=len(data),
        sha256=sha,
        storage_key=key,
        status=DocumentStatus.PENDING,
        extraction_status=ExtractionStatus.PENDING,
        processing_stage="queued",
    )
    db.add(doc)
    audit_service.record(
        db,
        "document.upload",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="document",
        resource_id=doc_id,
        details={"visibility": visibility.value, "category": category.value, "size_bytes": len(data)},
    )
    try:
        db.commit()
    except Exception:
        # The file is stored before the row is committed; if the commit fails, remove the file again so storage
        # never keeps an unreferenced (and unaudited) document (Phase 7 Stage 10 finding: orphaned objects).
        db.rollback()
        try:
            get_storage().delete(key)
        except Exception as exc:  # noqa: BLE001 - best effort; the original error is what the client needs
            log.warning("document.orphan_cleanup_failed", document_id=str(doc_id), error_type=type(exc).__name__)
        raise
    (schedule or jobs.submit)(doc_id)
    db.refresh(doc)
    return doc


# ------------------------------------------------------------------ processing


def _transient(exc: BaseException) -> bool:
    if isinstance(exc, (PDFError, ProcessingTimeout)):
        return False
    if isinstance(exc, (ConnectionError, OperationalError, StorageError)) or (
        isinstance(exc, TimeoutError) and not isinstance(exc, ProcessingTimeout)
    ):
        return True
    if isinstance(exc, DBAPIError):
        return bool(exc.connection_invalidated)
    return type(exc).__name__ in (
        "ConnectError",
        "ReadTimeout",
        "ConnectTimeout",
        "EndpointConnectionError",
        "ResponseError",
        "RemoteProtocolError",
    )


def process_document(document_id: uuid.UUID) -> None:
    """Run (and retry transient failures of) processing for one document. Safe to call twice."""
    s = get_settings()
    for attempt in range(1, s.document_max_attempts + 1):
        try:
            _process_once(document_id)
            return
        except Exception as exc:  # noqa: BLE001 - classified; the document records the outcome
            transient = _transient(exc) or (isinstance(exc, EmbeddingError) and "returned" not in str(exc))
            if transient and attempt < s.document_max_attempts:
                log.warning(
                    "document.retry", document_id=str(document_id), attempt=attempt, error_type=type(exc).__name__
                )
                time.sleep(min(30.0, 0.5 * 2**attempt))
                continue
            _fail(document_id, exc)
            return


def _fail(document_id: uuid.UUID, exc: BaseException) -> None:
    if isinstance(exc, PDFError):
        code, msg = "invalid_pdf", str(exc)
    elif isinstance(exc, ProcessingTimeout):
        code = "timeout"
        msg = f"Processing took longer than {get_settings().document_processing_timeout_seconds} s and was stopped."
    elif isinstance(exc, EmbeddingError):
        code, msg = "embedding_error", f"The embedding model failed: {str(exc)[:300]}"
    else:
        log.exception(
            "document.processing_failed", document_id=str(document_id), error_type=type(exc).__name__, exc_info=exc
        )
        code, msg = "processing_error", "Processing failed. Try reindexing or uploading the file again."
    with get_sessionmaker()() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status not in (DocumentStatus.PENDING, DocumentStatus.PROCESSING):
            return
        doc.status, doc.error, doc.error_code = DocumentStatus.FAILED, msg, code
        doc.processing_stage, doc.processed_at = "failed", utcnow()
        if doc.extraction_status is ExtractionStatus.PENDING:
            doc.extraction_status = ExtractionStatus.FAILED
        _notify_processed(db, doc)
        db.commit()


def _notify_processed(db: Session, doc: Document) -> None:
    from app.services import notification_service

    try:
        notification_service.on_document_processed(db, doc)
    except Exception as exc:  # noqa: BLE001 - a notification must never fail document processing
        log.warning("document.notify_failed", document_id=str(doc.id), error_type=type(exc).__name__)


def _progress(document_id: uuid.UUID) -> Callable[[str, int], None]:
    last: dict[str, Any] = {"t": 0.0, "stage": ""}

    def update(stage: str, pages: int) -> None:
        now = time.monotonic()
        if stage == last["stage"] and now - last["t"] < 1.0:  # at most one write per second per stage
            return
        last["t"], last["stage"] = now, stage
        with get_sessionmaker()() as db:
            doc = db.get(Document, document_id)
            if doc is not None and doc.status is DocumentStatus.PROCESSING:
                doc.processing_stage, doc.pages_processed = stage, pages
                db.commit()

    return update


def _process_once(document_id: uuid.UUID) -> None:
    s = get_settings()
    t0 = time.perf_counter()
    deadline = time.monotonic() + s.document_processing_timeout_seconds
    with get_sessionmaker()() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status not in (DocumentStatus.PENDING, DocumentStatus.PROCESSING) or not doc.storage_key:
            return
        doc.status, doc.processing_stage, doc.pages_processed = DocumentStatus.PROCESSING, "extracting", 0
        doc.attempts += 1
        doc.processing_started_at = utcnow()
        doc.error = doc.error_code = None
        db.commit()
        key, owner = doc.storage_key, doc.owner_id
    progress = _progress(document_id)

    ext = extract_document(get_storage().get(key), progress=progress, deadline=deadline)
    progress("chunking", len(ext.pages))
    chunks = chunk_pages(ext.pages)
    if not chunks:
        raise PDFError("No usable text was found in the document.")
    progress("embedding", len(ext.pages))
    emb = get_embeddings()
    vectors: list[list[float]] = []
    texts = [c.embedding_text() for c in chunks]
    for i in range(0, len(texts), s.embedding_batch_size):
        if time.monotonic() > deadline:
            raise ProcessingTimeout("Embedding took too long.")
        vectors += emb.embed_documents(texts[i : i + s.embedding_batch_size])
    model, dim = emb.model_id, emb.dim

    progress("indexing", len(ext.pages))
    with get_sessionmaker()() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status is not DocumentStatus.PROCESSING:
            return  # deleted (or reset) while we worked: write nothing
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))  # embeddings cascade
        db.execute(delete(ChunkEmbedding).where(ChunkEmbedding.document_id == doc.id))
        db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
        db.execute(
            insert(DocumentPage),
            [
                {
                    "id": uuid.uuid4(),
                    "document_id": doc.id,
                    "page_number": p.number,
                    "method": p.method,
                    "char_count": len(p.text),
                    "ocr_confidence": p.ocr_confidence,
                    "has_images": p.has_images,
                    "headings": p.headings[:50],
                    "table_count": len(p.tables),
                    "width": p.width,
                    "height": p.height,
                    "text": p.text,
                }
                for p in ext.pages
            ],
        )
        rows, emb_rows = [], []
        for c, v in zip(chunks, vectors, strict=True):
            cid = uuid.uuid4()
            rows.append(
                {
                    "id": cid,
                    "document_id": doc.id,
                    "owner_id": owner,
                    "chunk_index": c.index,
                    "page": c.page,
                    "page_end": c.page,
                    "kind": c.kind,
                    "section_heading": c.section_heading,
                    "text": c.text,
                    "char_count": c.char_count,
                    "content_hash": c.content_hash,
                    "extraction_method": c.method,
                    "injection_suspected": c.injection_suspected,
                }
            )
            emb_rows.append(
                {
                    "chunk_id": cid,
                    "model": model,
                    "document_id": doc.id,
                    "dim": dim,
                    "embedding": v,
                    "created_at": utcnow(),
                }
            )
        for i in range(0, len(rows), 500):
            db.execute(insert(DocumentChunk), rows[i : i + 500])
            db.execute(insert(ChunkEmbedding), emb_rows[i : i + 500])
        now = utcnow()
        doc.status, doc.processing_stage = DocumentStatus.COMPLETED, "done"
        doc.extraction_status = ExtractionStatus(ext.status)
        doc.page_count, doc.pages_processed = len(ext.pages), len(ext.pages)
        doc.ocr_page_count = ext.ocr_pages
        doc.chunk_count, doc.table_count = len(rows), sum(len(p.tables) for p in ext.pages)
        doc.flagged_chunk_count = sum(c.injection_suspected for c in chunks)
        doc.embedding_model, doc.embedding_dim = model, dim
        doc.pdf_metadata = ext.metadata or None
        doc.indexed_at = doc.processed_at = now
        from app.services import report_compare_service

        report_compare_service.on_document_completed(db, doc)  # lab values for review (medical reports only)
        _notify_processed(db, doc)
        db.commit()
        ensure_vector_index(db, model, dim)
    log.info(
        "document.processed",
        document_id=str(document_id),
        chunks=len(rows),
        pages=len(ext.pages),
        ocr_pages=ext.ocr_pages,
        duration_ms=round((time.perf_counter() - t0) * 1000),
    )


# ------------------------------------------------------------------ queries


def list_documents(
    db: Session,
    actor: User,
    params: PageParams,
    scope: str,
    patient_id: uuid.UUID | None,
    status: DocumentStatus | None = None,
    q: str | None = None,
) -> tuple[list[Document], int]:
    if patient_id is not None:
        resolve_patient(db, actor, patient_id, Access.READ)
    include_library = scope in ("all", "library")
    # None = every patient the actor may access; [] = none (library only)
    patients: list[uuid.UUID] | None = [] if scope == "library" else ([patient_id] if patient_id else None)
    stmt = select(Document).where(visibility_filter(db, actor, include_library, patients))
    if status is not None:
        stmt = stmt.where(Document.status == status)
    if q:
        like = f"%{q.strip()[:100].replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(Document.title.ilike(like), Document.filename.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(Document.created_at.desc()).offset(params.offset).limit(params.page_size))
    return list(items), total


def needs_reindex(doc: Document) -> bool:
    return doc.status is DocumentStatus.COMPLETED and doc.embedding_model != active_model_id()


# ------------------------------------------------------------------ reindex / delete


def reindex(db: Session, actor: User, document_id: uuid.UUID, ctx: RequestContext) -> Document:
    doc = get_visible(db, actor, document_id)
    if not _can_manage(actor, doc):
        raise PermissionDeniedError("You can only reindex documents you uploaded (or your own records).")
    if doc.status in (DocumentStatus.PENDING, DocumentStatus.PROCESSING):
        raise ConflictError("This document is already being processed.")
    if doc.visibility is Visibility.PRIVATE and doc.patient_id:
        patient = db.get(User, doc.patient_id)
        if patient is None or not has_ai_consent(patient):
            raise PermissionDeniedError(
                "The patient has not consented to AI analysis, so the document cannot be indexed."
            )
    doc.status, doc.processing_stage, doc.pages_processed, doc.attempts = DocumentStatus.PENDING, "queued", 0, 0
    doc.error = doc.error_code = None
    audit_service.record(
        db,
        "document.reindex",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="document",
        resource_id=doc.id,
        details={"embedding_model": active_model_id()},
    )
    db.commit()
    jobs.submit(doc.id)
    db.refresh(doc)
    return doc


def delete_document(db: Session, actor: User, document_id: uuid.UUID, ctx: RequestContext) -> Document:
    doc = get_visible(db, actor, document_id) if actor.role is not Role.ADMIN else db.get(Document, document_id)
    if doc is None or doc.status not in ACTIVE_STATUSES:
        raise NotFoundError("Document not found.")
    if not _can_manage(actor, doc):
        raise PermissionDeniedError("You can only delete documents you uploaded (or your own records).")
    doc.status, doc.processing_stage = DocumentStatus.DELETING, "deleting"
    audit_service.record(
        db, "document.delete", ctx=ctx, actor_id=actor.id, resource_type="document", resource_id=document_id
    )
    db.commit()
    jobs.submit_deletion(doc.id)
    db.refresh(doc)
    return doc


def finish_deletion(document_id: uuid.UUID) -> None:
    """Remove the file, pages, chunks and vectors; keep a metadata-only tombstone (status ``deleted``)."""
    with get_sessionmaker()() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status is not DocumentStatus.DELETING:
            return
        if doc.storage_key:
            try:
                get_storage().delete(doc.storage_key)
            except Exception as exc:  # noqa: BLE001 - stays 'deleting'; retried on restart
                log.warning("document.delete_storage_failed", document_id=str(doc.id), error_type=type(exc).__name__)
                return
        db.execute(delete(ChunkEmbedding).where(ChunkEmbedding.document_id == doc.id))
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
        db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
        from app.services import report_compare_service

        report_compare_service.purge_document(db, doc.id)  # values read from the report and their review
        doc.status, doc.processing_stage, doc.deleted_at = DocumentStatus.DELETED, None, utcnow()
        doc.storage_key = None
        doc.chunk_count = doc.flagged_chunk_count = None
        doc.pdf_metadata = None
        db.commit()


def download(db: Session, actor: User, document_id: uuid.UUID, ctx: RequestContext) -> tuple[Document, str | None]:
    doc = get_visible(db, actor, document_id)
    if not doc.storage_key:
        raise NotFoundError("Document not found.")
    url = get_storage().presigned_url(doc.storage_key, doc.filename)
    if doc.visibility is Visibility.PRIVATE:
        audit_service.record(
            db, "document.download", ctx=ctx, actor_id=actor.id, resource_type="document", resource_id=doc.id
        )
        db.commit()
    return doc, url


def purge_patient_documents(db: Session, patient_id: uuid.UUID) -> None:
    """Account erasure: remove the patient's private documents outright (files, pages, chunks, vectors). Caller
    commits."""
    from app.services import report_compare_service

    storage = get_storage()
    report_compare_service.purge_patient(db, patient_id)
    for doc in db.scalars(select(Document).where(Document.patient_id == patient_id)):
        if doc.storage_key:
            storage.delete(doc.storage_key)
        db.delete(doc)


# ------------------------------------------------------------------ pages (viewer)


def _completed(db: Session, actor: User, document_id: uuid.UUID) -> Document:
    doc = get_visible(db, actor, document_id)
    if doc.status is not DocumentStatus.COMPLETED:
        raise ConflictError("The document is not processed yet.")
    return doc


def get_page(
    db: Session,
    actor: User,
    document_id: uuid.UUID,
    page_number: int,
    highlight: uuid.UUID | None,
    ctx: RequestContext,
) -> dict[str, Any]:
    doc = _completed(db, actor, document_id)
    page = db.scalar(
        select(DocumentPage).where(DocumentPage.document_id == doc.id, DocumentPage.page_number == page_number)
    )
    if page is None:
        raise NotFoundError(f"Page {page_number} does not exist (the document has {doc.page_count} pages).")
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id, DocumentChunk.page == page_number)
        .order_by(DocumentChunk.chunk_index)
    ).all()
    passages = []
    for c in chunks:
        start = page.text.find(c.text[:80]) if c.kind == "text" else -1
        passages.append(
            {
                "id": str(c.id),
                "kind": c.kind,
                "section_heading": c.section_heading,
                "start": start if start >= 0 else None,
                "end": start + len(c.text) if start >= 0 else None,
                "extraction_method": c.extraction_method,
                "injection_suspected": c.injection_suspected,
                "text": c.text,
            }
        )
    boxes: list[dict[str, float]] = []
    if highlight is not None:
        target = next((c for c in chunks if c.id == highlight), None)
        if target is None:
            raise NotFoundError("That passage is not on this page.")
        if page.method == "text" and doc.storage_key:
            boxes = find_text_boxes(get_storage().get(doc.storage_key), page_number, target.text)
    if doc.visibility is Visibility.PRIVATE:
        audit_service.record(
            db,
            "document.view_page",
            ctx=ctx,
            actor_id=actor.id,
            resource_type="document",
            resource_id=doc.id,
            details={"page": page_number},
        )
        db.commit()
    return {
        "document_id": doc.id,
        "document_title": doc.title,
        "page_number": page.page_number,
        "page_count": doc.page_count,
        "method": page.method,
        "ocr_confidence": page.ocr_confidence,
        "has_images": page.has_images,
        "headings": page.headings,
        "table_count": page.table_count,
        "width": page.width,
        "height": page.height,
        "text": page.text,
        "passages": passages,
        "highlight_boxes": boxes,
    }


def render_page(db: Session, actor: User, document_id: uuid.UUID, page_number: int, scale: float) -> bytes:
    doc = _completed(db, actor, document_id)
    if not doc.storage_key or not 1 <= page_number <= (doc.page_count or 0):
        raise NotFoundError("Page not found.")
    try:
        return render_page_png(get_storage().get(doc.storage_key), page_number, scale)
    except PDFError as exc:
        raise NotFoundError(str(exc)) from exc
