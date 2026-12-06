"use client";

import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Plus } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import type { BodyPart } from "@/components/body-explorer/parts";
import { useLive } from "@/components/providers/live-provider";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { formatValue } from "@/lib/metrics";
import { cn, formatDateTime } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { DashboardSummary } from "@/types/api";
import type { MetricType, OverviewItem, TrendResponse } from "@/types/health";

const TrendChart = dynamic(() => import("@/components/charts/trend-chart").then((m) => m.TrendChart), {
  ssr: false,
  loading: () => <Skeleton className="h-56" />,
});

const longDate = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const RANGES = [7, 30, 90] as const;

function greeting(d: Date) {
  const h = d.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function ageFrom(dob: string | null | undefined): number | null {
  if (!dob) return null;
  const b = new Date(`${dob}T00:00:00`);
  const n = new Date();
  let a = n.getFullYear() - b.getFullYear();
  if (n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) a--;
  return a >= 0 && a < 130 ? a : null;
}

/** Patient dashboard heading: the large title, with the profile facts HealthMax actually holds beside it. */
export function DashboardTitle({ data, byType, className }: { data: DashboardSummary; byType: Map<string, OverviewItem>; className?: string }) {
  const { status } = useLive();
  const now = new Date();
  const firstName = data.user.full_name.split(" ")[0];
  const p = data.user.patient_profile;
  const weight = byType.get("weight");
  const age = ageFrom(p?.date_of_birth);
  // Only recorded values; a fact that is not set is left out, never guessed.
  const facts = [
    age !== null && { label: "Age", value: String(age), unit: "yrs" },
    p?.height_cm && { label: "Height", value: String(Math.round(p.height_cm)), unit: "cm" },
    weight?.latest && { label: weight.latest.source === "simulated" ? "Weight (simulated)" : "Weight", value: formatValue(weight.latest.value, weight.metric), unit: "kg" },
  ].filter(Boolean) as { label: string; value: string; unit: string }[];

  return (
    <section aria-labelledby="welcome-heading" className={cn("min-w-0", className)}>
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
        {/* The page heading is the personal greeting; the large display line below is the product title. */}
        <h1 id="welcome-heading" className="font-sans text-sm font-medium text-fg">{greeting(now)}, {firstName}</h1>
        <span aria-hidden>·</span>
        <time dateTime={now.toISOString().slice(0, 10)}>{longDate.format(now)}</time>
        <span aria-hidden>·</span>
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className={status === "live" ? "size-1.5 rounded-full bg-ok" : "size-1.5 rounded-full bg-muted"} />
          {status === "live" ? "Live" : "Reconnecting"}
        </span>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-8 gap-y-5">
        <p className="font-display text-5xl leading-[0.94] font-light tracking-[-0.03em] sm:text-7xl xl:text-[5rem]">
          Medical<br />Dashboard
        </p>
        {facts.length > 0 ? (
          <dl className="flex flex-wrap gap-6 sm:gap-8">
            {facts.map((f) => (
              <div key={f.label} className="text-center">
                <dd className="font-display text-3xl font-light tracking-tight tabular-nums sm:text-[2.125rem]">
                  {f.value}<span className="ml-0.5 text-lg text-muted">{f.unit}</span>
                </dd>
                <dt className="mt-1 text-[11px] font-medium text-muted">{f.label}</dt>
              </div>
            ))}
          </dl>
        ) : (
          <p className="max-w-44 text-sm text-muted">
            <Link href="/settings" className="font-medium text-trace hover:underline">Add your date of birth and height</Link> to see them here.
          </p>
        )}
      </div>
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <Button asChild>
          <Link href="/monitoring#readings"><Plus className="size-4" aria-hidden /> Add a reading</Link>
        </Button>
        <Button asChild variant="secondary">
          <Link href="/assistant">Ask the assistant <ArrowUpRight className="size-4" aria-hidden /></Link>
        </Button>
        <span className="ml-auto text-xs text-muted">Data last loaded {formatDateTime(data.generated_at)}.</span>
      </div>
    </section>
  );
}

const SECONDARY: { type: MetricType; label: string }[] = [
  { type: "heart_rate", label: "Heart rate" },
  { type: "spo2", label: "Blood oxygen" },
  { type: "systolic_bp", label: "Blood pressure" },
  { type: "respiratory_rate", label: "Breathing" },
  { type: "body_temperature", label: "Temperature" },
  { type: "sleep_duration", label: "Sleep" },
  { type: "weight", label: "Weight" },
];

function TrendBlock({ query, days, height }: { query: { data?: TrendResponse; error: unknown; isFetching: boolean; isPlaceholderData: boolean }; days: number; height: string }) {
  const t = query.data;
  if (query.error) return <ErrorState title="This trend could not be loaded">Refresh the page to try again.</ErrorState>;
  if (!t) return <Skeleton className={height} />;
  if (t.summary.count === 0) return <EmptyState title={`No ${t.metric.label.toLowerCase()} readings in the past ${days} days`}>Add readings in Health monitoring.</EmptyState>;
  const change = t.change_percent;
  return (
    <div className={cn("transition-opacity", query.isFetching && query.isPlaceholderData && "opacity-60")}>
      <dl className="mb-2 flex flex-wrap items-end gap-x-8 gap-y-2">
        <div>
          <dt className="text-xs text-muted">{t.metric.aggregation === "sum" ? "Average per day" : "Average"}</dt>
          <dd className="text-3xl font-bold tracking-tight tabular-nums">
            {formatValue(t.summary.mean, t.metric)} <span className="text-sm font-medium text-muted">{t.metric.unit}</span>
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Previous {days} days</dt>
          <dd className="text-sm">
            {t.previous_period_mean === null ? <span className="text-muted">No earlier data to compare</span> : (
              <>
                {formatValue(t.previous_period_mean, t.metric)} {t.metric.unit}
                {change !== null && <span className="ml-1.5 text-muted">({change > 0 ? "+" : ""}{change}%)</span>}
              </>
            )}
          </dd>
        </div>
      </dl>
      {t.includes_simulated && <p className="-mt-1 mb-2"><Badge tone="warn">Simulated demo data</Badge></p>}
      <TrendChart trend={t} height={height} />
    </div>
  );
}

const TREND_TITLE: Partial<Record<MetricType, string>> = { heart_rate: "Heart rate", spo2: "Blood oxygen", sleep_duration: "Sleep", steps: "Steps" };

/**
 * Trends for the body part chosen on the stage (heart: heart rate), with a second vital sign below it.
 * A part HealthMax records nothing for shows "No data available yet" instead of a chart.
 */
export function VitalsTrends({ part }: { part: BodyPart }) {
  const primary: MetricType | null = part.metrics[0] ?? null;
  const [days, setDays] = useState<number>(30);
  const [chosen, setChosen] = useState<MetricType>("spo2");
  const options = SECONDARY.filter((s) => s.type !== primary);
  const secondary = options.some((o) => o.type === chosen) ? chosen : options[0].type;
  const main = useQuery({
    queryKey: ["trend", null, primary, days],
    queryFn: () => healthService.trend({ patientId: null, metric: primary!, days }),
    placeholderData: keepPreviousData,
    enabled: primary !== null,
  });
  const sec = useQuery({ queryKey: ["trend", null, secondary, days], queryFn: () => healthService.trend({ patientId: null, metric: secondary, days }), placeholderData: keepPreviousData });
  return (
    <Panel
      variant="glass"
      title={`${primary ? (TREND_TITLE[primary] ?? part.label) : part.label} trends`}
      description="Coloured zones come from your own highlight thresholds. They are reminders, not medical limits."
      actions={<Segmented label="Date range" options={RANGES.map((d) => ({ value: d, label: `${d} days` }))} value={days} onChange={setDays} />}
    >
      {primary ? (
        <TrendBlock query={main} days={days} height="h-56" />
      ) : (
        <EmptyState title="No data available yet">{part.summary}</EmptyState>
      )}
      <div className="mt-6 border-t border-line pt-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-base font-semibold">Other vital signs</h3>
          <Segmented label="Vital sign" options={options.map((s) => ({ value: s.type, label: s.label }))} value={secondary} onChange={setChosen} />
        </div>
        <TrendBlock query={sec} days={days} height="h-44" />
      </div>
      <Link href="/monitoring" className="mt-4 inline-block text-sm font-medium text-trace hover:underline">Open full reading history</Link>
    </Panel>
  );
}

type Status = { label: "Normal" | "Low" | "High" | "No threshold"; tone: "ok" | "warn" | "danger" | "neutral" };

function rowStatus(values: { v: number | null; t: TrendResponse | undefined }[]): Status {
  let any = false;
  let high = false;
  let low = false;
  for (const { v, t } of values) {
    if (v === null || !t) continue;
    const { low: lo, high: hi } = t.thresholds;
    if (lo === null && hi === null) continue;
    any = true;
    if (hi !== null && v > hi) high = true;
    if (lo !== null && v < lo) low = true;
  }
  if (!any) return { label: "No threshold", tone: "neutral" };
  if (high) return { label: "High", tone: "danger" };
  if (low) return { label: "Low", tone: "warn" };
  return { label: "Normal", tone: "ok" };
}

/** Daily vital signs table (last 7 days) from the trend endpoint; status compares daily averages with your thresholds. */
export function VitalsTable() {
  const metrics: MetricType[] = ["heart_rate", "systolic_bp", "diastolic_bp", "spo2"];
  const qs = useQueries({ queries: metrics.map((metric) => ({ queryKey: ["trend", null, metric, 7], queryFn: () => healthService.trend({ patientId: null, metric, days: 7 }) })) });
  const [hr, sys, dia, spo2] = qs.map((q) => q.data);
  const loading = qs.some((q) => q.isLoading);
  const error = qs.some((q) => q.error);
  const days = [...(hr?.daily ?? [])].reverse();
  const at = (t: TrendResponse | undefined, date: string) => t?.daily.find((d) => d.date === date)?.value ?? null;
  const simulated = qs.some((q) => q.data?.includes_simulated);
  const hasAny = days.some((d) => [hr, sys, spo2].some((t) => at(t, d.date) !== null));
  return (
    <Panel
      variant="glass"
      title="Vital signs"
      description="Daily averages for the past 7 days. Status compares them with your highlight thresholds; it is informational, not a diagnosis."
      actions={simulated ? <Badge tone="warn">Simulated demo data</Badge> : undefined}
    >
      {error ? <ErrorState title="Vital signs could not be loaded" /> : loading ? <Skeleton className="h-56" /> : !hasAny ? (
        <EmptyState title="No vital signs recorded in the past 7 days">Add readings in Health monitoring.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm tabular-nums">
            <caption className="sr-only">Daily vital signs, newest first</caption>
            <thead className="text-xs text-muted">
              <tr className="border-b border-line">
                <th scope="col" className="py-2.5 pr-4 font-medium">Date</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">HR (bpm)</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">mmHg</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">SpO₂ (%)</th>
                <th scope="col" className="py-2.5 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {days.map((d) => {
                const h = at(hr, d.date);
                const s = at(sys, d.date);
                const di = at(dia, d.date);
                const o = at(spo2, d.date);
                if (h === null && s === null && o === null) return null;
                const st = rowStatus([{ v: h, t: hr }, { v: s, t: sys }, { v: di, t: dia }, { v: o, t: spo2 }]);
                return (
                  <tr key={d.date}>
                    <th scope="row" className="py-3 pr-4 font-medium whitespace-nowrap">{dayFmt.format(new Date(`${d.date}T00:00:00Z`))}</th>
                    <td className="py-3 pr-4 text-right">{hr ? formatValue(h, hr.metric) : "—"}</td>
                    <td className="py-3 pr-4 text-right">{s !== null && di !== null && sys && dia ? `${formatValue(s, sys.metric)}/${formatValue(di, dia.metric)}` : "—"}</td>
                    <td className="py-3 pr-4 text-right">{spo2 ? formatValue(o, spo2.metric) : "—"}</td>
                    <td className="py-3"><Badge tone={st.tone}>{st.label}</Badge></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
