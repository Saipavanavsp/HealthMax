// Mirrors backend/app/schemas/documents.py

export type DocumentCategory = "research_paper" | "guideline" | "public_health" | "medical_report" | "educational";
export type Visibility = "private" | "library";
export type DocumentStatus = "pending" | "processing" | "completed" | "failed" | "deleting" | "deleted";
export type ExtractionStatus = "pending" | "text" | "ocr" | "mixed" | "failed";

export interface DocumentRecord {
  id: string;
  title: string;
  filename: string;
  category: DocumentCategory;
  visibility: Visibility;
  patient_id: string | null;
  owner_id: string | null;
  uploaded_by_id: string | null;
  source_note: string | null;
  size_bytes: number;
  sha256: string;
  status: DocumentStatus;
  extraction_status: ExtractionStatus;
  processing_stage: string | null;
  pages_processed: number;
  attempts: number;
  error: string | null;
  error_code: string | null;
  page_count: number | null;
  ocr_page_count: number | null;
  chunk_count: number | null;
  table_count: number | null;
  flagged_chunk_count: number | null;
  embedding_model: string | null;
  embedding_dim: number | null;
  needs_reindex: boolean;
  created_at: string;
  processed_at: string | null;
  indexed_at: string | null;
}

export interface PassageOnPage {
  id: string;
  kind: "text" | "table";
  section_heading: string | null;
  start: number | null;
  end: number | null;
  extraction_method: "text" | "ocr";
  injection_suspected: boolean;
  text: string;
}

export interface DocumentPage {
  document_id: string;
  document_title: string;
  page_number: number;
  page_count: number | null;
  method: "text" | "ocr" | "empty" | "ocr_unavailable";
  ocr_confidence: number | null;
  has_images: boolean;
  headings: string[];
  table_count: number;
  width: number | null;
  height: number | null;
  text: string;
  passages: PassageOnPage[];
  highlight_boxes: { x0: number; top: number; x1: number; bottom: number }[];
}

export interface Relevance {
  method: string;
  rank: number;
  semantic_score: number | null;
  semantic_rank: number | null;
  keyword_score: number | null;
  keyword_rank: number | null;
  rrf_score: number | null;
  rerank_score: number | null;
}

export interface RagSource {
  id: string;
  source_id: string;
  document_id: string;
  document_title: string;
  category: DocumentCategory;
  visibility: Visibility;
  source_note: string | null;
  page: number;
  page_verified: boolean;
  section_heading: string | null;
  kind: "text" | "table";
  extraction_method: "text" | "ocr";
  ocr_confidence: number | null;
  injection_suspected: boolean;
  similarity: number;
  relevance: Relevance;
  quote: string;
  text: string;
  viewer_url: string;
}

export type RagTask = "answer" | "summary" | "compare";

export interface RagAnswer {
  id: string;
  question: string;
  task: RagTask;
  conversation_id: string | null;
  mode: "generated" | "extractive" | "insufficient_evidence";
  message: string | null;
  coverage: "yes" | "partly" | null;
  facts: { text: string; citations: string[] }[];
  explanation: string | null;
  explanation_note: string | null;
  sources: RagSource[];
  unsupported_removed: { text: string; reason: string }[];
  urgent_notice: string | null;
  model: { provider: string; name: string; external: boolean } | null;
  embedding_model: string;
  retrieval_method: string | null;
  stale_documents: number;
  score_note: string;
  usage: Record<string, number> | null;
  latency_ms: number;
  notice: string;
  created_at: string;
}

export interface RagHistoryItem {
  id: string;
  question: string;
  task: RagTask;
  conversation_id: string | null;
  mode: string;
  model: string | null;
  created_at: string;
}

export interface SearchResult {
  source_id: string;
  document_id: string;
  document_title: string;
  category: DocumentCategory;
  page: number;
  section_heading: string | null;
  kind: "text" | "table";
  extraction_method: "text" | "ocr";
  snippet: string;
  relevant: boolean;
  relevance: Relevance;
  viewer_url: string;
}

export interface SearchResponse {
  query: string;
  method: string;
  embedding_model: string;
  results: SearchResult[];
  stale_documents: number;
  score_note: string;
  notice: string | null;
}

export interface SourceDetail {
  source_id: string;
  document_id: string;
  document_title: string;
  category: DocumentCategory;
  page: number;
  page_count: number | null;
  page_verified: boolean;
  section_heading: string | null;
  kind: "text" | "table";
  extraction_method: "text" | "ocr";
  ocr_confidence: number | null;
  injection_suspected: boolean;
  text: string;
  page_text: string;
  start: number | null;
  end: number | null;
  viewer_url: string;
}

export interface RagOptions {
  answer_models: string[];
  default_model: string | null;
  provider: string | null;
  external: boolean;
  retrieval_mode: "semantic" | "keyword" | "hybrid";
  rerank: boolean;
  embedding_model: string;
  max_upload_mb: number;
  ocr_enabled: boolean;
}

export const CATEGORY_LABEL: Record<DocumentCategory, string> = {
  research_paper: "Research paper",
  guideline: "Clinical guideline",
  public_health: "Public health document",
  medical_report: "Medical report",
  educational: "Educational material",
};

export const STAGE_LABEL: Record<string, string> = {
  queued: "Queued",
  extracting: "Reading text",
  ocr: "Reading scanned pages (OCR)",
  chunking: "Splitting into passages",
  embedding: "Indexing for search",
  indexing: "Saving the index",
  deleting: "Deleting",
};
