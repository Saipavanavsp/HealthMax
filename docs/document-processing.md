# Document processing: upload, extraction, OCR, chunking, lifecycle

## Supported files and limits

| | |
| --- | --- |
| Format | PDF only (content is checked: `%PDF-` header and `%%EOF` trailer, not just the `.pdf` extension) |
| Size / pages | `DOCUMENT_MAX_MB` (20) / `DOCUMENT_MAX_PAGES` (300) |
| Rejected with a message | non-PDF content, truncated or damaged files, encrypted or password-protected PDFs, PDFs with no pages, PDFs with no readable text even after OCR |
| Duplicates | the same file (SHA-256) uploaded again to the same place is rejected with `409` and the existing document's id; it may be uploaded again after deletion |
| Storage | private object storage under a server-generated key (`documents/<uuid>.pdf`); the client file name never reaches a storage path |

## Lifecycle and job tracking

```
upload ─► pending (queued) ─► processing ─► completed
                                   │    └──► failed (reason, error_code)
completed | failed ─► reindex ─► pending ─► ...
any active state ─► delete ─► deleting ─► deleted (metadata-only tombstone)
```

Uploads return immediately; a bounded worker pool in the API process (`DOCUMENT_WORKERS`, default 2) does the
work, so large PDFs never block API requests. `GET /documents/{id}/status` reports the job:

| Field | Meaning |
| --- | --- |
| `job` | `queued`, `running`, `completed`, `failed`, `deleting`, `deleted` |
| `stage` | `queued`, `extracting`, `ocr`, `chunking`, `embedding`, `indexing`, `done` |
| `pages_processed` / `page_count` | progress (updated at most once a second) |
| `attempts`, `error`, `error_code` | `invalid_pdf`, `timeout`, `embedding_error`, `processing_error` |
| `extraction_status` | `text` (all pages had a text layer), `ocr`, `mixed`, `failed` |
| `embedding_model`, `needs_reindex` | the model the vectors were made with; true if it is not the active model |

Reliability:

- **Retries.** Transient failures (storage, database or embedding-service connection errors) are retried with
  back-off up to `DOCUMENT_MAX_ATTEMPTS` (3). Invalid PDFs and timeouts are not retried.
- **Timeout.** `DOCUMENT_PROCESSING_TIMEOUT_SECONDS` (900) is checked between pages and embedding batches;
  OCR has a per-page limit (`OCR_PAGE_TIMEOUT_SECONDS`, 60).
- **Restart recovery.** On startup the API re-queues documents left `pending`, `processing` or `deleting`.
  This assumes one API process owns the worker pool (the Compose setup); with several replicas, move the
  pool to a dedicated worker.
- **Atomic indexing.** Pages, chunks and vectors are replaced in one transaction, so a document is never
  half-indexed; a document deleted while being processed is not written.

## Extraction

pdfplumber (MIT) reads the text layer with word positions and font information. pypdfium2 (Apache/BSD, bundled
with pdfplumber) renders pages for OCR and for the viewer. PyMuPDF was not used because it is AGPL-licensed.

Per page:

1. **Tables** are detected and rendered as pipe-delimited rows; their area is excluded from the page text, so
   table content is indexed once, as a table passage.
2. **Reading order.** Words are grouped into lines. A page with a vertical gutter in the middle is read as two
   columns: full-width lines (titles), then the left column, then the right.
3. **Running headers and footers.** A line in the top or bottom 7% of the page that repeats (digits ignored) on
   at least half the pages, and on 3 or more, is removed, as are standalone page numbers ("Page 3 of 9").
4. **Headings** are lines noticeably larger (≥ 1.15× the body size) or bold where the body is not, short, and not
   ending like a sentence. They become section headings for chunking and are listed per page.
5. **Paragraphs** are joined from lines; words hyphenated across lines are rejoined.
6. **Unicode.** NFKC normalisation (ligatures such as "ﬁ" become "fi"), and control, bidirectional-override and
   zero-width characters are removed (they can hide text from a reader while a model still sees it).
7. **Document metadata** (title, author, subject, creator, producer, dates) is kept, sanitised and truncated.

Per-page provenance is stored in `document_pages`: method (`text`, `ocr`, `empty`, `ocr_unavailable`),
character count, mean OCR confidence, whether the page has images, headings, table count, size and the text.

## OCR fallback

Tesseract (`tesseract-ocr`, English) runs **only** when a page has fewer than `OCR_MIN_TEXT_CHARS` (25)
extractable characters and no table. The page is rendered at `OCR_DPI` (300) and the words, their paragraph
structure and confidences are read with `pytesseract.image_to_data`.

OCR output is never treated as exact text:

- the page is marked `ocr` with its mean word confidence (e.g. 95.6 on the test letter);
- passages from it carry `extraction_method: "ocr"`, are badged "OCR" in the interface, and answers citing them
  add "may contain recognition errors";
- the viewer shows the page image beside the recognised text so people can compare.

Pages that do have a text layer are not OCR'd, so text inside images on otherwise digital pages (figures,
stamps) is not indexed. Set `OCR_ENABLED=false` to turn OCR off (scanned PDFs are then rejected with a message).

## Chunking

- Text is split **per section** (page + heading) so a chunk never mixes sections, and **never across pages**, so
  every citation has one exact page (`page_end == page`).
- Within a section, a recursive splitter prefers paragraph, then sentence boundaries; `CHUNK_SIZE` (1000
  characters) with `CHUNK_OVERLAP` (150); passages shorter than 40 characters are dropped.
- Tables stay whole unless longer than 3× the chunk size.
- Each chunk stores: id, document id, owner id, page (and page end), section heading, text, character count,
  chunk index, SHA-256 content hash, extraction method, and whether it contains instruction-like text
  (possible prompt injection, see [security.md](security.md#documents-and-rag)).
- The heading is prepended to the text that is **embedded** (better retrieval); the stored text stays verbatim.

## Reindexing

`POST /documents/{id}/reindex` (owner, uploader or, for the library, an administrator) re-extracts, re-chunks
and re-embeds with the active embedding model, replacing the old pages, chunks and vectors. After changing the
embedding model, reindex everything that is stale:

```bash
docker compose exec backend python -m app.cli reindex-documents          # stale or failed documents only
docker compose exec backend python -m app.cli reindex-documents --all    # every document
```

## Deletion

`DELETE /documents/{id}` sets `deleting`, removes the file from storage, then deletes the document's pages,
chunks and vectors, and leaves a `deleted` tombstone (title, size, checksum, dates; no file, text or vectors)
for the audit trail. If storage is unreachable the document stays `deleting` and is retried on restart.
Account erasure removes a patient's documents outright, tombstones included.

## PDF limitations

- Complex tables (merged cells, tables spanning pages) may be split or flattened.
- Column detection handles two-column pages with a clear gutter; three columns or irregular layouts may be read
  out of order.
- Heading detection relies on font size and weight; documents that style headings like body text get none.
- Text in images on pages that also have a text layer is not read.
- OCR quality depends on the scan; handwriting is not supported.
