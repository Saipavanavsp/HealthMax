"""Document processing jobs: a bounded worker pool inside the API process.

Uploads return immediately with status ``pending``; a worker moves the document through ``processing`` (stages:
extracting, ocr, chunking, embedding, indexing) to ``completed`` or ``failed``. Progress, attempts and errors are
stored on the document, so ``GET /documents/{id}/status`` shows queued / running / completed / failed.

* Transient failures (storage, database or embedding-service connection errors) are retried with back-off up to
  ``DOCUMENT_MAX_ATTEMPTS``; invalid PDFs and timeouts are not.
* A whole-document timeout (``DOCUMENT_PROCESSING_TIMEOUT_SECONDS``) is checked between pages and batches.
* Each job holds a lease on its document (app.core.leases): with several API replicas exactly one runs it, and
  documents left ``pending``/``processing``/``deleting`` by a stopped worker are picked up again - at startup and by
  the periodic sweep of every replica once the lease expires.
API request threads never do this work, so large PDFs don't block the API.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.core import leases, metrics
from app.core.config import get_settings
from app.core.logging import get_logger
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
    """Runs a job under the document's lease (one worker across all replicas, P7-19) and records its duration and
    outcome (the document's final status; no identifiers in metrics)."""
    if not leases.claim(Document, document_id):
        log.info("documents.claim_skipped", kind=kind)  # another worker is on it
        return
    started = time.perf_counter()
    outcome = "error"
    try:
        fn(document_id)
        with get_sessionmaker()() as db:
            doc = db.get(Document, document_id)
            outcome = doc.status.value if doc is not None else "removed"
    finally:
        leases.release(Document, document_id)
        metrics.background_jobs.inc(kind=kind, outcome=outcome)
        metrics.background_duration.observe(time.perf_counter() - started, kind=kind)
        if outcome in ("failed", "error"):
            log.warning("documents.job_failed", kind=kind, outcome=outcome)


_queued: set[uuid.UUID] = set()  # jobs waiting in this process's pool (no double queueing by the sweeper)
_queued_lock = threading.Lock()


def _queue(kind: str, fn: Callable[[uuid.UUID], None], document_id: uuid.UUID) -> None:
    if get_settings().rag_process_inline:
        _tracked(kind, fn, document_id)
        return
    with _queued_lock:
        if document_id in _queued:
            return
        _queued.add(document_id)

    def job() -> None:
        try:
            _tracked(kind, fn, document_id)
        finally:
            with _queued_lock:
                _queued.discard(document_id)

    _pool().submit(job)


def submit(document_id: uuid.UUID) -> None:
    from app.services.document_service import process_document

    _queue("document_processing", process_document, document_id)


def submit_deletion(document_id: uuid.UUID) -> None:
    from app.services.document_service import finish_deletion

    _queue("document_deletion", finish_deletion, document_id)


def recover(startup: bool = True) -> int:
    """Re-queue interrupted work: documents still pending, processing or deleting whose lease is free or expired
    (their worker stopped - in this replica or another one). Called at startup and periodically by every replica
    (P7-23); the claim in ``_tracked`` keeps it to one worker. ``startup`` is kept for callers and has no effect.
    Returns the number re-queued."""
    del startup
    with get_sessionmaker()() as db:
        docs = db.scalars(
            select(Document).where(
                Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING, DocumentStatus.DELETING]),
                leases.available(Document),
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
