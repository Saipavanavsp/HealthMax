"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";
import { healthService } from "@/services/health";
import type { ImportReport } from "@/types/health";

export function CsvImportPanel({ scope }: { scope: { patientId: string | null } }) {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<"device" | "manual">("device");
  const [templateError, setTemplateError] = useState<string | null>(null);
  const history = useQuery({ queryKey: ["imports", scope.patientId], queryFn: () => healthService.imports(scope.patientId) });

  const upload = useMutation({
    mutationFn: () => healthService.importCsv(file!, source, scope.patientId),
    onSuccess: () => {
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
      for (const k of ["measurements", "trend", "overview", "imports"]) void qc.invalidateQueries({ queryKey: [k] });
    },
  });

  return (
    <Panel title="Import from a CSV file" description="One reading per row. Rows with problems are skipped and listed; the rest are imported.">
      <form
        className="grid gap-4"
        aria-label="Import CSV"
        onSubmit={(e) => {
          e.preventDefault();
          if (file) upload.mutate();
        }}
      >
        <div className="grid gap-1.5">
          <label htmlFor="csv-file" className="text-sm font-medium">CSV file (UTF-8, up to 5 MB)</label>
          <input
            id="csv-file"
            ref={fileRef}
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              upload.reset();
            }}
            className="text-sm file:mr-3 file:rounded-md file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:text-sm file:font-semibold file:text-fg"
          />
        </div>
        <fieldset className="grid gap-2 text-sm">
          <legend className="mb-1 font-medium">These values are</legend>
          <label className="flex items-center gap-2">
            <input type="radio" name="csv-source" checked={source === "device"} onChange={() => setSource("device")} className="accent-trace" />
            Measured by a device (an export from a monitor or wearable)
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="csv-source" checked={source === "manual"} onChange={() => setSource("manual")} className="accent-trace" />
            Recorded by hand
          </label>
        </fieldset>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={!file} loading={upload.isPending}>Import file</Button>
          <Button
            type="button"
            variant="link"
            onClick={() => healthService.downloadTemplate().catch((e: Error) => setTemplateError(e.message))}
          >
            Download a template
          </Button>
        </div>
        <FormError message={templateError} />
        <FormError message={upload.error ? (upload.error instanceof ApiError ? upload.error.message : "The file could not be imported.") : null} />
        {upload.data && <ImportResult report={upload.data} />}
      </form>

      {history.data && history.data.length > 0 && (
        <div className="mt-6 border-t border-line pt-4">
          <h3 className="mb-2 text-sm font-semibold">Recent imports</h3>
          <ul className="divide-y divide-line text-sm">
            {history.data.slice(0, 5).map((h) => (
              <li key={h.id} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="truncate">{h.filename}</span>
                <span className="text-muted">
                  {h.rows_imported} imported, {h.rows_rejected} skipped. {formatDateTime(h.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

function ImportResult({ report }: { report: ImportReport }) {
  return (
    <div role="status" className="rounded-md border border-line bg-surface px-4 py-3 text-sm">
      <p className="font-medium">
        Imported {report.rows_imported} of {report.rows_total} rows.
        {report.rows_duplicate > 0 && ` ${report.rows_duplicate} were already recorded.`}
        {report.rows_rejected > 0 && ` ${report.rows_rejected} could not be read.`}
      </p>
      {report.errors && report.errors.length > 0 && (
        <ul className="mt-2 max-h-40 list-inside list-disc overflow-auto text-muted">
          {report.errors.map((e) => (
            <li key={e.row}>
              Row {e.row}: {e.error}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
