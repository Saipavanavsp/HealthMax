"""Retrieval-augmented question answering with verified, page-level citations.

Pipeline: authorise and scope -> retrieve (semantic / keyword / hybrid, optional re-ranking; authorization in the
SQL) -> sufficiency check -> grounded prompt (sources delimited and marked untrusted) -> generation by the
configured LLM (if allowed) -> fact and citation verification -> page verification -> stored answer with its
retrieval log. Falls back to extractive answers (verbatim quotes) when no LLM may be used or the LLM fails.

Tasks: ``answer`` (default), ``summary`` (chosen documents), ``compare`` (two or more documents). Follow-up
questions pass a ``conversation_id``: the previous question helps retrieval, but earlier turns are never treated
as evidence - every fact must still be verified against a retrieved passage.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.agents.tools import circuit
from app.core import metrics
from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models.documents import Document, DocumentChunk, DocumentPage, DocumentStatus, RagQuery
from app.models.user import Role, User
from app.rag import llm as llm_mod
from app.rag.embeddings import active_model_id
from app.rag.grounding import (
    SYSTEM_PROMPT,
    Grounded,
    SourcePassage,
    best_sentence,
    best_table_rows,
    build_user_prompt,
    extractive,
    parse_and_verify,
)
from app.rag.injection import scan
from app.rag.retrieval import Candidate, Retrieval, is_relevant, retrieve, stale_document_count
from app.rag.safety import check_urgent
from app.schemas.common import PageParams
from app.schemas.documents import (
    FactRead,
    ModelUsed,
    RagAnswer,
    RagQueryRequest,
    RelevanceRead,
    RemovedStatement,
    SearchRequest,
    SearchResponse,
    SearchResult,
    SourceDetail,
    SourceRead,
)
from app.services import audit_service
from app.services.access_control import Access
from app.services.activity_service import has_ai_consent
from app.services.context import RequestContext
from app.services.document_service import get_visible, visibility_filter
from app.services.measurement_service import resolve_patient

log = get_logger(__name__)
_LLM_CIRCUIT = "rag_llm"  # shares the agent tools' breaker settings (AGENT_CIRCUIT_FAILURES / _COOLDOWN_SECONDS)

INSUFFICIENT_MESSAGE = "The uploaded documents do not contain enough information to answer this question reliably."
NOTICE = (
    "Answers come only from the documents listed. Source facts are taken from those documents and checked against "
    "them; the explanation is AI-generated and may simplify. This is general information, not medical advice."
)


class BadRequestError(AppError):
    status_code = 400
    code = "bad_request"


def viewer_url(document_id: uuid.UUID, page: int, chunk_id: uuid.UUID) -> str:
    return f"/documents/{document_id}/view?page={page}&source={chunk_id}"


def _scope(db: Session, actor: User, req: Any) -> tuple[bool, list[uuid.UUID], list[str]]:
    """Returns (include_library, patient ids whose private documents may be searched, notes)."""
    notes: list[str] = []
    include_library = req.scope in ("all", "library")
    patients: list[uuid.UUID] = []
    if req.scope in ("all", "patient"):
        if req.patient_id is not None:
            if actor.role is Role.ADMIN:
                raise PermissionDeniedError("Administrators cannot search patients' private documents.")
            patients = [resolve_patient(db, actor, req.patient_id, Access.READ).id]
        elif actor.role is Role.PATIENT:
            patients = [actor.id]
        elif req.scope == "patient":
            raise BadRequestError("patient_id is required to search a patient's documents.")
    # A patient who has withdrawn AI consent: their private documents are not AI-processed any more.
    consenting = {u.id for u in db.scalars(select(User).where(User.id.in_(patients))) if has_ai_consent(u)}
    if set(patients) - consenting:
        notes.append("Private documents were not searched because AI analysis consent is off.")
    return include_library, [p for p in patients if p in consenting], notes


def _where(db: Session, actor: User, req: Any) -> tuple[ColumnElement[bool], list[uuid.UUID], list[str]]:
    include_library, patients, notes = _scope(db, actor, req)
    where = visibility_filter(db, actor, include_library, patients)
    if req.document_ids:
        where = and_(where, Document.id.in_(req.document_ids))
    return where, patients, notes


def _llm_allowed(actor: User, notes: list[str], model: str | None) -> bool:
    s = get_settings()
    if llm_mod.provider_info(model) is None:
        return False
    if actor.role is Role.PATIENT and not has_ai_consent(actor):
        notes.append("Only quotes from the documents are shown because AI analysis consent is off.")
        return False
    if s.llm_is_external and not s.llm_external_processing_approved:
        notes.append(
            "Only quotes from the documents are shown: the configured AI provider is external and has not been "
            "approved for health information."
        )
        return False
    return True


def _relevance(c: Candidate, method: str) -> RelevanceRead:
    return RelevanceRead(
        method=method,
        rank=c.rank,
        semantic_score=c.semantic,
        semantic_rank=c.semantic_rank,
        keyword_score=c.keyword,
        keyword_rank=c.keyword_rank,
        rrf_score=c.rrf,
        rerank_score=c.rerank,
    )


# ------------------------------------------------------------------ evidence selection per task


def _summary_evidence(db: Session, where: ColumnElement[bool], doc_ids: list[uuid.UUID], qvec_model: str) -> Retrieval:
    """Summaries draw on passages spread across each chosen document (first passages, section starts, then evenly
    spaced), not on similarity to a short request."""
    docs = db.scalars(
        select(Document).where(where, Document.id.in_(doc_ids), Document.status == DocumentStatus.COMPLETED)
    ).all()
    if len(docs) < len(set(doc_ids)):
        raise NotFoundError("One of the chosen documents is not available (or not processed yet).")
    per_doc = max(2, 10 // max(1, len(docs)))
    cands: list[Candidate] = []
    for d in docs:
        chunks = db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == d.id).order_by(DocumentChunk.chunk_index)
        ).all()
        picked: list[DocumentChunk] = []
        seen_headings: set[str | None] = set()
        for c in chunks:  # first passage of each section
            if c.section_heading not in seen_headings and len(picked) < per_doc:
                picked.append(c)
                seen_headings.add(c.section_heading)
        step = max(1, len(chunks) // per_doc)
        for c in chunks[::step]:
            if len(picked) >= per_doc:
                break
            if c not in picked:
                picked.append(c)
        cands += [Candidate(c, d) for c in sorted(picked, key=lambda c: c.chunk_index)]
    for i, cand in enumerate(cands, 1):
        cand.rank = i
    return Retrieval(cands, "summary", qvec_model, False, 0)


def _compare_evidence(
    db: Session, query: str, where: ColumnElement[bool], doc_ids: list[uuid.UUID], notes: list[str]
) -> tuple[Retrieval, list[Candidate]]:
    s = get_settings()
    per_doc = max(2, s.rag_top_k // len(doc_ids))
    used: list[Candidate] = []
    all_cands: list[Candidate] = []
    method, model, reranked, stale = "hybrid", active_model_id(), False, 0
    titles: dict[uuid.UUID, str] = {
        i: t for i, t in db.execute(select(Document.id, Document.title).where(Document.id.in_(doc_ids))).all()
    }
    for did in dict.fromkeys(doc_ids):
        r = retrieve(db, query, and_(where, Document.id == did))
        method, reranked, stale = r.method, r.reranked, stale + r.stale_documents
        all_cands += r.candidates
        hits = [c for c in r.candidates if is_relevant(c)][:per_doc]
        if not hits:
            notes.append(f"'{titles.get(did, 'A chosen document')}' has no passage relevant enough to compare.")
        used += hits
    return Retrieval(all_cands, method, model, reranked, stale), used


# ------------------------------------------------------------------ question answering


@dataclass(slots=True)
class _Turn:
    conversation_id: uuid.UUID
    history: list[str]


def _conversation(db: Session, actor: User, conversation_id: uuid.UUID | None) -> _Turn:
    if conversation_id is None:
        return _Turn(uuid.uuid4(), [])
    turns = get_settings().rag_history_turns
    prev = db.scalars(
        select(RagQuery.question)
        .where(RagQuery.user_id == actor.id, RagQuery.conversation_id == conversation_id)
        .order_by(RagQuery.created_at.desc())
        .limit(max(turns, 1))
    ).all()
    if not prev:
        raise NotFoundError("Conversation not found.")
    return _Turn(conversation_id, list(reversed(prev))[-turns:] if turns else [])


def _verified_pages(db: Session, hits: list[Candidate]) -> dict[uuid.UUID, bool]:
    """A citation's page is verified when the document's extraction record has that page and the passage's text
    is on it (OCR or table passages: the page exists and belongs to the document)."""
    keys = {(c.doc.id, c.chunk.page) for c in hits}
    if not keys:
        return {}
    rows = db.execute(
        select(DocumentPage.document_id, DocumentPage.page_number, DocumentPage.text).where(
            DocumentPage.document_id.in_({k[0] for k in keys})
        )
    ).all()
    pages = {(d, p): t for d, p, t in rows}
    out = {}
    for c in hits:
        text = pages.get((c.doc.id, c.chunk.page))
        out[c.chunk.id] = (
            text is not None
            and (c.chunk.kind != "text" or c.chunk.text[:60] in text or c.chunk.extraction_method == "ocr")
            and 1 <= c.chunk.page <= (c.doc.page_count or 0)
        )
    return out


def query(db: Session, actor: User, req: RagQueryRequest, ctx: RequestContext) -> RagAnswer:
    s = get_settings()
    t0 = time.perf_counter()
    try:
        llm_mod.resolve_model(req.model)
    except llm_mod.ModelNotAllowedError as exc:
        raise BadRequestError(str(exc)) from exc
    where, patients, notes = _where(db, actor, req)
    turn = _conversation(db, actor, req.conversation_id)
    retrieval_query = " ".join([*turn.history[-1:], req.question]) if turn.history else req.question

    if req.task == "summary":
        r = _summary_evidence(db, where, list(req.document_ids or []), active_model_id())
        relevant = r.candidates
    elif req.task == "compare":
        r, relevant = _compare_evidence(db, retrieval_query, where, list(req.document_ids or []), notes)
    else:
        r = retrieve(db, retrieval_query, where)
        relevant = [c for c in r.candidates if is_relevant(c)][: s.rag_top_k]

    passages = [
        SourcePassage(
            i + 1,
            c.chunk.text,
            c.doc.title,
            c.chunk.page,
            c.chunk.section_heading,
            c.chunk.extraction_method,
            scan(c.chunk.text) if c.chunk.injection_suspected else [],
        )
        for i, c in enumerate(relevant)
    ]
    mode = "insufficient_evidence"
    grounded = Grounded(insufficient=True)
    model_used: ModelUsed | None = None
    usage: dict[str, int] | None = None
    if passages:
        llm_allowed = _llm_allowed(actor, notes, req.model)  # adds explanatory notes; call once
        if llm_allowed and not circuit.allow(_LLM_CIRCUIT):
            # Phase 9 (A-14): after repeated LLM failures, answer from quotes at once instead of every request
            # waiting for the model's timeout. One trial call is let through after the cool-down.
            metrics.llm_failures.inc(component="rag", reason="circuit_open")
            notes.append("The AI model is temporarily unavailable, so matching passages are quoted instead.")
            grounded = extractive(req.question, passages)
            mode = "extractive"
        elif llm_allowed:
            info = llm_mod.provider_info(req.model)
            chat = llm_mod.get_chat_model(req.model)
            llm_started = time.perf_counter()
            try:
                if chat is None or info is None:  # _llm_allowed guarantees both; handled by the fallback below
                    raise RuntimeError("LLM provider unavailable")
                msg = chat.invoke(
                    [
                        SystemMessage(SYSTEM_PROMPT),
                        HumanMessage(build_user_prompt(req.question, passages, req.task, turn.history)),
                    ]
                )
                circuit.record(_LLM_CIRCUIT, ok=True, transient=False)
                metrics.llm_duration.observe(time.perf_counter() - llm_started, component="rag", outcome="ok")
                grounded = parse_and_verify(str(msg.content), passages)
                if grounded.coverage == "partly" and grounded.facts:
                    notes.append("The documents answer this question only in part.")
                model_used = ModelUsed(provider=info.provider, name=info.model, external=info.external)
                um = getattr(msg, "usage_metadata", None) or {}
                usage = {k: int(um.get(k, 0)) for k in ("input_tokens", "output_tokens", "total_tokens")}
                mode = "insufficient_evidence" if grounded.insufficient else "generated"
            except Exception as exc:  # noqa: BLE001 - recover with an extractive answer
                log.warning("rag.llm_failed", error_type=type(exc).__name__)
                circuit.record(_LLM_CIRCUIT, ok=False, transient=True)
                metrics.llm_duration.observe(time.perf_counter() - llm_started, component="rag", outcome="error")
                metrics.llm_failures.inc(component="rag", reason=type(exc).__name__)
                notes.append("The AI model did not respond, so matching passages are quoted instead.")
                grounded = extractive(req.question, passages)
                mode = "extractive"
        else:
            grounded = extractive(req.question, passages)
            mode = "extractive"

    cited = {c for f in grounded.facts for c in f.citations}
    verified = _verified_pages(db, relevant)
    sources: list[SourceRead] = []
    for p, c in zip(passages, relevant, strict=True):
        if mode != "insufficient_evidence" and p.sid not in cited:
            continue
        basis = " ".join(f.text for f in grounded.facts if p.sid in f.citations) or req.question
        sources.append(
            SourceRead(
                id=f"S{p.sid}",
                source_id=c.chunk.id,
                document_id=c.doc.id,
                document_title=c.doc.title,
                category=c.doc.category,
                visibility=c.doc.visibility,
                source_note=c.doc.source_note,
                page=c.chunk.page,
                page_verified=verified.get(c.chunk.id, False),
                section_heading=c.chunk.section_heading,
                kind=c.chunk.kind,
                extraction_method=c.chunk.extraction_method,
                ocr_confidence=None,
                injection_suspected=c.chunk.injection_suspected,
                similarity=c.semantic or 0.0,
                relevance=_relevance(c, r.method),
                quote=best_table_rows(p.text, basis) if c.chunk.kind == "table" else best_sentence(p.text, basis),
                text=p.text,
                viewer_url=viewer_url(c.doc.id, c.chunk.page, c.chunk.id),
            )
        )
    # Never present a citation whose page could not be verified.
    unverified = [x for x in sources if not x.page_verified]
    if unverified:
        log.warning("rag.unverified_page", count=len(unverified))
        bad = {int(x.id[1:]) for x in unverified}
        grounded.facts = [f for f in grounded.facts if not set(f.citations) & bad]
        sources = [x for x in sources if x.page_verified]
        if not grounded.facts:
            mode, grounded.insufficient = "insufficient_evidence", True
    if mode == "insufficient_evidence":
        sources = []  # nothing was relied on; don't imply support
        notes.insert(
            0,
            "No passage was relevant enough to answer this."
            if not relevant
            else "The passages found did not contain a statement that could be verified as answering this.",
        )
    if r.stale_documents:
        notes.append(
            f"{r.stale_documents} document(s) were indexed with a different embedding model and were not "
            "searched by meaning. Reindex them."
        )
    if any(x.extraction_method == "ocr" for x in sources):
        notes.append("Some cited passages were read from scanned pages by OCR and may contain recognition errors.")
    if any(x.injection_suspected for x in sources):
        notes.append(
            "A cited passage contains text that looks like instructions to an AI; it was treated as data only."
        )

    latency = int((time.perf_counter() - t0) * 1000)
    answer_id = uuid.uuid4()
    answer = RagAnswer(
        id=answer_id,
        question=req.question,
        task=req.task,
        conversation_id=turn.conversation_id,
        mode=mode,  # type: ignore[arg-type]
        message=INSUFFICIENT_MESSAGE if mode == "insufficient_evidence" else None,
        coverage=None
        if mode == "insufficient_evidence"
        else (grounded.coverage or ("yes" if mode == "generated" else None)),
        facts=[FactRead(text=f.text, citations=[f"S{c}" for c in f.citations]) for f in grounded.facts]
        if mode != "insufficient_evidence"
        else [],
        explanation=grounded.explanation if mode == "generated" else None,
        explanation_note=grounded.explanation_withheld_reason,
        sources=sources,
        unsupported_removed=[
            RemovedStatement(text=f.text, reason=f.reason or "not supported") for f in grounded.removed
        ],
        urgent_notice=check_urgent(req.question),
        model=model_used,
        embedding_model=r.model,
        retrieval_method=r.method,
        stale_documents=r.stale_documents,
        usage=usage,
        latency_ms=latency,
        notice=" ".join([*notes, NOTICE]),
        created_at=utcnow(),
    )
    used = {x.source_id for x in sources}
    db.add(
        RagQuery(
            id=answer_id,
            user_id=actor.id,
            patient_id=patients[0] if len(patients) == 1 else None,
            conversation_id=turn.conversation_id,
            task=req.task,
            question=req.question,
            mode=mode,
            answer=answer.model_dump(mode="json"),
            retrieval={
                "method": r.method,
                "embedding_model": r.model,
                "reranked": r.reranked,
                "follow_up": bool(turn.history),
                "candidates": [
                    {
                        **c.log(),
                        "relevant": is_relevant(c) if r.method != "summary" else True,
                        "cited": c.chunk.id in used,
                    }
                    for c in r.candidates[:30]
                ],
            },
            provider=model_used.provider if model_used else None,
            model=model_used.name if model_used else None,
            input_tokens=usage.get("input_tokens") if usage else None,
            output_tokens=usage.get("output_tokens") if usage else None,
            latency_ms=latency,
        )
    )
    audit_service.record(
        db,
        "rag.query",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="rag_query",
        resource_id=answer_id,
        details={
            "mode": mode,
            "task": req.task,
            "method": r.method,
            "sources": len(sources),
            "removed": len(grounded.removed),
            "scope": req.scope,
        },
    )
    db.commit()
    log.info(
        "rag.answered",
        mode=mode,
        task=req.task,
        method=r.method,
        sources=len(sources),
        latency_ms=latency,
        tokens=usage.get("total_tokens") if usage else None,
    )  # never the question or passages
    return answer


# ------------------------------------------------------------------ search, sources, history


def search(db: Session, actor: User, req: SearchRequest, ctx: RequestContext) -> SearchResponse:
    s = get_settings()
    where, _, notes = _where(db, actor, req)
    r = retrieve(db, req.query, where, mode=req.mode, rerank=req.rerank, n_candidates=max(req.k * 3, s.rag_candidates))
    results = [
        SearchResult(
            source_id=c.chunk.id,
            document_id=c.doc.id,
            document_title=c.doc.title,
            category=c.doc.category,
            page=c.chunk.page,
            section_heading=c.chunk.section_heading,
            kind=c.chunk.kind,
            extraction_method=c.chunk.extraction_method,
            snippet=best_table_rows(c.chunk.text, req.query)
            if c.chunk.kind == "table"
            else best_sentence(c.chunk.text, req.query),
            relevant=is_relevant(c),
            relevance=_relevance(c, r.method),
            viewer_url=viewer_url(c.doc.id, c.chunk.page, c.chunk.id),
        )
        for c in r.candidates[: req.k]
    ]
    if r.stale_documents:
        notes.append(f"{r.stale_documents} document(s) need reindexing with the current embedding model.")
    audit_service.record(
        db,
        "rag.search",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="rag_search",
        details={"method": r.method, "results": len(results), "scope": req.scope},
    )
    db.commit()
    return SearchResponse(
        query=req.query,
        method=r.method,
        embedding_model=r.model,
        results=results,
        stale_documents=r.stale_documents,
        notice=" ".join(notes) or None,
    )


def get_source(db: Session, actor: User, source_id: uuid.UUID) -> SourceDetail:
    chunk = db.get(DocumentChunk, source_id)
    if chunk is None:
        raise NotFoundError("Source not found.")
    doc = get_visible(db, actor, chunk.document_id)  # same access rule as the document (404 if not allowed)
    page = db.scalar(
        select(DocumentPage).where(DocumentPage.document_id == doc.id, DocumentPage.page_number == chunk.page)
    )
    page_text = page.text if page else ""
    start = page_text.find(chunk.text[:80]) if chunk.kind == "text" and page_text else -1
    return SourceDetail(
        source_id=chunk.id,
        document_id=doc.id,
        document_title=doc.title,
        category=doc.category,
        page=chunk.page,
        page_count=doc.page_count,
        page_verified=page is not None,
        section_heading=chunk.section_heading,
        kind=chunk.kind,
        extraction_method=chunk.extraction_method,
        ocr_confidence=page.ocr_confidence if page else None,
        injection_suspected=chunk.injection_suspected,
        text=chunk.text,
        page_text=page_text,
        start=start if start >= 0 else None,
        end=start + len(chunk.text) if start >= 0 else None,
        viewer_url=viewer_url(doc.id, chunk.page, chunk.id),
    )


def history(
    db: Session, actor: User, params: PageParams, conversation_id: uuid.UUID | None = None
) -> tuple[list[RagQuery], int]:
    stmt = select(RagQuery).where(RagQuery.user_id == actor.id)
    if conversation_id is not None:
        stmt = stmt.where(RagQuery.conversation_id == conversation_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = RagQuery.created_at.asc() if conversation_id else RagQuery.created_at.desc()
    items = db.scalars(stmt.order_by(order).offset(params.offset).limit(params.page_size))
    return list(items), total


def get_answer(db: Session, actor: User, query_id: uuid.UUID) -> RagAnswer:
    q = db.get(RagQuery, query_id)
    if q is None or q.user_id != actor.id:
        raise NotFoundError("Answer not found.")
    return RagAnswer.model_validate(q.answer)


__all__ = ["INSUFFICIENT_MESSAGE", "get_answer", "get_source", "history", "query", "search", "stale_document_count"]
