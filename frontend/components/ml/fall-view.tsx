"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input } from "@/components/ui/form";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";
import { mlService } from "@/services/ml";
import type { FallCandidate, FallCriterion, FallEvent, FallPredictResponse } from "@/types/ml";
import { ModelCard, SignalSource } from "./shared";

const STATUS: Record<FallEvent["status"], { label: string; tone: "warn" | "danger" | "ok"; icon: string; Icon: typeof CircleDashed }> = {
  pending_review: { label: "Needs review", tone: "warn", icon: "text-warn", Icon: CircleDashed },
  confirmed: { label: "Confirmed fall", tone: "danger", icon: "text-danger", Icon: XCircle },
  false_alarm: { label: "False alarm", tone: "ok", icon: "text-ok", Icon: CheckCircle2 },
};

const CRITERION_TEXT: Record<FallCriterion["name"], (c: FallCriterion) => string> = {
  impact: (c) => `Peak acceleration ${c.value.toFixed(1)} g (threshold ${c.threshold} g)`,
  free_fall: (c) => `Free-fall phase ${(c.value * 1000).toFixed(0)} ms before impact (threshold ${(c.threshold * 1000).toFixed(0)} ms)`,
  stillness: (c) => `Movement after impact ${c.value.toFixed(2)} g (still below ${c.threshold} g)`,
  posture: (c) => `Posture changed by ${c.value.toFixed(0)}° (threshold ${c.threshold}°)`,
};

