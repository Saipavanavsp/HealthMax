"""Document tools: thin wrappers over the Phase 4 RAG and document services (no second index, no new processing).

Everything goes through the same service functions as the REST API, as the requesting user, so visibility rules,
consent, page verification and citation checks apply unchanged. Outputs carry references and short quotes, not
whole passages or pages.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import Field

from app.agents.tools.common import Args, CallContext, ToolSpec, session

QUOTE_CHARS = 600


class SearchArgs(Args):
    query: str = Field(min_length=2, max_length=500)
    mode: Literal["semantic", "keyword", "hybrid"] | None = None
    k: int = Field(default=8, ge=1, le=20)


class PassageArgs(Args):
    source_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


class DocumentArgs(Args):
    document_id: uuid.UUID


class PageArgs(DocumentArgs):
    page: int = Field(ge=1, le=5000)


class AnswerArgs(Args):
    question: str = Field(min_length=3, max_length=1000)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    conversation_id: uuid.UUID | None = None
    task: Literal["answer", "summary", "compare"] = "answer"


def _scope_patient(cc: CallContext, user: Any) -> uuid.UUID | None:
    # Patients search their own records by default; members must name the workflow's patient.
    return None if cc.patient_id is None or cc.patient_id == user.id else cc.patient_id


def search_authorized_documents(cc: CallContext, query: str, mode: str | None = None, k: int = 8) -> dict[str, Any]:
    """Semantic, keyword or hybrid passage search over the documents this user may open."""
    from app.schemas.documents import SearchRequest
    from app.services import rag_service

    with session(cc) as (db, user):
        res = rag_service.search(
            db,
            user,
            SearchRequest(query=query, scope="all", patient_id=_scope_patient(cc, user), mode=mode, k=k),
            cc.ctx,
        )  # type: ignore[arg-type]
        return {
            "method": res.method,
            "embedding_model": res.embedding_model,
            "stale_documents": res.stale_documents,
            "results": [
                {
                    "source_id": str(r.source_id),
                    "document_id": str(r.document_id),
                    "document_title": r.document_title,
                    "page": r.page,
                    "section_heading": r.section_heading,
                    "kind": r.kind,
                    "extraction_method": r.extraction_method,
                    "snippet": r.snippet[:QUOTE_CHARS],
                    "relevant": r.relevant,
                    "rank": r.relevance.rank,
                    "semantic_score": r.relevance.semantic_score,
                }
                for r in res.results
            ],
        }


def retrieve_document_passages(cc: CallContext, source_ids: list[uuid.UUID]) -> dict[str, Any]:
    """Verbatim quotes (truncated) and page verification for passages found by a search."""
    from app.core.exceptions import NotFoundError
    from app.services import rag_service

    out = []
    with session(cc) as (db, user):
        for sid in source_ids:
            try:
                s = rag_service.get_source(db, user, sid)
            except NotFoundError:
                out.append({"source_id": str(sid), "available": False})
                continue
            out.append(
                {
                    "source_id": str(sid),
                    "available": True,
                    "document_id": str(s.document_id),
                    "document_title": s.document_title,
                    "page": s.page,
                    "page_verified": s.page_verified,
                    "section_heading": s.section_heading,
                    "extraction_method": s.extraction_method,
                    "injection_suspected": s.injection_suspected,
                    "quote": s.text[:QUOTE_CHARS],
                }
            )
    return {"passages": out}


def _publication(meta: dict[str, Any] | None, source_note: str | None) -> str | None:
    import re

    if source_note and (m := re.search(r"\b(19|20)\d{2}\b", source_note)):
        return m.group(0)
    date = (meta or {}).get("creationdate") or ""
    m = re.search(r"(19|20)\d{2}", str(date))
    return m.group(0) if m else None


def get_document_metadata(cc: CallContext, document_id: uuid.UUID) -> dict[str, Any]:
    from app.services import document_service

    with session(cc) as (db, user):
        d = document_service.get_visible(db, user, document_id)
        return {
            "document_id": str(d.id),
            "title": d.title,
            "category": d.category.value,
            "visibility": d.visibility.value,
            "status": d.status.value,
            "page_count": d.page_count,
            "extraction_status": d.extraction_status.value,
            "ocr_page_count": d.ocr_page_count,
            "embedding_model": d.embedding_model,
            "source_note": d.source_note,
            "publication_year": _publication(d.pdf_metadata, d.source_note),
            "patient_id": str(d.patient_id) if d.patient_id else None,
        }


def get_document_page(cc: CallContext, document_id: uuid.UUID, page: int) -> dict[str, Any]:
    from app.services import document_service

    with session(cc) as (db, user):
        p = document_service.get_page(db, user, document_id, page, None, cc.ctx)
        return {
            "document_id": str(p["document_id"]),
            "page_number": p["page_number"],
            "page_count": p["page_count"],
            "method": p["method"],
            "ocr_confidence": p["ocr_confidence"],
            "headings": p["headings"],
            "passage_ids": [x["id"] for x in p["passages"]],
            "char_count": len(p["text"]),
        }


def answer_from_documents(
    cc: CallContext,
    question: str,
    document_ids: list[uuid.UUID] | None = None,
    conversation_id: uuid.UUID | None = None,
    task: str = "answer",
) -> dict[str, Any]:
    """The Phase 4 answer pipeline unchanged: hybrid retrieval, grounded generation, fact, citation and page
    verification, quote-only fallback, 'not enough information' when the documents don't answer it."""
    from app.schemas.documents import RagQueryRequest
    from app.services import rag_service

    with session(cc) as (db, user):
        req = RagQueryRequest(
            question=question,
            scope="all",
            patient_id=_scope_patient(cc, user),
            document_ids=document_ids,
            task=task,
            conversation_id=conversation_id,
        )  # type: ignore[arg-type]
        ans = rag_service.query(db, user, req, cc.ctx).model_dump(mode="json")
    for s in ans["sources"]:
        s.pop("text", None)  # the full passage stays in the database; the workflow keeps the verbatim quote
    return ans


AGENTS_DOC = frozenset({"document", "research"})
SPECS = [
    ToolSpec(
        "search_authorized_documents",
        search_authorized_documents,
        SearchArgs,
        AGENTS_DOC,
        lambda o: {"results": len(o["results"]), "method": o["method"]},
    ),
    ToolSpec(
        "retrieve_document_passages",
        retrieve_document_passages,
        PassageArgs,
        AGENTS_DOC,
        lambda o: {"passages": len(o["passages"])},
    ),
    ToolSpec(
        "get_document_metadata",
        get_document_metadata,
        DocumentArgs,
        AGENTS_DOC,
        lambda o: {"status": o["status"], "pages": o["page_count"]},
    ),
    ToolSpec(
        "get_document_page",
        get_document_page,
        PageArgs,
        frozenset({"document"}),
        lambda o: {"method": o["method"], "passages": len(o["passage_ids"])},
    ),
    ToolSpec(
        "answer_from_documents",
        answer_from_documents,
        AnswerArgs,
        frozenset({"document"}),
        lambda o: {
            "mode": o["mode"],
            "sources": len(o["sources"]),
            "removed_statements": len(o["unsupported_removed"]),
        },
        uses_llm=True,
    ),
]
