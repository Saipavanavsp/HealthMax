"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Badge, Panel } from "@/components/ui/panel";
import { useToast } from "@/components/ui/toast";
import { formatDateTime } from "@/lib/utils";
import { deviceService } from "@/services/devices";
import type { ImportPreview, ImportResult } from "@/types/devices";

/**
 * Upload a device file: a CSV file, or the Apple Health export (export.zip, or export.xml from inside it).
 * Step 1 shows a preview (nothing saved); step 2 imports and shows added / skipped / rejected counts.
 */
export function ImportPanel() {
  const inputId = useId();
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const check = useMutation({
    mutationFn: (f: File) => deviceService.previewImport(f),
    onSuccess: (p) => {
      setPreview(p);
      setError(null);
    },
    onError: (e: Error) => setError(e.message),
  });
  const save = useMutation({
    mutationFn: (f: File) => deviceService.runImport(f),
    onSuccess: (r) => {
      setResult(r);
      setPreview(null);
      setError(null);
      qc.invalidateQueries({ queryKey: ["overview"] });
      qc.invalidateQueries({ queryKey: ["measurements"] });
      toast(`Import finished: ${r.added} added`);
    },
    onError: (e: Error) => setError(e.message),
  });

  const pick = (f: File | null) => {
    setFile(f);
    setPreview(null);
    setResult(null);
    setError(null);
    if (f) check.mutate(f);
  };

  return (
    <Panel
      title="Upload a device file"
      description="A CSV file, or your Apple Health export (export.zip). Readings go to your own account only. The file is deleted from the server after reading."
    >
      <div className="grid gap-4">
        <div>
          <label htmlFor={inputId} className="text-sm font-medium">
            Choose a file (.csv, .zip or .xml)
          </label>
          <input
            id={inputId}
            type="file"
            accept=".csv,.zip,.xml,text/csv,application/zip,text/xml"
            className="mt-2 block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-surface file:px-4 file:py-2.5 file:font-medium"
            onChange={(e) => pick(e.target.files?.[0] ?? null)}
          />
          <p className="mt-2 text-xs text-muted">
            On iPhone: Health app → your picture → Export All Health Data, then upload the export.zip file here.
          </p>
        </div>

        {check.isPending && <p role="status" className="text-sm text-muted">Reading the file…</p>}
        <FormError message={error} />

        {preview && file && (
          <div className="grid gap-3" aria-label="Preview">
            <h3 className="text-sm font-semibold">Preview - nothing is saved yet</h3>
            <Counts data={preview} />
            <Button onClick={() => save.mutate(file)} loading={save.isPending} disabled={preview.metrics.length === 0} className="w-full sm:w-auto">
              Import these readings
            </Button>
          </div>
        )}

        {result && (
          <div className="grid gap-3" aria-label="Import result">
            <h3 className="text-sm font-semibold">Import finished</h3>
            <dl className="grid grid-cols-3 gap-2 text-center">
              <Stat label="Added" value={result.added} />
              <Stat label="Skipped" value={result.skipped} />
              <Stat label="Rejected" value={result.rejected} />
            </dl>
            <p className="text-xs text-muted">
              Skipped: {result.duplicates} already saved, {result.unsupported} not supported
              {result.skipped_other_app ? `, ${result.skipped_other_app} from another app (to avoid counting twice)` : ""}.
            </p>
            <Errors data={result} />
          </div>
        )}
      </div>
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border border-line px-2 py-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Counts({ data }: { data: ImportPreview }) {
  return (
    <>
      {data.metrics.length === 0 ? (
        <p className="text-sm">No supported readings were found in this file.</p>
      ) : (
        <ul className="grid gap-2">
          {data.metrics.map((m) => (
            <li key={m.metric_type} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2 text-sm">
              <span className="font-medium">{m.label}</span>
              <span className="text-muted">
                {m.count} {m.count === 1 ? "reading" : "readings"}
                {m.first && m.last ? ` · ${formatDateTime(m.first)} - ${formatDateTime(m.last)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        <Badge>{data.total} records in the file</Badge>
        {data.unsupported > 0 && <Badge>{data.unsupported} not supported (skipped)</Badge>}
        {data.rejected > 0 && <Badge tone="warn">{data.rejected} rejected</Badge>}
      </div>
      {data.notes.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-muted">
          {data.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      <Errors data={data} />
    </>
  );
}

function Errors({ data }: { data: ImportPreview }) {
  if (data.errors.length === 0) return null;
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-muted">Why some records were rejected (first {data.errors.length})</summary>
      <ul className="mt-2 grid gap-1">
        {data.errors.map((e, i) => (
          <li key={i}>
            {e.row ? `Record ${e.row}: ` : ""}
            {e.error}
          </li>
        ))}
      </ul>
    </details>
  );
}
