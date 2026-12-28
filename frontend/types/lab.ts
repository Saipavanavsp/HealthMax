// Mirrors backend/app/schemas/lab.py

export interface LabValue {
  test_key: string;
  label: string;
  kind: "compare" | "lab_only";
  extracted_value: number | null;
  extracted_unit: string | null;
  reference_range: string | null;
  source_page: number | null;
  note: string | null;
  value: number | null;
  unit: string | null;
  measured_at: string | null;
  measured_local?: string | null;
  accepted_units: string[];
  description: string | null;
  description_source: string | null;
  description_checked_on: string | null;
}

export interface LabComparison {
  test_key: string;
  label: string;
  unit: string;
  status: "matched" | "no_match" | "no_time";
  message: string | null;
  report_value: number;
  measured_at: string | null;
  device_value: number | null;
  device_measured_at: string | null;
  device_source: string | null;
  difference: number | null;
  percent: number | null;
  at_or_above_setting: boolean;
  summary: string | null;
}

export interface LabReview {
  document_id: string;
  available: boolean;
  processing: boolean;
  can_confirm: boolean;
  review: {
    status: "needs_review" | "confirmed";
    is_demo: boolean;
    collected_at_extracted: string | null;
    collected_at_text: string | null;
    collected_at: string | null;
    extraction_note: string | null;
    confirmed_at: string | null;
  } | null;
  values: LabValue[];
  comparisons: LabComparison[];
  settings: { window_minutes: number; note: string; rules: Record<string, { kind: string; limit: number; same_day: boolean }> };
  timezone: string;
  collected_local: string | null;
  primary_label: string;
  disclaimer: string;
}

export interface LabTest {
  test_key: string;
  label: string;
  kind: "compare" | "lab_only";
  units: string[];
  device_unit: string | null;
}

export interface LabReviewConfirm {
  collected_at: string | null; // "YYYY-MM-DDTHH:MM" in the patient's time zone
  is_demo: boolean;
  values: { test_key: string; value: number | null; unit: string | null; measured_at?: string | null }[];
}
