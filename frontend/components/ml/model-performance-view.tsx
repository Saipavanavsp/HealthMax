"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { mlService } from "@/services/ml";
import type { ModelDetail, ModelId, ModelSpec } from "@/types/ml";
import {
  binaryMatrix,
  ConfusionMatrix,
  DataBadge,
  MODEL_TITLE,
  num,
  pct,
  PerClassTable,
  ShareBars,
  variantLabel,
} from "./model-metrics";

const IDS: ModelId[] = ["har", "fall", "anomaly"];

export function ModelPerformanceView() {
  const [id, setId] = useState<ModelId>("har");
  const [version, setVersion] = useState<string | undefined>(undefined);
  const q = useQuery({ queryKey: ["ml-model", id, version], queryFn: () => mlService.model(id, version), retry: false });

  return (
    <>
      <PageHeader
        title="Model performance"
        description="Results for each installed model on data it never saw during training, read directly from the model's saved evaluation."
      />
      <div className="mb-6 flex flex-wrap items-end gap-4">
        <div role="radiogroup" aria-label="Model" className="flex w-fit flex-wrap rounded-xl border border-line p-0.5">
          {IDS.map((m) => (
            <button
              key={m}
              type="button"
              role="radio"
              aria-checked={id === m}
              onClick={() => { setId(m); setVersion(undefined); }}
              className={`h-8 rounded-lg px-3 text-sm ${id === m ? "bg-brand font-semibold text-brand-fg" : "text-muted hover:text-fg"}`}
            >
              {MODEL_TITLE[m]}
            </button>
          ))}
        </div>
        {q.data && q.data.versions.length > 1 && (
          <label className="grid gap-1.5 text-sm font-medium">
            Version
            <Select className="w-56" value={version ?? q.data.current_version ?? ""} onChange={(e) => setVersion(e.target.value)}>
              {q.data.versions.map((v) => (
                <option key={v} value={v}>{v}{v === q.data.current_version ? " (in use)" : ""}</option>
              ))}
            </Select>
          </label>
        )}
        <Link href="/models/evaluation" className="text-sm font-medium text-trace hover:underline">Compare models side by side</Link>
      </div>
      {q.isLoading && <Skeleton className="h-64" />}
      {q.error && <EmptyState title="This model is not installed">An administrator needs to run its training pipeline.</EmptyState>}
      {q.data && (id === "anomaly" ? <AnomalyCard detail={q.data} /> : <ClassifierCard key={`${id}-${q.data.metadata.version}`} detail={q.data} />)}
    </>
  );
}

function Provenance({ detail }: { detail: ModelDetail }) {
  const m = detail.metadata;
  const ds = m.dataset ?? {};
  const name = (m.data?.dataset as string | undefined) ?? ds.name ?? "unknown";
  const version = (m.data?.dataset_version as string | undefined) ?? ds.dataset_version ?? null;
  const env = m.environment ?? {};
  return (
    <Panel title="Training data and provenance">
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <div><dt className="text-muted">Dataset</dt><dd className="flex flex-wrap items-center gap-2">{name} <DataBadge synthetic={Boolean(ds.synthetic)} /></dd></div>
        <div><dt className="text-muted">Dataset version</dt><dd className="break-all font-mono text-xs">{version ?? "not recorded"}</dd></div>
        <div><dt className="text-muted">Model version</dt><dd>{m.version}{m.version === detail.current_version && <span className="ml-2"><Badge tone="ok">In use</Badge></span>}</dd></div>
        <div><dt className="text-muted">Split</dt><dd>{String(m.data?.split ?? m.split?.type ?? "—")}</dd></div>
        {"device" in env && <div><dt className="text-muted">Trained on</dt><dd>{String(env.device)}{env.gpu ? ` (${String(env.gpu)})` : ""}</dd></div>}
        {typeof m.mlflow_run_id === "string" && <div><dt className="text-muted">Experiment run</dt><dd className="break-all font-mono text-xs">{m.mlflow_run_id}</dd></div>}
      </dl>
      {ds.warning && <p className="mt-3 text-sm text-warn">{ds.warning}</p>}
      {ds.terms && <p className="mt-3 text-sm text-muted">Data terms: {ds.terms}</p>}
      {m.limitations && (
        <>
          <h3 className="mt-4 text-sm font-semibold">Known limitations</h3>
          <ul className="mt-1 list-inside list-disc text-sm text-muted">
            {m.limitations.map((l) => <li key={l}>{l}</li>)}
          </ul>
        </>
      )}
    </Panel>
  );
}

