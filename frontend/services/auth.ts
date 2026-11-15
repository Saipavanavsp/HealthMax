import { api } from "@/lib/api-client";
import type { Session, TokenResponse, User } from "@/types/api";

export interface RegisterInput {
  email: string;
  password: string;
  full_name: string;
  role: "patient" | "caregiver" | "healthcare_professional";
}

export const authService = {
  register: (data: RegisterInput) => api.post<User>("/auth/register", data, { auth: false }),
  login: (email: string, password: string) =>
    api.post<TokenResponse>("/auth/login", { email, password }, { auth: false }),
  logout: () => api.post<{ message: string }>("/auth/logout", undefined, { auth: false }),
  sessions: () => api.get<Session[]>("/auth/sessions"),
  revokeSession: (id: string) => api.delete<{ message: string }>(`/auth/sessions/${id}`),
};
