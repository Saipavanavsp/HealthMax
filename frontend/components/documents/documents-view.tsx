"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Loader2, ScanText, ShieldAlert, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { ConsentNotice } from "@/components/ml/shared";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { Badge, EmptyState, Panel, Skeleton } from "@/components/ui/panel";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api-client";
import { cn, formatDateTime } from "@/lib/utils";
import { ACTIVE, documentService } from "@/services/documents";
import type { User } from "@/types/api";
import { CATEGORY_LABEL, STAGE_LABEL, type DocumentCategory, type DocumentRecord, type DocumentStatus, type Visibility } from "@/types/documents";

export function canManageLibrary(user: User): boolean {
  return (
    user.role === "admin" ||
    (user.role === "healthcare_professional" && user.professional_profile?.verification_status === "verified")
  );
}

const kb = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export function DocumentsView() {
  const scope = usePatientScope();
  const user = scope.user;
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<DocumentStatus | "">("");
  const docs = useQuery({
    queryKey: ["documents", scope.patientId, q, status],
    queryFn: () => documentService.list({ scope: "all", patientId: scope.patientId, q, status }),
    enabled: scope.ready && !(scope.noPatients && user?.role !== "admin"),
    // Poll while anything is queued, processing or being deleted.
    refetchInterval: (query) => (query.state.data?.items.some((d) => ACTIVE.includes(d.status)) ? 1500 : false),
  });
  if (!user) return null;
  const isAdmin = user.role === "admin";
  const library = canManageLibrary(user);
  const items = docs.data?.items ?? [];
  const records = items.filter((d) => d.visibility === "private");
  const shared = items.filter((d) => d.visibility === "library");
  const canUploadPrivate = scope.isPatient ? scope.consent !== false : user.role === "healthcare_professional" && !!scope.patientId;

  return (
    <>
      <PageHeader
        title="Documents"
        description="Medical reports and reference documents that the document assistant can quote from. Every answer cites the document and page it came from."
      >
        <div className="flex gap-2">
          <Button asChild variant="secondary"><Link href="/documents/search">Search passages</Link></Button>
          <Button asChild><Link href="/knowledge">Ask your documents</Link></Button>
        </div>
      </PageHeader>
      {!scope.isPatient && !isAdmin && scope.patients.length > 0 && (
        <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <div className="grid content-start gap-6">
          <div className="flex flex-wrap items-end gap-3" role="search" aria-label="Filter documents">
            <Field id="doc-filter" label="Find by title or file name">
              <Input id="doc-filter" className="w-64" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} />
            </Field>
            <Field id="doc-status" label="Status">
              <Select id="doc-status" className="w-44" value={status} onChange={(e) => setStatus(e.target.value as DocumentStatus | "")}>
                <option value="">All</option>
                <option value="completed">Ready</option>
                <option value="pending">Queued</option>
                <option value="processing">Processing</option>
                <option value="failed">Failed</option>
              </Select>
            </Field>
          </div>
          {!isAdmin && (
            <Panel
              title={scope.isPatient ? "Your records" : "Patient records"}
              description={scope.isPatient ? "Only you and the people in your care team can see these." : "Shared with you by the patient."}
            >
              {scope.noPatients ? <NoPatients /> : <DocList docs={records} loading={docs.isLoading} user={user} empty="No records uploaded yet" />}
            </Panel>
          )}
          <Panel title="Reference library" description="Guidelines, research and educational material available to everyone on HealthMax.">
            <DocList docs={shared} loading={docs.isLoading} user={user} empty="The library is empty" />
          </Panel>
        </div>
        <div className="grid content-start gap-6">
          {scope.isPatient && scope.consent === false && (
            <ConsentNotice feature="Documents are indexed with an AI language model so they can be searched." />
          )}
          {(canUploadPrivate || library) && (
            <UploadPanel allowPrivate={canUploadPrivate} allowLibrary={library} patientId={scope.isPatient ? null : scope.patientId} />
          )}
        </div>
      </div>
    </>
  );
}

export function StatusBadge({ d }: { d: DocumentRecord }) {
  if (d.status === "pending" || d.status === "processing" || d.status === "deleting") {
    const stage = d.status === "pending" ? "Queued" : STAGE_LABEL[d.processing_stage ?? ""] ?? "Processing";
    const pages = d.status === "processing" && d.pages_processed ? ` (page ${d.pages_processed}${d.page_count ? ` of ${d.page_count}` : ""})` : "";
    return (
      <span className="inline-flex items-center gap-1 text-xs text-muted" role="status">
        <Loader2 className="size-3 animate-spin" aria-hidden /> {stage}{pages}
      </span>
    );
  }
  if (d.status === "failed") return <Badge tone="danger">Could not be processed</Badge>;
  return <Badge tone="ok">Ready</Badge>;
}

function DocList({ docs, loading, user, empty }: { docs: DocumentRecord[]; loading: boolean; user: User; empty: string }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const done = () => void qc.invalidateQueries({ queryKey: ["documents"] });
  const fail = (e: Error) => setError(e instanceof ApiError ? e.message : "The action failed.");
  const toast = useToast();
  const remove = useMutation({ mutationFn: documentService.remove, onSuccess: () => { setConfirm(null); done(); toast("Document deleted"); }, onError: fail });
  const reindex = useMutation({ mutationFn: documentService.reindex, onSuccess: done, onError: fail });
  if (loading) return <Skeleton className="h-24" />;
  if (docs.length === 0) return <EmptyState title={empty} />;
  return (
    <>
      <FormError message={error} />
      <ul className="divide-y divide-line">
        {docs.map((d) => {
          const manageable =
            d.visibility === "library" ? user.role === "admin" || d.uploaded_by_id === user.id : user.id === d.patient_id || d.uploaded_by_id === user.id;
          const busy = ACTIVE.includes(d.status);
          return (
            <li key={d.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="flex min-w-0 gap-3">
                <FileText className="mt-0.5 size-5 shrink-0 text-muted" aria-hidden />
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {d.status === "completed" ? <Link className="hover:underline" href={`/documents/${d.id}/view`}>{d.title}</Link> : d.title}
                    <StatusBadge d={d} />
                    {d.needs_reindex && <Badge tone="warn">Needs reindexing</Badge>}
                  </p>
                  <p className="text-sm text-muted">
                    {CATEGORY_LABEL[d.category]}, {kb(d.size_bytes)}
                    {d.page_count ? `, ${d.page_count} ${d.page_count === 1 ? "page" : "pages"}` : ""}
                    {d.table_count ? `, ${d.table_count} ${d.table_count === 1 ? "table" : "tables"}` : ""}, added {formatDateTime(d.created_at)}
                  </p>
                  {d.status === "completed" && (d.ocr_page_count || d.flagged_chunk_count) ? (
                    <p className="mt-1 flex flex-wrap gap-2 text-xs text-muted">
                      {d.ocr_page_count ? <span className="inline-flex items-center gap-1"><ScanText className="size-3.5" aria-hidden /> {d.ocr_page_count} {d.ocr_page_count === 1 ? "page" : "pages"} read by OCR (may contain recognition errors)</span> : null}
                      {d.flagged_chunk_count ? <span className="inline-flex items-center gap-1 text-warn"><ShieldAlert className="size-3.5" aria-hidden /> Contains text that looks like instructions to an AI; it is treated as data only</span> : null}
                    </p>
                  ) : null}
                  {d.source_note && <p className="text-sm text-muted">Source: {d.source_note}</p>}
                  {d.status === "failed" && d.error && <p className="text-sm text-danger">{d.error}</p>}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {d.status === "completed" && (
                  <>
                    <Button asChild size="sm" variant="secondary"><Link href={`/knowledge?doc=${d.id}`}>Ask about this</Link></Button>
                    <Button asChild size="sm" variant="ghost"><Link href={`/assistant?document=${d.id}${d.patient_id && user.role !== "patient" ? `&patient=${d.patient_id}` : ""}`}>Assistant</Link></Button>
                    <Button asChild size="sm" variant="ghost"><Link href={`/documents/${d.id}/view`}>Open</Link></Button>
                  </>
                )}
                {!busy && <Button size="sm" variant="ghost" onClick={() => documentService.download(d.id).catch(fail)}>Download</Button>}
                {manageable && !busy && (d.status === "failed" || d.needs_reindex || d.status === "completed") && (
                  <Button size="sm" variant="ghost" loading={reindex.isPending && reindex.variables === d.id} onClick={() => reindex.mutate(d.id)}>
                    Reindex
                  </Button>
                )}
                {manageable && !busy && (confirm === d.id ? (
                  <span className="flex items-center gap-1">
                    <Button size="sm" variant="danger" loading={remove.isPending} onClick={() => remove.mutate(d.id)}>Delete permanently</Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>Keep</Button>
                  </span>
                ) : (
                  <Button size="sm" variant="ghost" onClick={() => setConfirm(d.id)}>Delete</Button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}

interface QueuedFile {
  key: string;
  file: File;
  title: string;
  progress: number;
  state: "waiting" | "uploading" | "uploaded" | "failed";
  error?: string;
}

function UploadPanel({ allowPrivate, allowLibrary, patientId }: { allowPrivate: boolean; allowLibrary: boolean; patientId: string | null }) {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [queue, setQueue] = useState<QueuedFile[]>([]);
  const [dragging, setDragging] = useState(false);
  const [visibility, setVisibility] = useState<Visibility>(allowPrivate ? "private" : "library");
  const [category, setCategory] = useState<DocumentCategory>(allowPrivate ? "medical_report" : "guideline");
  const [sourceNote, setSourceNote] = useState("");
  const [attest, setAttest] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const categories = (Object.keys(CATEGORY_LABEL) as DocumentCategory[]).filter((c) => visibility === "private" || c !== "medical_report");

  function add(files: FileList | File[]) {
    setError(null);
    const pdfs = Array.from(files).filter((f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"));
    if (pdfs.length < Array.from(files).length) setError("Only PDF files can be added.");
    setQueue((q) => [
      ...q,
      ...pdfs.map((f) => ({ key: `${f.name}-${f.size}-${f.lastModified}`, file: f, title: f.name.replace(/\.pdf$/i, ""), progress: 0, state: "waiting" as const })),
    ]);
  }

  const update = (key: string, patch: Partial<QueuedFile>) => setQueue((q) => q.map((x) => (x.key === key ? { ...x, ...patch } : x)));

  async function uploadAll(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!queue.some((x) => x.state === "waiting" || x.state === "failed")) return setError("Add at least one PDF.");
    if (visibility === "library" && !attest) return setError("Confirm the documents contain no personal information.");
    setRunning(true);
    for (const item of queue.filter((x) => x.state === "waiting" || x.state === "failed")) {
      update(item.key, { state: "uploading", progress: 0, error: undefined });
      try {
        await documentService.upload(
          { file: item.file, title: item.title.trim() || item.file.name, category, visibility, sourceNote, patientId: visibility === "private" ? patientId : null },
          (p) => update(item.key, { progress: p }),
        );
        update(item.key, { state: "uploaded", progress: 1 });
        void qc.invalidateQueries({ queryKey: ["documents"] });
      } catch (err) {
        update(item.key, { state: "failed", error: err instanceof ApiError ? err.message : "Upload failed." });
      }
    }
    setRunning(false);
  }

  return (
    <Panel title="Add documents" description="PDF files. Text, headings and tables are extracted page by page; scanned pages are read with OCR.">
      <form className="grid gap-3" onSubmit={uploadAll} aria-label="Add documents" noValidate>
        <FormError message={error} />
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files); }}
          className={cn("grid place-items-center gap-2 rounded-2xl border-2 border-dashed px-4 py-6 text-center text-sm",
                        dragging ? "border-trace bg-trace/5" : "border-line")}
        >
          <UploadCloud className="size-6 text-muted" aria-hidden />
          <p>Drop PDF files here, or</p>
          <Button type="button" size="sm" variant="secondary" onClick={() => fileRef.current?.click()}>Choose files</Button>
          <input ref={fileRef} id="doc-files" type="file" multiple accept="application/pdf,.pdf" className="sr-only" aria-label="PDF files"
                 onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
        </div>
        {queue.length > 0 && (
          <ul className="grid gap-2" aria-label="Files to upload">
            {queue.map((x) => (
              <li key={x.key} className="rounded-xl border border-line p-2 text-sm">
                <div className="flex items-center gap-2">
                  <Input aria-label={`Title for ${x.file.name}`} className="h-8 flex-1" value={x.title} maxLength={300}
                         disabled={x.state === "uploading" || x.state === "uploaded"} onChange={(e) => update(x.key, { title: e.target.value })} />
                  <span className="w-16 text-right text-xs text-muted tabular-nums">{kb(x.file.size)}</span>
                  {x.state !== "uploading" && (
                    <button type="button" aria-label={`Remove ${x.file.name}`} onClick={() => setQueue((q) => q.filter((y) => y.key !== x.key))}>
                      <X className="size-4 text-muted" aria-hidden />
                    </button>
                  )}
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-lg bg-surface" role="progressbar" aria-label={`Upload progress for ${x.title}`}
                     aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(x.progress * 100)}>
                  <div className={cn("h-full rounded-lg transition-[width]", x.state === "failed" ? "bg-danger" : "bg-trace")} style={{ width: `${Math.round(x.progress * 100)}%` }} />
                </div>
                <p className={cn("mt-1 text-xs", x.state === "failed" ? "text-danger" : "text-muted")}>
                  {{ waiting: "Ready to upload", uploading: `Uploading ${Math.round(x.progress * 100)}%`, uploaded: "Uploaded; processing in the list", failed: x.error }[x.state]}
                </p>
              </li>
            ))}
          </ul>
        )}
        {allowPrivate && allowLibrary && (
          <fieldset className="grid gap-2 text-sm">
            <legend className="mb-1 font-medium">Who can see them</legend>
            <label className="flex items-center gap-2"><input type="radio" className="accent-trace" checked={visibility === "private"} onChange={() => setVisibility("private")} /> Patient record (private)</label>
            <label className="flex items-center gap-2"><input type="radio" className="accent-trace" checked={visibility === "library"} onChange={() => { setVisibility("library"); if (category === "medical_report") setCategory("guideline"); }} /> Reference library (everyone)</label>
          </fieldset>
        )}
        <Field id="doc-category" label="Type">
          <Select id="doc-category" value={category} onChange={(e) => setCategory(e.target.value as DocumentCategory)}>
            {categories.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
          </Select>
        </Field>
        {visibility === "library" && (
          <>
            <Field id="doc-source" label="Publisher, year or link" hint="Shown with every citation so readers can check the original.">
              <Input id="doc-source" value={sourceNote} maxLength={500} onChange={(e) => setSourceNote(e.target.value)} />
            </Field>
            <label className="flex gap-2 text-sm">
              <input type="checkbox" className="mt-1 accent-trace" checked={attest} onChange={(e) => setAttest(e.target.checked)} />
              <span>These documents contain no personal health information and I have the right to share them with all HealthMax users.</span>
            </label>
          </>
        )}
        <div className="flex items-center gap-3">
          <Button type="submit" loading={running}>Upload {queue.filter((x) => x.state === "waiting" || x.state === "failed").length || ""} {queue.length === 1 ? "document" : "documents"}</Button>
          {queue.some((x) => x.state === "uploaded") && !running && (
            <Button type="button" variant="ghost" size="sm" onClick={() => setQueue((q) => q.filter((x) => x.state !== "uploaded"))}>Clear finished</Button>
          )}
        </div>
      </form>
    </Panel>
  );
}
