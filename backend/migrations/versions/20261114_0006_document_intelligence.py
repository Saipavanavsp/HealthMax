"""document intelligence: lifecycle states, page provenance, chunk metadata, per-model embeddings, hybrid search

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-14

* documents: PENDING/PROCESSING/COMPLETED/FAILED/DELETING/DELETED (``ready`` becomes ``completed``), extraction
  status, job tracking, indexing timestamp, tombstones.
* document_pages: per-page extraction method (text layer / OCR), OCR confidence, headings and text.
* document_chunks: owner, section heading, page range, character count, content hash, extraction method,
  prompt-injection flag; full-text (GIN) index for keyword retrieval.
* chunk_embeddings: vectors move here, keyed by (chunk, model) with their dimension, so embeddings of
  different models are never compared; a partial HNSW index per model.
* rag_queries: conversation id, task, retrieval log.
"""

from collections.abc import Sequence
import hashlib

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONT = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
NEW_STATUSES = ("pending", "processing", "completed", "failed", "deleting", "deleted")
OLD_STATUSES = ("processing", "ready", "failed")
EXTRACTION = ("pending", "text", "ocr", "mixed", "failed")
DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"


def hnsw_index_name(model: str) -> str:
    return "ix_chunk_embeddings_hnsw_" + hashlib.sha256(model.encode()).hexdigest()[:10]


