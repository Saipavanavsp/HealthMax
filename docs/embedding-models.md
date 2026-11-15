# Embedding models

## Default: BAAI/bge-small-en-v1.5

| | |
| --- | --- |
| Dimensions / size | 384 / about 130 MB |
| Runtime | FastEmbed (ONNX Runtime) on the CPU, inside the API container |
| Why | compact, English, strong for its size; no GPU needed in production, so the RTX 5050's 8 GB stays free for the local LLM (qwen3:8b uses about 5 GB) |
| Offline | baked into the API image at build time (`HF_HUB_OFFLINE=1`); nothing is downloaded or sent at runtime |

## Providers

| `EMBEDDING_PROVIDER` | Runs on | Use |
| --- | --- | --- |
| `fastembed` (default) | CPU (ONNX) | production default |
| `sentence_transformers` | CUDA when visible (`EMBEDDING_DEVICE=auto`), else CPU | optional; needs `pip install -r requirements-gpu.txt` (PyTorch, several GB) and GPU passthrough |
| `ollama` | your Ollama server (GPU) | local models such as `nomic-embed-text` (768 dims); `search_document:` / `search_query:` prefixes are added for nomic |
| `hash` | CPU | deterministic lexical vectors for tests only |

Settings: `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_BATCH_SIZE` (32), `EMBEDDING_DEVICE`,
`EMBEDDING_BASE_URL` (Ollama; defaults to `LLM_BASE_URL`), `EMBEDDING_CACHE_DIR`.

**Measured on this machine** (`python -m app.ml.check_embeddings`, the 17 evaluation passages):

| Provider (bge-small-en-v1.5) | Device | Passages / s | Cosine vs. FastEmbed (passages / queries) |
| --- | --- | --- | --- |
| Sentence Transformers | cuda (RTX 5050) | 488 | 1.000 / 1.000 |
| Sentence Transformers | cpu | 75 | 1.000 / 1.000 |
| FastEmbed | cpu | 40 | – |

The Sentence Transformers and FastEmbed vectors for the same model are identical, so switching between these two
providers needs no reindexing. (An earlier version added BGE's optional query instruction in the Sentence
Transformers provider only; the check showed query cosine 0.97, and the prefix was removed so the providers agree.)

## Validation and no mixing

- Every vector is checked before it is stored or compared: its length must equal `EMBEDDING_DIM` and every value
  must be finite. A mismatch fails the document with `embedding_error` and a message to fix `EMBEDDING_DIM`.
- Vectors live in `chunk_embeddings`, keyed by (chunk, model), with their dimension per row. Retrieval compares the
  query only with vectors of the **active** model (`EMBEDDING_MODEL`, or `hash-<dim>`), so vectors from different
  models are never compared.
- Each model gets its own partial HNSW index, `(embedding::vector(dim)) vector_cosine_ops WHERE model = '<model>'`,
  created on first use. Queries use pgvector 0.8 iterative index scans so the access filter cannot starve the
  result.
- Documents indexed with another model are reported (`needs_reindex` on the document; `stale_documents` and a
  notice on answers and searches) and are not searched by meaning until they are reindexed. Keyword search still
  finds them.

## Changing the model

1. Set `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` and `EMBEDDING_DIM` (for example `ollama`, `nomic-embed-text`,
   `768`; pull the model first with `ollama pull nomic-embed-text`).
2. Restart the backend.
3. Reindex: `docker compose exec backend python -m app.cli reindex-documents`.
4. **Recalibrate `RAG_MIN_SIMILARITY`.** Similarity scales differ between models. Run
   `python -m app.ml.calibrate_rag` and the evaluation (`python -m app.ml.evaluate_rag`, see
   [retrieval-evaluation.md](retrieval-evaluation.md)) and set the threshold from the measured distributions.

## bge-small vs. nomic-embed-text (evaluation corpus)

| Model | Semantic P@1 | Semantic MRR@10 | Hybrid MRR@10 | Retrieval p50 |
| --- | --- | --- | --- | --- |
| BAAI/bge-small-en-v1.5 (FastEmbed, CPU) | 0.87 | 0.93 | 0.91 | 92 ms |
| nomic-embed-text (Ollama, GPU) | 0.83 | 0.90 | 0.90 | 18 ms |

On this small fictional corpus both models find the right page within the top 5 for every answerable question;
bge-small ranks it first slightly more often (one question). nomic-embed-text is faster per query because it runs
on the GPU through Ollama, but it makes indexing and search depend on the Ollama service. bge-small stays the
default. The best-match similarity of unanswerable questions overlaps with answerable ones for both models
(bge-small: no-answer up to 0.817, answerable from 0.615), so no threshold separates them.
