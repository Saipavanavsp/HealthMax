// Mirrors backend/app/schemas/agents.py and the result built by backend/app/agents/nodes/report.py.

export interface FactRead {
  text: string;
  citations: string[];
}

export type AgentTask =
  | "auto" | "monitoring" | "document" | "research" | "ml_analysis" | "report" | "share_report" | "combined"
  | "health_summary" | "question" | "ml_check";
export type AgentRunStatus =
  | "queued" | "running" | "awaiting_approval" | "completed" | "rejected" | "blocked" | "expired" | "failed" | "cancelled";
export type Intent =
  | "monitoring_summary" | "document_question" | "research_question" | "ml_analysis" | "report" | "share_report"
  | "combined" | "out_of_scope";
export type DataAgent = "monitoring" | "ml" | "document" | "research";
export type ReportType = "daily" | "weekly" | "monthly" | "activity" | "anomaly" | "document_research" | "combined";
export type ApprovalAction = "record_report" | "share_report" | "export_report" | "external_notification";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";

export interface AgentOptions {
  days?: number | null;
  report_type?: ReportType | null;
  record_to_patient_record?: boolean;
  notify?: boolean;
  report_id?: string | null;
  recipient_id?: string | null;
  fall_recording_id?: string | null;
  activity_recording_id?: string | null;
  document_ids?: string[] | null;
}

export interface AgentRunEvent {
  seq: number;
  agent: string;
  kind: "agent" | "router" | "approval" | "status";
  name: string;
  status: string; // running | ok | error | skipped | rejected | waiting | cancelled
  attempt: number;
  started_at: string;
  finished_at: string | null;
  duration_ms: number;
  error_type: string | null;
  input_tokens: number;
  output_tokens: number;
  detail: Record<string, unknown>;
}

export interface AgentToolExecution {
  seq: number;
  agent: string;
  tool: string;
  status: "ok" | "error" | "timeout" | "denied" | "circuit_open";
  attempt: number;
  started_at: string;
  finished_at: string | null;
  duration_ms: number;
  error_type: string | null;
  input_tokens: number;
  output_tokens: number;
  arguments: Record<string, string>;
  result_summary: Record<string, unknown>;
}

export interface AgentTrace {
  run_id: string;
  status: AgentRunStatus;
  events: AgentRunEvent[];
  tool_executions: AgentToolExecution[];
}

export interface StepState {
  agent: string;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  error_type: string | null;
}

export interface AgentRunStatusRead {
  id: string;
  status: AgentRunStatus;
  intent: Intent | null;
  route: DataAgent[];
  agents: StepState[];
  safety_outcome: string | null;
  human_approval_status: string | null;
  error_code: string | null;
  updated_at: string;
}

export interface ModelRef {
  name: string | null;
  version: string | null;
  variant?: string | null;
  data_kind?: string | null;
  dataset?: string | null;
  synthetic_training_data?: boolean | null;
  real_world_validation?: string | null;
  available?: boolean;
}

export interface ReportItem {
  ref: string;
  text: string;
  source: string;
  timestamp: string;
  model?: ModelRef;
  certainty?: "stated" | "uncertain";
  verification_status?: string;
  provenance?: string;
}

export interface DocumentSource {
  id: string;
  source_id: string;
  document_id: string;
  document_title: string;
  category?: string;
  page: number;
  page_verified: boolean;
  section_heading: string | null;
  extraction_method: string;
  ocr_confidence: number | null;
  injection_suspected: boolean;
  quote: string;
}

export interface DocumentAnswer {
  mode: "generated" | "extractive" | "insufficient_evidence";
  message: string | null;
  coverage?: "yes" | "partly" | null;
  facts: FactRead[];
  explanation: string | null;
  sources: DocumentSource[];
  model?: { provider: string; name: string; external: boolean } | null;
}

export interface ResearchConflict {
  topic_words: string[];
  a: { title: string; page: number; quote: string };
  b: { title: string; page: number; quote: string };
}

export interface ReportSection {
  id: DataAgent;
  title: string;
  status: "ok" | "unavailable" | "skipped" | "insufficient_evidence";
  items: ReportItem[];
  note?: string | null;
  notes?: string[];
  answer?: DocumentAnswer;
  conflicts?: ResearchConflict[];
  external?: { title: string; journal: string; publication_date: string; url: string }[];
}

export interface Reference {
  ref: string;
  kind: "measurements" | "model" | "document" | "external" | "report";
  description: string;
  document_id?: string;
  page?: number;
  page_verified?: boolean;
  url?: string;
  report_id?: string;
}

export interface ModelProvenance {
  model: "har" | "fall" | "anomaly";
  available: boolean;
  reason?: string | null;
  task?: string | null;
  version?: string | null;
  variant?: string | null;
  synthetic_training_data?: boolean | null;
  training_data?: { dataset?: string | null; dataset_version?: string | null; data_kind: string } | null;
  evaluation?: (Record<string, unknown> & { data_kind: string; description?: string; warning?: string }) | null;
  real_world_validation?: string | null;
}

export interface AgentResult {
  kind: "answer" | "report" | "urgent" | "out_of_scope" | "share";
  report_type: ReportType | null;
  title: string;
  patient_id: string | null;
  period: { start: string | null; end: string | null; days?: number; timezone?: string } | null;
  generated_at: string;
  released_at?: string;
  report_id?: string | null;
  draft?: boolean;
  disclaimer: string;
  urgent_notice?: string | null;
  message?: string;
  question?: string | null;
  narrative?: { text: string; generated_by: { provider: string; model: string }; checked?: boolean } | null;
  sections: ReportSection[];
  since_last?: string[];
  next_steps: string[];
  references: Reference[];
  data_sources: string[];
  model_versions: Record<string, string | null>;
  provenance?: Partial<Record<"anomaly" | "fall" | "activity", ModelProvenance>>;
  limitations: string[];
  missing_information: string[];
  notices: string[];
  unavailable?: string[];
  shared_report?: { report_id: string; title: string; report_type: string; content_hash: string; created_at: string };
  recipient_id?: string | null;
  review?: { decision: "approved"; action: ApprovalAction; reviewer_id: string | null; decided_at: string | null;
             note: string | null; recipient_id?: string | null };
  safety?: { verdict: string; checked_at: string; removed: number };
}

