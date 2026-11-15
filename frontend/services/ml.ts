import { api, apiRequest } from "@/lib/api-client";
import type { Page } from "@/types/api";
import type {
  ActivityPredictionRecord,
  ActivityPredictResponse,
  AnomalyRun,
  AnomalyRunSummary,
  DemoRecording,
  DemoRecordingInfo,
  Evaluations,
  FallEvent,
  FallEventStatus,
  FallPredictResponse,
  FallSettings,
  InputSource,
  ModelDetail,
  ModelId,
  ModelOverview,
} from "@/types/ml";

const q = (patientId?: string | null) => (patientId ? { patient_id: patientId } : {});

export interface SignalPayload {
  recorded_at: string;
  sample_rate_hz: number;
  acc_unit: "g" | "m/s2";
  acc: number[][];
  gyro?: number[][] | null;
  source: InputSource;
}

export const mlService = {
  models: () => api.get<ModelOverview[]>("/ml/models"),
  model: (id: ModelId, version?: string) =>
    api.get<ModelDetail>(`/ml/models/${id}`, { query: version ? { version } : {} }),
  evaluations: () => api.get<Evaluations>("/ml/evaluations"),

  activitySamples: () => api.get<DemoRecordingInfo[]>("/activity/samples"),
  activitySample: (id: string) => api.get<DemoRecording>(`/activity/samples/${encodeURIComponent(id)}`),
  predictActivity: (body: SignalPayload & { model?: string }, patientId?: string | null) =>
    api.post<ActivityPredictResponse>("/ml/activity/predict", body, { query: q(patientId) }),
  activityHistory: (patientId?: string | null, page = 1) =>
    api.get<Page<ActivityPredictionRecord>>("/activity/history", { query: { ...q(patientId), page, page_size: 10 } }),

  fallSamples: () => api.get<DemoRecordingInfo[]>("/fall-detection/samples"),
  fallSample: (id: string) => api.get<DemoRecording>(`/fall-detection/samples/${encodeURIComponent(id)}`),
  predictFall: (body: SignalPayload, patientId?: string | null) =>
    api.post<FallPredictResponse>("/ml/fall/predict", body, { query: q(patientId) }),
  fallEvents: (patientId?: string | null, status?: FallEventStatus) =>
    api.get<Page<FallEvent>>("/fall-detection/events", { query: { ...q(patientId), status, page_size: 20 } }),
  reviewFall: (id: string, status: "confirmed" | "false_alarm", note?: string) =>
    api.post<FallEvent>(`/fall-detection/events/${id}/review`, { status, note: note || undefined }),
  fallSettings: (patientId?: string | null) => api.get<FallSettings>("/fall-detection/settings", { query: q(patientId) }),
  updateFallSettings: (body: { enabled: boolean; sensitivity: number }, patientId?: string | null) =>
    apiRequest<FallSettings>("/fall-detection/settings", { method: "PUT", body, query: q(patientId) }),

  analyze: (body: { analysis_days: number; baseline_days: number }, patientId?: string | null) =>
    api.post<AnomalyRun>("/ml/anomaly/analyze", body, { query: q(patientId) }),
  anomalyHistory: (patientId?: string | null) =>
    api.get<Page<AnomalyRunSummary>>("/ml/anomaly/history", { query: { ...q(patientId), page_size: 10 } }),
  anomalyRun: (id: string) => api.get<AnomalyRun>(`/anomaly/runs/${id}`),
};

/** Parse a sensor CSV with a header row containing acc_x, acc_y, acc_z (and optionally gyro_x, gyro_y, gyro_z). */
export function parseSensorCsv(text: string): { acc: number[][]; gyro: number[][] | null } {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2) throw new Error("The file needs a header row and at least one data row.");
  const header = lines[0].split(",").map((h) => h.trim().toLowerCase());
  const col = (name: string) => header.indexOf(name);
  const accIdx = ["acc_x", "acc_y", "acc_z"].map(col);
  if (accIdx.some((i) => i < 0)) throw new Error("The header must include acc_x, acc_y and acc_z.");
  const gyroIdx = ["gyro_x", "gyro_y", "gyro_z"].map(col);
  const hasGyro = gyroIdx.every((i) => i >= 0);
  const acc: number[][] = [];
  const gyro: number[][] = [];
  lines.slice(1).forEach((line, n) => {
    if (!line.trim()) return;
    const cells = line.split(",");
    const read = (idx: number[]) =>
      idx.map((i) => {
        const v = Number(cells[i]);
        if (!Number.isFinite(v)) throw new Error(`Row ${n + 2} has a value that is not a number.`);
        return v;
      });
    acc.push(read(accIdx));
    if (hasGyro) gyro.push(read(gyroIdx));
  });
  return { acc, gyro: hasGyro ? gyro : null };
}
