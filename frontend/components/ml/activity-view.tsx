"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";
import { mlService } from "@/services/ml";
import type { Activity, ActivityPredictResponse, DemoRecordingInfo } from "@/types/ml";
import { ConsentNotice, ModelCard, SignalSource } from "./shared";

export const ACTIVITY_LABEL: Record<Activity, string> = {
  walking: "Walking",
  walking_upstairs: "Walking upstairs",
  walking_downstairs: "Walking downstairs",
  sitting: "Sitting",
  standing: "Standing",
  lying: "Lying down",
};
const LANES: Activity[] = ["walking", "walking_upstairs", "walking_downstairs", "standing", "sitting", "lying"];
const clock = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const fmtS = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

export function ActivityView() {
  const scope = usePatientScope();
  const qc = useQueryClient();
  const [result, setResult] = useState<{ res: ActivityPredictResponse; sample: DemoRecordingInfo | null } | null>(null);
  const [model, setModel] = useState("primary");
  const samples = useQuery({ queryKey: ["activity-samples"], queryFn: mlService.activitySamples, retry: false });
  const history = useQuery({
    queryKey: ["activity-history", scope.patientId],
    queryFn: () => mlService.activityHistory(scope.patientId),
    enabled: scope.ready && !scope.noPatients,
  });
  const run = useMutation({
    mutationFn: ({ payload }: { payload: Parameters<typeof mlService.predictActivity>[0]; sample: DemoRecordingInfo | null }) =>
      mlService.predictActivity({ ...payload, model }, scope.patientId),
    onSuccess: (res, vars) => {
      setResult({ res, sample: vars.sample });
      void qc.invalidateQueries({ queryKey: ["activity-history"] });
    },
  });

  if (!scope.user) return null;
  return (
    <>
      <PageHeader
        title="Activity recognition"
        description="Estimates what someone was doing (walking, using stairs, sitting, standing or lying down) from phone motion sensors, in 2.56-second windows."
      />
      {!scope.isPatient && scope.patients.length > 0 && (
        <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>
      )}
      {scope.noPatients ? (
        <NoPatients />
      ) : (
        <div className="grid gap-6">
          {scope.consent === false && (
            <ConsentNotice feature="Activity recognition uses a machine-learning model, so it only runs with your consent." />
          )}
          {scope.canWrite && scope.consent !== false && (
            <Panel title="Analyse a recording">
              {samples.error && <FormError message="Demo recordings are not available until the model is trained." />}
              <SignalSource
                samples={samples.data}
                loadSample={(id) => mlService.activitySample(id).then((r) => ({ ...r, gyro: r.gyro ?? null }))}
                requireGyro
                busy={run.isPending}
                submitLabel="Recognise activities"
                onSubmit={(payload, sample) => run.mutate({ payload, sample })}
              />
              <label className="mt-4 flex items-center gap-2 text-sm">
                Model
                <select className="h-8 rounded-xl border border-line bg-bg px-2" value={model} onChange={(e) => setModel(e.target.value)}>
                  <option value="primary">Recommended (best on validation participants)</option>
                  <option value="feature_model">Feature-based gradient boosting</option>
                  <option value="cnn">1-D convolutional network</option>
                  <option value="cnn_lstm">CNN-LSTM (convolution + recurrent)</option>
                </select>
              </label>
              <FormError message={run.error ? (run.error instanceof ApiError ? run.error.message : "Analysis failed.") : null} />
            </Panel>
          )}
          {result && <ActivityResult res={result.res} sample={result.sample} />}
          <ModelCard name="har" />
          <Panel title="Previous analyses">
            {history.data && history.data.items.length === 0 && <EmptyState title="No activity analyses yet" />}
            {history.data && history.data.items.length > 0 && (
              <ul className="divide-y divide-line text-sm">
                {history.data.items.map((h) => (
                  <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>
                      {formatDateTime(h.recorded_at)}, {Math.round(h.duration_s)} s
                      <span className="ml-2"><Badge tone={h.source === "device" ? "neutral" : "warn"}>{h.source === "public_dataset" ? "Public dataset" : h.source === "simulated" ? "Simulated" : "Device"}</Badge></span>
                    </span>
                    <span className="text-muted">
                      Mostly {h.dominant_activity ? ACTIVITY_LABEL[h.dominant_activity].toLowerCase() : "—"}, model {h.model_variant} {h.model_version}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}

function ActivityResult({ res, sample }: { res: ActivityPredictResponse; sample: DemoRecordingInfo | null }) {
  const [view, setView] = useState<"timeline" | "table">("timeline");
  const total = res.duration_s;
  const segments = sample?.segments ?? null;
  const truthAt = (t: number) => segments?.find((s) => t >= s.start_s && t < s.end_s)?.label;
  const agree = segments
    ? res.windows.filter((w) => truthAt((w.start_s + w.end_s) / 2) === w.label).length / res.windows.length
    : null;

  return (
    <Panel
      title="Result"
      description={`${res.windows.length} windows over ${Math.round(total)} s. Model ${res.model.variant}, version ${res.model.version}.`}
      actions={
        <div className="flex gap-1" role="group" aria-label="Display as">
          <Button size="sm" variant={view === "timeline" ? "secondary" : "ghost"} aria-pressed={view === "timeline"} onClick={() => setView("timeline")}>Timeline</Button>
          <Button size="sm" variant={view === "table" ? "secondary" : "ghost"} aria-pressed={view === "table"} onClick={() => setView("table")}>Table</Button>
        </div>
      }
    >
      <dl className="mb-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div><dt className="text-xs text-muted">Most of the time</dt><dd className="text-xl font-semibold">{res.summary.dominant_activity ? ACTIVITY_LABEL[res.summary.dominant_activity] : "—"}</dd></div>
        <div><dt className="text-xs text-muted">Average confidence</dt><dd className="text-xl font-semibold">{res.summary.mean_confidence !== null ? `${Math.round(res.summary.mean_confidence * 100)}%` : "—"}</dd></div>
        <div><dt className="text-xs text-muted">Uncertain windows (below 60%)</dt><dd className="text-xl font-semibold">{res.summary.low_confidence_windows}</dd></div>
        {agree !== null && (
          <div><dt className="text-xs text-muted">Agreement with the dataset&apos;s labels</dt><dd className="text-xl font-semibold">{Math.round(agree * 100)}%</dd></div>
        )}
      </dl>

      {view === "timeline" ? (
        <div>
          <div className="mb-2 flex flex-wrap gap-4 text-xs text-muted">
            <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm bg-chart-line" aria-hidden /> Model estimate (darker = more confident)</span>
            {segments && <span className="flex items-center gap-1.5"><span className="inline-block h-1 w-4 rounded-sm bg-chart-muted" aria-hidden /> Activity recorded in the dataset</span>}
          </div>
          <div className="grid gap-1" role="img" aria-label="Estimated activity over time; see the table view for values">
            {LANES.map((lane) => (
              <div key={lane} className="grid grid-cols-[9rem_1fr] items-center gap-3">
                <span className="text-sm">{ACTIVITY_LABEL[lane]}</span>
                <div className="relative h-7 rounded-lg bg-surface">
                  {segments?.filter((s) => s.label === lane).map((s) => (
                    <div key={s.start_s} className="absolute bottom-0.5 h-1 rounded-sm bg-chart-muted"
                         style={{ left: `${(s.start_s / total) * 100}%`, width: `${((s.end_s - s.start_s) / total) * 100}%` }} />
                  ))}
                  {res.windows.filter((w) => w.label === lane).map((w) => (
                    <div key={w.index} title={`${fmtS(w.start_s)}–${fmtS(w.end_s)}: ${ACTIVITY_LABEL[w.label]}, ${Math.round(w.confidence * 100)}% confidence`}
                         className="absolute top-1 h-4 rounded-sm bg-chart-line"
                         style={{ left: `${(w.start_s / total) * 100}%`, width: `${(1.28 / total) * 100}%`, opacity: 0.35 + 0.65 * w.confidence }} />
                  ))}
                </div>
              </div>
            ))}
            <div className="grid grid-cols-[9rem_1fr] gap-3 text-xs text-muted">
              <span />
              <div className="flex justify-between tabular-nums"><span>0:00</span><span>{fmtS(total / 2)}</span><span>{fmtS(total)}</span></div>
            </div>
          </div>
        </div>
      ) : (
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="sticky top-0 bg-bg text-muted">
              <tr className="border-b border-line">
                <th className="py-2 pr-4 font-medium">Time</th>
                <th className="py-2 pr-4 font-medium">Estimate</th>
                <th className="py-2 pr-4 text-right font-medium">Confidence</th>
                {segments && <th className="py-2 font-medium">Dataset label</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {res.windows.map((w) => (
                <tr key={w.index}>
                  <td className="py-1.5 pr-4">
                    <time dateTime={w.start_time}>{clock.format(new Date(w.start_time))}</time>
                    <span className="ml-2 text-xs text-muted">{fmtS(w.start_s)}–{fmtS(w.end_s)}</span>
                  </td>
                  <td className="py-1.5 pr-4">{ACTIVITY_LABEL[w.label]}</td>
                  <td className="py-1.5 pr-4 text-right">{Math.round(w.confidence * 100)}%</td>
                  {segments && <td className="py-1.5">{(() => { const t = truthAt((w.start_s + w.end_s) / 2); return t ? ACTIVITY_LABEL[t] : "—"; })()}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-xs text-muted">{res.notice}</p>
    </Panel>
  );
}
