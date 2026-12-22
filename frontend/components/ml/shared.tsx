"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { Badge, Panel } from "@/components/ui/panel";
import { mlService, parseSensorCsv, type SignalPayload } from "@/services/ml";
import type { DemoRecordingInfo, ModelOverview } from "@/types/ml";

const pct = (v: unknown) => (typeof v === "number" ? `${(v * 100).toFixed(1)}%` : "—");

/** Evaluation facts for the installed model, straight from its metadata (nothing hand-entered). */
export function ModelCard({ name }: { name: "har" | "fall" }) {
  const { data } = useQuery({ queryKey: ["ml-models"], queryFn: mlService.models, staleTime: 5 * 60_000 });
  const m: ModelOverview | undefined = data?.find((x) => x.name === name);
  if (!data) return null;
  if (!m?.available || !m.metadata) {
    return (
      <Panel title="Model">
        <p className="text-sm text-muted">
          {name === "fall"
            ? "No trained classifier is installed; the transparent rule-based detector is used."
            : "No trained model is installed yet. An administrator needs to run the training pipeline."}
        </p>
      </Panel>
    );
  }
  const meta = m.metadata as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  if (name === "har") {
    const primary = meta.models[meta.primary_model];
    const cross = meta.cross_dataset?.wisdm_trained_on_uci;
    return (
      <Panel title="About this model" description={`Version ${meta.version}. Trained on ${meta.data.dataset}.`}>
        <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
          <div><dt className="text-muted">Model in use</dt><dd className="font-medium">{primary.algorithm}</dd></div>
          <div><dt className="text-muted">Accuracy on unseen people</dt><dd className="font-medium">{pct(primary.test.accuracy)}</dd></div>
          <div><dt className="text-muted">Macro F1 on unseen people</dt><dd className="font-medium">{pct(primary.test.macro_f1)}</dd></div>
          <div><dt className="text-muted">Tested on</dt><dd className="font-medium">{meta.data.test_subjects.length} participants, {primary.test.n.toLocaleString()} windows</dd></div>
        </dl>
        {cross && (
          <p className="mt-3 text-sm text-muted">
            On a different dataset with the phone in a trouser pocket (WISDM), macro F1 was {pct(cross.macro_f1)}. Accuracy depends on
            where the device is worn.
          </p>
        )}
        <p className="mt-3 text-sm"><Link href="/models" className="font-medium text-trace hover:underline">Per-activity results and confusion matrix</Link></p>
        <ul className="mt-3 list-inside list-disc text-sm text-muted">
          {(meta.limitations as string[]).map((l) => <li key={l}>{l}</li>)}
        </ul>
      </Panel>
    );
  }
  const served = meta.served_classifier as string;
  const clf = meta.models?.[served];
  const rules = meta.models?.rules;
  const stream = clf?.stream;
  return (
    <Panel title="About this model" description={`Version ${meta.version}. Trained on ${meta.dataset.name}.`}>
      {meta.dataset.synthetic && (
        <p className="mb-3 flex items-start gap-2 rounded-xl border border-warn/40 bg-warn/10 px-3 py-2 text-sm">
          <Badge tone="warn">Synthetic</Badge>
          <span>{meta.dataset.warning}</span>
        </p>
      )}
      <dl className="grid grid-cols-2 gap-4 text-sm">
        <div><dt className="text-muted">Classifier in use</dt><dd className="font-medium">{clf?.algorithm ?? served}</dd></div>
        <div><dt className="text-muted">Falls caught (test windows)</dt><dd className="font-medium">{pct(clf?.test.recall_sensitivity)}</dd></div>
        <div><dt className="text-muted">Specificity</dt><dd className="font-medium">{pct(clf?.test.specificity)}</dd></div>
        <div><dt className="text-muted">Rules alone: falls caught</dt><dd className="font-medium">{pct(rules?.test.recall_sensitivity)}</dd></div>
        {stream && (
          <div className="col-span-2"><dt className="text-muted">On continuous test recordings</dt>
            <dd className="font-medium">{stream.falls_detected} of {stream.fall_trials} falls found, {stream.false_alarms_per_hour ?? "—"} false alarms per hour of daily activity</dd></div>
        )}
      </dl>
      <p className="mt-3 text-sm"><Link href="/models/evaluation" className="font-medium text-trace hover:underline">How this compares with other models</Link></p>
      <ul className="mt-3 list-inside list-disc text-sm text-muted">
        {(meta.limitations as string[]).map((l) => <li key={l}>{l}</li>)}
      </ul>
    </Panel>
  );
}

export function ConsentNotice({ feature }: { feature: string }) {
  return (
    <div role="note" className="rounded-xl border border-line bg-surface px-4 py-3 text-sm">
      <p className="font-medium">AI analysis is turned off for your account</p>
      <p className="mt-1 text-muted">
        {feature} Turn on &ldquo;Let AI features analyse my data&rdquo; in{" "}
        <Link href="/settings" className="font-medium text-trace hover:underline">Settings</Link> to use it.
      </p>
    </div>
  );
}

