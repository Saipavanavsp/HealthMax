// Types mirroring the FastAPI response schemas (backend/app/schemas).

export type Role = "patient" | "caregiver" | "healthcare_professional" | "admin";
export type VerificationStatus = "unverified" | "pending" | "verified" | "rejected";
export type RelationshipType = "caregiver" | "healthcare_professional";

export interface PatientProfile {
  date_of_birth: string | null;
  sex_at_birth: string | null;
  height_cm: number | null;
  timezone: string;
  consent_data_sharing: boolean;
  consent_ai_processing: boolean;
  consent_ai_memory: boolean;
}

export interface ProfessionalProfile {
  specialty: string | null;
  organization: string | null;
  license_number: string | null;
  verification_status: VerificationStatus;
  verified_at: string | null;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  email_verified?: boolean;
  created_at: string;
  last_login_at: string | null;
  patient_profile: PatientProfile | null;
  professional_profile: ProfessionalProfile | null;
}

export interface UserBrief {
  id: string;
  full_name: string;
  email: string;
  role: Role;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
}

export interface Session {
  id: string;
  started_at: string;
  last_refreshed_at: string;
  expires_at: string;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface CareRelationship {
  id: string;
  patient: UserBrief;
  member: UserBrief;
  relationship_type: RelationshipType;
  status: "active" | "revoked";
  created_at: string;
  revoked_at: string | null;
}

export interface SecurityEvent {
  action: string;
  status: string;
  created_at: string;
  ip_address: string | null;
}

export interface DashboardSummary {
  user: User;
  profile_completion: number;
  missing_profile_fields: string[];
  active_sessions: number;
  care_team: CareRelationship[];
  recent_security_events: SecurityEvent[];
  generated_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AuditLog {
  id: string;
  created_at: string;
  actor_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  status: string;
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown> | null;
}

export interface PlatformStats {
  users_by_role: Record<Role, number>;
  active_users: number;
  active_sessions: number;
  pending_professional_verifications: number;
  audit_events_last_24h: number;
}

export interface ApiErrorBody {
  error: { code: string; message: string; request_id: string | null; details: unknown };
}
