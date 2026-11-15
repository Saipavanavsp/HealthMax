"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { mlService } from "@/services/ml";
import type { ComparisonRow, Evaluations } from "@/types/ml";
import { DataBadge, num, pct, ShareBars, variantLabel } from "./model-metrics";

const FEATURE_LABEL: Record<string, string> = {
  heart_rate_mean: "Heart rate",
  heart_rate_night: "Overnight heart rate",
  body_temperature_mean: "Temperature",
  respiratory_rate_mean: "Respiratory rate",
  spo2_mean: "Blood oxygen",
  systolic_bp_mean: "Systolic pressure",
  diastolic_bp_mean: "Diastolic pressure",
  blood_glucose_mean: "Blood glucose",
  weight_mean: "Weight",
  steps_total: "Steps",
  active_minutes_total: "Active minutes",
  sleep_duration_total: "Sleep",
};

export function ModelEvaluationView() {
  const q = useQuery({ queryKey: ["ml-evaluations"], queryFn: mlService.evaluations, staleTime: 5 * 60_000 });
  return (
    <>
      <PageHeader
        title="Model evaluation"
        description="Every model is compared with a simpler baseline on held-out people. The model in use was chosen on validation data; test results were only reported, never used to choose."
      />
      <p role="note" className="mb-6 max-w-3xl rounded-md border border-line bg-surface px-4 py-3 text-sm">
        These are research results on public or simulated datasets. They are not clinical validation, and real-world accuracy
        will usually be lower. <Link href="/models" className="font-medium text-trace hover:underline">See per-class results and confusion matrices</Link>.
      </p>
      {q.isLoading && <Skeleton className="h-64" />}
      {q.error && <EmptyState title="Evaluations could not be loaded">{q.error.message}</EmptyState>}
      {q.data && (
        <div className="grid gap-6">
          <HarSection ev={q.data.har} />
          <FallSection ev={q.data.fall} />
          <AnomalySection ev={q.data.anomaly} />
        </div>
      )}
    </>
  );
}

const Served = () => <Badge tone="ok">In use</Badge>;
const sentence = (s: string | null) => (s ? `${s[0].toUpperCase()}${s.slice(1)}${s.endsWith(".") ? "" : "."}` : "");

function HarSection({ ev }: { ev: Evaluations["har"] }) {
  if (!ev.available) return <Panel title="Activity recognition"><p className="text-sm text-muted">{ev.reason}</p></Panel>;
  const cross = ev.cross_dataset as Record<string, unknown> | null;
  const wisdm = cross?.wisdm_trained_on_uci as { macro_f1?: number } | undefined;
  const accOnly = cross?.uci_test_acc_only as { macro_f1?: number } | undefined;
  return (
    <Panel title="Activity recognition" description={`Version ${ev.version}. ${sentence(ev.selection)}`}>
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted">{String(ev.dataset.dataset ?? "")} <DataBadge synthetic={false} /></p>
      <ComparisonTable
        rows={ev.comparison}
        served={ev.served}
        columns={[
          { label: "Validation macro F1", get: (r) => pct(r.validation_score) },
          { label: "Test accuracy", get: (r) => pct(r.test.accuracy) },
          { label: "Test macro F1", get: (r) => pct(r.test.macro_f1) },
          { label: "Training time", get: (r) => (r.train_seconds !== null ? `${num(r.train_seconds, 1)} s` : "—") },
        ]}
      />
      {(wisdm || accOnly) && (
        <div className="mt-4 grid gap-1 text-sm text-muted">
          <h3 className="font-semibold text-fg">Robustness checks</h3>
          {accOnly?.macro_f1 !== undefined && <p>Accelerometer only (no gyroscope), same test people: macro F1 {pct(accOnly.macro_f1)}.</p>}
          {wisdm?.macro_f1 !== undefined && (
            <p>Different dataset and phone position (WISDM, trouser pocket), no retraining: macro F1 {pct(wisdm.macro_f1)}. The model does not transfer to other wear positions.</p>
          )}
        </div>
      )}
    </Panel>
  );
}

