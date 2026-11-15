import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/care",
  useSearchParams: () => new URLSearchParams(),
}));

const care = vi.fn();
const unread = vi.fn();
vi.mock("@/services/notifications", () => ({
  notificationService: { care: () => care(), unread: () => unread(), preferences: vi.fn() },
}));

import { CareView, relativeTime } from "@/components/care/care-view";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { parseSse } from "@/lib/event-stream";
import type { CarePatient } from "@/types/notifications";

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("parseSse", () => {
  it("parses complete events, skips keep-alives and keeps the partial remainder", () => {
    const { events, rest } = parseSse(
      'event: ready\ndata: {"patients":1}\n\n: keep-alive\n\nevent: measurements\ndata: {"patient_id":"p1","count":2}\n\nevent: notifi',
    );
    expect(events).toEqual([
      { type: "ready", data: { patients: 1 } },
      { type: "measurements", data: { patient_id: "p1", count: 2 } },
    ]);
    expect(rest).toBe("event: notifi");
  });

  it("ignores malformed data", () => {
    expect(parseSse("event: x\ndata: {not json\n\n").events).toEqual([]);
  });
});

describe("relativeTime", () => {
  it("describes recent and old times", () => {
    const now = new Date("2026-11-14T12:00:00Z").getTime();
    expect(relativeTime(null, now)).toBe("never");
    expect(relativeTime("2026-11-14T11:59:40Z", now)).toBe("just now");
    expect(relativeTime("2026-11-14T11:30:00Z", now)).toBe("30 min ago");
    expect(relativeTime("2026-11-13T12:00:00Z", now)).toBe("24 h ago");
    expect(relativeTime("2026-11-10T12:00:00Z", now)).toBe("4 days ago");
  });
});

const patient = (over: Partial<CarePatient>): CarePatient => ({
  patient_id: "p1", full_name: "Alex Doe", relationship: "caregiver", last_reading_at: new Date().toISOString(),
  readings_24h: 12, out_of_range_24h: {}, pending_fall_reviews: 0, last_anomaly_flagged_days: null, last_anomaly_at: null,
  unread_notifications: 0, latest_report_id: null, latest_report_title: null, latest_report_at: null,
  includes_simulated: false, ai_consent: true, attention: [], priority: 0, can_write: false, ...over,
});

describe("CareView", () => {
  it("lists patients with what needs attention and patient-scoped links", async () => {
    care.mockResolvedValue({
      generated_at: "2026-11-14T12:00:00Z",
      notice: "Counts of things that may need attention.",
      patients: [
        patient({ patient_id: "p2", full_name: "Blake Roe", priority: 3, pending_fall_reviews: 1, includes_simulated: true,
                  out_of_range_24h: { "Heart rate": 2 },
                  attention: ["1 fall-like event waiting for review", "2 readings outside thresholds in the last 24 hours"] }),
        patient({}),
      ],
    });
    wrap(<CareView />);
    const items = await screen.findAllByRole("listitem", { name: undefined });
    expect(items.length).toBeGreaterThan(0);
    const blake = screen.getByRole("heading", { name: "Blake Roe" }).closest("li")!;
    expect(within(blake).getByText("Needs review")).toBeInTheDocument();
    expect(within(blake).getByText("1 fall-like event waiting for review")).toBeInTheDocument();
    expect(within(blake).getByText("Heart rate: 2")).toBeInTheDocument();
    expect(within(blake).getByText(/simulated data/)).toBeInTheDocument();
    expect(within(blake).getByRole("link", { name: /Fall-like events \(1\)/ })).toHaveAttribute("href", "/fall-detection?patient=p2");
    expect(within(blake).getByRole("link", { name: /Ask the assistant/ })).toHaveAttribute("href", "/assistant?patient=p2");
    const alex = screen.getByRole("heading", { name: "Alex Doe" }).closest("li")!;
    expect(within(alex).getByText("Nothing flagged in the last 24 hours.")).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    care.mockResolvedValue({ generated_at: "2026-11-14T12:00:00Z", notice: "", patients: [] });
    wrap(<CareView />);
    expect(await screen.findByText("No patients have shared data with you yet")).toBeInTheDocument();
  });
});

describe("NotificationBell", () => {
  it("announces the unread count", async () => {
    unread.mockResolvedValue({ unread: 3 });
    wrap(<NotificationBell />);
    expect(await screen.findByText("3")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Notifications: 3 unread/ })).toHaveAttribute("href", "/notifications");
  });
});
