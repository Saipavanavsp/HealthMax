"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError, Input, Label, Select } from "@/components/ui/form";
import { Badge, LoadingState, Panel } from "@/components/ui/panel";
import { useToast } from "@/components/ui/toast";
import { formatDateTime } from "@/lib/utils";
import { documentService } from "@/services/documents";
import type { LabComparison, LabReview, LabTest, LabValue } from "@/types/lab";

interface Draft { test_key: string; value: string; unit: string; measured: string }

function initialDrafts(values: LabValue[]): Draft[] {
  return values.map((v) => {
    const value = v.value ?? v.extracted_value;
    return { test_key: v.test_key, value: value == null ? "" : String(value), unit: v.unit ?? v.extracted_unit ?? "", measured: v.measured_local ?? "" };
  });
}

function fmt(n: number | null, unit: string): string {
  if (n == null) return "—";
  const decimals = unit === "°C" || unit === "kg" ? 1 : 0;
  return `${n.toFixed(decimals)} ${unit}`;
}

/**
 * Values read from a private lab report, shown beside the report. The person confirms or corrects them; only then
 * are they compared with the patient's own device readings (the lab report is always the primary value).
 */
export function LabReviewPanel({ documentId }: { documentId: string }) {
  const q = useQuery({ queryKey: ["lab-review", documentId], queryFn: () => documentService.labReview(documentId), retry: false });
  if (q.isLoading) return <Panel title="Lab report values"><LoadingState label="Loading lab values" /></Panel>;
  if (q.error || !q.data) return null; // not a private medical report, or no access
  // Remount the form whenever the stored review changes, so it starts from what the server holds.
  const stamp = `${q.data.review?.status}:${q.data.review?.confirmed_at}:${q.data.values.length}`;
  return <LabReviewForm key={stamp} documentId={documentId} r={q.data} />;
}

