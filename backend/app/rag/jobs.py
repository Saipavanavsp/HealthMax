"""Document processing jobs: a bounded worker pool inside the API process.

Uploads return immediately with status ``pending``; a worker moves the document through ``processing`` (stages:
extracting, ocr, chunking, embedding, indexing) to ``completed`` or ``failed``. Progress, attempts and errors are
stored on the document, so ``GET /documents/{id}/status`` shows queued / running / completed / failed.

* Transient failures (storage, database or embedding-service connection errors) are retried with back-off up to
  ``DOCUMENT_MAX_ATTEMPTS``; invalid PDFs and timeouts are not.
* A whole-document timeout (``DOCUMENT_PROCESSING_TIMEOUT_SECONDS``) is checked between pages and batches.
* On startup, documents left ``pending``/``processing``/``deleting`` by a restart are picked up again.
API request threads never do this work, so large PDFs don't block the API.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import utcnow
from app.db.session import get_sessionmaker
from app.models.documents import Document, DocumentStatus

log = get_logger(__name__)
_executor: ThreadPoolExecutor | None = None


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=get_settings().document_workers, thread_name_prefix="doc-worker")
    return _executor


def submit(document_id: uuid.UUID) -> None:
    from app.services.document_service import process_document

    if get_settings().rag_process_inline:
        process_document(document_id)
    else:
        _pool().submit(process_document, document_id)


def submit_deletion(document_id: uuid.UUID) -> None:
    from app.services.document_service import finish_deletion

    if get_settings().rag_process_inline:
        finish_deletion(document_id)
    else:
        _pool().submit(finish_deletion, document_id)


def recover(startup: bool = True) -> int:
    """Re-queue work interrupted by a restart. At startup every ``processing`` document is orphaned (one API
    process owns the worker pool); otherwise only ones past the timeout. Returns the number re-queued."""
    s = get_settings()
    stale = utcnow() if startup else utcnow() - timedelta(seconds=s.document_processing_timeout_seconds + 60)
    with get_sessionmaker()() as db:
        docs = db.scalars(
            select(Document).where(
                or_(
                    Document.status == DocumentStatus.PENDING,
                    Document.status == DocumentStatus.DELETING,
                    (Document.status == DocumentStatus.PROCESSING)
                    & or_(Document.processing_started_at.is_(None), Document.processing_started_at < stale),
                )
            )
        ).all()
        todo = [(d.id, d.status) for d in docs]
        for d in docs:
            if d.status is DocumentStatus.PROCESSING:
                d.status, d.processing_stage = DocumentStatus.PENDING, "queued"
        db.commit()
    for doc_id, status in todo:
        (submit_deletion if status is DocumentStatus.DELETING else submit)(doc_id)
    if todo:
        log.info("documents.recovered", count=len(todo))
    return len(todo)
