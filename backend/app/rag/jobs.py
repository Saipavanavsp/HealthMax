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

import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import or_, select

from app.core import metrics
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


def shutdown() -> None:
    """Graceful stop: cancel queued (not yet started) jobs; their documents stay pending and are re-queued by
    ``recover(startup=True)`` at the next start. Jobs already running finish if the stop grace period allows."""
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def queue_depth() -> int:
    """Jobs waiting for a worker (an operational count for metrics; no document identifiers)."""
    ex = _executor
    return ex._work_queue.qsize() if ex is not None else 0


def _tracked(kind: str, fn: Callable[[uuid.UUID], None], document_id: uuid.UUID) -> None:
    """Runs a job and records its duration and outcome (the document's final status; no identifiers in metrics)."""
    started = time.perf_counter()
    outcome = "error"
    try:
        fn(document_id)
        with get_sessionmaker()() as db:
            doc = db.get(Document, document_id)
            outcome = doc.status.value if doc is not None else "removed"
    finally:
        metrics.background_jobs.inc(kind=kind, outcome=outcome)
        metrics.background_duration.observe(time.perf_counter() - started, kind=kind)
        if outcome in ("failed", "error"):
            log.warning("documents.job_failed", kind=kind, outcome=outcome)


def submit(document_id: uuid.UUID) -> None:
    from app.services.document_service import process_document

    if get_settings().rag_process_inline:
        _tracked("document_processing", process_document, document_id)
    else:
        _pool().submit(_tracked, "document_processing", process_document, document_id)


def submit_deletion(document_id: uuid.UUID) -> None:
    from app.services.document_service import finish_deletion

    if get_settings().rag_process_inline:
        _tracked("document_deletion", finish_deletion, document_id)
    else:
        _pool().submit(_tracked, "document_deletion", finish_deletion, document_id)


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