function LabReviewForm({ documentId, r }: { documentId: string; r: LabReview }) {
  const qc = useQueryClient();
  const toast = useToast();
  const tests = useQuery({ queryKey: ["lab-tests"], queryFn: documentService.labTests, staleTime: Infinity });
  const [drafts, setDrafts] = useState<Draft[]>(() => initialDrafts(r.values));
  const [collected, setCollected] = useState(r.collected_local ?? "");
  const [demo, setDemo] = useState(r.review?.is_demo ?? false);
  const [error, setError] = useState<string | null>(null);

  const done = (data: LabReview, message: string) => {
    qc.setQueryData(["lab-review", documentId], data);
    qc.invalidateQueries({ queryKey: ["notifications"] });
    toast(message);
    setError(null);
  };
  const confirm = useMutation({
    mutationFn: () =>
      documentService.confirmLabReview(documentId, {
        collected_at: collected || null,
        is_demo: demo,
        values: drafts.map((d) => ({
          test_key: d.test_key,
          value: d.value.trim() === "" ? null : Number(d.value),
          unit: d.unit || null,
          ...(d.measured ? { measured_at: d.measured } : {}),
        })),
      }),
    onSuccess: (data) => done(data, "Values confirmed"),
    onError: (e: Error) => setError(e.message),
  });
  const reread = useMutation({
    mutationFn: () => documentService.extractLabReview(documentId),
    onSuccess: (data) => done(data, "Values read from the report"),
    onError: (e: Error) => setError(e.message),
  });

  const confirmed = r.review?.status === "confirmed";
  const byKey = new Map(r.values.map((v) => [v.test_key, v]));
  const missing = (tests.data ?? []).filter((t) => !drafts.some((d) => d.test_key === t.test_key));
  const update = (i: number, patch: Partial<Draft>) => setDrafts((ds) => ds.map((d, j) => (j === i ? { ...d, ...patch } : d)));

  return (
    <Panel
      title="Lab report values"
      description={confirmed ? "Confirmed values are compared with your own device readings." : "Check these values against the report and confirm or correct them. Nothing is compared before you confirm."}
      actions={
        <span className="flex flex-wrap gap-1.5">
          {r.review && <Badge tone={confirmed ? "ok" : "warn"}>{confirmed ? "Confirmed" : "Needs your confirmation"}</Badge>}
          {r.review?.is_demo && <Badge tone="trace">Demo data</Badge>}
        </span>
      }
    >
      {!r.available ? (
        <div className="grid gap-3 text-sm">
          <p className="text-muted">{r.processing ? "Values are read when the report finishes processing." : "No values have been read from this report yet."}</p>
          {!r.processing && r.can_confirm && (
            <Button size="sm" variant="secondary" loading={reread.isPending} onClick={() => reread.mutate()}>Read values from this report</Button>
          )}
          <FormError message={error} />
        </div>
      ) : (
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); confirm.mutate(); }}>
          <div className="grid gap-1.5">
            <Label htmlFor="collected">Sample collected ({r.timezone})</Label>
            <Input id="collected" type="datetime-local" value={collected} onChange={(e) => setCollected(e.target.value)} disabled={!r.can_confirm} />
            <p className="text-xs text-muted">
              {r.review?.collected_at_text ? `Read from the report: “${r.review.collected_at_text}”.` : null} {r.review?.extraction_note}
            </p>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={demo} onChange={(e) => setDemo(e.target.checked)} disabled={!r.can_confirm} />
            <span>This is a demo report. Compare it only with simulated readings, never with real device data.</span>
          </label>
          <ul className="grid gap-3">
            {drafts.map((d, i) => {
              const v = byKey.get(d.test_key);
              const t: LabTest | undefined = tests.data?.find((x) => x.test_key === d.test_key);
              const units = v?.accepted_units ?? t?.units ?? [];
              const label = v?.label ?? t?.label ?? d.test_key;
              const lab_only = (v?.kind ?? t?.kind) === "lab_only";
              return (
                <li key={d.test_key} className="rounded-xl border border-line p-3">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    {label}
                    {lab_only && <Badge>Lab report only - no device reading to compare</Badge>}
                    {v?.source_page && <span className="text-xs font-normal text-muted">page {v.source_page}</span>}
                  </p>
                  <div className="mt-2 grid grid-cols-[1fr_8rem] gap-2">
                    <Input aria-label={`${label} value`} inputMode="decimal" value={d.value} onChange={(e) => update(i, { value: e.target.value })} disabled={!r.can_confirm} placeholder="Not on this report" />
                    <Select aria-label={`${label} unit`} value={d.unit} onChange={(e) => update(i, { unit: e.target.value })} disabled={!r.can_confirm}>
                      <option value="">Unit</option>
                      {units.map((u) => <option key={u} value={u}>{u}</option>)}
                    </Select>
                  </div>
                  {!lab_only && (
                    <div className="mt-2 grid gap-1">
                      <Label htmlFor={`m-${d.test_key}`} className="text-xs font-normal text-muted">Measured at, if different from the sample time (optional)</Label>
                      <Input id={`m-${d.test_key}`} type="datetime-local" className="h-8" value={d.measured} onChange={(e) => update(i, { measured: e.target.value })} disabled={!r.can_confirm} />
                    </div>
                  )}
                  <p className="mt-1.5 text-xs text-muted">
                    {v?.reference_range ? `Reference range printed on the report: ${v.reference_range}` : "Range not given in this report"}
                  </p>
                  {v?.note && <p className="mt-1 text-xs text-warn">{v.note}</p>}
                  {v?.description && (
                    <p className="mt-1 text-xs text-muted">
                      {v.description}{" "}
                      {v.description_source && <a className="underline" href={v.description_source} target="_blank" rel="noreferrer">Source: MedlinePlus</a>}
                      {v.description_checked_on && ` (checked ${v.description_checked_on})`}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
          {r.can_confirm && missing.length > 0 && (
            <Select aria-label="Add a value from the report" value="" onChange={(e) => {
              const t = missing.find((x) => x.test_key === e.target.value);
              if (t) setDrafts((ds) => [...ds, { test_key: t.test_key, value: "", unit: t.units[0] ?? "", measured: "" }]);
            }}>
              <option value="">Add a value that was not read…</option>
              {missing.map((t) => <option key={t.test_key} value={t.test_key}>{t.label}</option>)}
            </Select>
          )}
          <FormError message={error} />
          {r.can_confirm ? (
            <Button type="submit" loading={confirm.isPending}>{confirmed ? "Save corrections" : "Confirm values"}</Button>
          ) : (
            <p className="text-sm text-muted">Only the patient can confirm these values.</p>
          )}
        </form>
      )}
      {confirmed && <Comparisons r={r} />}
    </Panel>
  );
}

function Comparisons({ r }: { r: LabReview }) {
  const demo = r.review?.is_demo ?? false;
  return (
    <div className="mt-6 grid gap-3">
      <h3 className="text-sm font-semibold">Lab report and device</h3>
      {r.comparisons.length === 0 && <p className="text-sm text-muted">No confirmed value on this report can be measured by a device.</p>}
      {r.comparisons.map((c: LabComparison) => (
        <div key={c.test_key} className="rounded-xl border border-line p-3 text-sm">
          <p className="font-medium">{c.label}</p>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            <dt className="font-medium">{r.primary_label}</dt>
            <dd className="tabular-nums">{fmt(c.report_value, c.unit)}{c.measured_at ? `, ${formatDateTime(c.measured_at)}` : ""}</dd>
            <dt className="text-muted">{demo ? "Device (simulated)" : "Device"}</dt>
            <dd className="tabular-nums">{c.status === "matched" ? `${fmt(c.device_value, c.unit)}, ${formatDateTime(c.device_measured_at)}` : c.message}</dd>
            {c.status === "matched" && c.difference != null && (
              <>
                <dt className="text-muted">Difference</dt>
                <dd className="tabular-nums">
                  {c.difference > 0 ? "+" : ""}
                  {c.unit === "%" ? `${c.difference.toFixed(0)} percentage points` : fmt(c.difference, c.unit)}
                  {c.percent != null ? ` (${c.percent.toFixed(1)}%)` : ""}
                  {c.at_or_above_setting && <span className="ml-2"><Badge tone="warn">At or above the display setting</Badge></span>}
                </dd>
              </>
            )}
          </dl>
          {demo && <p className="mt-2"><Badge tone="trace">Demo data</Badge></p>}
        </div>
      ))}
      <p className="text-xs text-muted">{r.disclaimer} {r.settings.note} Device readings are matched within {r.settings.window_minutes} minutes of the sample.</p>
    </div>
  );
}
