import { api, API_BASE, ApiError, apiRequest, getAccessToken, refreshSession } from "@/lib/api-client";
import type { Page, UserBrief } from "@/types/api";
import type {
  ImportReport,
  Measurement,
  MeasurementInput,
  MeasurementSource,
  MetricInfo,
  MetricType,
  OverviewResponse,
  SimulateResult,
  Threshold,
  TrendResponse,
} from "@/types/health";

type PatientScope = { patientId?: string | null };
const q = (patientId?: string | null) => (patientId ? { patient_id: patientId } : {});

async function uploadCsv(file: File, source: "device" | "manual", patientId?: string | null, retried = false): Promise<ImportReport> {
  const form = new FormData();
  form.set("file", file);
  form.set("source", source);
  const qs = patientId ? `?patient_id=${encodeURIComponent(patientId)}` : "";
  const res = await fetch(`${API_BASE}/health/measurements/import${qs}`, {
    method: "POST",
    body: form,
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
  if (res.status === 401 && !retried && (await refreshSession())) return uploadCsv(file, source, patientId, true);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, body?.error?.code ?? "http_error", body?.error?.message ?? "Upload failed.");
  }
  return (await res.json()) as ImportReport;
}

export const healthService = {
  metrics: () => api.get<MetricInfo[]>("/health/metrics"),
  patients: () => api.get<UserBrief[]>("/patients"),
  overview: ({ patientId }: PatientScope) => api.get<OverviewResponse>("/health/overview", { query: q(patientId) }),
  trend: ({ patientId, metric, days }: PatientScope & { metric: MetricType; days: number }) =>
    api.get<TrendResponse>("/health/trends", { query: { ...q(patientId), metric_type: metric, days } }),
  measurements: ({
    patientId,
    metric,
    source,
    page = 1,
    pageSize = 20,
  }: PatientScope & { metric?: MetricType; source?: MeasurementSource; page?: number; pageSize?: number }) =>
    api.get<Page<Measurement>>("/health/measurements", {
      query: { ...q(patientId), metric_type: metric, source, page, page_size: pageSize },
    }),
  create: (data: MeasurementInput, patientId?: string | null) =>
    api.post<Measurement>("/health/measurements", data, { query: q(patientId) }),
  remove: (id: string) => api.delete<{ message: string }>(`/health/measurements/${id}`),
  importCsv: uploadCsv,
  imports: (patientId?: string | null) => api.get<ImportReport[]>("/health/imports", { query: q(patientId) }),
  async downloadTemplate(): Promise<void> {
    const res = await fetch(`${API_BASE}/health/measurements/import/template`, {
      headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
    });
    if (!res.ok) throw new ApiError(res.status, "download_failed", "The template could not be downloaded.");
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "healthmax-measurements-template.csv";
    a.click();
    URL.revokeObjectURL(url);
  },
  thresholds: (patientId?: string | null) => api.get<Threshold[]>("/health/thresholds", { query: q(patientId) }),
  setThreshold: (data: { metric_type: MetricType; low: number | null; high: number | null }, patientId?: string | null) =>
    apiRequest<Threshold>("/health/thresholds", { method: "PUT", body: data, query: q(patientId) }),
  resetThreshold: (metric: MetricType, patientId?: string | null) =>
    api.delete<Threshold>(`/health/thresholds/${metric}`, undefined, { query: q(patientId) }),
  simulate: (days: number) => api.post<SimulateResult>("/health/simulate", { days }),
  deleteSimulated: () => api.delete<{ message: string }>("/health/simulate"),
};
