"""Check an embedding provider against the default one: device, dimension, agreement, throughput.

    python -m app.ml.check_embeddings --provider sentence_transformers --device auto

Embeds the evaluation corpus passages and questions with the chosen provider and with fastembed (the default),
then reports the cosine similarity between the two providers' vectors for the same text. Values near 1.0 mean the
providers produce interchangeable vectors for the same model; anything else means documents must be reindexed when
switching providers.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path

os.environ.setdefault("JWT_SECRET_KEY", "embedding-check-only-0123456789abcdefghij")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="sentence_transformers")
    ap.add_argument("--model", default="BAAI/bge-small-en-v1.5")
    ap.add_argument("--dim", type=int, default=384)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--repeat", type=int, default=20, help="passes over the corpus for the throughput figure")
    args = ap.parse_args()

    import numpy as np

    from app.core.config import get_settings
    from app.rag.chunking import chunk_pages
    from app.rag.embeddings import _build
    from app.rag.pdf import extract_document

    s = get_settings()
    s.embedding_device = args.device  # type: ignore[assignment]
    corpus = Path(__file__).resolve().parent / "rag_eval" / "corpus"
    texts = [
        c.embedding_text()
        for f in sorted(corpus.glob("*.pdf"))
        for c in chunk_pages(extract_document(f.read_bytes()).pages)
    ]
    questions = [q["question"] for q in json.loads((corpus.parent / "questions.json").read_text())["questions"]]

    def run(provider: str) -> dict:
        emb = _build(provider, args.model, args.dim)
        emb.embed_documents(texts[:2])  # warm-up (model load, CUDA context)
        t0 = time.perf_counter()
        for _ in range(args.repeat):
            docs = emb.embed_documents(texts)
        dt = time.perf_counter() - t0
        return {
            "device": emb.device,
            "docs": np.asarray(docs),
            "queries": np.asarray([emb.embed_query(q) for q in questions]),
            "passages_per_second": round(len(texts) * args.repeat / dt, 1),
        }

    other = run(args.provider)
    base = run("fastembed")

    def cos(a: np.ndarray, b: np.ndarray) -> list[float]:
        return [float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y))) for x, y in zip(a, b, strict=True)]

    d, q = cos(other["docs"], base["docs"]), cos(other["queries"], base["queries"])
    report = {
        "provider": args.provider,
        "model": args.model,
        "device": other["device"],
        "dimension": int(other["docs"].shape[1]),
        "passages": len(texts),
        "throughput_passages_per_second": {
            args.provider: other["passages_per_second"],
            "fastembed_cpu": base["passages_per_second"],
        },
        "agreement_with_fastembed": {
            "passages_min_cosine": round(min(d), 5),
            "passages_median_cosine": round(statistics.median(d), 5),
            "queries_min_cosine": round(min(q), 5),
            "queries_median_cosine": round(statistics.median(q), 5),
        },
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
