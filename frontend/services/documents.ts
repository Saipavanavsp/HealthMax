import { api, API_BASE, ApiError, getAccessToken, refreshSession } from "@/lib/api-client";
import type { Page } from "@/types/api";
import type {
  DocumentCategory,
  DocumentPage,
  DocumentRecord,
  DocumentStatus,
  RagAnswer,
  RagHistoryItem,
  RagOptions,
  RagTask,
  SearchResponse,
  SourceDetail,
  Visibility,
} from "@/types/documents";
import type { LabReview, LabReviewConfirm, LabTest } from "@/types/lab";

export interface UploadInput {
  file: File;
  title: string;
  category: DocumentCategory;
  visibility: Visibility;
  sourceNote?: string;
  patientId?: string | null;
}

function sendUpload(input: UploadInput, onProgress?: (fraction: number) => void): Promise<{ status: number; body: unknown }> {
  // XMLHttpRequest (not fetch) because only XHR reports upload progress.
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.set("file", input.file);
    form.set("title", input.title);
    form.set("category", input.category);
    form.set("visibility", input.visibility);
    if (input.sourceNote) form.set("source_note", input.sourceNote);
    if (input.patientId) form.set("patient_id", input.patientId);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/documents/upload`);
    xhr.setRequestHeader("Authorization", `Bearer ${getAccessToken() ?? ""}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => {
      let body: unknown = null;
      try { body = JSON.parse(xhr.responseText); } catch { body = null; }
      resolve({ status: xhr.status, body });
    };
    xhr.onerror = () => reject(new ApiError(0, "network_error", "The upload was interrupted. Check your connection."));
    xhr.send(form);
  });
}

async function upload(input: UploadInput, onProgress?: (fraction: number) => void, retried = false): Promise<DocumentRecord> {
  const res = await sendUpload(input, onProgress);
  if (res.status === 401 && !retried && (await refreshSession())) return upload(input, onProgress, true);
  const body = res.body as { error?: { code?: string; message?: string } } | null;
  if (res.status < 200 || res.status >= 300) {
    throw new ApiError(res.status, body?.error?.code ?? "http_error", body?.error?.message ?? "Upload failed.");
  }
  return res.body as DocumentRecord;
}

async function authorisedBlob(path: string): Promise<Blob> {
  const go = () => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` } });
  let res = await go();
  if (res.status === 401 && (await refreshSession())) res = await go();
  if (!res.ok) throw new ApiError(res.status, "http_error", "The page could not be loaded.");
  return res.blob();
}

async function download(id: string): Promise<void> {
  const link = await api.get<{ url: string; expires_in_seconds: number | null }>(`/documents/${id}/download`);
  if (link.expires_in_seconds !== null) {
    // Short-lived signed URL from object storage; access was checked by the API when it was issued.
    window.location.assign(link.url);
    return;
  }
  const blob = await authorisedBlob(`/documents/${id}/file`);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "document.pdf";
  a.click();
  URL.revokeObjectURL(url);
}

export interface AskInput {
  question: string;
  scope: "all" | "library" | "patient";
  patient_id?: string | null;
  document_ids?: string[];
  task?: RagTask;
  conversation_id?: string | null;
  model?: string | null;
}

export const documentService = {
  upload,
  download,
  list: (params: { scope?: "all" | "library" | "patient"; patientId?: string | null; page?: number; status?: DocumentStatus | ""; q?: string }) =>
    api.get<Page<DocumentRecord>>("/documents", {
      query: { scope: params.scope ?? "all", patient_id: params.patientId, page: params.page ?? 1, page_size: 50, status: params.status || undefined, q: params.q || undefined },
    }),
  get: (id: string) => api.get<DocumentRecord>(`/documents/${id}`),
  remove: (id: string) => api.delete<DocumentRecord>(`/documents/${id}`),
  reindex: (id: string) => api.post<DocumentRecord>(`/documents/${id}/reindex`),
  page: (id: string, n: number, highlight?: string | null) =>
    api.get<DocumentPage>(`/documents/${id}/pages/${n}`, { query: { highlight: highlight || undefined } }),
  pageImage: (id: string, n: number) => authorisedBlob(`/documents/${id}/pages/${n}/image?scale=1.6`),
  ask: (body: AskInput) =>
    api.post<RagAnswer>("/rag/query", { ...body, conversation_id: body.conversation_id || undefined, model: body.model || undefined }),
  search: (body: { query: string; scope?: "all" | "library" | "patient"; patient_id?: string | null; mode?: "semantic" | "keyword" | "hybrid"; k?: number }) =>
    api.post<SearchResponse>("/rag/search", { ...body, patient_id: body.patient_id || undefined }),
  source: (id: string) => api.get<SourceDetail>(`/rag/sources/${id}`),
  options: () => api.get<RagOptions>("/rag/options"),
  history: (conversationId?: string | null) =>
    api.get<Page<RagHistoryItem>>("/rag/history", { query: { page_size: conversationId ? 50 : 20, conversation_id: conversationId || undefined } }),
  answer: (id: string) => api.get<RagAnswer>(`/rag/history/${id}`),
  labReview: (id: string) => api.get<LabReview>(`/documents/${id}/lab-review`),
  confirmLabReview: (id: string, body: LabReviewConfirm) => api.put<LabReview>(`/documents/${id}/lab-review`, body),
  extractLabReview: (id: string) => api.post<LabReview>(`/documents/${id}/lab-review/extract`),
  labTests: () => api.get<LabTest[]>("/documents/lab-review/tests"),
};

export const ACTIVE: DocumentStatus[] = ["pending", "processing", "deleting"];
