// Mirrors backend/app/schemas/ml.py

export type InputSource = "device" | "simulated" | "public_dataset";
export type Activity = "walking" | "walking_upstairs" | "walking_downstairs" | "sitting" | "standing" | "lying";

export interface ModelInfo {
  name: string;
  version: string | null;
  variant: string | null;
  trained_on: string | null;
  synthetic_training_data: boolean;
  test_metrics: Record<string, number | null> | null;
}

export interface WindowPrediction {
  index: number;
  start_s: number;
  end_s: number;
  start_time: string;
  end_time: string;
  label: Activity;
  confidence: number;
  probabilities: Record<Activity, number>;
}

export interface ActivitySummary {
  dominant_activity: Activity | null;
  seconds_by_activity: Partial<Record<Activity, number>>;
  share_by_activity: Partial<Record<Activity, number>>;
  mean_confidence: number | null;
  low_confidence_windows: number;
}

export interface ActivityPredictResponse {
  prediction_id: string | null;
  model: ModelInfo;
  source: InputSource;
  duration_s: number;
  windows: WindowPrediction[];
  summary: ActivitySummary;
  notice: string;
}

export interface ActivityPredictionRecord {
  id: string;
  patient_id: string;
  recorded_at: string;
  duration_s: number;
  source: InputSource;
  model_version: string;
  model_variant: string;
  dominant_activity: Activity | null;
  summary: ActivitySummary;
  created_at: string;
}

export interface DemoRecordingInfo {
  id: string;
  title: string;
  description: string | null;
  source: string;
  synthetic: boolean;
  sample_rate_hz: number;
  duration_s: number;
  expected_fall_like: boolean | null;
  segments: { start_s: number; end_s: number; label: Activity }[] | null;
}

export interface DemoRecording extends DemoRecordingInfo {
  acc_unit: "g" | "m/s2";
  acc: [number, number, number][];
  gyro: [number, number, number][] | null;
}

export interface FallCriterion {
  name: "impact" | "free_fall" | "stillness" | "posture";
  description: string;
  value: number;
  threshold: number;
  met: boolean;
  weight: number;
  strength: number;
}

export interface FallCandidate {
  peak_time_s: number;
  occurred_at: string;
  fall_like: boolean;
  confidence: number;
  rule_score: number;
  rule_fall_like: boolean;
  model_probability: number | null;
  criteria: FallCriterion[];
  phases: Record<string, number | null>;
  event_id: string | null;
  verification_status: "pending_review" | "not_recorded";
}

export interface FallPredictResponse {
  model: ModelInfo;
  method: "rules" | "rules+classifier";
  sensitivity: number;
  detection_enabled: boolean;
  candidates: FallCandidate[];
  events_created: number;
  notice: string;
}

export type FallEventStatus = "pending_review" | "confirmed" | "false_alarm";

