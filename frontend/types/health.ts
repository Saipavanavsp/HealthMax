// Mirrors backend/app/schemas/health.py

export type MetricType =
  | "heart_rate"
  | "spo2"
  | "systolic_bp"
  | "diastolic_bp"
  | "respiratory_rate"
  | "body_temperature"
  | "blood_glucose"
  | "weight"
  | "steps"
  | "active_minutes"
  | "sleep_duration";

export type MeasurementSource = "device" | "manual" | "simulated" | "model_estimate";

export interface MetricInfo {
  type: MetricType;
  label: string;
  unit: string;
  category: "vital_sign" | "body" | "activity" | "sleep";
  aggregation: "mean" | "sum";
  plausible_min: number;
  plausible_max: number;
  default_low: number | null;
  default_high: number | null;
  decimals: number;
  accepted_units: string[];
}

export interface Measurement {
  id: string;
  patient_id: string;
  metric_type: MetricType;
  value: number;
  unit: string;
  measured_at: string;
  source: MeasurementSource;
  source_label: string;
  device_id: string | null;
  notes: string | null;
  recorded_by_id: string | null;
  import_id: string | null;
  created_at: string;
}

export interface LatestReading {
  value: number;
  measured_at: string;
  source: MeasurementSource;
  source_label: string;
}

export interface Threshold {
  metric_type: MetricType;
  low: number | null;
  high: number | null;
  is_default: boolean;
}

export interface DailyPoint {
  date: string;
  count: number;
  value: number | null;
  min: number | null;
  max: number | null;
}

export interface TrendResponse {
  patient_id: string;
  metric: MetricInfo;
  timezone: string;
  period_start: string;
  period_end: string;
  daily: DailyPoint[];
  summary: {
    count: number;
    days_with_data: number;
    mean: number | null;
    min: number | null;
    max: number | null;
    stdev: number | null;
  };
  previous_period_mean: number | null;
  change_percent: number | null;
  latest: LatestReading | null;
  thresholds: Threshold;
  readings_below_low: number;
  readings_above_high: number;
  source_counts: Partial<Record<MeasurementSource, number>>;
  includes_simulated: boolean;
  notice: string;
  generated_at: string;
}

export interface OverviewItem {
  metric: MetricInfo;
  latest: LatestReading | null;
  seven_day_mean: number | null;
  sparkline: (number | null)[];
  out_of_range_latest: boolean;
}

export interface OverviewResponse {
  patient_id: string;
  timezone: string;
  items: OverviewItem[];
  includes_simulated: boolean;
  generated_at: string;
}

export interface ImportReport {
  id: string;
  patient_id: string;
  filename: string;
  source: MeasurementSource;
  rows_total: number;
  rows_imported: number;
  rows_duplicate: number;
  rows_rejected: number;
  errors: { row: number; error: string }[] | null;
  created_at: string;
}

export interface SimulateResult {
  created: number;
  replaced: number;
  period_start: string;
  period_end: string;
  injected_episode_start: string | null;
  injected_episode_end: string | null;
  notice: string;
}

export interface MeasurementInput {
  metric_type: MetricType;
  value: number;
  unit?: string;
  measured_at: string;
  source?: "manual" | "device";
  notes?: string;
}
