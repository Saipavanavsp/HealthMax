"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { FormError, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDate, formatDateTime } from "@/lib/utils";
import { mlService } from "@/services/ml";
import type { AnomalyDay, AnomalyRun } from "@/types/ml";

const METHOD_LABEL: Record<string, string> = {
  robust_z: "Robust z-score (statistical)",
  isolation_forest: "Isolation Forest (machine learning)",
  autoencoder: "Autoencoder (machine learning)",
};
const FEATURE_LABEL: Record<string, string> = {
  heart_rate_mean: "heart rate",
  heart_rate_night: "overnight heart rate",
  spo2_mean: "blood oxygen",
  body_temperature_mean: "temperature",
  respiratory_rate_mean: "respiratory rate",
  systolic_bp_mean: "systolic pressure",
  diastolic_bp_mean: "diastolic pressure",
  blood_glucose_mean: "blood glucose",
  weight_mean: "weight",
  steps_total: "steps",
  active_minutes_total: "active minutes",
  sleep_duration_total: "sleep",
};
const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", timeZone: "UTC" });
const asDate = (d: string) => new Date(`${d}T00:00:00Z`);

export function AnomalyView() {
  const scope = usePatientScope();
  const qc = useQueryClient();
  const [analysisDays, setAnalysisDays] = useState(14);
  const [baselineDays, setBaselineDays] = useState(42);
  const [selected, setSelected] = useState<string | null>(null);
  const history = useQuery({
    queryKey: ["anomaly-history", scope.patientId],
    queryFn: () => mlService.anomalyHistory(scope.patientId),
    enabled: scope.ready && !scope.noPatients,
  });
  const latestId = selected ?? history.data?.items[0]?.id ?? null;
  const run = useQuery({ queryKey: ["anomaly-run", latestId], queryFn: () => mlService.anomalyRun(latestId!), enabled: !!latestId });
  const analyze = useMutation({
    mutationFn: () => mlService.analyze({ analysis_days: analysisDays, baseline_days: baselineDays }, scope.patientId),
    onSuccess: (r) => {
      qc.setQueryData(["anomaly-run", r.id], r);
      setSelected(r.id);
      void qc.invalidateQueries({ queryKey: ["anomaly-history"] });
      void qc.invalidateQueries({ queryKey: ["dashboard-insights"] });
    },
  });

  if (!scope.user) return null;
  return (
    <>
      <PageHeader
        title="Unusual changes"
        description="Compares recent days with this person's own baseline and explains which measurements moved, and by how much."
      />
      {!scope.isPatient && scope.patients.length > 0 && (
        <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>
      )}
      {scope.noPatients ? (
        <NoPatients />
      ) : (
        <div className="grid gap-6">
          <Panel title="Run an analysis">
            <form className="flex flex-wrap items-end gap-4" onSubmit={(e) => { e.preventDefault(); analyze.mutate(); }} aria-label="Run an analysis">
              <label className="grid gap-1.5 text-sm font-medium">
                Recent period to check
                <Select className="w-44" value={analysisDays} onChange={(e) => setAnalysisDays(Number(e.target.value))}>
                  <option value={7}>Last 7 days</option>
                  <option value={14}>Last 14 days</option>
                  <option value={30}>Last 30 days</option>
                </Select>
              </label>
              <label className="grid gap-1.5 text-sm font-medium">
                Compare with the previous
                <Select className="w-44" value={baselineDays} onChange={(e) => setBaselineDays(Number(e.target.value))}>
                  <option value={28}>28 days</option>
                  <option value={42}>42 days</option>
                  <option value={90}>90 days</option>
                </Select>
              </label>
              <Button type="submit" loading={analyze.isPending}>Analyse</Button>
            </form>
            {scope.consent === false && (
              <p className="mt-3 text-sm text-muted">
                AI analysis consent is off, so only the statistical check runs. The machine-learning checks need consent in Settings.
              </p>
            )}
            <FormError message={analyze.error ? (analyze.error instanceof ApiError ? analyze.error.message : "Analysis failed.") : null} />
          </Panel>

          {run.data ? <RunResult run={run.data} /> : !history.isLoading && <EmptyState title="No analyses yet">Run an analysis to compare recent days with the baseline.</EmptyState>}

          {history.data && history.data.items.length > 1 && (
            <Panel title="Earlier analyses">
              <ul className="divide-y divide-line text-sm">
                {history.data.items.map((h) => (
                  <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>
                      {formatDateTime(h.created_at)}: {h.analysis_start ? `${formatDate(h.analysis_start)} to ${formatDate(h.analysis_end)}` : "no data"}
                    </span>
                    <span className="flex items-center gap-3">
                      <span className="text-muted">{h.flagged_days} unusual {h.flagged_days === 1 ? "day" : "days"}</span>
                      <Button size="sm" variant="ghost" onClick={() => setSelected(h.id)} aria-pressed={h.id === latestId}>View</Button>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      )}
    </>
  );
}

function DayCell({ d }: { d: AnomalyDay }) {
  return (
    <li
      className={`flex flex-col items-center gap-1 rounded-md border px-2 py-2 text-xs ${d.flagged ? "border-warn/50 bg-warn/10" : "border-line"}`}
      title={d.flagged ? `Unusual (${d.confidence} confidence)` : "Typical"}
    >
      <span className="text-muted">{dayFmt.format(asDate(d.date))}</span>
      {d.flagged ? <AlertTriangle className="size-4 text-warn" aria-hidden /> : <Check className="size-4 text-muted" aria-hidden />}
      <span className={d.flagged ? "font-semibold" : "text-muted"}>{d.flagged ? "Unusual" : "Typical"}</span>
    </li>
  );
}

/** Per-day scores from each method, next to the threshold each was compared with. */
function DayScores({ run }: { run: AnomalyRun }) {
  if (!run.days.length) return null;
  const t = run.thresholds;
  const over = (v: number | null, thr: number | undefined) => v !== null && thr !== undefined && v > thr;
  return (
    <div className="mt-2 max-h-80 overflow-auto">
      <table className="w-full text-left text-sm tabular-nums">
        <caption className="sr-only">Daily scores from each method</caption>
        <thead className="sticky top-0 bg-bg">
          <tr className="border-b border-line">
            <th scope="col" className="py-2 pr-4 font-medium">Day</th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">Largest robust z</th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">Isolation Forest score</th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">Autoencoder error</th>
            <th scope="col" className="py-2 font-medium">Result</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {run.days.map((d) => (
            <tr key={d.date}>
              <th scope="row" className="py-1.5 pr-4 font-normal">{formatDate(d.date)}</th>
              <td className={`py-1.5 pr-4 text-right ${d.robust_z_max !== null && Math.abs(d.robust_z_max) >= 3.5 ? "font-semibold text-fg" : ""}`}>{d.robust_z_max?.toFixed(1) ?? "—"}</td>
              <td className={`py-1.5 pr-4 text-right ${over(d.if_score, t.isolation_forest) ? "font-semibold text-fg" : ""}`}>{d.if_score?.toFixed(3) ?? "—"}</td>
              <td className={`py-1.5 pr-4 text-right ${over(d.ae_error, t.autoencoder) ? "font-semibold text-fg" : ""}`}>{d.ae_error?.toFixed(3) ?? "—"}</td>
              <td className="py-1.5">{d.flagged ? "Unusual" : "Typical"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs">Bold values are past that method&apos;s threshold.</p>
    </div>
  );
}

function RunResult({ run }: { run: AnomalyRun }) {
  const flagged = run.days.filter((d) => d.flagged);
  return (
    <Panel
      title={run.analysis_start ? `${formatDate(run.analysis_start)} to ${formatDate(run.analysis_end)}` : "Analysis"}
      description={
        run.baseline_days
          ? `Compared with ${run.baseline_days} baseline days (${formatDate(run.baseline_start)} to ${formatDate(run.baseline_end)}).`
          : "Not enough earlier data for a baseline."
      }
    >
      {run.includes_simulated && (
        <p className="mb-4 flex items-start gap-2 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm">
          <Badge tone="warn">Simulated</Badge><span>This analysis includes simulated demonstration data.</span>
        </p>
      )}
      {run.days.length > 0 && (
        <ol className="mb-5 grid grid-cols-4 gap-2 sm:grid-cols-7" aria-label="Day by day result">
          {run.days.map((d) => <DayCell key={d.date} d={d} />)}
        </ol>
      )}
      {flagged.length === 0 ? (
        <p className="text-sm">
          {run.methods_run.length ? "No day stood out from the baseline." : "The analysis could not run."}
        </p>
      ) : (
        <ul className="grid gap-4">
          {flagged.map((d) => (
            <li key={d.date} className="rounded-md border border-line p-4">
              <p className="flex flex-wrap items-center gap-2 font-medium">
                {formatDate(d.date)}
                <Badge tone="warn">{d.severity === "none" ? "Unusual" : `${d.severity[0].toUpperCase()}${d.severity.slice(1)} change`}</Badge>
                <span className="text-sm font-normal text-muted">{d.confidence} confidence; flagged by {d.methods_flagged.map((m) => METHOD_LABEL[m] ?? m).join(", ")}</span>
              </p>
              {d.deviations.length > 0 ? (
                <ul className="mt-2 grid gap-1 text-sm">
                  {d.deviations.map((x) => <li key={x.feature}>{x.text}</li>)}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-muted">No single measurement stood out; the combination of values was unusual.</p>
              )}
              {d.missing_features.length > 0 && (
                <p className="mt-2 text-xs text-muted">No data that day for: {d.missing_features.map((f) => FEATURE_LABEL[f] ?? f).join(", ")}.</p>
              )}
            </li>
          ))}
        </ul>
      )}
      <details className="mt-5 text-sm">
        <summary className="cursor-pointer font-medium">How this was calculated</summary>
        <div className="mt-2 grid gap-2 text-muted">
          <p>Methods run: {run.methods_run.length ? run.methods_run.map((m) => METHOD_LABEL[m] ?? m).join(", ") : "none"}.</p>
          {Object.entries(run.methods_skipped).map(([m, why]) => <p key={m}>{METHOD_LABEL[m] ?? m} not run: {why}.</p>)}
          <p>Measurements used: {run.features_used.map((f) => FEATURE_LABEL[f] ?? f).join(", ") || "none"}.</p>
          {Object.keys(run.features_skipped).length > 0 && (
            <p>Not used (too little baseline data): {Object.keys(run.features_skipped).map((f) => FEATURE_LABEL[f] ?? f).join(", ")}.</p>
          )}
          <p>A day counts as unusual when a measurement is at least 3.5 robust standard deviations from its baseline median, or when two methods agree.</p>
          {(run.thresholds.isolation_forest !== undefined || run.thresholds.autoencoder !== undefined) && (
            <p>
              Machine-learning thresholds were set from the highest score on {run.thresholds.validation_days ?? "the later"} held-out baseline days
              {run.thresholds.isolation_forest !== undefined && `: Isolation Forest ${run.thresholds.isolation_forest.toFixed(3)}`}
              {run.thresholds.autoencoder !== undefined && `, autoencoder ${run.thresholds.autoencoder.toFixed(3)}`}.
            </p>
          )}
          <DayScores run={run} />
          <p>Only complete days are analysed, so today is left out until it has ended.</p>
        </div>
      </details>
      <p className="mt-4 text-xs text-muted">{run.notice}</p>
    </Panel>
  );
}
