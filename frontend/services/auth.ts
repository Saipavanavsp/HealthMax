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
  // P7-10. The request endpoints answer the same way whether or not an account exists.
  requestVerification: (email: string) =>
    api.post<{ message: string }>("/auth/verify-email/request", { email }, { auth: false }),
  confirmEmail: (token: string) =>
    api.post<{ message: string }>("/auth/verify-email/confirm", { token }, { auth: false }),
  requestPasswordReset: (email: string) =>
    api.post<{ message: string }>("/auth/password-reset/request", { email }, { auth: false }),
  confirmPasswordReset: (token: string, new_password: string) =>
    api.post<{ message: string }>("/auth/password-reset/confirm", { token, new_password }, { auth: false }),
  // E-mail change: signed in, current password required; same answer whether or not the address is in use.
  requestEmailChange: (new_email: string, current_password: string) =>
    api.post<{ message: string }>("/auth/email-change/request", { new_email, current_password }),
  confirmEmailChange: (token: string) =>
    api.post<{ message: string }>("/auth/email-change/confirm", { token }, { auth: false }),
  sessions: () => api.get<Session[]>("/auth/sessions"),
  revokeSession: (id: string) => api.delete<{ message: string }>(`/auth/sessions/${id}`),
};
