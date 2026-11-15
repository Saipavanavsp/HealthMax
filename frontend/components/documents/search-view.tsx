"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/page-header";
import { PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { documentService } from "@/services/documents";
import type { Relevance, SearchResponse } from "@/types/documents";

const METHOD_LABEL: Record<string, string> = {
  hybrid: "Hybrid (meaning + exact words)",
  semantic: "Meaning only",
  keyword: "Exact words only",
};

export function RelevanceLine({ r }: { r: Relevance }) {
  const parts = [`rank ${r.rank}`];
  if (r.semantic_rank) parts.push(`meaning #${r.semantic_rank}${r.semantic_score != null ? ` (similarity ${r.semantic_score.toFixed(2)})` : ""}`);
  if (r.keyword_rank) parts.push(`exact words #${r.keyword_rank}`);
  if (r.rerank_score != null) parts.push(`re-ranker ${r.rerank_score.toFixed(2)}`);
  return <span>{parts.join(", ")}</span>;
}

export function SearchView() {
  const scope = usePatientScope();
  // The top-bar search can hand over a query (?q=); it pre-fills the field but never runs the search by itself.
  const initial = useSearchParams().get("q") ?? "";
  const [query, setQuery] = useState(initial.slice(0, 500));
  const [mode, setMode] = useState<"hybrid" | "semantic" | "keyword">("hybrid");
  const [res, setRes] = useState<SearchResponse | null>(null);
  const run = useMutation({
    mutationFn: () => documentService.search({ query, mode, k: 15, scope: "all", patient_id: scope.isPatient ? null : scope.patientId }),
    onSuccess: setRes,
  });
  if (!scope.user) return null;
  return (
    <>
      <PageHeader title="Search documents" description="Find passages in the documents you can access. Results link to the exact page. No answer is generated here." />
      <Panel>
        <form className="flex flex-wrap items-end gap-3" aria-label="Search passages" onSubmit={(e) => { e.preventDefault(); if (query.trim().length >= 2) run.mutate(); }}>
          <Field id="search-q" label="Search for">
            <Input id="search-q" className="w-80" value={query} maxLength={500} onChange={(e) => setQuery(e.target.value)} />
          </Field>
          <Field id="search-mode" label="Method">
            <Select id="search-mode" className="w-64" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
              {Object.entries(METHOD_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </Field>
          {!scope.isPatient && scope.user.role !== "admin" && scope.patients.length > 0 && <PatientPicker patients={scope.patients} value={scope.patientId} />}
          <Button type="submit" loading={run.isPending} disabled={query.trim().length < 2}>Search</Button>
        </form>
        <FormError message={run.error ? (run.error instanceof ApiError ? run.error.message : "Search failed.") : null} />
      </Panel>
      {res && (
        <Panel
          className="mt-6"
          title={`${res.results.length} ${res.results.length === 1 ? "passage" : "passages"}`}
          description={`${METHOD_LABEL[res.method.split("+")[0]] ?? res.method}${res.method.includes("rerank") ? ", re-ranked" : ""}; embedding model ${res.embedding_model}.`}
        >
          {res.notice && <p className="mb-3 text-sm text-warn">{res.notice}</p>}
          {res.results.length === 0 ? (
            <EmptyState title="No passage matched">Try other words or the meaning-only method.</EmptyState>
          ) : (
            <ol className="grid gap-3">
              {res.results.map((r) => (
                <li key={r.source_id} className="rounded-md border border-line p-3">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    <Link href={r.viewer_url} className="text-trace hover:underline">{r.document_title}, page {r.page}</Link>
                    {r.section_heading && <span className="font-normal text-muted">{r.section_heading}</span>}
                    {r.kind === "table" && <Badge tone="neutral">Table</Badge>}
                    {r.extraction_method === "ocr" && <Badge tone="warn">OCR</Badge>}
                    {!r.relevant && <Badge tone="neutral">Below the answer threshold</Badge>}
                  </p>
                  <p className="mt-1 text-sm whitespace-pre-line">{r.snippet}</p>
                  <p className="mt-1 text-xs text-muted"><RelevanceLine r={r.relevance} /></p>
                </li>
              ))}
            </ol>
          )}
          <p className="mt-3 text-xs text-muted">{res.score_note}</p>
        </Panel>
      )}
    </>
  );
}
