"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FormError, FormSuccess, Input, Select } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { localInputToIso, nowLocalInput } from "@/lib/metrics";
import { healthService } from "@/services/health";
import type { MetricInfo, MetricType } from "@/types/health";

/** Manual entry. Blood pressure is entered as one reading (systolic/diastolic) and stored as two metrics. */
export function EntryForm({
  scope,
  metrics,
  initialMetric,
}: {
  scope: { patientId: string | null };
  metrics: MetricInfo[];
  initialMetric: MetricType;
}) {
  const qc = useQueryClient();
  const initial = initialMetric === "diastolic_bp" ? "systolic_bp" : initialMetric;
  const [metric, setMetric] = useState<MetricType>(initial);
  const info = metrics.find((m) => m.type === metric)!;
  const isBP = metric === "systolic_bp";
  const [unit, setUnit] = useState(info.unit);
  const [value, setValue] = useState("");
  const [diastolic, setDiastolic] = useState("");
  const [when, setWhen] = useState(nowLocalInput);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: async () => {
      const measured_at = localInputToIso(when);
      const base = { measured_at, notes: notes.trim() || undefined, source: "manual" as const };
      await healthService.create({ ...base, metric_type: metric, value: Number(value), unit }, scope.patientId);
      if (isBP) {
        await healthService.create({ ...base, metric_type: "diastolic_bp", value: Number(diastolic), unit: "mmHg" }, scope.patientId);
      }
    },
    onSuccess: () => {
      setValue("");
      setDiastolic("");
      setNotes("");
      setError(null);
      for (const k of ["measurements", "trend", "overview"]) void qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "The reading could not be saved."),
  });

  function changeMetric(next: MetricType) {
    setMetric(next);
    setUnit(metrics.find((m) => m.type === next)!.unit);
    save.reset();
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (value === "" || Number.isNaN(Number(value))) return setError("Enter a number.");
    if (isBP && (diastolic === "" || Number.isNaN(Number(diastolic)))) return setError("Enter both blood pressure numbers.");
    if (!when) return setError("Enter when the reading was taken.");
    save.mutate();
  }

  const selectable = metrics.filter((m) => m.type !== "diastolic_bp");

  return (
    <Panel title="Add a reading" description="Saved as entered by a person.">
      <form onSubmit={submit} className="grid gap-3" noValidate aria-label="Add a reading">
        <FormError message={error} />
        <FormSuccess message={save.isSuccess ? "Reading saved." : null} />
        <Field id="entry-metric" label="Measurement">
          <Select id="entry-metric" value={metric} onChange={(e) => changeMetric(e.target.value as MetricType)}>
            {selectable.map((m) => (
              <option key={m.type} value={m.type}>
                {m.type === "systolic_bp" ? "Blood pressure" : m.label}
              </option>
            ))}
          </Select>
        </Field>
        {isBP ? (
          <div className="grid grid-cols-2 gap-3">
            <Field id="entry-value" label="Systolic (mmHg)">
              <Input id="entry-value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
            </Field>
            <Field id="entry-diastolic" label="Diastolic (mmHg)">
              <Input id="entry-diastolic" inputMode="decimal" value={diastolic} onChange={(e) => setDiastolic(e.target.value)} />
            </Field>
          </div>
        ) : (
          <div className="grid grid-cols-[1fr_8rem] gap-3">
            <Field id="entry-value" label="Value">
              <Input id="entry-value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
            </Field>
            <Field id="entry-unit" label="Unit">
              <Select id="entry-unit" value={unit} onChange={(e) => setUnit(e.target.value)}>
                {info.accepted_units.filter((u, i, a) => a.indexOf(u) === i).map((u) => (
                  <option key={u} value={u}>{u}</option>
                ))}
              </Select>
            </Field>
          </div>
        )}
        <Field id="entry-when" label="Taken at" hint="Your device's local time.">
          <Input id="entry-when" type="datetime-local" value={when} max={nowLocalInput()} onChange={(e) => setWhen(e.target.value)} />
        </Field>
        <Field id="entry-notes" label="Notes (optional)">
          <Input id="entry-notes" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <div>
          <Button type="submit" loading={save.isPending}>Save reading</Button>
        </div>
      </form>
    </Panel>
  );
}
