import { api, getAccessToken, API_BASE, ApiError } from "@/lib/api-client";
import type {
  AuditLog,
  CareRelationship,
  DashboardSummary,
  Page,
  PatientProfile,
  PlatformStats,
  ProfessionalProfile,
  RelationshipType,
  Role,
  User,
  VerificationStatus,
} from "@/types/api";

export interface UserUpdate {
  full_name?: string;
  patient_profile?: Partial<Omit<PatientProfile, "timezone">> & { timezone?: string };
  professional_profile?: Partial<Pick<ProfessionalProfile, "specialty" | "organization" | "license_number">>;
}

export const userService = {
  me: () => api.get<User>("/users/me"),
  update: (data: UserUpdate) => api.patch<User>("/users/me", data),
  changePassword: (current_password: string, new_password: string) =>
    api.post<{ message: string }>("/users/me/password", { current_password, new_password }),
  deleteAccount: (password: string) =>
    api.delete<{ message: string }>("/users/me", { password, confirm: "DELETE" }),
  /** Downloads the JSON export through the browser (keeps auth header out of the URL). */
  async exportData(): Promise<void> {
    const res = await fetch(`${API_BASE}/users/me/export`, {
      headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
    });
    if (!res.ok) throw new ApiError(res.status, "export_failed", "Export failed. Please try again.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "healthmax-export.json";
    a.click();
    URL.revokeObjectURL(url);
  },
  careTeam: () => api.get<CareRelationship[]>("/users/me/care-team"),
  grantAccess: (email: string, relationship_type: RelationshipType) =>
    api.post<CareRelationship>("/users/me/care-team", { email, relationship_type }),
  revokeAccess: (id: string) => api.delete<{ message: string }>(`/users/me/care-team/${id}`),
  dashboard: () => api.get<DashboardSummary>("/dashboard/summary"),
};

export const adminService = {
  stats: () => api.get<PlatformStats>("/admin/stats"),
  users: (params: { page?: number; page_size?: number; role?: Role | ""; q?: string }) =>
    api.get<Page<User>>("/admin/users", { query: params }),
  updateUser: (id: string, data: { is_active?: boolean; verification_status?: VerificationStatus }) =>
    api.patch<User>(`/admin/users/${id}`, data),
  auditLogs: (params: { page?: number; page_size?: number; action?: string }) =>
    api.get<Page<AuditLog>>("/admin/audit-logs", { query: params }),
};
