import type { AgentRunStatus, Intent, ReportType } from "@/types/agents";

export const STEP_LABEL: Record<string, string> = {
  supervisor: "Supervisor",
  authorize: "Access check",
  classify_intent: "Understanding the request",
  plan: "Planning",
  monitoring: "Health monitoring",
  ml: "ML models",
  document: "Documents",
  research: "Research",
  aggregate: "Combining results",
  report: "Report generation",
  safety: "Safety and validation",
  prepare_action: "Preparing the action",
  human_approval: "Human approval",
  finalize: "Release",
};

export const INTENT_LABEL: Record<Intent, string> = {
  monitoring_summary: "Measurements",
  document_question: "Document question",
  research_question: "Research question",
  ml_analysis: "Model results",
  report: "Report",
  share_report: "Share a report",
  combined: "Combined question",
  out_of_scope: "Outside what the agents do",
};

export const REPORT_TYPE_LABEL: Record<ReportType, string> = {
  daily: "Daily",
  weekly: "Weekly",
  monthly: "Monthly",
  activity: "Activity",
  anomaly: "Unusual changes",
  document_research: "Documents and research",
  combined: "Combined",
};

export const ACTION_LABEL: Record<string, string> = {
  record_report: "Add the report to the patient's record",
  share_report: "Share the report with a care-team member",
  export_report: "Export the report",
  external_notification: "Send an external notification",
};

type Tone = "neutral" | "ok" | "warn" | "danger" | "trace";
export const RUN_STATUS: Record<AgentRunStatus, { label: string; tone: Tone }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "trace" },
  awaiting_approval: { label: "Waiting for approval", tone: "warn" },
  completed: { label: "Completed", tone: "ok" },
  rejected: { label: "Not approved", tone: "neutral" },
  blocked: { label: "Blocked by safety check", tone: "danger" },
  expired: { label: "Approval expired", tone: "neutral" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const isActive = (s: AgentRunStatus) => s === "queued" || s === "running";

export const ms = (v: number | null | undefined) =>
  v === null || v === undefined ? "–" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;

export const runTitle = (r: { request: string | null; question: string | null; intent: Intent | null }) =>
  r.request ?? r.question ?? (r.intent ? INTENT_LABEL[r.intent] : "Workflow");