function FallSection({ ev }: { ev: Evaluations["fall"] }) {
  if (!ev.available) return <Panel title="Fall-like event detection"><p className="text-sm text-muted">{ev.reason}</p></Panel>;
  const ds = ev.dataset as { name?: string; synthetic?: boolean; warning?: string };
  const hasStream = ev.comparison.some((r) => r.stream);
  return (
    <Panel title="Fall-like event detection" description={`Version ${ev.version}. ${sentence(ev.selection)}`}>
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted">{ds.name} <DataBadge synthetic={ds.synthetic} /></p>
      {ds.warning && <p className="mb-3 text-sm text-warn">{ds.warning}</p>}
      <h3 className="mb-2 text-sm font-semibold">Fixed 6-second windows</h3>
      <ComparisonTable
        rows={ev.comparison}
        served={ev.served}
        columns={[
          { label: "Validation F1", get: (r) => pct(r.validation_score) },
          { label: "Sensitivity", get: (r) => pct(r.test.recall_sensitivity) },
          { label: "Specificity", get: (r) => pct(r.test.specificity) },
          { label: "Precision", get: (r) => pct(r.test.precision) },
          { label: "F1", get: (r) => pct(r.test.f1) },
        ]}
      />
      {hasStream && (
        <>
          <h3 className="mb-2 mt-5 text-sm font-semibold">Continuous recordings (as the app scans them)</h3>
          <ComparisonTable
            rows={ev.comparison.filter((r) => r.stream)}
            served={ev.served}
            columns={[
              { label: "Falls detected", get: (r) => (r.stream ? `${r.stream.falls_detected} of ${r.stream.fall_trials}` : "—") },
              { label: "Event sensitivity", get: (r) => pct(r.stream?.event_sensitivity) },
              { label: "False alarms", get: (r) => String(r.stream?.false_alarms ?? "—") },
              { label: "False alarms per hour", get: (r) => num(r.stream?.false_alarms_per_hour) },
            ]}
          />
          <p className="mt-2 text-xs text-muted">{ev.comparison.find((r) => r.stream)?.stream?.note}</p>
        </>
      )}
      <p className="mt-3 text-sm text-muted">In the app, the rules find candidate impacts and the classifier in use scores them; every event still needs a person to review it.</p>
    </Panel>
  );
}

function AnomalySection({ ev }: { ev: Evaluations["anomaly"] }) {
  if (!ev.available) return <Panel title="Unusual-change detection"><p className="text-sm text-muted">{ev.reason}</p></Panel>;
  const contrib = Object.entries(ev.contributing_measurements ?? {}).map(([k, v]) => [FEATURE_LABEL[k] ?? k, v] as [string, number]);
  return (
    <Panel title="Unusual-change detection" description={`Version ${ev.version}. Seeds ${String(ev.protocol.seeds)}.`}>
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted">{ev.dataset.name} <DataBadge synthetic={ev.dataset.synthetic} /></p>
      <p className="mb-3 text-sm text-muted">
        Each simulated patient has {String(ev.protocol.days)} days of data with a documented episode ({String(ev.protocol.episode)}). The last{" "}
        {String(ev.protocol.analysis_days)} complete days are checked against the previous {String(ev.protocol.baseline_days)}.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm tabular-nums">
          <thead className="text-muted">
            <tr className="border-b border-line">
              <th scope="col" className="py-2 pr-4 font-medium">Decision</th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">Episode days found</th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">Episodes noticed</th>
              <th scope="col" className="py-2 pr-4 text-right font-medium">Day precision</th>
              <th scope="col" className="py-2 text-right font-medium">False alarms per 30 normal days</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {Object.entries(ev.results).map(([k, r]) => (
              <tr key={k}>
                <th scope="row" className="py-1.5 pr-4 font-normal">
                  {variantLabel(k)} {k === "ensemble" && <Served />}
                </th>
                <td className="py-1.5 pr-4 text-right">{r.tp}/{r.tp + r.fn} ({pct(r.day_recall, 0)})</td>
                <td className="py-1.5 pr-4 text-right">{pct(r.episode_detection_rate, 0)}</td>
                <td className="py-1.5 pr-4 text-right">{pct(r.day_precision, 0)}</td>
                <td className="py-1.5 text-right">{num(r.false_alarms_per_30_normal_days, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {contrib.length > 0 && (
        <>
          <h3 className="mb-2 mt-5 text-sm font-semibold">Measurements named on detected episode days</h3>
          <ShareBars items={contrib} label="Share of listed deviations on detected episode days, by measurement" />
          {ev.share_from_planted_measurements !== null && (
            <p className="mt-2 text-xs text-muted">
              {pct(ev.share_from_planted_measurements, 0)} of the explanations named a measurement that was actually changed in the planted episode.
            </p>
          )}
        </>
      )}
      <p className="mt-3 text-xs text-muted">{ev.dataset.warning}</p>
    </Panel>
  );
}

function ComparisonTable({
  rows,
  served,
  columns,
}: {
  rows: ComparisonRow[];
  served: string;
  columns: { label: string; get: (r: ComparisonRow) => string }[];
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <thead className="text-muted">
          <tr className="border-b border-line">
            <th scope="col" className="py-2 pr-4 font-medium">Model</th>
            {columns.map((c) => <th key={c.label} scope="col" className="py-2 pr-4 text-right font-medium">{c.label}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.model}>
              <th scope="row" className="py-1.5 pr-4 font-normal">
                <span className="flex flex-wrap items-center gap-2">{variantLabel(r.model)} {r.model === served && <Served />}</span>
                {r.algorithm && <span className="block text-xs text-muted">{r.algorithm}</span>}
              </th>
              {columns.map((c) => <td key={c.label} className="py-1.5 pr-4 text-right">{c.get(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
