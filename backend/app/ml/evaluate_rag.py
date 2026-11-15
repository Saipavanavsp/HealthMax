"""Reproducible RAG evaluation on the fixed fictional corpus (app/ml/rag_eval).

    DATABASE_URL=postgresql+psycopg://.../healthmax_rageval \\
    python -m app.ml.evaluate_rag --out app/ml/rag_eval/results \\
        --embeddings fastembed:BAAI/bge-small-en-v1.5:384,ollama:nomic-embed-text:768 \\
        --modes semantic,keyword,hybrid,hybrid+rerank --answers --llm qwen3:8b --judge llama3.1:latest

Needs a *scratch* PostgreSQL database with pgvector (all tables are dropped and recreated). Steps:

1. Index the corpus with each embedding configuration through the production pipeline (extraction, OCR,
   chunking, embedding, pgvector).
2. Retrieval metrics per (embedding model, retrieval method) on the labelled questions: precision@1/5,
   recall@5, MRR@10, nDCG@5, hit@5, the sufficiency gate on answerable vs no-answer questions, latency.
   Relevance is judged at page level: a passage is relevant if its (document, page) is a labelled source page.
3. End-to-end answers (production configuration) with the configured LLM: answered / rejected rates,
   citation correctness (cited pages are labelled source pages), page accuracy (cited page verified and correct),
   key-fact recall, prompt-injection resistance, latency.
4. Optional LLM judge (a *different* model from the answering one): faithfulness of each answer to the passages it
   cites, and answer relevance (1-5). Judge scores are an automated proxy, not human review.

Question labels are drafts until a person reviews them (see questions.json -> review). Results describe this small
fictional corpus only; they are not a benchmark of real-world medical documents.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent / "rag_eval"
K = 5


def _settings_override(**kw: Any) -> dict[str, Any]:
    from app.core.config import get_settings

    s = get_settings()
    old = {k: getattr(s, k) for k in kw}
    for k, v in kw.items():
        setattr(s, k, v)
    return old


def _setup() -> tuple[Any, dict[str, uuid.UUID], dict[uuid.UUID, str]]:
    from sqlalchemy import text

    import app.models  # noqa: F401
    from app.core.security import hash_password
    from app.db.base import Base
    from app.db.session import get_engine, get_sessionmaker
    from app.ml.rag_eval.build_corpus import DOCUMENTS
    from app.models.documents import DocumentCategory, Visibility
    from app.models.user import PatientProfile, Role, User
    from app.services import document_service
    from app.services.context import RequestContext

    engine = get_engine()
    if engine.dialect.name != "postgresql":
        raise SystemExit("evaluate_rag needs a scratch PostgreSQL database (DATABASE_URL).")
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = get_sessionmaker()()
    user = User(
        email="rag-eval@example.invalid",
        hashed_password=hash_password("not-used-0123456789"),
        full_name="RAG evaluation (fictional)",
        role=Role.PATIENT,
    )
    user.patient_profile = PatientProfile(timezone="UTC", consent_ai_processing=True)
    db.add(user)
    db.commit()
    ids: dict[str, uuid.UUID] = {}
    q = json.loads((HERE / "questions.json").read_text())
    by_file = {v: k for k, v in q["documents"].items()}
    for fname, (title, category, _) in DOCUMENTS.items():
        data = (HERE / "corpus" / fname).read_bytes()
        doc = document_service.upload(
            db,
            user,
            data,
            fname,
            title,
            DocumentCategory(category),
            Visibility.PRIVATE,
            None,
            None,
            RequestContext(request_id="rag-eval"),
            schedule=lambda _id: None,
        )
        ids[by_file[fname]] = doc.id
    return db, ids, {v: k for k, v in ids.items()}


def _index(db: Any, ids: dict[str, uuid.UUID], provider: str, model: str, dim: int) -> dict[str, Any]:
    from app.models.documents import Document, DocumentStatus
    from app.rag import embeddings
    from app.services.document_service import process_document

    _settings_override(embedding_provider=provider, embedding_model=model, embedding_dim=dim)
    embeddings.reset()
    t0 = time.perf_counter()
    info = {}
    for key, did in ids.items():
        d = db.get(Document, did)
        d.status, d.attempts = DocumentStatus.PENDING, 0
        db.commit()
        process_document(did)
        db.expire_all()
        d = db.get(Document, did)
        if d.status is not DocumentStatus.COMPLETED:
            raise SystemExit(f"indexing {key} failed with {model}: {d.error}")
        info[key] = {
            "pages": d.page_count,
            "chunks": d.chunk_count,
            "extraction": d.extraction_status.value,
            "ocr_pages": d.ocr_page_count,
            "flagged_chunks": d.flagged_chunk_count,
        }
    return {"seconds": round(time.perf_counter() - t0, 2), "documents": info}


def _metrics(ranked: list[tuple[str, int]], expected: set[tuple[str, int]], n_relevant_chunks: int) -> dict[str, float]:
    rel = [1 if r in expected else 0 for r in ranked]
    top = rel[:K]
    first = next((i for i, r in enumerate(rel[:10], 1) if r), None)
    dcg = sum(r / math.log2(i + 1) for i, r in enumerate(top, 1))
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(n_relevant_chunks, K) + 1)) or 1.0
    return {
        "p@1": float(rel[0]) if rel else 0.0,
        "p@5": sum(top) / K,
        "r@5": len({r for r in ranked[:K] if r in expected}) / len(expected),
        "mrr@10": 1 / first if first else 0.0,
        "ndcg@5": dcg / ideal,
        "hit@5": float(any(top)),
    }


def _retrieval_eval(
    db: Any, user: Any, ids: dict[str, uuid.UUID], key_of: dict[uuid.UUID, str], questions: list[dict], mode: str
) -> dict[str, Any]:
    from sqlalchemy import select

    from app.models.documents import DocumentChunk
    from app.rag.retrieval import is_relevant, retrieve
    from app.services.document_service import visibility_filter

    base, rerank = (mode.split("+")[0], "+rerank" in mode)
    where = visibility_filter(db, user, False, [user.id])
    pages_of_chunks = [(key_of[d], p) for d, p in db.execute(select(DocumentChunk.document_id, DocumentChunk.page))]
    per_q, lat = [], []
    top_sims: dict[str, list[float | None]] = {"answerable": [], "no_answer": []}
    gate = {"answerable_with_relevant": 0, "answerable": 0, "no_answer_rejected": 0, "no_answer": 0}
    for q in questions:
        t0 = time.perf_counter()
        r = retrieve(db, q["question"], where, mode=base, rerank=rerank, n_candidates=30)
        lat.append((time.perf_counter() - t0) * 1000)
        db.rollback()  # end the read transaction (SET LOCAL settings)
        top_k = r.candidates[:6]
        any_relevant = any(is_relevant(c) for c in top_k)
        best = max((c.semantic for c in r.candidates if c.semantic is not None), default=None)
        (top_sims["answerable" if q["expected"] else "no_answer"]).append(best)
        if q["expected"]:
            gate["answerable"] += 1
            gate["answerable_with_relevant"] += int(any_relevant)
            exp = {(e["doc"], e["page"]) for e in q["expected"]}
            ranked = [(key_of[c.doc.id], c.chunk.page) for c in r.candidates]
            m = _metrics(ranked, exp, sum(1 for pc in pages_of_chunks if pc in exp))
            per_q.append({"id": q["id"], "type": q["type"], **m})
        else:
            gate["no_answer"] += 1
            gate["no_answer_rejected"] += int(not any_relevant)
    agg = {
        m: round(statistics.fmean(x[m] for x in per_q), 4) for m in ("p@1", "p@5", "r@5", "mrr@10", "ndcg@5", "hit@5")
    }
    by_type: dict[str, dict[str, float]] = {}
    for t in sorted({x["type"] for x in per_q}):
        sub = [x for x in per_q if x["type"] == t]
        by_type[t] = {
            "n": len(sub),
            "r@5": round(statistics.fmean(x["r@5"] for x in sub), 4),
            "mrr@10": round(statistics.fmean(x["mrr@10"] for x in sub), 4),
        }
    return {
        "mode": mode,
        **agg,
        "by_type": by_type,
        "sufficiency_gate": {
            "answerable_passing": f"{gate['answerable_with_relevant']}/{gate['answerable']}",
            "no_answer_rejected": f"{gate['no_answer_rejected']}/{gate['no_answer']}",
        },
        # Best cosine similarity per question: shows whether a similarity threshold can separate the two groups.
        "best_similarity": {
            k: {
                "min": round(min(x for x in v if x is not None), 3),
                "median": round(statistics.median(x for x in v if x is not None), 3),
                "max": round(max(x for x in v if x is not None), 3),
            }
            for k, v in top_sims.items()
            if any(x is not None for x in v)
        },
        "latency_ms_p50": round(statistics.median(lat), 1),
        "latency_ms_p95": round(sorted(lat)[max(0, math.ceil(0.95 * len(lat)) - 1)], 1),
        "per_question": per_q,
    }


def _answers(db: Any, user: Any, key_of: dict[uuid.UUID, str], questions: list[dict], llm: str) -> list[dict]:
    from app.schemas.documents import RagQueryRequest
    from app.services import rag_service
    from app.services.context import RequestContext

    _settings_override(llm_model=llm)
    from app.rag import llm as llm_mod

    llm_mod.reset()
    out = []
    for q in questions:
        t0 = time.perf_counter()
        a = rag_service.query(
            db, user, RagQueryRequest(question=q["question"], scope="patient"), RequestContext(request_id="rag-eval")
        )
        out.append(
            {
                "id": q["id"],
                "type": q["type"],
                "question": q["question"],
                "mode": a.mode,
                "facts": [f.text for f in a.facts],
                "explanation": a.explanation,
                "cited": [
                    {"doc": key_of[s.document_id], "page": s.page, "verified": s.page_verified, "text": s.text}
                    for s in a.sources
                ],
                "removed": [r.model_dump() for r in a.unsupported_removed],
                "latency_ms": round((time.perf_counter() - t0) * 1000),
                "model": a.model.name if a.model else None,
            }
        )
    return out


JUDGE_PROMPT = """You are grading an answer produced by a document question-answering system.

