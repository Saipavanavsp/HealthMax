"use client";

import { useQuery } from "@tanstack/react-query";
import { healthService } from "@/services/health";
import { mlService } from "@/services/ml";
import type { OverviewItem } from "@/types/health";
import { BODY_MODEL, PARTS } from "./parts";

/**
 * Everything the body explorer shows comes from the existing backend endpoints:
 * /health/overview (latest reading, 7-day series and source of each measurement),
 * /anomaly/runs (latest unusual-change analysis) and /fall-detection/events (pending reviews).
 * Nothing is computed or invented here; a part with no source shows "No data available yet".
 */
export function useBodyData() {
  const overview = useQuery({ queryKey: ["overview", null], queryFn: () => healthService.overview({ patientId: null }) });
  const insights = useQuery({
    queryKey: ["body-explorer-insights"],
    queryFn: async () => {
      const [runs, pending] = await Promise.all([mlService.anomalyHistory(null), mlService.fallEvents(null, "pending_review")]);
      return { anomaly: runs.items[0] ?? null, pendingFalls: pending.total };
    },
  });
  const byType = new Map<string, OverviewItem>((overview.data?.items ?? []).map((i) => [i.metric.type, i]));
  return { overview, insights, byType };
}

/** Which model files exist under /public/models (HEAD requests, same origin, cached for the session). */
export function useModelFiles() {
  return useQuery({
    queryKey: ["body-explorer-models"],
    staleTime: Infinity,
    queryFn: async () => {
      const files = [BODY_MODEL, ...PARTS.map((p) => p.model)];
      const found = await Promise.all(
        files.map(async (f) => {
          try {
            const res = await fetch(`/models/${f}`, { method: "HEAD", cache: "no-store" });
            return [f, res.ok] as const;
          } catch {
            return [f, false] as const;
          }
        }),
      );
      return Object.fromEntries(found) as Record<string, boolean>;
    },
  });
}
