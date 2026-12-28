import type { MetricType } from "@/types/health";

export interface ImportMetricCount {
  metric_type: MetricType;
  label: string;
  count: number;
  first: string | null;
  last: string | null;
}

export interface ImportPreview {
  file_type: "csv" | "zip" | "xml";
  total: number;
  metrics: ImportMetricCount[];
  unsupported: number;
  unsupported_types: { type: string; count: number }[];
  rejected: number;
  errors: { row?: number; error?: string }[];
  notes: string[];
  will_skip_other_app: number;
}

export interface ImportResult extends ImportPreview {
  import_id: string;
  added: number;
  skipped: number;
  duplicates: number;
  skipped_other_app: number;
}

export interface LinkedDevice {
  id: string;
  name: string;
  key_prefix: string;
  created_at: string;
  last_sync_at: string | null;
  last_sync_count: number | null;
  revoked_at: string | null;
  active: boolean;
  readings: number;
}

export interface LinkedDeviceCreated {
  device: LinkedDevice;
  key: string;
  ingest_path: string;
}
