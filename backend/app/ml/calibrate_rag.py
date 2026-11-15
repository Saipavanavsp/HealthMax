"""Measure real-embedding similarities for relevant vs unrelated questions (to set RAG_MIN_SIMILARITY).

    python -m app.ml.calibrate_rag

Uses the fictional test document and question sets below; prints the best-chunk cosine similarity per
question and the gap between the lowest relevant and highest unrelated score.
"""

from __future__ import annotations

import json

import numpy as np

from app.rag.chunking import chunk_pages
from app.rag.embeddings import FastEmbedEmbeddings
from app.rag.pdf import extract
from app.tests.pdf_fixtures import make_pdf

RELEVANT = [
    "What resting heart rate was considered typical?",
    "How many hours did participants sleep?",
    "How often did participants walk each week?",
    "What did the protocol say about drinking water in hot weather?",
    "normal pulse range in the walking programme",
    "average sleep duration per night",
]
UNRELATED = [
    "What is the boiling point of mercury?",
    "Who won the football world cup in 1998?",
    "How do I reset my router password?",
    "What are the side effects of ibuprofen?",
    "Explain how insulin pumps work",
    "What vaccines are recommended for travel to Brazil?",
]


def main() -> int:
    from app.core.config import get_settings

    s = get_settings()
    emb = FastEmbedEmbeddings(s.embedding_model, s.embedding_cache_dir, s.embedding_batch_size)
    chunks = chunk_pages(extract(make_pdf()))
    m = np.asarray(emb.embed_documents([c.text for c in chunks]))

    def best(q: str) -> float:
        v = np.asarray(emb.embed_query(q))
        return float(np.max(m @ v / (np.linalg.norm(m, axis=1) * np.linalg.norm(v))))

    rel = {q: round(best(q), 4) for q in RELEVANT}
    unr = {q: round(best(q), 4) for q in UNRELATED}
    out = {
        "model": s.embedding_model,
        "relevant": rel,
        "unrelated": unr,
        "min_relevant": min(rel.values()),
        "max_unrelated": max(unr.values()),
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