def _check(values: Sequence[str], column: str) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"

    # ---- documents
    op.drop_constraint(op.f("ck_documents_document_status"), "documents", type_="check")
    op.execute("UPDATE documents SET status = 'completed' WHERE status = 'ready'")
    op.create_check_constraint(op.f("ck_documents_document_status"), "documents", _check(NEW_STATUSES, "status"))
    with op.batch_alter_table("documents") as b:
        b.alter_column("storage_key", existing_type=sa.String(300), nullable=True)
        b.alter_column("embedding_model", existing_type=sa.String(100), type_=sa.String(120))
        b.add_column(sa.Column("extraction_status", sa.String(32), nullable=False, server_default="pending"))
        b.add_column(sa.Column("error_code", sa.String(64)))
        b.add_column(sa.Column("ocr_page_count", sa.Integer()))
        b.add_column(sa.Column("flagged_chunk_count", sa.Integer()))
        b.add_column(sa.Column("embedding_dim", sa.Integer()))
        b.add_column(sa.Column("pdf_metadata", JSONT))
        b.add_column(sa.Column("processing_stage", sa.String(32)))
        b.add_column(sa.Column("pages_processed", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("processing_started_at", sa.DateTime(timezone=True)))
        b.add_column(sa.Column("indexed_at", sa.DateTime(timezone=True)))
        b.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(op.f("ck_documents_extraction_status"), "documents", _check(EXTRACTION, "extraction_status"))
    op.execute(
        "UPDATE documents SET extraction_status = CASE status WHEN 'completed' THEN 'text' "
        "WHEN 'failed' THEN 'failed' ELSE 'pending' END, indexed_at = processed_at, "
        "processing_stage = CASE status WHEN 'completed' THEN 'done' ELSE NULL END"
    )
    op.execute(f"UPDATE documents SET embedding_dim = 384 WHERE embedding_model = '{DEFAULT_MODEL}'")

    # ---- document_pages
    op.create_table(
        "document_pages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("ocr_confidence", sa.Float()),
        sa.Column("has_images", sa.Boolean(), nullable=False),
        sa.Column("headings", JSONT, nullable=False),
        sa.Column("table_count", sa.Integer(), nullable=False),
        sa.Column("width", sa.Float()),
        sa.Column("height", sa.Float()),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_document_pages_document_id_documents"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_pages")),
        sa.UniqueConstraint("document_id", "page_number", name="uq_document_pages_doc_page"),
    )
    op.create_index(op.f("ix_document_pages_document_id"), "document_pages", ["document_id"])

    # ---- document_chunks: richer metadata
    with op.batch_alter_table("document_chunks") as b:
        b.add_column(sa.Column("owner_id", sa.Uuid()))
        b.add_column(sa.Column("page_end", sa.Integer()))
        b.add_column(sa.Column("section_heading", sa.String(300)))
        b.add_column(sa.Column("char_count", sa.Integer()))
        b.add_column(sa.Column("content_hash", sa.String(64)))
        b.add_column(sa.Column("extraction_method", sa.String(16), nullable=False, server_default="text"))
        b.add_column(sa.Column("injection_suspected", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(
        "UPDATE document_chunks SET page_end = page, char_count = length(text), owner_id = ("
        "SELECT CASE d.visibility WHEN 'private' THEN d.patient_id ELSE d.uploaded_by_id END "
        "FROM documents d WHERE d.id = document_chunks.document_id)"
    )
    if pg:
        op.execute("UPDATE document_chunks SET content_hash = encode(sha256(convert_to(text, 'UTF8')), 'hex')")
    else:
        rows = bind.execute(sa.text("SELECT id, text FROM document_chunks")).all()
        for cid, txt in rows:
            bind.execute(sa.text("UPDATE document_chunks SET content_hash = :h WHERE id = :i"),
                         {"h": hashlib.sha256(txt.encode()).hexdigest(), "i": cid})
    with op.batch_alter_table("document_chunks") as b:
        b.alter_column("page_end", existing_type=sa.Integer(), nullable=False)
        b.alter_column("char_count", existing_type=sa.Integer(), nullable=False)
        b.alter_column("content_hash", existing_type=sa.String(64), nullable=False)
    op.create_index(op.f("ix_document_chunks_owner_id"), "document_chunks", ["owner_id"])

    # ---- chunk_embeddings (per model), then drop the old fixed-dimension column
    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("dim", sa.Integer(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector() if pg else sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], name=op.f("fk_chunk_embeddings_chunk_id_document_chunks"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_chunk_embeddings_document_id_documents"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id", "model", name=op.f("pk_chunk_embeddings")),
    )
    op.create_index(op.f("ix_chunk_embeddings_document_id"), "chunk_embeddings", ["document_id"])
    if pg:
        op.execute(
            "INSERT INTO chunk_embeddings (chunk_id, model, document_id, dim, embedding, created_at) "
            f"SELECT c.id, coalesce(d.embedding_model, '{DEFAULT_MODEL}'), c.document_id, vector_dims(c.embedding), "
            "c.embedding::vector, now() FROM document_chunks c JOIN documents d ON d.id = c.document_id"
        )
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw")
        op.execute(
            f"CREATE INDEX IF NOT EXISTS {hnsw_index_name(DEFAULT_MODEL)} ON chunk_embeddings "
            f"USING hnsw ((embedding::vector(384)) vector_cosine_ops) WHERE model = '{DEFAULT_MODEL}'"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_fts ON document_chunks "
            "USING gin (to_tsvector('english'::regconfig, text))"
        )
    with op.batch_alter_table("document_chunks") as b:
        b.drop_column("embedding")

    # ---- rag_queries
    with op.batch_alter_table("rag_queries") as b:
        b.add_column(sa.Column("conversation_id", sa.Uuid()))
        b.add_column(sa.Column("task", sa.String(16), nullable=False, server_default="answer"))
        b.add_column(sa.Column("retrieval", JSONT))
    op.create_index(op.f("ix_rag_queries_conversation_id"), "rag_queries", ["conversation_id"])


def downgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    op.drop_index(op.f("ix_rag_queries_conversation_id"), table_name="rag_queries")
    with op.batch_alter_table("rag_queries") as b:
        b.drop_column("retrieval")
        b.drop_column("task")
        b.drop_column("conversation_id")

    with op.batch_alter_table("document_chunks") as b:
        b.add_column(sa.Column("embedding", pgvector.sqlalchemy.Vector(384) if pg else sa.JSON(), nullable=True))
    if pg:
        op.execute(
            "UPDATE document_chunks c SET embedding = e.embedding::vector(384) FROM chunk_embeddings e "
            f"WHERE e.chunk_id = c.id AND e.model = '{DEFAULT_MODEL}' AND e.dim = 384"
        )
        op.execute("DELETE FROM document_chunks WHERE embedding IS NULL")  # only the default model can go back
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_fts")
        op.execute(
            "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops)"
        )
    with op.batch_alter_table("document_chunks") as b:
        b.alter_column("embedding", nullable=False)
    op.drop_index(op.f("ix_chunk_embeddings_document_id"), table_name="chunk_embeddings")
    op.drop_table("chunk_embeddings")  # also drops the per-model partial HNSW indexes

    op.drop_index(op.f("ix_document_chunks_owner_id"), table_name="document_chunks")
    with op.batch_alter_table("document_chunks") as b:
        for col in ("injection_suspected", "extraction_method", "content_hash", "char_count", "section_heading",
                    "page_end", "owner_id"):
            b.drop_column(col)

    op.drop_index(op.f("ix_document_pages_document_id"), table_name="document_pages")
    op.drop_table("document_pages")

    op.drop_constraint(op.f("ck_documents_extraction_status"), "documents", type_="check")
    op.drop_constraint(op.f("ck_documents_document_status"), "documents", type_="check")
    op.execute("DELETE FROM documents WHERE status IN ('deleting', 'deleted')")
    op.execute("UPDATE documents SET status = 'ready' WHERE status = 'completed'")
    op.execute("UPDATE documents SET status = 'processing' WHERE status = 'pending'")
    op.create_check_constraint(op.f("ck_documents_document_status"), "documents", _check(OLD_STATUSES, "status"))
    with op.batch_alter_table("documents") as b:
        for col in ("deleted_at", "indexed_at", "processing_started_at", "attempts", "pages_processed",
                    "processing_stage", "pdf_metadata", "embedding_dim", "flagged_chunk_count", "ocr_page_count",
                    "error_code", "extraction_status"):
            b.drop_column(col)
        b.alter_column("embedding_model", existing_type=sa.String(120), type_=sa.String(100))
        b.alter_column("storage_key", existing_type=sa.String(300), nullable=False)
