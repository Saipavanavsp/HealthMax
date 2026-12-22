"use client";

import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import { axisFormatter, formatValue } from "@/lib/metrics";
import type { DailyPoint, TrendResponse } from "@/types/health";

const dayFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const longDayFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });

// Dates are calendar days in the patient's zone ("2026-11-13"); format them as UTC so they don't shift.
const asDate = (d: string) => new Date(`${d}T00:00:00Z`);

interface Row {
  date: string;
  value: number | null;
  range: [number, number] | null;
  count: number;
}

function toRows(daily: DailyPoint[]): Row[] {
  return daily.map((d) => ({
    date: d.date,
    value: d.value,
    range: d.min !== null && d.max !== null ? [d.min, d.max] : null,
    count: d.count,
  }));
}

function ChartTooltip({ active, payload, trend }: TooltipContentProps<number, string> & { trend: TrendResponse }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as Row;
  const m = trend.metric;
  const isSum = m.aggregation === "sum";
  return (
    <div className="rounded-xl border border-line bg-bg px-3 py-2 text-sm shadow-card">
      <p className="font-medium">{longDayFmt.format(asDate(row.date))}</p>
      {row.count === 0 ? (
        <p className="text-muted">No readings</p>
      ) : (
        <>
          <p>
            {isSum ? "Total" : "Average"}: <span className="font-semibold">{formatValue(row.value, m)}</span> {m.unit}
          </p>
          {!isSum && row.range && (
            <p className="text-muted">
              Range {formatValue(row.range[0], m)} to {formatValue(row.range[1], m)} {m.unit}
            </p>
          )}
          <p className="text-muted">
            {row.count} {row.count === 1 ? "reading" : "readings"}
          </p>
        </>
      )}
    </div>
  );
}

/**
 * Daily trend for one metric.
 * - Point metrics (heart rate, SpO2...): 2px line = daily average, 10% wash = daily min-max range.
 * - Cumulative metrics (steps, sleep): one bar per day = daily total.
 * Days without readings are gaps, never interpolated. Threshold lines are dashed and labelled.
 */