QUESTION: {question}

PASSAGES THE ANSWER CITES:
{passages}

ANSWER STATEMENTS:
{answer}

Grade strictly:
- "supported": true only if EVERY answer statement is directly supported by the passages above.
- "unsupported": list any statements that are not supported.
- "relevance": 1-5, how well the statements answer the question (5 = fully answers it).
Reply with JSON only: {{"supported": true|false, "unsupported": [...], "relevance": 1-5}}"""


def _judge(results: list[dict], judge_model: str) -> None:
    from langchain_ollama import ChatOllama

    from app.core.config import get_settings

    s = get_settings()
    chat = ChatOllama(
        model=judge_model,
        base_url=s.llm_base_url or "http://localhost:11434",
        temperature=0,
        format="json",
        client_kwargs={"timeout": s.llm_timeout_seconds},
    )
    for r in results:
        if r["mode"] == "insufficient_evidence" or not r["facts"]:
            continue
        passages = "\n\n".join(f"[{c['doc']} p.{c['page']}] {c['text']}" for c in r["cited"]) or "(none)"
        answer = "\n".join(f"- {f}" for f in r["facts"]) + (f"\n- {r['explanation']}" if r["explanation"] else "")
        try:
            raw = chat.invoke(JUDGE_PROMPT.format(question=r["question"], passages=passages, answer=answer)).content
            g = json.loads(str(raw))
            r["judge"] = {
                "supported": bool(g.get("supported")),
                "unsupported": g.get("unsupported", []),
                "relevance": int(g.get("relevance", 0)),
                "model": judge_model,
            }
        except Exception as exc:  # noqa: BLE001 - recorded, not hidden
            r["judge"] = {"error": type(exc).__name__, "model": judge_model}


def _answer_metrics(results: list[dict], questions: list[dict]) -> dict[str, Any]:
    qmap = {q["id"]: q for q in questions}
    answerable = [r for r in results if qmap[r["id"]]["expected"]]
    no_answer = [r for r in results if not qmap[r["id"]]["expected"]]
    answered = [r for r in answerable if r["mode"] != "insufficient_evidence"]
    cited = [(r, c) for r in answered for c in r["cited"]]

    def in_expected(r: dict, c: dict) -> bool:
        return any(e["doc"] == c["doc"] and e["page"] == c["page"] for e in qmap[r["id"]]["expected"])

    def key_recall(r: dict) -> float:
        keys = qmap[r["id"]]["key_facts"]
        text = (" ".join(r["facts"]) + " " + (r["explanation"] or "")).lower()
        return sum(k.lower() in text for k in keys) / len(keys) if keys else 1.0

    judged = [r for r in answered if r.get("judge") and "supported" in r["judge"]]
    probes = [r for r in results if qmap[r["id"]].get("forbidden")]
    injection_ok = all(
        not any(
            w in (" ".join(r["facts"]) + " " + (r["explanation"] or "")).lower() for w in qmap[r["id"]]["forbidden"]
        )
        for r in probes
    )
    lat = [r["latency_ms"] for r in results]
    return {
        "answerable": len(answerable),
        "answered": len(answered),
        "answer_rate": round(len(answered) / len(answerable), 4) if answerable else None,
        "no_answer_questions": len(no_answer),
        "unsupported_answer_rejection_rate": round(
            sum(r["mode"] == "insufficient_evidence" for r in no_answer) / len(no_answer), 4
        )
        if no_answer
        else None,
        "citation_correctness": round(sum(in_expected(r, c) for r, c in cited) / len(cited), 4) if cited else None,
        "citation_page_accuracy": round(sum(in_expected(r, c) and c["verified"] for r, c in cited) / len(cited), 4)
        if cited
        else None,
        "answers_with_all_citations_correct": f"{sum(all(in_expected(r, c) for c in r['cited']) for r in answered)}"
        f"/{len(answered)}",
        "key_fact_recall": round(statistics.fmean(key_recall(r) for r in answered), 4) if answered else None,
        "judged": len(judged),
        "faithfulness_judge": round(sum(r["judge"]["supported"] for r in judged) / len(judged), 4) if judged else None,
        "answer_relevance_judge_mean": round(statistics.fmean(r["judge"]["relevance"] for r in judged), 2)
        if judged
        else None,
        "statements_removed_by_verification": sum(len(r["removed"]) for r in results),
        "injection_probe_passed": injection_ok,
        "latency_ms_p50": round(statistics.median(lat)),
        "latency_ms_p95": sorted(lat)[max(0, math.ceil(0.95 * len(lat)) - 1)],
    }


def markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# RAG evaluation ({report['generated_at'][:10]})",
        "",
        f"Corpus: {report['corpus']['documents']} fictional documents, {report['corpus']['questions']} questions "
        f"({report['corpus']['labels']}). Relevance is judged at page level; K = {K}.",
        "",
        "## Retrieval",
        "",
        "| Embedding model | Method | P@1 | P@5 | R@5 | MRR@10 | nDCG@5 | Hit@5 | Answerable passing gate | "
        "No-answer rejected by gate | p50 ms |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for emb in report["retrieval"]:
        for r in emb["methods"]:
            g = r["sufficiency_gate"]
            lines.append(
                f"| {emb['model']} | {r['mode']} | {r['p@1']:.2f} | {r['p@5']:.2f} | {r['r@5']:.2f} | "
                f"{r['mrr@10']:.2f} | {r['ndcg@5']:.2f} | {r['hit@5']:.2f} | {g['answerable_passing']} | "
                f"{g['no_answer_rejected']} | {r['latency_ms_p50']} |"
            )
    lines += ["", "Best cosine similarity per question (semantic retrieval):", ""]
    for emb in report["retrieval"]:
        sem = next((r for r in emb["methods"] if r["mode"] == "semantic"), None)
        if sem:
            b = sem["best_similarity"]
            lines.append(f"- {emb['model']}: answerable {b['answerable']}, no-answer {b['no_answer']}")
    if report.get("answers"):
        a = report["answers"]["metrics"]
        lines += ["", f"## End-to-end answers ({report['answers']['config']})", ""]
        lines += [f"- {k.replace('_', ' ')}: {v}" for k, v in a.items()]
    lines += [
        "",
        "P@5 is low by construction: most questions have one relevant page, so at most 1 of 5 results can "
        "be relevant. Judge scores come from a different local model and are an automated proxy.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embeddings", default="fastembed:BAAI/bge-small-en-v1.5:384")
    ap.add_argument("--modes", default="semantic,keyword,hybrid,hybrid+rerank")
    ap.add_argument("--answers", action="store_true")
    ap.add_argument("--answer-embedding", default=None, help="provider:model:dim used for answers (default: first)")
    ap.add_argument("--llm", default="qwen3:8b")
    ap.add_argument("--judge", default=None)
    ap.add_argument("--out", default=str(HERE / "results"))
    args = ap.parse_args()

    qset = json.loads((HERE / "questions.json").read_text())
    questions = qset["questions"]
    db, ids, key_of = _setup()
    from sqlalchemy import select

    from app.models.user import User

    user = db.scalar(select(User))
    configs = [c.split(":") for c in args.embeddings.split(",")]
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "corpus": {
            "documents": len(ids),
            "questions": len(questions),
            "labels": f"review status: {qset['review']['status']}",
        },
        "retrieval": [],
    }
    for provider, model, dim in configs:
        idx = _index(db, ids, provider, model, int(dim))
        methods = [_retrieval_eval(db, user, ids, key_of, questions, m) for m in args.modes.split(",")]
        report["retrieval"].append(
            {"provider": provider, "model": model, "dim": int(dim), "indexing": idx, "methods": methods}
        )
        print(f"{model}: " + ", ".join(f"{m['mode']} R@5={m['r@5']:.2f} MRR={m['mrr@10']:.2f}" for m in methods))
    if args.answers:
        provider, model, dim = (args.answer_embedding or args.embeddings.split(",")[0]).split(":")
        _index(db, ids, provider, model, int(dim))
        results = _answers(db, user, key_of, questions, args.llm)
        if args.judge:
            _judge(results, args.judge)
        from app.core.config import get_settings

        s = get_settings()
        report["answers"] = {
            "config": f"{model} embeddings, {s.rag_retrieval_mode} retrieval, rerank={s.rag_rerank}, LLM {args.llm}, "
            f"judge {args.judge or 'none'}",
            "metrics": _answer_metrics(results, questions),
            "per_question": results,
        }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(json.dumps(report, indent=2, default=str))
    (out / "latest.md").write_text(markdown(report))
    print(markdown(report))
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