function ClassifierCard({ detail }: { detail: ModelDetail }) {
  const m = detail.metadata;
  const specs = Object.entries(m.models ?? {});
  const served = m.primary_model ?? m.served_classifier ?? specs[0]?.[0];
  const [chosen, setChosen] = useState<string | undefined>(undefined);
  const key = chosen ?? served;
  const spec: ModelSpec | undefined = key ? m.models?.[key] : undefined;
  if (!spec || !key) return <EmptyState title="No evaluation stored for this model" />;
  const t = spec.test;
  const isBinary = t.tp !== undefined;
  const bm = isBinary ? binaryMatrix(t) : null;

  return (
    <div className="grid gap-6">
      <Panel
        title={variantLabel(key)}
        description={`${spec.algorithm}. Scored on ${t.n.toLocaleString()} test windows from people not used for training or model selection.`}
        actions={
          <label className="flex items-center gap-2 text-sm">
            Model
            <Select className="w-64" value={key} onChange={(e) => setChosen(e.target.value)}>
              {specs.map(([k]) => <option key={k} value={k}>{variantLabel(k)}{k === served ? " (in use)" : ""}</option>)}
            </Select>
          </label>
        }
      >
        <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
          {isBinary ? (
            <>
              <div><dt className="text-muted">Sensitivity (falls caught)</dt><dd className="text-xl font-semibold">{pct(t.recall_sensitivity)}</dd></div>
              <div><dt className="text-muted">Specificity</dt><dd className="text-xl font-semibold">{pct(t.specificity)}</dd></div>
              <div><dt className="text-muted">Precision</dt><dd className="text-xl font-semibold">{pct(t.precision)}</dd></div>
              <div><dt className="text-muted">F1</dt><dd className="text-xl font-semibold">{pct(t.f1)}</dd></div>
            </>
          ) : (
            <>
              <div><dt className="text-muted">Accuracy</dt><dd className="text-xl font-semibold">{pct(t.accuracy)}</dd></div>
              <div><dt className="text-muted">Macro F1</dt><dd className="text-xl font-semibold">{pct(t.macro_f1)}</dd></div>
              <div><dt className="text-muted">Macro precision</dt><dd className="text-xl font-semibold">{pct(t.macro_precision)}</dd></div>
              <div><dt className="text-muted">Macro recall</dt><dd className="text-xl font-semibold">{pct(t.macro_recall)}</dd></div>
            </>
          )}
        </dl>
        <p className="mt-3 text-sm text-muted">
          Validation score used for model selection: {pct(spec.validation_macro_f1 ?? spec.validation_f1)}
          {spec.train_seconds !== undefined && `; training took ${num(spec.train_seconds, 1)} s`}
          {spec.onnx_parity_max_abs_diff !== undefined && `; exported model matches the trained one to within ${spec.onnx_parity_max_abs_diff.toExponential(1)}`}.
        </p>
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Confusion matrix" description="Rows are the true class, columns the model's estimate. Shading shows each cell's share of its row.">
          {t.confusion_matrix && t.labels ? (
            <ConfusionMatrix matrix={t.confusion_matrix} labels={t.labels} caption={`${t.n.toLocaleString()} test windows`} />
          ) : bm ? (
            <ConfusionMatrix matrix={bm.matrix} labels={bm.labels} caption={`${t.n.toLocaleString()} test windows`} />
          ) : (
            <p className="text-sm text-muted">Not stored for this model.</p>
          )}
        </Panel>
        <Panel title={isBinary ? "Alarms by activity" : "Per-class results"}>
          {isBinary ? (
            t.alarm_rate_by_activity ? (
              <ShareBars
                label="Share of test windows flagged as fall-like, by recorded activity"
                items={Object.entries(t.alarm_rate_by_activity).sort((a, b) => b[1] - a[1])}
              />
            ) : <p className="text-sm text-muted">Not stored.</p>
          ) : (
            <PerClassTable test={t} />
          )}
          {isBinary && <p className="mt-3 text-xs text-muted">Share of test windows of each activity flagged as fall-like. For falls this is the detection rate; for everything else it is the false-alarm rate.</p>}
        </Panel>
      </div>

      {spec.stream && (
        <Panel title="Continuous-recording test" description={spec.stream.note}>
          <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
            <div><dt className="text-muted">Falls detected</dt><dd className="text-xl font-semibold">{spec.stream.falls_detected} of {spec.stream.fall_trials}</dd></div>
            <div><dt className="text-muted">False alarms</dt><dd className="text-xl font-semibold">{spec.stream.false_alarms}</dd></div>
            <div><dt className="text-muted">Daily-activity time</dt><dd className="text-xl font-semibold">{num(spec.stream.daily_activity_hours_monitored, 2)} h</dd></div>
            <div><dt className="text-muted">False alarms per hour</dt><dd className="text-xl font-semibold">{num(spec.stream.false_alarms_per_hour)}</dd></div>
          </dl>
        </Panel>
      )}
      <Provenance detail={detail} />
    </div>
  );
}

function AnomalyCard({ detail }: { detail: ModelDetail }) {
  const m = detail.metadata as ModelDetail["metadata"] & {
    results?: Record<string, { day_recall: number; day_precision: number; false_alarm_rate_per_normal_day: number; tp: number; fn: number }>;
    methods?: Record<string, string>;
  };
  return (
    <div className="grid gap-6">
      <Panel title="Methods" description="Each person is compared with their own history; nothing is learned across patients.">
        <dl className="grid gap-3 text-sm">
          {Object.entries(m.methods ?? {}).map(([k, v]) => (
            <div key={k}><dt className="font-medium">{variantLabel(k)}</dt><dd className="text-muted">{v}</dd></div>
          ))}
        </dl>
      </Panel>
      {m.results && (
        <Panel title="Planted-episode test" description="Simulated patients with a documented 3-day episode. Thresholds were fixed before this test.">
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="text-muted">
              <tr className="border-b border-line">
                <th scope="col" className="py-2 pr-4 font-medium">Decision</th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">Episode days found</th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">Precision</th>
                <th scope="col" className="py-2 text-right font-medium">False alarms per normal day</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {Object.entries(m.results).map(([k, r]) => (
                <tr key={k}>
                  <th scope="row" className="py-1.5 pr-4 font-normal">{variantLabel(k)}</th>
                  <td className="py-1.5 pr-4 text-right">{r.tp}/{r.tp + r.fn} ({pct(r.day_recall, 0)})</td>
                  <td className="py-1.5 pr-4 text-right">{pct(r.day_precision, 0)}</td>
                  <td className="py-1.5 text-right">{pct(r.false_alarm_rate_per_normal_day)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      <Provenance detail={detail} />
    </div>
  );
}