export function Criteria({ criteria }: { criteria: FallCriterion[] }) {
  return (
    <ul className="grid gap-1.5 text-sm">
      {criteria.map((c) => (
        <li key={c.name} className="flex items-start gap-2">
          {c.met ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden /> : <CircleDashed className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />}
          <span>
            <span className="font-medium">{c.met ? "Present" : "Not present"}:</span> {CRITERION_TEXT[c.name](c)}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function FallView() {
  const scope = usePatientScope();
  const qc = useQueryClient();
  const [result, setResult] = useState<FallPredictResponse | null>(null);
  const samples = useQuery({ queryKey: ["fall-samples"], queryFn: mlService.fallSamples, retry: false });
  const events = useQuery({
    queryKey: ["fall-events", scope.patientId],
    queryFn: () => mlService.fallEvents(scope.patientId),
    enabled: scope.ready && !scope.noPatients,
  });
  const run = useMutation({
    mutationFn: (payload: Parameters<typeof mlService.predictFall>[0]) => mlService.predictFall(payload, scope.patientId),
    onSuccess: (res) => {
      setResult(res);
      void qc.invalidateQueries({ queryKey: ["fall-events"] });
      void qc.invalidateQueries({ queryKey: ["dashboard-insights"] });
    },
  });

  if (!scope.user) return null;
  return (
    <>
      <PageHeader
        title="Fall-like events"
        description="Looks for movement patterns that resemble a fall: a drop, a hard impact, then stillness in a new position. Every event waits for a person to review it."
      />
      <p role="note" className="mb-6 max-w-3xl rounded-xl border border-line bg-surface px-4 py-3 text-sm">
        This is an experimental detector, not a medical alarm. It does not contact anyone automatically. If someone may be hurt,
        check on them in person or call your local emergency number.
      </p>
      {!scope.isPatient && scope.patients.length > 0 && (
        <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>
      )}
      {scope.noPatients ? (
        <NoPatients />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <div className="grid content-start gap-6">
            <EventsPanel events={events.data?.items ?? []} loading={events.isLoading} canReview={scope.user.role !== "admin"} />
            {result && <ResultPanel res={result} />}
          </div>
          <div className="grid content-start gap-6">
            {scope.canWrite && (
              <Panel title="Check a recording" description="Detected events are added to the list for review.">
                <SignalSource
                  samples={samples.data}
                  loadSample={(id) => mlService.fallSample(id).then((r) => ({ ...r, gyro: r.gyro ?? null }))}
                  requireGyro={false}
                  busy={run.isPending}
                  submitLabel="Check for fall-like events"
                  onSubmit={(payload) => run.mutate(payload)}
                />
                <FormError message={run.error ? (run.error instanceof ApiError ? run.error.message : "Detection failed.") : null} />
              </Panel>
            )}
            <SettingsPanel patientId={scope.patientId} canWrite={scope.canWrite} />
            <ModelCard name="fall" />
          </div>
        </div>
      )}
    </>
  );
}

function ResultPanel({ res }: { res: FallPredictResponse }) {
  return (
    <Panel title="Latest check" description={`Method: ${res.method === "rules" ? "rule-based detector" : "rules and classifier"}. Events are recorded at ${Math.round(res.sensitivity * 100)}% confidence or higher.`}>
      {!res.detection_enabled && <p className="mb-3 text-sm text-warn">Event recording is turned off, so nothing was added to the list.</p>}
      {res.candidates.length === 0 ? (
        <EmptyState title="No fall-like movement found">No acceleration peak was strong enough to examine.</EmptyState>
      ) : (
        <ul className="grid gap-4">
          {res.candidates.map((c: FallCandidate) => (
            <li key={c.peak_time_s} className="rounded-xl border border-line p-4">
              <p className="flex flex-wrap items-center gap-2 font-medium">
                At {c.peak_time_s.toFixed(1)} s:
                <Badge tone={c.fall_like ? "warn" : "neutral"}>{c.fall_like ? "Fall-like pattern" : "Not fall-like"}</Badge>
                <span className="text-sm font-normal text-muted">
                  confidence {Math.round(c.confidence * 100)}%
                  {c.model_probability !== null && ` (classifier ${Math.round(c.model_probability * 100)}%, rules ${Math.round(c.rule_score * 100)}%)`}
                </span>
                {c.verification_status === "pending_review" && <Badge tone="warn">Added for review</Badge>}
              </p>
              <p className="mt-1 text-xs text-muted">
                <time dateTime={c.occurred_at}>{formatDateTime(c.occurred_at)}</time>
                {c.verification_status === "not_recorded" && ". Not added to the review list."}
              </p>
              <div className="mt-2"><Criteria criteria={c.criteria} /></div>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">{res.notice}</p>
    </Panel>
  );
}

function EventsPanel({ events, loading, canReview }: { events: FallEvent[]; loading: boolean; canReview: boolean }) {
  const pending = events.filter((e) => e.status === "pending_review").length;
  return (
    <Panel title="Event history" description={pending ? `${pending} waiting for review.` : "Nothing waiting for review."}>
      {!loading && events.length === 0 && <EmptyState title="No fall-like events recorded" />}
      <ul className="grid gap-3">
        {events.map((e) => <EventItem key={e.id} event={e} canReview={canReview} />)}
      </ul>
    </Panel>
  );
}

function EventItem({ event, canReview }: { event: FallEvent; canReview: boolean }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const review = useMutation({
    mutationFn: (status: "confirmed" | "false_alarm") => mlService.reviewFall(event.id, status, note),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["fall-events"] });
      void qc.invalidateQueries({ queryKey: ["dashboard-insights"] });
    },
  });
  const s = STATUS[event.status];
  return (
    <li className="rounded-xl border border-line p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 font-medium">
          <s.Icon className={`size-4 ${s.icon}`} aria-hidden />
          {formatDateTime(event.occurred_at)}
          <Badge tone={s.tone}>{s.label}</Badge>
          {event.source !== "device" && <Badge tone="warn">{event.source === "simulated" ? "Simulated data" : "Public dataset"}</Badge>}
        </p>
        <span className="text-sm text-muted">Confidence {Math.round(event.confidence * 100)}%</span>
      </div>
      <button className="mt-2 text-sm font-medium text-trace hover:underline" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {open ? "Hide details" : "Why was this flagged?"}
      </button>
      {open && <div className="mt-2"><Criteria criteria={event.explanation.criteria} /></div>}
      {event.status !== "pending_review" && event.review_note && <p className="mt-2 text-sm text-muted">Note: {event.review_note}</p>}
      {event.status === "pending_review" && canReview && (
        <div className="mt-3 grid gap-2 border-t border-line pt-3">
          <Field id={`note-${event.id}`} label="Note (optional)">
            <Input id={`note-${event.id}`} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="danger" loading={review.isPending && review.variables === "confirmed"} onClick={() => review.mutate("confirmed")}>
              Confirm a fall happened
            </Button>
            <Button size="sm" variant="secondary" loading={review.isPending && review.variables === "false_alarm"} onClick={() => review.mutate("false_alarm")}>
              Mark as false alarm
            </Button>
          </div>
          <FormError message={review.error ? review.error.message : null} />
        </div>
      )}
    </li>
  );
}

function SettingsPanel({ patientId, canWrite }: { patientId: string | null; canWrite: boolean }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["fall-settings", patientId], queryFn: () => mlService.fallSettings(patientId) });
  return (
    <Panel title="Detection settings">
      {data && <SettingsForm key={`${data.enabled}-${data.sensitivity}`} initial={data} canWrite={canWrite}
                             onSave={(v) => mlService.updateFallSettings(v, patientId).then(() => qc.invalidateQueries({ queryKey: ["fall-settings"] }))} />}
    </Panel>
  );
}

function SettingsForm({ initial, canWrite, onSave }: { initial: { enabled: boolean; sensitivity: number }; canWrite: boolean; onSave: (v: { enabled: boolean; sensitivity: number }) => Promise<unknown> }) {
  const [enabled, setEnabled] = useState(initial.enabled);
  const [sens, setSens] = useState(Math.round(initial.sensitivity * 100));
  const save = useMutation({ mutationFn: () => onSave({ enabled, sensitivity: sens / 100 }) });
  if (!canWrite) {
    return <p className="text-sm">Recording is {initial.enabled ? "on" : "off"}; events need {Math.round(initial.sensitivity * 100)}% confidence.</p>;
  }
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }} aria-label="Detection settings">
      <FormSuccess message={save.isSuccess ? "Settings saved." : null} />
      <FormError message={save.error ? save.error.message : null} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="accent-trace" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        Record fall-like events for review
      </label>
      <Field id="sens" label={`Confidence needed to record an event: ${sens}%`} hint="Lower values catch more events but raise more false alarms.">
        <input id="sens" type="range" min={5} max={95} step={5} value={sens} onChange={(e) => setSens(Number(e.target.value))} className="accent-trace" />
      </Field>
      <div><Button type="submit" variant="secondary" loading={save.isPending}>Save settings</Button></div>
    </form>
  );
}