/** Choose a demo recording or upload a CSV; produces a SignalPayload. */
export function SignalSource({
  samples,
  loadSample,
  requireGyro,
  busy,
  submitLabel,
  onSubmit,
}: {
  samples: DemoRecordingInfo[] | undefined;
  loadSample: (id: string) => Promise<{ acc: number[][]; gyro: number[][] | null; sample_rate_hz: number; acc_unit: "g" | "m/s2"; synthetic: boolean }>;
  requireGyro: boolean;
  busy: boolean;
  submitLabel: string;
  onSubmit: (payload: SignalPayload, sample: DemoRecordingInfo | null) => void;
}) {
  const [mode, setMode] = useState<"demo" | "csv">("demo");
  const [sampleId, setSampleId] = useState<string>("");
  const [file, setFile] = useState<File | null>(null);
  const [rate, setRate] = useState("50");
  const [unit, setUnit] = useState<"g" | "m/s2">("g");
  const [error, setError] = useState<string | null>(null);
  const chosen = samples?.find((s) => s.id === (sampleId || samples[0]?.id)) ?? null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "demo") {
        if (!chosen) return setError("Choose a recording.");
        const rec = await loadSample(chosen.id);
        onSubmit(
          {
            recorded_at: new Date(Date.now() - rec.acc.length / rec.sample_rate_hz * 1000).toISOString(),
            sample_rate_hz: rec.sample_rate_hz,
            acc_unit: rec.acc_unit,
            acc: rec.acc,
            gyro: rec.gyro,
            source: rec.synthetic ? "simulated" : "public_dataset",
          },
          chosen,
        );
      } else {
        if (!file) return setError("Choose a CSV file.");
        const parsed = parseSensorCsv(await file.text());
        if (requireGyro && !parsed.gyro) return setError("This model also needs gyro_x, gyro_y and gyro_z columns.");
        const hz = Number(rate);
        if (!(hz >= 10 && hz <= 500)) return setError("Sample rate must be between 10 and 500 Hz.");
        onSubmit(
          {
            recorded_at: new Date(Date.now() - (parsed.acc.length / hz) * 1000).toISOString(),
            sample_rate_hz: hz,
            acc_unit: unit,
            acc: parsed.acc,
            gyro: parsed.gyro,
            source: "device",
          },
          null,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The recording could not be read.");
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" aria-label="Choose motion data">
      <div role="radiogroup" aria-label="Data source" className="flex w-fit rounded-xl border border-line p-0.5">
        {(["demo", "csv"] as const).map((m) => (
          <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                  className={`h-8 rounded-lg px-3 text-sm ${mode === m ? "bg-brand font-semibold text-brand-fg" : "text-muted hover:text-fg"}`}>
            {m === "demo" ? "Demo recording" : "Upload CSV"}
          </button>
        ))}
      </div>
      <FormError message={error} />
      {mode === "demo" ? (
        <>
          <Field id="sample" label="Recording">
            <Select id="sample" value={chosen?.id ?? ""} onChange={(e) => setSampleId(e.target.value)}>
              {samples?.map((s) => (
                <option key={s.id} value={s.id}>{s.title} ({s.duration_s.toFixed(0)} s)</option>
              ))}
            </Select>
          </Field>
          {chosen && (
            <p className="flex items-start gap-2 text-sm text-muted">
              <Badge tone={chosen.synthetic ? "warn" : "neutral"}>{chosen.synthetic ? "Synthetic" : "Public dataset"}</Badge>
              <span>{chosen.description ?? `${chosen.source}.`} Not your data.</span>
            </p>
          )}
        </>
      ) : (
        <>
          <div className="grid gap-1.5">
            <label htmlFor="sensor-csv" className="text-sm font-medium">CSV with columns acc_x, acc_y, acc_z{requireGyro ? ", gyro_x, gyro_y, gyro_z" : " (gyro_x, gyro_y, gyro_z optional)"}</label>
            <input id="sensor-csv" type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                   className="text-sm file:mr-3 file:rounded-xl file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:text-sm file:font-semibold file:text-fg" />
          </div>
          <div className="grid grid-cols-2 gap-3 sm:max-w-md">
            <Field id="rate" label="Sample rate (Hz)">
              <Input id="rate" inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} />
            </Field>
            <Field id="acc-unit" label="Acceleration unit">
              <Select id="acc-unit" value={unit} onChange={(e) => setUnit(e.target.value as "g" | "m/s2")}>
                <option value="g">g (including gravity)</option>
                <option value="m/s2">m/s² (including gravity)</option>
              </Select>
            </Field>
          </div>
          <p className="text-xs text-muted">Gyroscope values in rad/s. Uploaded samples are analysed and stored as measured by a device.</p>
        </>
      )}
      <div className="flex items-center gap-3">
        <Button type="submit" loading={busy} disabled={mode === "demo" && !samples?.length}>{submitLabel}</Button>
        {mode === "demo" && samples === undefined && (
          <span role="status" className="text-sm text-muted">Loading recordings…</span>
        )}
      </div>
    </form>
  );
}
