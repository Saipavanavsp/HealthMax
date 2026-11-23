"""Semantic, keyword and hybrid retrieval with optional cross-encoder re-ranking.

* **Semantic**: cosine similarity between the query vector and chunk vectors of the *active* embedding model only
  (pgvector ``<=>`` over a per-model partial HNSW index, with iterative index scans so access filters don't
  starve the result). Vectors of other models are never compared.
* **Keyword**: PostgreSQL full-text search (``to_tsvector('english', text)`` GIN index) with an OR query over the
  question's terms, ranked by ``ts_rank_cd``. SQLite (tests) uses an equivalent TF-IDF scorer in Python.
* **Hybrid**: Reciprocal Rank Fusion, score = sum over retrievers of 1 / (k + rank).
* **Re-ranking** (optional): a cross-encoder scores (question, passage) pairs for the fused top candidates.

Every candidate keeps its scores and ranks from each stage, which are logged with the answer. These scores rank
passages by relevance; they are not probabilities that a passage, or an answer, is correct.
Authorization is applied by the caller's ``where`` clause inside the same SQL query (never after the fact).
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
from sqlalchemy import Float, Text, and_, cast, exists, func, literal, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core import metrics
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.documents import (
    FTS_CONFIG,
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentStatus,
    fts_vector,
)
from app.rag.embeddings import active_model_id, get_embeddings
from app.rag.grounding import STOPWORDS

log = get_logger(__name__)
_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(slots=True)
class Candidate:
    chunk: DocumentChunk
    doc: Document
    semantic: float | None = None
    semantic_rank: int | None = None
    keyword: float | None = None
    keyword_rank: int | None = None
    rrf: float | None = None
    rerank: float | None = None
    rank: int = 0

    def log(self) -> dict[str, Any]:
        return {
            "chunk_id": str(self.chunk.id),
            "document_id": str(self.doc.id),
            "page": self.chunk.page,
            "rank": self.rank,
            "semantic_score": self.semantic,
            "semantic_rank": self.semantic_rank,
            "keyword_score": self.keyword,
            "keyword_rank": self.keyword_rank,
            "rrf_score": self.rrf,
            "rerank_score": self.rerank,
        }


@dataclass(slots=True)
class Retrieval:
    candidates: list[Candidate]
    method: str  # semantic | keyword | hybrid (+rerank)
    model: str
    reranked: bool
    stale_documents: int  # visible documents not indexed with the active embedding model
    qvec: list[float] = field(default_factory=list)


# ------------------------------------------------------------------ vector index per model

_index_lock = threading.Lock()


def hnsw_index_name(model: str) -> str:
    return "ix_chunk_embeddings_hnsw_" + hashlib.sha256(model.encode()).hexdigest()[:10]


def ensure_vector_index(db: Session, model: str, dim: int) -> None:
    """A partial HNSW index for one model's vectors (PostgreSQL). Idempotent; created on first use. Existence is
    checked in the catalog (no lock) every time, so a dropped index or a recreated table is repaired."""
    if db.get_bind().dialect.name != "postgresql":
        return
    name = hnsw_index_name(model)
    if db.scalar(text("SELECT 1 FROM pg_indexes WHERE indexname = :n"), {"n": name}):
        return
    with _index_lock:
        safe_model = model.replace("'", "''")
        try:
            db.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS {name} ON chunk_embeddings "
                    f"USING hnsw ((embedding::vector({int(dim)})) vector_cosine_ops) WHERE model = '{safe_model}'"
                )
            )
            db.commit()
        except ProgrammingError as exc:
            # A least-privilege runtime role may not create indexes. Search still works (sequential scan); the
            # index is created by `python -m app.cli prepare-runtime`, which the migration step runs as the owner.
            db.rollback()
            log.warning("rag.vector_index_missing", index=name, error_type=type(exc.orig).__name__)


# ------------------------------------------------------------------ retrievers


def _semantic(db: Session, qvec: list[float], where: ColumnElement[bool], n: int, model: str) -> list[Candidate]:
    dim = len(qvec)
    base = (
        select(DocumentChunk, Document)
        .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(where, ChunkEmbedding.model == model, ChunkEmbedding.dim == dim)
    )
    if db.get_bind().dialect.name == "postgresql":
        from pgvector.sqlalchemy import Vector

        ensure_vector_index(db, model, dim)
        qv = cast(literal("[" + ",".join(f"{x:.7f}" for x in qvec) + "]"), Vector(dim))
        dist = cast(ChunkEmbedding.embedding, Vector(dim)).op("<=>", return_type=Float)(qv)
        # Filtered HNSW: keep scanning the graph until enough rows pass the access filter (pgvector >= 0.8).
        db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        db.execute(text("SET LOCAL hnsw.ef_search = 200"))
        rows = db.execute(base.add_columns(dist.label("dist")).order_by(dist).limit(n)).all()
        out = [Candidate(c, d, semantic=round(1.0 - float(dist_), 4)) for c, d, dist_ in rows]
    else:  # SQLite: exact cosine similarity in NumPy
        rows = db.execute(base.add_columns(ChunkEmbedding.embedding)).all()
        if not rows:
            return []
        m = np.asarray([e for _, _, e in rows], dtype=np.float32)
        q = np.asarray(qvec, dtype=np.float32)
        sims = (m @ q) / (np.linalg.norm(m, axis=1) * np.linalg.norm(q) + 1e-12)
        out = [Candidate(rows[i][0], rows[i][1], semantic=round(float(sims[i]), 4)) for i in np.argsort(-sims)[:n]]
    out.sort(key=lambda c: -(c.semantic or 0))
    for i, c in enumerate(out, 1):
        c.semantic_rank = i
    return out


def _terms(query: str) -> list[str]:
    return [t for t in _TOKEN.findall(query.lower()) if len(t) > 2 and t not in STOPWORDS]


def _keyword(db: Session, query: str, where: ColumnElement[bool], n: int) -> list[Candidate]:
    terms = _terms(query)
    if not terms:
        return []
    if db.get_bind().dialect.name == "postgresql":
        # plainto_tsquery stems and drops stop words; OR the terms so partial matches still rank.
        or_query = func.replace(cast(func.plainto_tsquery(FTS_CONFIG, " ".join(terms)), Text), "&", "|")
        tsq = func.to_tsquery(FTS_CONFIG, or_query)
        rank = func.ts_rank_cd(fts_vector, tsq, 32)  # normalisation 32: rank / (rank + 1)
        rows = db.execute(
            select(DocumentChunk, Document, rank.label("r"))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(where, fts_vector.op("@@")(tsq))
            .order_by(rank.desc())
            .limit(n)
        ).all()
        out = [Candidate(c, d, keyword=round(float(r), 4)) for c, d, r in rows]
    else:  # SQLite: TF-IDF over the visible chunks
        rows = db.execute(
            select(DocumentChunk, Document).join(Document, Document.id == DocumentChunk.document_id).where(where)
        ).all()
        tokens = [Counter(_TOKEN.findall(c.text.lower())) for c, _ in rows]
        df = Counter(t for tk in tokens for t in set(tk))
        scored = []
        for (c, d), tk in zip(rows, tokens, strict=True):
            score = sum((1 + math.log(tk[t])) * math.log(1 + len(rows) / df[t]) for t in set(terms) if tk[t])
            if score > 0:
                scored.append(Candidate(c, d, keyword=round(score, 4)))
        out = sorted(scored, key=lambda c: -(c.keyword or 0))[:n]
    for i, c in enumerate(out, 1):
        c.keyword_rank = i
    return out


@lru_cache(maxsize=1)
def _cross_encoder(model: str) -> Any:
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(model_name=model, cache_dir=get_settings().embedding_cache_dir)


def rerank_scores(query: str, passages: list[str]) -> list[float]:
    return [float(x) for x in _cross_encoder(get_settings().rag_rerank_model).rerank(query, passages)]


def _fill_semantic(db: Session, cands: list[Candidate], qvec: list[float], model: str) -> None:
    """Keyword-only hits get their cosine similarity too (sufficiency checks always use the same scale)."""
    missing = [c for c in cands if c.semantic is None]
    if not missing:
        return
    rows = db.execute(
        select(ChunkEmbedding.chunk_id, ChunkEmbedding.embedding).where(
            ChunkEmbedding.chunk_id.in_([c.chunk.id for c in missing]),
            ChunkEmbedding.model == model,
            ChunkEmbedding.dim == len(qvec),
        )
    ).all()
    vecs = {cid: np.asarray(e, dtype=np.float32) for cid, e in rows}
    q = np.asarray(qvec, dtype=np.float32)
    for c in missing:
        v = vecs.get(c.chunk.id)
        if v is not None:
            c.semantic = round(float(v @ q / (np.linalg.norm(v) * np.linalg.norm(q) + 1e-12)), 4)


def stale_document_count(db: Session, where: ColumnElement[bool], model: str) -> int:
    has_model = exists().where(ChunkEmbedding.document_id == Document.id, ChunkEmbedding.model == model)
    return int(
        db.scalar(select(func.count(Document.id)).where(where, Document.status == DocumentStatus.COMPLETED, ~has_model))
        or 0
    )


def retrieve(
    db: Session,
    query: str,
    where: ColumnElement[bool],
    *,
    mode: str | None = None,
    rerank: bool | None = None,
    n_candidates: int | None = None,
    qvec: list[float] | None = None,
) -> Retrieval:
    started = time.perf_counter()
    s = get_settings()
    mode = mode or s.rag_retrieval_mode
    rerank = s.rag_rerank if rerank is None else rerank
    n = n_candidates or s.rag_candidates
    model = active_model_id()
    qvec = qvec or get_embeddings().embed_query(query)
    where = and_(where, Document.status == DocumentStatus.COMPLETED)

    sem = _semantic(db, qvec, where, n, model) if mode in ("semantic", "hybrid") else []
    kw = _keyword(db, query, where, n) if mode in ("keyword", "hybrid") else []
    merged: dict[Any, Candidate] = {}
    for c in [*sem, *kw]:
        cur = merged.setdefault(c.chunk.id, c)
        if cur is not c:
            cur.keyword, cur.keyword_rank = c.keyword, c.keyword_rank
    cands = list(merged.values())
    if mode == "hybrid":
        for c in cands:
            c.rrf = round(sum(1.0 / (s.rag_rrf_k + r) for r in (c.semantic_rank, c.keyword_rank) if r), 6)
        cands.sort(key=lambda c: -(c.rrf or 0))
    elif mode == "keyword":
        cands.sort(key=lambda c: -(c.keyword or 0))
    _fill_semantic(db, cands, qvec, model)
    reranked = False
    if rerank and cands:
        top = cands[:20]
        try:
            for c, sc in zip(top, rerank_scores(query, [c.chunk.text for c in top]), strict=True):
                c.rerank = round(sc, 4)
            top.sort(key=lambda c: -(c.rerank if c.rerank is not None else -1e9))
            cands = top + cands[20:]
            reranked = True
        except Exception as exc:  # noqa: BLE001 - re-ranking is an optional refinement
            log.warning("rag.rerank_failed", error_type=type(exc).__name__)
    for i, c in enumerate(cands, 1):
        c.rank = i
    metrics.rag_retrieval_duration.observe(time.perf_counter() - started, mode=mode)
    return Retrieval(
        cands, mode + ("+rerank" if reranked else ""), model, reranked, stale_document_count(db, where, model), qvec
    )


def is_relevant(c: Candidate) -> bool:
    """Retrieval sufficiency: calibrated cosine threshold; a little lower for exact keyword matches; or a positive
    cross-encoder judgement when re-ranking is on."""
    s = get_settings()
    if c.rerank is not None and c.rerank >= s.rag_rerank_min_score and (c.semantic or 0) >= s.rag_min_similarity - 0.2:
        return True
    if c.semantic is None:
        return False
    if c.semantic >= s.rag_min_similarity:
        return True
    return c.keyword_rank is not None and c.semantic >= s.rag_min_similarity - s.rag_keyword_similarity_margin
