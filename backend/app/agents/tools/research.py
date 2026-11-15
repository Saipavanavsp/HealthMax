"""Research tools: approved sources only.

* The curated shared library (only administrators and verified professionals add to it; personal medical reports
  are not allowed there) - searched with the Phase 4 retrieval, never a second index.
* An optional external provider (``AGENT_EXTERNAL_RESEARCH_PROVIDER=pubmed``) that sends the research question to
  NCBI PubMed E-utilities. Off by default; it also needs ``AGENT_EXTERNAL_RESEARCH_APPROVED=true`` because the
  question leaves the machine. Only titles, journals, dates and links are returned (no abstracts), labelled
  external and untrusted.

``summarize_research_evidence`` is deterministic: it quotes findings, labels each as stated or uncertain (hedged
language), and flags conflicts (findings on the same topic with different figures in different documents).
"""

from __future__ import annotations

import itertools
import re
import uuid
from typing import Any

from pydantic import Field
from sqlalchemy import and_, select

from app.agents.tools.common import Args, CallContext, ToolError, ToolSpec, session
from app.agents.tools.documents import _publication
from app.core.config import get_settings

APPROVED_CATEGORIES = ("research_paper", "guideline", "public_health", "educational")
_HEDGE = re.compile(
    r"\b(may|might|could|possibly|suggests?|appears?|preliminary|limited evidence|unclear|"
    r"uncertain|not yet known|small (study|sample)|associated with)\b",
    re.IGNORECASE,
)
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


class EvidenceArgs(Args):
    question: str = Field(min_length=3, max_length=1000)
    max_documents: int = Field(default=5, ge=1, le=10)


class ResearchDocArgs(Args):
    document_id: uuid.UUID
    question: str = Field(min_length=3, max_length=1000)


class SummaryArgs(Args):
    question: str = Field(min_length=3, max_length=1000)
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


def _library_where() -> Any:
    from app.models.documents import Document, DocumentCategory, DocumentStatus, Visibility

    return and_(
        Document.status == DocumentStatus.COMPLETED,
        Document.visibility == Visibility.LIBRARY,
        Document.category.in_([DocumentCategory(c) for c in APPROVED_CATEGORIES]),
    )


def _pubmed(question: str) -> list[dict[str, Any]]:
    import httpx

    s = get_settings()
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    with httpx.Client(timeout=s.agent_external_research_timeout_seconds) as client:
        ids = client.get(
            f"{base}/esearch.fcgi",
            params={"db": "pubmed", "term": question[:300], "retmax": 5, "retmode": "json", "sort": "relevance"},
        ).json()
        pmids = ids.get("esearchresult", {}).get("idlist", [])
        if not pmids:
            return []
        summ = (
            client.get(f"{base}/esummary.fcgi", params={"db": "pubmed", "id": ",".join(pmids), "retmode": "json"})
            .json()
            .get("result", {})
        )
    return [
        {
            "source": "pubmed",
            "external": True,
            "title": str(summ[p].get("title", ""))[:300],
            "journal": str(summ[p].get("fulljournalname", ""))[:200],
            "publication_date": summ[p].get("pubdate"),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{p}/",
        }
        for p in pmids
        if p in summ
    ]


def search_approved_sources(cc: CallContext, question: str, max_documents: int = 5) -> dict[str, Any]:
    """Rank approved library documents for a question (best passage each) and, if configured and approved, list
    external PubMed records."""
    from app.rag.grounding import best_sentence
    from app.rag.retrieval import is_relevant, retrieve

    s = get_settings()
    with session(cc) as (db, _user):
        from app.models.documents import Document

        where = _library_where()
        hits = retrieve(db, question, where, n_candidates=s.rag_top_k * 3).candidates
        docs: dict[uuid.UUID, dict[str, Any]] = {}
        for h in hits:
            if not is_relevant(h):
                continue
            d = docs.setdefault(
                h.doc.id,
                {
                    "document_id": str(h.doc.id),
                    "title": h.doc.title,
                    "category": h.doc.category.value,
                    "source_note": h.doc.source_note,
                    "publication_year": _publication(h.doc.pdf_metadata, h.doc.source_note),
                    "best_similarity": h.semantic or 0.0,
                    "page": h.chunk.page,
                    "source_id": str(h.chunk.id),
                    "quote": best_sentence(h.chunk.text, question)[:600],
                    "matching_passages": 0,
                    "pages": [],
                },
            )
            d["matching_passages"] += 1
            if h.chunk.page not in d["pages"]:
                d["pages"].append(h.chunk.page)
        ranked = sorted(docs.values(), key=lambda d: -d["best_similarity"])[:max_documents]
        n_library = len(db.scalars(select(Document.id).where(where)).all())
    external: list[dict[str, Any]] = []
    external_status = "not_configured"
    if s.agent_external_research_provider == "pubmed":
        if not s.agent_external_research_approved:
            external_status = "not_approved"
        else:
            try:
                external, external_status = _pubmed(question), "ok"
            except Exception as exc:  # noqa: BLE001 - external research is optional
                external_status = f"unavailable ({type(exc).__name__})"
    for d in ranked:
        d["pages"] = sorted(d["pages"])
    return {
        "documents": ranked,
        "library_documents_searched": n_library,
        "external": external,
        "external_status": external_status,
    }


