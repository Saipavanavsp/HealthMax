"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState } from "react";
import { useAuth } from "@/components/providers/auth-provider";
import { connectLive, type LiveEvent, type LiveStatus } from "@/lib/event-stream";
import { notificationService } from "@/services/notifications";

interface LiveContextValue {
  status: LiveStatus;
  /** Monotonic counter per patient id, bumped on every "new readings" event (for "updated just now" hints). */
  lastReadings: Record<string, number>;
}

const LiveContext = createContext<LiveContextValue>({ status: "off", lastReadings: {} });

/** Turns live events into React Query invalidations: pages refetch through the normal, authorised API. */
export function LiveProvider({ children }: { children: React.ReactNode }) {
  const { status: auth, user } = useAuth();
  const qc = useQueryClient();
  const [status, setStatus] = useState<LiveStatus>("off");
  const [lastReadings, setLastReadings] = useState<Record<string, number>>({});
  const prefs = useQuery({
    queryKey: ["notification-preferences"],
    queryFn: notificationService.preferences,
    enabled: auth === "authenticated",
    staleTime: 5 * 60_000,
  });
  const enabled = auth === "authenticated" && !!user && (prefs.data?.live_updates ?? true);

  useEffect(() => {
    if (!enabled) return;
    const handle = (e: LiveEvent) => {
      const inv = (key: unknown[]) => void qc.invalidateQueries({ queryKey: key });
      switch (e.type) {
        case "notification":
        case "notification_read":
          inv(["notifications"]);
          inv(["notifications-unread"]);
          inv(["care-overview"]);
          break;
        case "care_team":
          for (const k of ["care-overview", "patients", "dashboard", "notifications", "notifications-unread"]) inv([k]);
          break;
        case "measurements": {
          for (const k of ["overview", "trend", "measurements", "care-overview", "dashboard-insights"]) inv([k]);
          const pid = String(e.data.patient_id ?? "");
          setLastReadings((prev) => ({ ...prev, [pid]: Date.now() }));
          break;
        }
        case "agent_step":
        case "agent_run": {
          const id = String(e.data.run_id ?? "");
          inv(["agent-status", id]);
          inv(["agent-run", id]);
          if (e.type === "agent_run") {
            inv(["agent-trace", id]);
            inv(["agent-runs"]);
            inv(["agent-approvals"]);
            inv(["agent-reports"]);
          }
          break;
        }
      }
    };
    return connectLive(handle, setStatus);
  }, [enabled, user?.id, qc]);

  return <LiveContext.Provider value={{ status: enabled ? status : "off", lastReadings }}>{children}</LiveContext.Provider>;
}

export function useLive() {
  return useContext(LiveContext);
}
