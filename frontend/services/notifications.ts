import { api } from "@/lib/api-client";
import type { CareOverview, NotificationKind, NotificationPage, NotificationPreferences, NotificationRead } from "@/types/notifications";

export const notificationService = {
  list: (opts: { page?: number; unreadOnly?: boolean; patientId?: string | null; pageSize?: number } = {}) =>
    api.get<NotificationPage>("/notifications", {
      query: { page: opts.page ?? 1, page_size: opts.pageSize ?? 20, unread_only: opts.unreadOnly || undefined, patient_id: opts.patientId },
    }),
  unread: () => api.get<{ unread: number }>("/notifications/unread-count"),
  markRead: (id: string) => api.post<NotificationRead>(`/notifications/${id}/read`, {}),
  markUnread: (id: string) => api.post<NotificationRead>(`/notifications/${id}/unread`, {}),
  markAll: () => api.post<{ unread: number }>("/notifications/read-all", {}),
  preferences: () => api.get<NotificationPreferences>("/notifications/preferences"),
  setPreferences: (disabled_kinds: NotificationKind[], live_updates: boolean) =>
    api.put<NotificationPreferences>("/notifications/preferences", { disabled_kinds, live_updates }),
  care: () => api.get<CareOverview>("/care/overview"),
};
