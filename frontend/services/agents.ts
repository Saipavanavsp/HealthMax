import { api, apiRequest } from "@/lib/api-client";
import type { Page } from "@/types/api";
import type {
  AgentMetrics, AgentOptions, AgentRun, AgentRunOps, AgentRunStatus, AgentRunStatusRead, AgentRunSummary, AgentTask,
  AgentTrace, AvailableAgents, ConversationSummary, PendingApproval, Report, ReportExport, ReportSummary,
} from "@/types/agents";

export interface StartRun {
  request?: string | null;
  task?: AgentTask;
  patient_id?: string | null;
  conversation_id?: string | null;
  idempotency_key?: string;
  options?: AgentOptions;
}

/** A fresh key per user action: a double-click or a network retry returns the same workflow instead of a second. */
export const newIdempotencyKey = () =>
  `ui-${typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;

export const agentService = {
  start: (body: StartRun) =>
    api.post<AgentRun>("/agents/run", {
      ...body,
      patient_id: body.patient_id ?? undefined,
      conversation_id: body.conversation_id ?? undefined,
      idempotency_key: body.idempotency_key ?? newIdempotencyKey(),
    }),
  runs: (opts: { patientId?: string | null; status?: AgentRunStatus | null; conversationId?: string | null; page?: number; pageSize?: number } = {}) =>
    api.get<Page<AgentRunSummary>>("/agents/runs", {
      query: { page: opts.page ?? 1, page_size: opts.pageSize ?? 20, patient_id: opts.patientId, status: opts.status, conversation_id: opts.conversationId },
    }),
  run: (id: string) => api.get<AgentRun>(`/agents/runs/${id}`),
  status: (id: string) => api.get<AgentRunStatusRead>(`/agents/runs/${id}/status`),
  trace: (id: string) => api.get<AgentTrace>(`/agents/runs/${id}/trace`),
  approve: (id: string, dataHash: string, note?: string) =>
    api.post<AgentRun>(`/agents/runs/${id}/approve`, { data_hash: dataHash, note: note || undefined }),
  reject: (id: string, note?: string) => api.post<AgentRun>(`/agents/runs/${id}/reject`, { note: note || undefined }),
  cancel: (id: string) => api.post<AgentRun>(`/agents/runs/${id}/cancel`, {}),
  resume: (id: string) => api.post<AgentRun>(`/agents/runs/${id}/resume`, {}),
  pendingApprovals: () => api.get<PendingApproval[]>("/agents/approvals/pending"),
  available: () => api.get<AvailableAgents>("/agents/available"),
  myMetrics: (days = 30) => api.get<AgentMetrics>("/agents/metrics", { query: { days } }),
  conversations: (page = 1) => api.get<Page<ConversationSummary>>("/agents/conversations", { query: { page, page_size: 20 } }),
  reports: (patientId?: string | null, page = 1) =>
    api.get<Page<ReportSummary>>("/agents/reports", { query: { page, page_size: 20, patient_id: patientId } }),
  report: (id: string) => api.get<Report>(`/agents/reports/${id}`),
  exportReport: (id: string, format: "markdown" | "json" = "markdown") =>
    api.get<ReportExport>(`/agents/reports/${id}/export`, { query: { format } }),
  revokeShare: (reportId: string, shareId: string) =>
    apiRequest<void>(`/agents/reports/${reportId}/shares/${shareId}`, { method: "DELETE" }),
  clearMemory: (patientId?: string | null) =>
    apiRequest<void>("/agents/memory", { method: "DELETE", query: patientId ? { patient_id: patientId } : {} }),

  metrics: (days = 7) => api.get<AgentMetrics>("/admin/agents/metrics", { query: { days } }),
  opsRuns: (page = 1) => api.get<Page<AgentRunOps>>("/admin/agents/runs", { query: { page, page_size: 10 } }),
  opsTrace: (id: string) => api.get<AgentTrace>(`/admin/agents/runs/${id}/trace`),
};
