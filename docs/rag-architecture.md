# Document intelligence: RAG architecture

HealthMax answers questions from uploaded PDFs. It retrieves the passages that match, asks a language model to
answer **only** from them, checks every statement against the passage it cites, and shows the source page.
If the documents don't contain the answer it says so instead of guessing.

Related: [document-processing.md](document-processing.md) (upload, extraction, OCR, chunking, lifecycle),
[embedding-models.md](embedding-models.md), [retrieval-evaluation.md](retrieval-evaluation.md),
[security.md](security.md#documents-and-rag).

## Components

All of it runs inside the existing services; nothing new needs deploying.

| Part | Where | Technology |
| --- | --- | --- |
| Upload, access control, audit | API (`app/services/document_service.py`) | FastAPI, SQLAlchemy, the care-relationship policy |
| File storage | `objectstore` (SeaweedFS, S3-compatible) or local disk | private bucket, presigned downloads after an access check |
| Processing jobs | worker pool in the API process (`app/rag/jobs.py`) | pdfplumber + pypdfium2, Tesseract OCR, FastEmbed |
| Vector + keyword index | PostgreSQL 16 with pgvector 0.8 | `chunk_embeddings` (per-model partial HNSW), GIN full-text index |
| Retrieval | `app/rag/retrieval.py` | cosine (pgvector), `ts_rank_cd`, Reciprocal Rank Fusion, optional cross-encoder |
| Answering and verification | `app/services/rag_service.py`, `app/rag/grounding.py` | LangChain chat models (Ollama by default) |
| Viewer and chat UI | Next.js (`/documents`, `/documents/[id]/view`, `/documents/search`, `/knowledge`) | page images rendered by the API |

## Question answering

```
question ─► authenticate ─► scope: library + private documents the asker may open (consent required)
        ─► retrieve (in SQL, with the access filter):
              semantic: query vector vs. vectors of the ACTIVE embedding model only (HNSW, cosine)
              keyword:  PostgreSQL full-text, OR of the question's terms (GIN index)
              hybrid:   Reciprocal Rank Fusion, score = Σ 1/(60 + rank)          [default]
              optional: cross-encoder re-ranking of the fused top 20              [off by default]
        ─► sufficiency: cosine ≥ RAG_MIN_SIMILARITY (slightly lower for exact keyword matches)
              none → "The uploaded documents do not contain enough information to answer this question reliably."
        ─► LLM allowed? (provider configured, the asker's consent, external provider approved)
              no  → quote-only answer (verbatim sentences, cited)
              yes → grounded prompt: numbered <source> blocks (untrusted, neutralised) + rules
                    model answers: ANSWERS_QUESTION (yes|partly) + SOURCE FACTS [S#] + EXPLANATION
        ─► verify every fact against its cited passage (numbers present, ≥ 50% of key words, citation exists,
           not a repeat of instruction-like text); off-target answers ("no") are not answers
        ─► verify every cited page against the extraction record; drop anything unverified
        ─► store the answer and its retrieval log (chunk ids, scores, ranks, method, cited or not)
```

**Source facts and interpretation are kept apart.** Facts come from the documents, each with `S#` citations,
document, verified page, section and a verbatim quote. The explanation is labelled as AI-generated
interpretation and is withheld if it introduces figures, or repeats instruction-like text, not in the sources.

**Citations.** A citation can only point to a passage that was retrieved for this question, so the system
cannot invent a document or page. Before an answer is returned, each cited page is checked against
`document_pages`: the page must exist and contain the passage. Each source links to
`/documents/{id}/view?page=N&source={chunk}`, which opens the page with the passage highlighted.

**Relevance scores** (cosine similarity, keyword rank, RRF score, re-ranker score) rank passages. They are not
probabilities that a passage or an answer is correct, and the interface never shows them as percentages.

### Tasks and conversations

| `task` | Evidence | Requirement |
| --- | --- | --- |
| `answer` (default) | hybrid retrieval over the scope (or `document_ids`) | – |
| `summary` | passages spread across each chosen document (first passage of each section, then evenly spaced) | 1+ `document_ids` |
| `compare` | top passages retrieved separately for each chosen document; a document with nothing relevant is named | 2+ `document_ids` |

Follow-ups: pass the `conversation_id` returned with the previous answer. The previous question is added to the
retrieval query so references like "they" resolve, and the earlier questions appear in the prompt marked
"context only, not evidence". Every fact must still be verified against a passage retrieved for this turn.

### Choosing the answer model

`LLM_MODEL` is the default; `LLM_ALTERNATIVE_MODELS` lists others a user may pick per question (Compose:
`llama3.1:latest`). Anything else returns `400`. `GET /api/v1/rag/options` lists them.

| `LLM_PROVIDER` | Where it runs | Notes |
| --- | --- | --- |
| `ollama` (Compose default) | your machine | `qwen3:8b` default; `llama3.1:latest`, `qwen3:4b` also fit in 8 GB VRAM. Ollama swaps models; one stays loaded 30 min. |
| `anthropic` | Anthropic API | needs `ANTHROPIC_API_KEY` and `LLM_MODEL` |
| `openai` | OpenAI-compatible API | needs `OPENAI_API_KEY`; `LLM_BASE_URL` for other servers |
| `none` | – | quote-only answers, no text generation |

External providers receive the question and the retrieved passages; they are used only when
`LLM_EXTERNAL_PROCESSING_APPROVED=true` (set it only once the necessary agreements for health information are in
place) and only with the asking patient's AI consent.

## Access rules

| Document | Visible to (and searchable by) | Upload | Delete / reindex |
| --- | --- | --- | --- |
| Private (a patient's record) | the patient and their active care team; never administrators | the patient, or a professional with access; patient AI consent required | the patient or the uploader |
| Library | every signed-in user | administrators and *verified* professionals; medical reports not allowed | administrators or the uploader |

The same rule is applied inside the retrieval SQL (and in `/rag/sources/{id}`, `/documents/{id}/pages/{n}`), so a
question or search can never surface another user's private passage. If a patient withdraws AI consent, their
private documents are excluded from search and answers.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `RAG_RETRIEVAL_MODE` | `hybrid` | `semantic`, `keyword` or `hybrid` |
| `RAG_RRF_K` | `60` | Reciprocal Rank Fusion constant |
| `RAG_CANDIDATES` | `30` | candidates per retriever before fusion |
| `RAG_RERANK` / `RAG_RERANK_MODEL` | `false` / `Xenova/ms-marco-MiniLM-L-6-v2` | cross-encoder re-ranking (baked into the image) |
| `RAG_MIN_SIMILARITY` | `0.60` | sufficiency threshold for bge-small; recalibrate for another model |
| `RAG_KEYWORD_SIMILARITY_MARGIN` | `0.08` | how far below the threshold an exact keyword match may be |
| `RAG_TOP_K` | `6` | passages given to the model |
| `RAG_HISTORY_TURNS` | `3` | earlier questions used for follow-ups |
| `LLM_MODEL`, `LLM_ALTERNATIVE_MODELS`, `LLM_TIMEOUT_SECONDS` | `qwen3:8b`, `llama3.1:latest`, `120` | answer models; timeout falls back to quotes |
| Processing, OCR, chunking, embeddings | | see [document-processing.md](document-processing.md) and [embedding-models.md](embedding-models.md) |

## API examples

```bash
TOKEN=...   # from POST /api/v1/auth/login
API=http://localhost:8000/api/v1

# upload (returns at once with status "pending"), then follow the job
curl -s -H "Authorization: Bearer $TOKEN" -F file=@letter.pdf -F title="Clinic letter" -F category=medical_report \
  $API/documents/upload
curl -s -H "Authorization: Bearer $TOKEN" $API/documents/$DOC/status        # job: queued|running|completed|failed

# ask, follow up, summarise, compare
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"question": "When is the next review?"}' $API/rag/query
curl -s ... -d '{"question": "And what was the blood pressure?", "conversation_id": "<from the answer>"}' $API/rag/query
curl -s ... -d '{"question": "Summarise", "task": "summary", "document_ids": ["<id>"]}' $API/rag/query
curl -s ... -d '{"question": "What do they say about sleep?", "task": "compare", "document_ids": ["<a>", "<b>"]}' $API/rag/query

# passage search (no answer generated), a cited source, a page with the passage located
curl -s ... -d '{"query": "refrigerator temperature", "mode": "hybrid", "k": 10}' $API/rag/search
curl -s -H "Authorization: Bearer $TOKEN" $API/rag/sources/$SOURCE_ID
curl -s -H "Authorization: Bearer $TOKEN" "$API/documents/$DOC/pages/3?highlight=$SOURCE_ID"
curl -s -H "Authorization: Bearer $TOKEN" -o page3.png $API/documents/$DOC/pages/3/image

# reindex and delete
curl -s -X POST -H "Authorization: Bearer $TOKEN" $API/documents/$DOC/reindex
curl -s -X DELETE -H "Authorization: Bearer $TOKEN" $API/documents/$DOC
```

## Known limitations

- **Lexical verification.** Facts are checked for numbers and key words. This catches invented figures,
  drifting paraphrases and repeated injections, but not every subtle misreading of a correct passage, and not
  an answer that cites true facts but answers a slightly different question unless the model itself says so
  (`ANSWERS_QUESTION`). Sources are always shown so people can check.
- **The sufficiency threshold cannot separate on-topic unanswerable questions.** In the evaluation, the best
  passage for "What is the Pemberton clinic's weekend opening time?" scores as high as answerable questions, so
  rejection of such questions relies on the model and the verification step (see
  [retrieval-evaluation.md](retrieval-evaluation.md)).
- **English only.** The embedding model, the full-text configuration (`english`) and OCR (`eng`) are English.
- **Answers do not stream.** The first answer after a model load can take 30 s or more on the RTX 5050.
- **Small evaluation.** Retrieval and answer quality are measured on a small fictional corpus whose labels are
  not yet human-reviewed; real-world quality on clinical documents is not established.
