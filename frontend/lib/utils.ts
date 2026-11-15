import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

export function formatDateTime(iso: string | null | undefined): string {
  return iso ? dateTime.format(new Date(iso)) : "—";
}

export function formatDate(iso: string | null | undefined): string {
  return iso ? dateOnly.format(new Date(iso)) : "—";
}

const ROLE_LABELS: Record<string, string> = {
  patient: "Patient",
  caregiver: "Caregiver",
  healthcare_professional: "Healthcare professional",
  admin: "Administrator",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.logout": "Signed out",
  "auth.register": "Account created",
  "auth.session_revoke": "Session ended remotely",
  "auth.refresh_reuse_detected": "Suspicious token reuse blocked",
};

export function actionLabel(action: string, status?: string): string {
  const base = ACTION_LABELS[action] ?? action;
  if (action === "auth.login" && status === "failure") return "Failed sign-in attempt";
  return base;
}
