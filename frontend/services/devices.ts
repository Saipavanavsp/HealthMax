import { api, API_BASE, ApiError, getAccessToken, refreshSession } from "@/lib/api-client";
import type { ImportPreview, ImportResult, LinkedDevice, LinkedDeviceCreated } from "@/types/devices";

/** Send the file as the raw request body, so the server can stream it to disk instead of holding it in memory. */
async function sendFile<T>(path: string, file: File, retried = false): Promise<T> {
  const res = await fetch(`${API_BASE}${path}?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    body: file,
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}`, "Content-Type": "application/octet-stream" },
  });
  if (res.status === 401 && !retried && (await refreshSession())) return sendFile<T>(path, file, true);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const message =
      res.status === 413 && !body?.error ? "The file is too large to upload here." : (body?.error?.message ?? "Upload failed.");
    throw new ApiError(res.status, body?.error?.code ?? "http_error", message);
  }
  return (await res.json()) as T;
}

export const deviceService = {
  previewImport: (file: File) => sendFile<ImportPreview>("/devices/import/preview", file),
  runImport: (file: File) => sendFile<ImportResult>("/devices/import", file),
  linked: () => api.get<LinkedDevice[]>("/devices/linked"),
  link: (name: string) => api.post<LinkedDeviceCreated>("/devices/linked", { name }),
  unlink: (id: string) => api.post<LinkedDevice>(`/devices/linked/${id}/unlink`),
  deleteReadings: (id: string) => api.delete<{ deleted: number }>(`/devices/linked/${id}/readings`),
};

/** What the HealthMax Sync app reads from the QR code: this site's address and the device key. */
export function linkPayload(origin: string, key: string): string {
  return `healthmax://link?v=1&server=${encodeURIComponent(origin)}&key=${encodeURIComponent(key)}`;
}
