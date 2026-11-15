import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Sparkline } from "@/components/charts/sparkline";
import { EntryForm } from "@/components/monitoring/entry-form";
import { TrendPanel } from "@/components/monitoring/trend-panel";
import { formatValue, localInputToIso } from "@/lib/metrics";
import type { MetricInfo, TrendResponse } from "@/types/health";

const create = vi.fn();
vi.mock("@/services/health", () => ({ healthService: { create: (...a: unknown[]) => create(...a) } }));

const metric = (over: Partial<MetricInfo>): MetricInfo => ({
  type: "heart_rate",
  label: "Heart rate",
  unit: "bpm",
  category: "vital_sign",
  aggregation: "mean",
  plausible_min: 20,
  plausible_max: 250,
  default_low: 50,
  default_high: 110,
  decimals: 0,
  accepted_units: ["bpm"],
  ...over,
});

function wrap(ui: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
}

describe("metric helpers", () => {
  it("formats with the metric precision", () => {
    expect(formatValue(36.66, { decimals: 1 })).toBe("36.7");
    expect(formatValue(null, { decimals: 0 })).toBe("—");
  });
  it("converts datetime-local input to an ISO instant", () => {
    expect(localInputToIso("2026-01-15T08:00")).toBe(new Date(2026, 0, 15, 8, 0).toISOString());
  });
});

describe("Sparkline", () => {
  it("breaks the line at missing days and marks the latest value", () => {
    const { container } = render(<Sparkline values={[60, 62, null, 65, 64, null, null]} />);
    expect(container.querySelectorAll("path")).toHaveLength(2);
    const circles = container.querySelectorAll("circle");
    expect(circles[circles.length - 1].getAttribute("fill")).toBe("var(--chart-line)");
  });
});

const trend = (over: Partial<TrendResponse> = {}): TrendResponse => ({
  patient_id: "p",
  metric: metric({}),
  timezone: "UTC",
  period_start: "2026-11-11",
  period_end: "2026-11-13",
  daily: [
    { date: "2026-11-11", count: 2, value: 70, min: 65, max: 75 },
    { date: "2026-11-12", count: 0, value: null, min: null, max: null },
    { date: "2026-11-13", count: 1, value: 80, min: 80, max: 80 },
  ],
  summary: { count: 3, days_with_data: 2, mean: 73.3, min: 65, max: 80, stdev: 7.6 },
  previous_period_mean: 70,
  change_percent: 4.7,
  latest: { value: 80, measured_at: "2026-11-13T08:00:00Z", source: "simulated", source_label: "Simulated demonstration data" },
  thresholds: { metric_type: "heart_rate", low: 50, high: 110, is_default: true },
  readings_below_low: 0,
  readings_above_high: 0,
  source_counts: { simulated: 3 },
  includes_simulated: true,
  notice: "Trends are informational.",
  generated_at: "2026-11-13T09:00:00Z",
  ...over,
});

describe("TrendPanel", () => {
  it("labels simulated data and offers a table view of every day", async () => {
    render(<TrendPanel trend={trend()} days={3} refetching={false} />);
    expect(screen.getByText(/includes simulated demonstration data/)).toBeInTheDocument();
    expect(screen.getByText("+4.7%")).toBeInTheDocument();
    expect(screen.getByText(/Simulated 3/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(4); // header + 3 days, including the empty one
    expect(rows[2]).toHaveTextContent("—");
  });

  it("shows an empty state when there are no readings", () => {
    render(
      <TrendPanel
        trend={trend({ summary: { count: 0, days_with_data: 0, mean: null, min: null, max: null, stdev: null }, includes_simulated: false })}
        days={30}
        refetching={false}
      />,
    );
    expect(screen.getByText("No heart rate readings in this period")).toBeInTheDocument();
  });
});

describe("EntryForm", () => {
  const metrics = [
    metric({}),
    metric({ type: "systolic_bp", label: "Systolic blood pressure", unit: "mmHg", accepted_units: ["mmHg"] }),
    metric({ type: "diastolic_bp", label: "Diastolic blood pressure", unit: "mmHg", accepted_units: ["mmHg"] }),
    metric({ type: "body_temperature", label: "Body temperature", unit: "°C", decimals: 1, accepted_units: ["°C", "°F"] }),
  ];

  it("validates before saving", async () => {
    wrap(<EntryForm scope={{ patientId: null }} metrics={metrics} initialMetric="heart_rate" />);
    await userEvent.click(screen.getByRole("button", { name: "Save reading" }));
    expect(await screen.findByText("Enter a number.")).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });

  it("saves blood pressure as systolic and diastolic readings", async () => {
    create.mockReset().mockResolvedValue({});
    wrap(<EntryForm scope={{ patientId: "pat-1" }} metrics={metrics} initialMetric="diastolic_bp" />);
    expect(screen.getByLabelText("Measurement")).toHaveValue("systolic_bp");
    await userEvent.type(screen.getByLabelText("Systolic (mmHg)"), "121");
    await userEvent.type(screen.getByLabelText("Diastolic (mmHg)"), "79");
    await userEvent.click(screen.getByRole("button", { name: "Save reading" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(2));
    expect(create.mock.calls[0][0]).toMatchObject({ metric_type: "systolic_bp", value: 121, source: "manual" });
    expect(create.mock.calls[1][0]).toMatchObject({ metric_type: "diastolic_bp", value: 79 });
    expect(create.mock.calls[0][1]).toBe("pat-1");
    expect(await screen.findByText("Reading saved.")).toBeInTheDocument();
  });

  it("offers the metric's alternative units", async () => {
    wrap(<EntryForm scope={{ patientId: null }} metrics={metrics} initialMetric="body_temperature" />);
    const unit = screen.getByLabelText("Unit");
    expect(Array.from((unit as HTMLSelectElement).options).map((o) => o.value)).toEqual(["°C", "°F"]);
  });
});