export interface SafetyCheck {
  name: string;
  status: string; // passed | changed | flagged | failed | required | not_required | ok | not_run | unavailable
  removed?: number;
  missing?: string[];
  added?: string[];
  treatment_question?: boolean;
}

export interface SafetyVerdict {
  verdict: "passed" | "passed_with_changes" | "retry" | "rejected";
  checks: SafetyCheck[];
  removed: { section: string; text: string; reason: string }[];
  blocking: string[];
  urgent_notice?: string | null;
  requires_human_review: boolean;
  checked_at: string;
  failed?: boolean;
}

export interface AgentApproval {
  id: string;
  run_id: string;
  action: ApprovalAction;
  status: ApprovalStatus;
  approver_user_id: string | null;
  patient_id: string | null;
  recipient_user_id: string | null;
  report_id: string | null;
  data_hash: string | null;
  sensitivity: string;
  reason: string | null;
  reasons: string[];
  requested_at: string;
  expires_at: string | null;
  decided_by_id: string | null;
  decided_at: string | null;
  note: string | null;
  can_decide: boolean;
}

export interface PendingApproval extends AgentApproval {
  run_status: AgentRunStatus;
  requested_by_id: string;
  report_title: string | null;
  report_type: string | null;
}

export interface AgentRunSummary {
  id: string;
  task: AgentTask;
  status: AgentRunStatus;
  intent: Intent | null;
  patient_id: string | null;
  requested_by_id: string;
  conversation_id: string | null;
  request: string | null;
  question: string | null;
  report_type: ReportType | null;
  safety_outcome: string | null;
  human_approval_status: string | null;
  created_at: string;
  finished_at: string | null;
  duration_ms: number | null;
}

export interface AgentRun extends AgentRunSummary {
  options: AgentOptions;
  route: DataAgent[];
  period_start: string | null;
  period_end: string | null;
  authorization_status: string | null;
  consent_status: { ai_processing?: boolean; ai_memory?: boolean } | null;
  result: AgentResult | null;
  safety: SafetyVerdict | null;
  error_code: string | null;
  error: string | null;
  llm_provider: string | null;
  llm_model: string | null;
  input_tokens: number;
  output_tokens: number;
  memory_used: boolean;
  attempts: number;
  retry_count: number;
  idempotency_key: string | null;
  started_at: string | null;
  updated_at: string;
  approval: AgentApproval | null;
  is_draft: boolean;
  can_approve: boolean;
  can_cancel: boolean;
  can_resume: boolean;
  stalled: boolean;
}

export interface AvailableAgent {
  name: string;
  title: string;
  description: string;
  status: "available" | "limited" | "unavailable";
  notes: string[];
  tools: string[];
}

export interface AvailableAgents {
  agents: AvailableAgent[];
  llm: { configured: boolean; provider: string | null; model: string | null; external: boolean; external_approved: boolean };
  limits: Record<string, number>;
}

export interface ReportSummary {
  id: string;
  run_id: string | null;
  patient_id: string | null;
  created_by_id: string;
  report_type: ReportType;
  title: string;
  status: "draft" | "recorded" | "blocked";
  period_start: string | null;
  period_end: string | null;
  content_hash: string;
  created_at: string;
  recorded_at: string | null;
}

export interface ReportShare {
  id: string;
  report_id: string;
  recipient_id: string;
  shared_by_id: string | null;
  approval_id: string | null;
  created_at: string;
}

export interface Report extends ReportSummary {
  content: AgentResult;
  shares: ReportShare[];
  can_share: boolean;
}

export interface ReportExport {
  report_id: string;
  format: "json" | "markdown";
  content_hash: string;
  body: string;
}

export interface ConversationSummary {
  conversation_id: string;
  runs: number;
  first_request: string | null;
  patient_id: string | null;
  started_at: string;
  last_at: string;
}

export interface AgentMetrics {
  scope: "own" | "all";
  period_days: number;
  runs_total: number;
  runs_by_status: Record<string, number>;
  runs_by_task: Record<string, number>;
  runs_by_intent: Record<string, number>;
  duration_ms_avg: number | null;
  duration_ms_p95: number | null;
  agents: { agent: string; calls: number; errors: number; skipped: number; rejected: number; duration_ms_avg: number | null; duration_ms_p95: number | null }[];
  tools: { tool: string; attempts: number; ok: number; errors: number; timeouts: number; denied: number; circuit_open: number; retries: number; duration_ms_avg: number | null; duration_ms_p95: number | null }[];
  tokens: { input: number; output: number };
  approvals: Record<string, number>;
  approval_wait_ms_avg: number | null;
  safety: Record<string, number>;
  generated_at: string;
}

export interface AgentRunOps {
  id: string;
  task: AgentTask;
  intent: Intent | null;
  status: AgentRunStatus;
  requester_role: string;
  created_at: string;
  duration_ms: number | null;
  steps: number;
  errors: number;
  retries: number;
  timeouts: number;
  input_tokens: number;
  output_tokens: number;
  error_code: string | null;
}

export const ACTIVE: AgentRunStatus[] = ["queued", "running"];
export const TERMINAL: AgentRunStatus[] = ["completed", "rejected", "blocked", "expired", "failed", "cancelled"];