export function TrendChart({ trend, height = "h-72" }: { trend: TrendResponse; height?: string }) {
  const rows = toRows(trend.daily);
  const m = trend.metric;
  const isSum = m.aggregation === "sum";
  // Heart rate carries the brand red; every other measurement stays in neutral ink.
  const line = m.type === "heart_rate" ? "var(--accent)" : "var(--chart-line)";
  const { low, high } = trend.thresholds;
  const values = rows.flatMap((r) => (r.range ? r.range : r.value !== null ? [r.value] : []));
  const lo = Math.min(...values, ...(low !== null ? [low] : []));
  const hi = Math.max(...values, ...(high !== null ? [high] : []));
  const pad = (hi - lo) * 0.1 || 1;
  const domain: [number, number] = isSum ? [0, Math.ceil(hi + pad)] : [Math.floor(lo - pad), Math.ceil(hi + pad)];
  const dense = rows.length > 45;

  return (
    <figure className="w-full">
    <div className={`${height} w-full`} role="img" aria-label={`${m.label} daily ${isSum ? "totals" : "averages"} chart`}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 12, right: 76, bottom: 4, left: 0 }}>
          <defs>
            <linearGradient id="hm-zone-ok-grad" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="var(--zone-ok)" stopOpacity="0.04" />
              <stop offset="50%" stopColor="var(--zone-ok)" stopOpacity="0.16" />
              <stop offset="100%" stopColor="var(--zone-ok)" stopOpacity="0.04" />
            </linearGradient>
            <linearGradient id="hm-zone-high-grad" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="var(--zone-high)" stopOpacity="0.04" />
              <stop offset="50%" stopColor="var(--zone-high)" stopOpacity="0.16" />
              <stop offset="100%" stopColor="var(--zone-high)" stopOpacity="0.04" />
            </linearGradient>
            <linearGradient id="hm-zone-low-grad" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="var(--zone-low)" stopOpacity="0.04" />
              <stop offset="50%" stopColor="var(--zone-low)" stopOpacity="0.14" />
              <stop offset="100%" stopColor="var(--zone-low)" stopOpacity="0.04" />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" strokeWidth={1} />
          <XAxis
            dataKey="date"
            tickFormatter={(d: string) => dayFmt.format(asDate(d))}
            tick={{ fill: "var(--muted)", fontSize: 12 }}
            tickLine={false}
            axisLine={{ stroke: "var(--chart-grid)" }}
            minTickGap={24}
          />
          <YAxis
            domain={domain}
            tickFormatter={axisFormatter(domain[1])}
            tick={{ fill: "var(--muted)", fontSize: 12 }}
            tickLine={false}
            axisLine={false}
            width={52}
            className="tabular-nums"
          />
          <Tooltip
            content={(props) => <ChartTooltip {...(props as TooltipContentProps<number, string>)} trend={trend} />}
            cursor={isSum ? { fill: "var(--chart-grid)", opacity: 0.6 } : { stroke: "var(--muted)", strokeWidth: 1 }}
            isAnimationActive={false}
          />
          {/* Coloured zones from the patient's own highlight thresholds (informational, not clinical limits). */}
          {!isSum && (low !== null || high !== null) && (
            <ReferenceArea y1={low ?? domain[0]} y2={high ?? domain[1]} fill="url(#hm-zone-ok-grad)" stroke="none" ifOverflow="hidden" />
          )}
          {!isSum && high !== null && high < domain[1] && (
            <ReferenceArea y1={high} y2={domain[1]} fill="url(#hm-zone-high-grad)" stroke="none" ifOverflow="hidden" />
          )}
          {!isSum && low !== null && low > domain[0] && (
            <ReferenceArea y1={domain[0]} y2={low} fill="url(#hm-zone-low-grad)" stroke="none" ifOverflow="hidden" />
          )}
          {low !== null && (
            <ReferenceLine
              y={low}
              stroke="var(--muted)"
              strokeDasharray="4 4"
              label={{ value: `Low ${formatValue(low, m)}`, position: "right", fill: "var(--muted)", fontSize: 12 }}
            />
          )}
          {high !== null && (
            <ReferenceLine
              y={high}
              stroke="var(--muted)"
              strokeDasharray="4 4"
              label={{ value: `High ${formatValue(high, m)}`, position: "right", fill: "var(--muted)", fontSize: 12 }}
            />
          )}
          {isSum ? (
            <Bar dataKey="value" fill={line} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
          ) : (
            <>
              <Area
                type="monotone"
                dataKey="range"
                stroke="none"
                fill="var(--chart-band)"
                fillOpacity={0.45}
                connectNulls={false}
                isAnimationActive={false}
                activeDot={false}
              />
              <Line
                type="monotone"
                dataKey="value"
                stroke={line}
                strokeWidth={2.25}
                strokeLinejoin="round"
                strokeLinecap="round"
                connectNulls={false}
                dot={dense ? false : { r: 3, fill: line, stroke: "var(--bg)", strokeWidth: 2 }}
                activeDot={{ r: 5, fill: line, stroke: "var(--bg)", strokeWidth: 2 }}
                isAnimationActive={false}
              />
            </>
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
    <figcaption className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      {isSum ? (
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: line }} /> Daily total</span>
      ) : (
        <>
          <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 rounded-full" style={{ background: line }} /> Daily average</span>
          <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-4 rounded-sm bg-mist/60" /> Lowest to highest that day</span>
        </>
      )}
      {(low !== null || high !== null) && (
        <>
          <span className="inline-flex items-center gap-1.5"><span aria-hidden className="w-4 border-t border-dashed border-muted" /> Your highlight thresholds (informational)</span>
          {!isSum && (
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: "var(--zone-ok)", opacity: 0.5 }} /> within
              <span aria-hidden className="ml-1 h-2.5 w-2.5 rounded-sm" style={{ background: "var(--zone-high)", opacity: 0.5 }} /> above
              <span aria-hidden className="ml-1 h-2.5 w-2.5 rounded-sm" style={{ background: "var(--zone-low)", opacity: 0.5 }} /> below
            </span>
          )}
        </>
      )}
      <span>Gaps are days without readings.</span>
    </figcaption>
    </figure>
  );
}

/** Table twin of the chart: every value is readable without hover or colour. */
export function TrendTable({ trend }: { trend: TrendResponse }) {
  const m = trend.metric;
  const isSum = m.aggregation === "sum";
  const rows = [...trend.daily].reverse();
  return (
    <div className="max-h-80 overflow-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <caption className="sr-only">{m.label} by day</caption>
        <thead className="sticky top-0 bg-bg text-muted">
          <tr className="border-b border-line">
            <th className="py-2 pr-4 font-medium">Day</th>
            <th className="py-2 pr-4 text-right font-medium">{isSum ? "Total" : "Average"} ({m.unit})</th>
            {!isSum && <th className="py-2 pr-4 text-right font-medium">Lowest</th>}
            {!isSum && <th className="py-2 pr-4 text-right font-medium">Highest</th>}
            <th className="py-2 text-right font-medium">Readings</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((d) => (
            <tr key={d.date}>
              <td className="py-1.5 pr-4">{longDayFmt.format(asDate(d.date))}</td>
              <td className="py-1.5 pr-4 text-right">{formatValue(d.value, m)}</td>
              {!isSum && <td className="py-1.5 pr-4 text-right">{formatValue(d.min, m)}</td>}
              {!isSum && <td className="py-1.5 pr-4 text-right">{formatValue(d.max, m)}</td>}
              <td className="py-1.5 text-right text-muted">{d.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
