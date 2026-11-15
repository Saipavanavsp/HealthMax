# Document intelligence (RAG)

This topic is split into:

- [rag-architecture.md](rag-architecture.md) – components, question answering, citations, tasks and
  conversations, LLM providers, access rules, configuration, API examples, limitations
- [document-processing.md](document-processing.md) – supported files, lifecycle and job tracking, extraction,
  OCR, chunking, reindexing, deletion, PDF limitations
- [embedding-models.md](embedding-models.md) – providers (FastEmbed, Sentence Transformers on CUDA, Ollama),
  validation, per-model indexes, changing the model
- [retrieval-evaluation.md](retrieval-evaluation.md) – the evaluation corpus, commands and actual results
- [security.md](security.md#documents-and-rag) – access control, prompt-injection defences, privacy

## Storage

Compose runs **SeaweedFS** (S3-compatible) as `objectstore`. The bucket is private: unsigned requests and
tampered signatures get `403`. Downloads use SigV4 presigned URLs valid for 5 minutes, issued only after the API
has checked access; the in-app viewer shows pages as images rendered by the API, so the PDF is never exposed.
`S3_PUBLIC_ENDPOINT_URL` is the host a browser can reach. On AWS, leave `S3_ENDPOINT_URL` unset and set
`S3_SERVER_SIDE_ENCRYPTION=AES256` or `aws:kms`.
