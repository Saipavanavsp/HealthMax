"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Loader2, Plus, RotateCcw, Send } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { RunDetail } from "@/components/agents/run-detail-view";
import { DoctorAvatar } from "@/components/doctor-avatar";
import { PageHeader } from "@/components/page-header";
import { NoPatients, PatientPicker, usePatientScope } from "@/components/patient-scope";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/panel";
import { ApiError } from "@/lib/api-client";
import { agentService } from "@/services/agents";
import { documentService } from "@/services/documents";

const EXAMPLES = [
  "How has my heart rate been this week?",
  "Generate my weekly report",
  "Were there any fall-like events recently?",
  "What does my discharge letter say about follow-up?",
  "Is there research evidence on sleep and blood pressure?",
];

export function AssistantView() {
  const scope = usePatientScope();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const qc = useQueryClient();
  const conversationId = search.get("conversation");
  const [text, setText] = useState(() => search.get("q") ?? "");
  const [docIds, setDocIds] = useState<string[]>(() => (search.get("document") ? [search.get("document") as string] : []));
  const end = useRef<HTMLDivElement>(null);
  const turns = useQuery({
    queryKey: ["agent-runs", "conversation", conversationId],
    queryFn: () => agentService.runs({ conversationId, pageSize: 50 }),
    enabled: !!conversationId,
  });
  const send = useMutation({
    mutationFn: (request: string) =>
      agentService.start({
        request,
        patient_id: scope.isPatient ? null : scope.patientId,
        conversation_id: conversationId,
        options: docIds.length ? { document_ids: docIds } : undefined,
      }),
    onSuccess: (run) => {
      setText("");
      qc.setQueryData(["agent-run", run.id], run);
      if (!conversationId && run.conversation_id) {
        const next = new URLSearchParams(search.toString());
        next.set("conversation", run.conversation_id);
        router.replace(`${pathname}?${next.toString()}`, { scroll: false });
      }
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });
  const items = [...(turns.data?.items ?? [])].reverse();
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [items.length]);
  if (!scope.user) return null;
  const isAdmin = scope.user.role === "admin";

  return (
    <>
      <PageHeader
        title="AI assistant"
        description="Ask in your own words. Only the agents your request needs will run, a safety agent checks every answer, and anything that records or shares information waits for a person to approve it."
      >
        <div className="flex flex-wrap gap-2">
          {conversationId && (
            <Button asChild variant="secondary" size="sm">
              <Link href={pathname}><Plus className="size-3.5" aria-hidden /> New conversation</Link>
            </Button>
          )}
          <Button asChild variant="ghost" size="sm">
            <Link href="/assistant/history"><History className="size-3.5" aria-hidden /> Conversation history</Link>
          </Button>
        </div>
      </PageHeader>
      {!scope.isPatient && !isAdmin && scope.patients.length > 0 && (
        <div className="mb-6"><PatientPicker patients={scope.patients} value={scope.patientId} /></div>
      )}
      {scope.noPatients && !isAdmin ? (
        <NoPatients />
      ) : (
        <div className="mx-auto grid max-w-4xl gap-6">
          {conversationId && turns.isLoading && <Skeleton className="h-40" />}
          {items.length === 0 && !turns.isLoading && !send.isPending && (
            <section aria-labelledby="assistant-welcome" className="grid justify-items-center gap-4 py-6 text-center sm:py-10">
              <DoctorAvatar className="size-20 rounded-full ring-1 ring-line" />
              <div>
                <h2 id="assistant-welcome" className="type-title text-3xl">What would you like to know?</h2>
                <p className="mt-2 text-sm text-muted">Pick a suggestion or write your own request below.</p>
              </div>
              <ul className="flex max-w-2xl flex-wrap justify-center gap-2" aria-label="Suggested questions">
                {EXAMPLES.map((e) => (
                  <li key={e}>
                    <button
                      type="button"
                      onClick={() => { setText(e); document.getElementById("assistant-input")?.focus(); }}
                      className="card pressable rounded-full px-4 py-2 text-sm hover:bg-surface"
                    >
                      {e}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {items.map((r) => (
            <article key={r.id} className="grid gap-3" aria-label={`Request: ${r.request ?? ""}`}>
              <p className="ml-auto max-w-[85%] rounded-3xl rounded-br-lg bg-fg px-4 py-2.5 text-sm text-bg">{r.request ?? r.question}</p>
              <div className="flex gap-3">
                <DoctorAvatar className="hidden size-9 shrink-0 rounded-full ring-1 ring-line sm:block" />
                <div className="min-w-0 flex-1"><RunDetail id={r.id} compact /></div>
              </div>
            </article>
          ))}
          {send.isPending && (
            <div className="grid gap-3" role="status">
              <p className="ml-auto max-w-[85%] rounded-3xl rounded-br-lg bg-fg px-4 py-2.5 text-sm text-bg">{send.variables}</p>
              <div className="flex items-center gap-3 text-sm text-muted">
                <DoctorAvatar className="hidden size-9 shrink-0 rounded-full ring-1 ring-line sm:block" />
                <Loader2 className="size-4 animate-spin" aria-hidden /> Starting the workflow…
              </div>
            </div>
          )}
          <div ref={end} />
          <form
            aria-label="Ask the agents"
            className="glass sticky bottom-4 grid gap-2 p-3"
            onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 3) send.mutate(text.trim()); }}
          >
            <DocumentScope patientId={scope.isPatient ? null : scope.patientId} ready={scope.ready} value={docIds} onChange={setDocIds} />
            <label htmlFor="assistant-input" className="sr-only">Your request</label>
            <div className="flex items-end gap-2">
              <textarea
                id="assistant-input"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
                rows={2}
                maxLength={2000}
                placeholder="For example: Generate my weekly report"
                className="min-h-11 flex-1 resize-none rounded-2xl border border-line bg-bg px-4 py-2.5 text-sm placeholder:text-muted focus-visible:outline-2 focus-visible:outline-ring"
              />
              <Button type="submit" loading={send.isPending} disabled={text.trim().length < 3} aria-label="Send" className="size-11 shrink-0 px-0">
                {!send.isPending && <Send className="size-4" aria-hidden />}
              </Button>
            </div>
            {send.error && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="min-w-0 flex-1">
                  <FormError message={send.error instanceof ApiError ? send.error.message : "The request could not be sent."} />
                </div>
                {send.variables && (
                  <Button type="button" variant="secondary" size="sm" onClick={() => send.mutate(send.variables)}>
                    <RotateCcw className="size-3.5" aria-hidden /> Try again
                  </Button>
                )}
              </div>
            )}
          </form>
          {/* Below the composer, not inside it: keeps the sticky composer short on phones. */}
          <p role="note" className="-mt-3 px-4 text-center text-xs text-muted">
            The agents summarise and quote. They do not diagnose, recommend medication or treatment changes, confirm fall-like
            events, or contact anyone. If someone may be in danger, call your local emergency number.
          </p>
        </div>
      )}
    </>
  );
}

/** Optional: answer only from chosen documents (the server still checks each one may be opened). */
function DocumentScope({ patientId, ready, value, onChange }: { patientId: string | null; ready: boolean; value: string[]; onChange: (v: string[]) => void }) {
  const [open, setOpen] = useState(value.length > 0);
  const docs = useQuery({
    queryKey: ["documents", "completed", patientId],
    queryFn: () => documentService.list({ scope: "all", patientId, status: "completed" }),
    enabled: ready && open,
  });
  const chosen = docs.data?.items.filter((d) => value.includes(d.id)) ?? [];
  return (
    <div className="text-sm">
      <button type="button" className="text-trace hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>
        {value.length ? `Answering from ${value.length} chosen document${value.length === 1 ? "" : "s"}` : "Answer from specific documents"}
      </button>
      {open && (
        <div className="mt-2 grid gap-2 rounded-xl border border-line p-2">
          {docs.isLoading && <p className="text-muted">Loading documents…</p>}
          {docs.data?.items.length === 0 && <p className="text-muted">No processed documents yet. Upload them on the Documents page.</p>}
          <ul className="grid max-h-40 gap-1 overflow-y-auto" aria-label="Documents to answer from">
            {docs.data?.items.map((d) => (
              <li key={d.id}>
                <label className="flex items-center gap-2">
                  <input type="checkbox" className="accent-trace" checked={value.includes(d.id)}
                         onChange={(e) => onChange(e.target.checked ? [...value, d.id].slice(0, 20) : value.filter((x) => x !== d.id))} />
                  <span className="truncate">{d.title}</span>
                  <span className="ml-auto shrink-0 text-xs text-muted">{d.visibility === "library" ? "Library" : "Private"}</span>
                </label>
              </li>
            ))}
          </ul>
          {value.length > 0 && (
            <p className="flex items-center justify-between text-xs text-muted">
              {chosen.length ? chosen.map((d) => d.title).join(", ") : `${value.length} selected`}
              <button type="button" className="text-trace hover:underline" onClick={() => onChange([])}>Clear</button>
            </p>
          )}
        </div>
      )}
    </div>
  );
}