export interface FallEvent {
  id: string;
  patient_id: string;
  occurred_at: string;
  detected_at: string;
  confidence: number;
  rule_score: number;
  model_probability: number | null;
  model_version: string | null;
  sensitivity: number;
  source: InputSource;
  explanation: { criteria: FallCriterion[]; phases: Record<string, number | null>; method: string; synthetic_training_data: boolean };
  status: FallEventStatus;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface FallSettings {
  enabled: boolean;
  sensitivity: number;
  is_default: boolean;
}

export interface Deviation {
  feature: string;
  label: string;
  unit: string;
  value: number;
  baseline_median: number;
  baseline_low: number;
  baseline_high: number;
  z: number;
  direction: "higher" | "lower";
  text: string;
}

export interface AnomalyDay {
  date: string;
  flagged: boolean;
  methods_flagged: string[];
  robust_z_max: number | null;
  if_score: number | null;
  ae_error: number | null;
  confidence: "low" | "medium" | "high";
  severity: "none" | "mild" | "moderate" | "marked";
  deviations: Deviation[];
  missing_features: string[];
}

export interface AnomalyRun {
  id: string;
  patient_id: string;
  created_at: string;
  analysis_start: string | null;
  analysis_end: string | null;
  baseline_start: string | null;
  baseline_end: string | null;
  baseline_days: number;
  flagged_days: number;
  includes_simulated: boolean;
  ml_consent: boolean;
  methods_run: string[];
  methods_skipped: Record<string, string>;
  features_used: string[];
  features_skipped: Record<string, string>;
  thresholds: Record<string, number>;
  days: AnomalyDay[];
  notice: string;
}

export interface AnomalyRunSummary {
  id: string;
  patient_id: string;
  created_at: string;
  analysis_start: string | null;
  analysis_end: string | null;
  flagged_days: number;
  includes_simulated: boolean;
}

export type ModelId = "har" | "fall" | "anomaly";

export interface ModelOverview {
  name: ModelId;
  available: boolean;
  reason?: string;
  metadata?: Record<string, unknown> & { version: string; limitations?: string[] };
}

export interface ClassMetrics {
  precision: number;
  recall: number;
  f1: number;
  support: number;
}

/** Multi-class test metrics (HAR) or binary window metrics (fall), as written by the training pipeline. */
export interface TestMetrics {
  n: number;
  accuracy: number;
  macro_precision?: number;
  macro_recall?: number;
  macro_f1?: number;
  per_class?: Record<string, ClassMetrics>;
  confusion_matrix?: number[][];
  labels?: string[];
  tp?: number;
  tn?: number;
  fp?: number;
  fn?: number;
  precision?: number;
  recall_sensitivity?: number;
  specificity?: number;
  f1?: number;
  alarm_rate_by_activity?: Record<string, number>;
}

export interface StreamResult {
  fall_trials: number;
  falls_detected: number;
  event_sensitivity: number | null;
  false_alarms: number;
  daily_activity_hours_monitored: number;
  false_alarms_per_hour: number | null;
  false_alarms_by_activity: Record<string, number>;
  note: string;
}

export interface ModelSpec {
  kind: string;
  algorithm: string;
  file: string | null;
  train_seconds?: number;
  validation_macro_f1?: number;
  validation_f1?: number;
  onnx_parity_max_abs_diff?: number;
  training?: Record<string, unknown>;
  test: TestMetrics;
  stream?: StreamResult;
}

export interface ModelMetadata {
  name: ModelId;
  version: string;
  task: string;
  models?: Record<string, ModelSpec>;
  primary_model?: string;
  served_classifier?: string;
  selection?: string;
  data?: Record<string, unknown> & { dataset?: string; test_subjects?: number[] };
  dataset?: Record<string, unknown> & { name?: string; synthetic?: boolean; warning?: string; terms?: string; dataset_version?: string | null };
  split?: Record<string, unknown>;
  environment?: Record<string, unknown>;
  cross_dataset?: Record<string, unknown>;
  limitations?: string[];
  [key: string]: unknown;
}

export interface ModelDetail {
  id: ModelId;
  current_version: string | null;
  versions: string[];
  metadata: ModelMetadata;
}

export interface ComparisonRow {
  model: string;
  algorithm: string | null;
  validation_score: number | null;
  test: Omit<TestMetrics, "per_class" | "confusion_matrix" | "labels" | "alarm_rate_by_activity">;
  stream: StreamResult | null;
  train_seconds: number | null;
}

export interface AnomalyMethodResult {
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  episodes_detected: number;
  analysed_days: number;
  day_precision: number;
  day_recall: number;
  day_f1: number;
  false_alarm_rate_per_normal_day: number;
  false_alarms_per_30_normal_days: number;
  episode_detection_rate: number;
}

export type Unavailable = { available: false; reason: string };

export interface Evaluations {
  har: Unavailable | { available: true; version: string; served: string; selection: string | null; dataset: Record<string, unknown>; comparison: ComparisonRow[]; cross_dataset: ModelMetadata["cross_dataset"] | null };
  fall: Unavailable | { available: true; version: string; served: string; selection: string | null; dataset: Record<string, unknown>; comparison: ComparisonRow[]; cross_dataset: null };
  anomaly:
    | Unavailable
    | {
        available: true;
        version: string;
        dataset: { name: string; synthetic: boolean; warning: string };
        protocol: Record<string, string | number | boolean>;
        results: Record<string, AnomalyMethodResult>;
        contributing_measurements: Record<string, number> | null;
        share_from_planted_measurements: number | null;
      };
}
