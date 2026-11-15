import type { MeasurementSource, MetricInfo } from "@/types/health";

const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });

/** Format a value with the metric's precision; large cumulative values (steps) get grouping. */
export function formatValue(value: number | null | undefined, metric: Pick<MetricInfo, "decimals">): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: metric.decimals,
    maximumFractionDigits: metric.decimals,
  }).format(value);
}

/** One tick style per axis: compact (10K) when the axis reaches 10,000, otherwise full numbers. */
export function axisFormatter(domainMax: number): (value: number) => string {
  const full = new Intl.NumberFormat();
  return Math.abs(domainMax) >= 10_000 ? (v) => compact.format(v) : (v) => full.format(v);
}

export const SOURCE_SHORT: Record<MeasurementSource, string> = {
  device: "Measured",
  manual: "Entered",
  simulated: "Simulated",
  model_estimate: "Estimate",
};

export const SOURCE_TONE: Record<MeasurementSource, "neutral" | "trace" | "warn"> = {
  device: "neutral",
  manual: "neutral",
  simulated: "warn",
  model_estimate: "warn",
};

/** Convert an <input type="datetime-local"> value (device local time) into an ISO string with offset. */
export function localInputToIso(value: string): string {
  return new Date(value).toISOString();
}

export function nowLocalInput(): string {
  const d = new Date();
  d.setSeconds(0, 0);
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60_000).toISOString().slice(0, 16);
}

export const PERIODS = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
  { days: 365, label: "1 year" },
] as const;
