"""Document Intelligence agent and Research agent.

* Document agent: the Phase 4 answer pipeline (hybrid retrieval, grounded generation, fact/citation/page checks,
  quote-only fallback, the fixed "not enough information" answer) over the documents this user may open.
* Research agent: approved sources only - the curated shared library, plus PubMed titles if explicitly
  configured and approved. Findings are verbatim quotes with certainty labels and conflicts between documents.
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.nodes.common import AgentTools
from app.agents.state import AgentState

SOURCE_KEYS = (
    "id",
    "source_id",
    "document_id",
    "document_title",
    "category",
    "page",
    "page_verified",
    "section_heading",
    "extraction_method",
    "ocr_confidence",
    "injection_suspected",
    "quote",
)


def document_agent(state: AgentState, t: AgentTools) -> dict[str, Any]:
    q = (state.get("request") or "").strip()
    if len(q) < 3:
        return {"status": "skipped", "reason": "No question was asked."}
    summarise = (state.get("intent") or {}).get("name") == "report" or bool(
        re.search(r"\b(summar(y|ise|ize)|overview|key points)\b", q, re.IGNORECASE)
    )
    args: dict[str, Any] = {"question": q, "task": "summary" if summarise else "answer"}
    if doc_ids := (state.get("options") or {}).get("document_ids"):
        args["document_ids"] = [str(d) for d in doc_ids][:20]  # the Phase 4 service checks the user may open each
    ans = t.call("answer_from_documents", args)
    sources = [{k: s.get(k) for k in SOURCE_KEYS} for s in ans["sources"]]
    answer = {
        "mode": ans["mode"],
        "message": ans.get("message"),
        "coverage": ans.get("coverage"),
        "facts": ans["facts"],
        "explanation": ans.get("explanation"),
        "sources": sources,
        "unsupported_removed": len(ans["unsupported_removed"]),
        "urgent_notice": ans.get("urgent_notice"),
        "model": ans.get("model"),
        "embedding_model": ans.get("embedding_model"),
        "retrieval_method": ans.get("retrieval_method"),
    }
    facts = [
        {"ref": f"D{i}", "kind": "document_fact", "text": f["text"], "citations": f["citations"]}
        for i, f in enumerate(ans["facts"], 1)
    ]
    status = "insufficient_evidence" if ans["mode"] == "insufficient_evidence" else "ok"
    return {
        "status": status,
        "answer": answer,
        "facts": facts,
        "reason": ans.get("message") if status == "insufficient_evidence" else None,
        "injection_suspected": any(s.get("injection_suspected") for s in sources),
        "_trace": {"mode": ans["mode"], "sources": len(sources)},
    }


def research_agent(state: AgentState, t: AgentTools) -> dict[str, Any]:
    q = (state.get("request") or "").strip()
    if len(q) < 3:
        return {"status": "skipped", "reason": "No question was asked."}
    found = t.call("search_approved_sources", {"question": q})
    docs = found["documents"]
    external = [
        {
            "title": e["title"],
            "journal": e["journal"],
            "publication_date": e["publication_date"],
            "url": e["url"],
            "external": True,
        }
        for e in found["external"]
    ]
    base = {
        "approved_sources": "Shared library documents (added by administrators and verified professionals)",
        "library_documents_searched": found["library_documents_searched"],
        "external_status": found["external_status"],
        "external": external,
    }
    if not docs:
        return {
            "status": "insufficient_evidence",
            **base,
            "facts": [],
            "conflicts": [],
            "reason": "No approved source matched this question closely enough to cite.",
            "_trace": {"documents": 0, "external": len(external)},
        }
    ev = t.call("summarize_research_evidence", {"question": q, "document_ids": [d["document_id"] for d in docs[:3]]})
    facts = [
        {
            "ref": f"E{i}",
            "kind": "library_evidence",
            "text": f["quote"],
            "document_id": f["document_id"],
            "document_title": f["title"],
            "page": f["page"],
            "source_id": f["source_id"],
            "publication_year": f["publication_year"],
            "certainty": f["certainty"],
        }
        for i, f in enumerate(ev["findings"], 1)
    ]
    return {
        "status": "ok" if facts else "insufficient_evidence",
        **base,
        "facts": facts,
        "documents": [
            {
                k: d[k]
                for k in (
                    "document_id",
                    "title",
                    "category",
                    "source_note",
                    "publication_year",
                    "best_similarity",
                    "pages",
                    "matching_passages",
                )
            }
            for d in docs
        ],
        "conflicts": ev["conflicts"],
        "summary": f"{len(docs)} of the {found['library_documents_searched']} approved library documents matched "
        "this question.",
        "_trace": {
            "documents": len(docs),
            "findings": len(facts),
            "conflicts": len(ev["conflicts"]),
            "external": len(external),
        },
    }
