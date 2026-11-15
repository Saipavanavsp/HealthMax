"""Embedding providers behind the LangChain ``Embeddings`` interface, with dimension validation.

* ``fastembed`` (default) - Hugging Face sentence-embedding models via ONNX Runtime on CPU; the default
  ``BAAI/bge-small-en-v1.5`` (384 dims, ~130 MB) is baked into the API image, nothing is downloaded at runtime.
* ``sentence_transformers`` - the same family of models through Sentence Transformers (PyTorch). Uses CUDA when a
  GPU is visible (``EMBEDDING_DEVICE=auto``), otherwise the CPU. Optional install (requirements-gpu.txt).
* ``ollama`` - a local Ollama embedding model such as ``nomic-embed-text`` (768 dims), with the task prefixes
  that model expects. Nothing leaves the machine.
* ``hash`` - deterministic hashed bag-of-words vectors; lexical only, for tests and offline CI.

Every vector is checked against ``EMBEDDING_DIM`` and for non-finite values before it is stored or compared.
The model identity (``model_id``) is recorded with every stored vector; retrieval only compares vectors of the
active model, so documents indexed with a different model are reported for reindexing, never mixed.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
import threading
from functools import lru_cache
from typing import Any

import numpy as np
from langchain_core.embeddings import Embeddings

from app.core.config import get_settings

_TOKEN = re.compile(r"[a-z0-9]+")


class EmbeddingError(RuntimeError):
    """The embedding model failed or returned unusable vectors."""


class HashEmbeddings(Embeddings):
    """Feature-hashing embeddings (unigrams + bigrams). Not semantic - for tests only."""

    def __init__(self, dim: int):
        self.dim = dim
        self.model_id = f"hash-{dim}"

    def _vec(self, text: str) -> list[float]:
        toks = _TOKEN.findall(text.lower())
        feats = toks + [f"{a}_{b}" for a, b in itertools.pairwise(toks)]
        v = np.zeros(self.dim, dtype=np.float32)
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = float(np.linalg.norm(v))
        return (v / n).tolist() if n else v.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FastEmbedEmbeddings(Embeddings):
    def __init__(self, model_name: str, cache_dir: str | None, batch_size: int):
        from fastembed import TextEmbedding

        self.model_id = model_name
        self.batch_size = batch_size
        self._model: Any = TextEmbedding(model_name=model_name, cache_dir=cache_dir)
        self._lock = threading.Lock()  # ONNX session is thread-safe, tokenizer batching is not guaranteed

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            return [v.tolist() for v in self._model.passage_embed(texts, batch_size=self.batch_size)]

    def embed_query(self, text: str) -> list[float]:
        with self._lock:
            return next(iter(self._model.query_embed(text))).tolist()


class SentenceTransformerEmbeddings(Embeddings):
    def __init__(self, model_name: str, device: str, batch_size: int, cache_dir: str | None):
        import torch
        from sentence_transformers import SentenceTransformer

        dev = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        if dev == "cuda" and not torch.cuda.is_available():
            raise EmbeddingError("EMBEDDING_DEVICE=cuda but no CUDA device is available.")
        self.device = dev
        self.model_id = model_name
        self.batch_size = batch_size
        self._model = SentenceTransformer(model_name, device=dev, cache_folder=cache_dir)
        # No query instruction: bge v1.5 works without it, and fastembed (the default provider) does not add it, so
        # vectors stay interchangeable between providers for the same model (verified: app/ml/check_embeddings.py).
        self._query_prefix = ""

    def _encode(self, texts: list[str]) -> list[list[float]]:
        out = self._model.encode(
            texts, batch_size=self.batch_size, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        )
        return [v.tolist() for v in out]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._query_prefix + text])[0]


class OllamaEmbeddingModel(Embeddings):
    def __init__(self, model_name: str, base_url: str, batch_size: int):
        from langchain_ollama import OllamaEmbeddings

        self.model_id = model_name
        self.batch_size = batch_size
        self._client = OllamaEmbeddings(model=model_name, base_url=base_url)
        nomic = model_name.lower().startswith("nomic-embed")
        self._doc_prefix = "search_document: " if nomic else ""
        self._query_prefix = "search_query: " if nomic else ""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out += self._client.embed_documents([self._doc_prefix + t for t in texts[i : i + self.batch_size]])
        return out

    def embed_query(self, text: str) -> list[float]:
        return self._client.embed_query(self._query_prefix + text)


class ValidatedEmbeddings(Embeddings):
    """Batches requests and checks every vector's dimension and values before it is used."""

    def __init__(self, inner: Embeddings, dim: int, batch_size: int):
        self.inner, self.dim, self.batch_size = inner, dim, batch_size
        self.model_id: str = getattr(inner, "model_id", type(inner).__name__)
        self.device: str = getattr(inner, "device", "cpu")

    def _check(self, vectors: list[list[float]], expected: int) -> list[list[float]]:
        if len(vectors) != expected:
            raise EmbeddingError(f"The embedding model returned {len(vectors)} vectors for {expected} texts.")
        for v in vectors:
            if len(v) != self.dim:
                raise EmbeddingError(
                    f"The embedding model '{self.model_id}' returned {len(v)}-dimensional vectors but EMBEDDING_DIM is "
                    f"{self.dim}. Set EMBEDDING_DIM to match the model and reindex."
                )
            if not all(math.isfinite(x) for x in v):
                raise EmbeddingError("The embedding model returned non-finite values.")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            out += self._check(self.inner.embed_documents(batch), len(batch))
        return out

    def embed_query(self, text: str) -> list[float]:
        return self._check([self.inner.embed_query(text)], 1)[0]


def _build(provider: str, model: str, dim: int) -> ValidatedEmbeddings:
    s = get_settings()
    inner: Embeddings
    if provider == "hash":
        inner = HashEmbeddings(dim)
    elif provider == "sentence_transformers":
        inner = SentenceTransformerEmbeddings(model, s.embedding_device, s.embedding_batch_size, s.embedding_cache_dir)
    elif provider == "ollama":
        inner = OllamaEmbeddingModel(
            model, s.embedding_base_url or s.llm_base_url or "http://localhost:11434", s.embedding_batch_size
        )
    else:
        inner = FastEmbedEmbeddings(model, s.embedding_cache_dir, s.embedding_batch_size)
    return ValidatedEmbeddings(inner, dim, s.embedding_batch_size)


@lru_cache(maxsize=4)
def _cached(provider: str, model: str, dim: int) -> ValidatedEmbeddings:
    return _build(provider, model, dim)


def get_embeddings() -> ValidatedEmbeddings:
    s = get_settings()
    return _cached(s.embedding_provider, s.embedding_model, s.embedding_dim)


def active_model_id() -> str:
    s = get_settings()
    return f"hash-{s.embedding_dim}" if s.embedding_provider == "hash" else s.embedding_model


def model_name(emb: Embeddings) -> str:
    return str(getattr(emb, "model_id", getattr(emb, "model_name", type(emb).__name__)))


def reset() -> None:
    _cached.cache_clear()