def retrieve_research_document(cc: CallContext, document_id: uuid.UUID, question: str) -> dict[str, Any]:
    """An approved library document's metadata and its passages most relevant to the question."""
    from app.models.documents import Document
    from app.rag.grounding import best_sentence
    from app.rag.retrieval import retrieve

    with session(cc) as (db, _user):
        doc = db.scalar(select(Document).where(_library_where(), Document.id == document_id))
        if doc is None:
            raise ToolError("retrieve_research_document", "not_found", "Not an approved library document.", False)
        hits = retrieve(db, question, and_(_library_where(), Document.id == document_id), n_candidates=10).candidates
        return {
            "document_id": str(doc.id),
            "title": doc.title,
            "category": doc.category.value,
            "source_note": doc.source_note,
            "publication_year": _publication(doc.pdf_metadata, doc.source_note),
            "page_count": doc.page_count,
            "passages": [
                {
                    "source_id": str(h.chunk.id),
                    "page": h.chunk.page,
                    "section_heading": h.chunk.section_heading,
                    "quote": best_sentence(h.chunk.text, question)[:600],
                    "semantic_score": h.semantic,
                }
                for h in hits[:4]
            ],
        }


def _words(text: str) -> set[str]:
    from app.rag.grounding import _words as w

    return w(text)


def summarize_research_evidence(cc: CallContext, question: str, document_ids: list[uuid.UUID]) -> dict[str, Any]:
    """Findings (verbatim) with certainty labels and conflicts between documents. No generated text."""
    findings: list[dict[str, Any]] = []
    for did in document_ids:
        doc = retrieve_research_document(cc, did, question)
        for p in doc["passages"][:2]:
            findings.append(
                {
                    "document_id": doc["document_id"],
                    "title": doc["title"],
                    "page": p["page"],
                    "source_id": p["source_id"],
                    "publication_year": doc["publication_year"],
                    "quote": p["quote"],
                    "certainty": "uncertain" if _HEDGE.search(p["quote"]) else "stated",
                }
            )
    conflicts: list[dict[str, Any]] = []
    for a, b in itertools.combinations(findings, 2):
        if a["document_id"] == b["document_id"]:
            continue
        shared = _words(a["quote"]) & _words(b["quote"])
        na, nb = set(_NUM.findall(a["quote"])), set(_NUM.findall(b["quote"]))
        if len(shared) >= 3 and na and nb and na != nb and not (na & nb):
            conflicts.append(
                {
                    "topic_words": sorted(shared)[:6],
                    "a": {"title": a["title"], "page": a["page"], "quote": a["quote"]},
                    "b": {"title": b["title"], "page": b["page"], "quote": b["quote"]},
                }
            )
    return {"findings": findings, "conflicts": conflicts}


RES = frozenset({"research"})
SPECS = [
    ToolSpec(
        "search_approved_sources",
        search_approved_sources,
        EvidenceArgs,
        RES,
        lambda o: {
            "documents_returned": len(o["documents"]),
            "external": len(o["external"]),
            "external_status": o["external_status"][:40],
        },
    ),
    ToolSpec(
        "retrieve_research_document",
        retrieve_research_document,
        ResearchDocArgs,
        RES,
        lambda o: {"passages": len(o["passages"])},
    ),
    ToolSpec(
        "summarize_research_evidence",
        summarize_research_evidence,
        SummaryArgs,
        RES,
        lambda o: {"findings": len(o["findings"]), "conflicts": len(o["conflicts"])},
    ),
]
