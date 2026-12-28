/**
 * Fetch wrapper for the HealthMax API.
 *
 * - The access token lives only in memory (never localStorage).
 * - The refresh token is an HttpOnly cookie the browser sends to /api/v1/auth/*.
 * - On a 401 the client performs one refresh (de-duplicated across concurrent
 *   requests, because the backend treats a replayed refresh token as theft) and
 *   retries the original request once.
 */
import type { ApiErrorBody, TokenResponse } from "@/types/api";

export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
    public requestId?: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let accessToken: string | null = null;
let refreshInFlight: Promise<TokenResponse | null> | null = null;
let onSessionChange: ((t: TokenResponse | null) => void) | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

/** Lets the auth provider learn about refreshes/expiry that happen inside requests. */
export function registerSessionListener(fn: ((t: TokenResponse | null) => void) | null) {
  onSessionChange = fn;
}

async function toApiError(res: Response): Promise<ApiError> {
  let body: Partial<ApiErrorBody> | null = null;
  try {
    body = (await res.json()) as ApiErrorBody;
  } catch {
    /* non-JSON error */
  }
  const e = body?.error;
  return new ApiError(
    res.status,
    e?.code ?? "http_error",
    e?.message ?? `Request failed with status ${res.status}`,
    e?.details,
    e?.request_id,
  );
}

/** Waits before retrying a rate-limited refresh: the server's Retry-After, kept within 1–30 seconds. */
const REFRESH_RETRIES = 3;
function retryDelayMs(res: Response): number {
  const seconds = Number(res.headers.get("Retry-After"));
  return Math.min(Math.max(Number.isFinite(seconds) && seconds > 0 ? seconds : 1, 1), 30) * 1000;
}

/**
 * Rotate the refresh cookie. Returns null if there is no valid session.
 *
 * A 429 is not a rejected session: the rate limiter answers before the cookie is checked or rotated, so the session
 * is still valid. Treating it as signed out sent people to the sign-in page after a few quick reloads (many tabs, or
 * the e2e suite's 60 refreshes a minute per address). The refresh is retried after Retry-After instead, a few times.
 */
export function refreshSession(): Promise<TokenResponse | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        let res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "same-origin" });
        for (let i = 0; res.status === 429 && i < REFRESH_RETRIES; i++) {
          await new Promise((resolve) => setTimeout(resolve, retryDelayMs(res)));
          res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "same-origin" });
        }
        if (!res.ok) {
          setAccessToken(null);
          onSessionChange?.(null);
          return null;
        }
        const data = (await res.json()) as TokenResponse;
        setAccessToken(data.access_token);
        onSessionChange?.(data);
        return data;
      } catch {
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
  query?: Record<string, string | number | boolean | null | undefined>;
}

export async function apiRequest<T>(path: string, opts: RequestOptions = {}, retried = false): Promise<T> {
  const { body, auth = true, query, headers, ...rest } = opts;
  let url = `${API_BASE}${path}`;
  if (query) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    const s = qs.toString();
    if (s) url += `?${s}`;
  }
  const h = new Headers(headers);
  if (body !== undefined) h.set("Content-Type", "application/json");
  if (auth && accessToken) h.set("Authorization", `Bearer ${accessToken}`);

  const res = await fetch(url, {
    ...rest,
    headers: h,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (res.status === 401 && auth && !retried) {
    const refreshed = await refreshSession();
    if (refreshed) return apiRequest<T>(path, opts, true);
  }
  if (!res.ok) throw await toApiError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string, opts?: RequestOptions) => apiRequest<T>(path, { ...opts, method: "GET" }),
  post: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiRequest<T>(path, { ...opts, method: "POST", body }),
  patch: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiRequest<T>(path, { ...opts, method: "PATCH", body }),
  put: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiRequest<T>(path, { ...opts, method: "PUT", body }),
  delete: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiRequest<T>(path, { ...opts, method: "DELETE", body }),
};

/** Map FastAPI validation details onto form field names. */
export function fieldErrors(err: unknown): Record<string, string> {
  if (!(err instanceof ApiError) || err.code !== "validation_error" || !Array.isArray(err.details)) return {};
  const out: Record<string, string> = {};
  for (const d of err.details as { loc: (string | number)[]; msg: string }[]) {
    const field = d.loc.filter((p) => p !== "body").join(".");
    if (field && !out[field]) out[field] = d.msg.replace(/^Value error, /, "");
  }
  return out;
}
