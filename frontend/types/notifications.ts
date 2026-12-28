// Mirrors backend/app/schemas/notifications.py and schemas/care.py.

export type NotificationKind =
  | "threshold" | "fall_like_event" | "unusual_change" | "approval_requested" | "approval_decided" | "report_shared"
  | "document_processed" | "report_comparison" | "system";
export type NotificationSeverity = "info" | "attention" | "urgent";

export interface NotificationRead {
  id: string;
  patient_id: string | null;
  kind: NotificationKind;
  severity: NotificationSeverity;
  title: string;
  body: string | null;
  link: string | null;
  data: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  read_at: string | null;
}

export interface NotificationPage {
  items: NotificationRead[];
  total: number;
  unread: number;
  page: number;
  page_size: number;
}

export interface NotificationPreferences {
  disabled_kinds: NotificationKind[];
  live_updates: boolean;
  available_kinds: NotificationKind[];
  channels: string[];
}

export interface CarePatient {
  patient_id: string;
  full_name: string;
  relationship: "caregiver" | "healthcare_professional" | null;
  last_reading_at: string | null;
  readings_24h: number;
  out_of_range_24h: Record<string, number>;
  pending_fall_reviews: number;
  last_anomaly_flagged_days: number | null;
  last_anomaly_at: string | null;
  unread_notifications: number;
  latest_report_id: string | null;
  latest_report_title: string | null;
  latest_report_at: string | null;
  includes_simulated: boolean;
  ai_consent: boolean;
  attention: string[];
  priority: number;
  can_write: boolean;
}

export interface CareOverview {
  patients: CarePatient[];
  generated_at: string;
  notice: string;
}
