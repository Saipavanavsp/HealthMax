"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ScanText, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { LabReviewPanel } from "@/components/documents/lab-review-panel";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { FormError, Input } from "@/components/ui/form";
import { Badge, Panel, Skeleton } from "@/components/ui/panel";
import { cn } from "@/lib/utils";
import { documentService } from "@/services/documents";
import type { DocumentPage } from "@/types/documents";

/** Page image (authenticated fetch; the PDF itself is never exposed) as an object URL. */
function usePageImage(id: string, page: number) {
  const q = useQuery({
    queryKey: ["page-image", id, page],
    queryFn: async () => URL.createObjectURL(await documentService.pageImage(id, page)),
    gcTime: 0, // never reuse a revoked object URL from the cache
  });
  useEffect(() => {
    const u = q.data;
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [q.data]);
  return { url: q.data ?? null, error: q.error, loading: q.isLoading };
}

export function DocumentViewer() {
  const { id } = useParams<{ id: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const pageNum = Math.max(1, Number(search.get("page")) || 1);
  const source = search.get("source");
  const doc = useQuery({ queryKey: ["document", id], queryFn: () => documentService.get(id) });
  const page = useQuery({ queryKey: ["doc-page", id, pageNum, source], queryFn: () => documentService.page(id, pageNum, source), retry: false });
  const image = usePageImage(id, pageNum);
  const [jump, setJump] = useState("");
  const total = doc.data?.page_count ?? page.data?.page_count ?? 1;

  const go = (n: number, src?: string | null) => {
    const p = new URLSearchParams();
    p.set("page", String(Math.min(Math.max(1, n), total)));
    if (src) p.set("source", src);
    router.replace(`${pathname}?${p.toString()}`, { scroll: false });
  };

  return (
    <>
      <PageHeader title={doc.data?.title ?? "Document"} description={doc.data ? `${doc.data.filename}, ${total} ${total === 1 ? "page" : "pages"}` : undefined}>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary"><Link href="/documents">All documents</Link></Button>
          <Button asChild><Link href={`/knowledge?doc=${id}`}>Ask about this document</Link></Button>
          <Button asChild variant="secondary"><Link href={`/assistant?document=${id}`}>Ask the AI assistant</Link></Button>
        </div>
      </PageHeader>
      <nav className="mb-4 flex flex-wrap items-center gap-2" aria-label="Pages">
        <Button size="sm" variant="secondary" onClick={() => go(pageNum - 1)} disabled={pageNum <= 1} aria-label="Previous page"><ChevronLeft className="size-4" aria-hidden /></Button>
        <span className="text-sm tabular-nums" aria-live="polite">Page {pageNum} of {total}</span>
        <Button size="sm" variant="secondary" onClick={() => go(pageNum + 1)} disabled={pageNum >= total} aria-label="Next page"><ChevronRight className="size-4" aria-hidden /></Button>
        <form className="ml-2 flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (Number(jump)) go(Number(jump)); setJump(""); }}>
          <label htmlFor="jump" className="text-sm text-muted">Go to page</label>
          <Input id="jump" className="h-8 w-20" inputMode="numeric" value={jump} onChange={(e) => setJump(e.target.value)} />
        </form>
      </nav>
      <FormError message={page.error ? page.error.message : null} />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="relative w-full overflow-hidden rounded-2xl border border-line bg-white" style={page.data?.width && page.data?.height ? { aspectRatio: `${page.data.width} / ${page.data.height}` } : undefined}>
          {image.url ? (
            // eslint-disable-next-line @next/next/no-img-element -- authenticated blob URL, not a static asset
            <img src={image.url} alt={`Page ${pageNum} of ${doc.data?.title ?? "the document"}`} className="block h-full w-full object-contain" />
          ) : (
            <Skeleton className="aspect-[1/1.41] w-full" />
          )}
          {page.data?.highlight_boxes.map((b, i) => (
            <span key={i} aria-hidden className="pointer-events-none absolute rounded-sm bg-warn/30 ring-2 ring-warn/70"
                  style={{ left: `${b.x0 * 100}%`, top: `${b.top * 100}%`, width: `${(b.x1 - b.x0) * 100}%`, height: `${(b.bottom - b.top) * 100}%` }} />
          ))}
        </div>
        <div className="grid content-start gap-4">
          {doc.data?.category === "medical_report" && doc.data.visibility === "private" && <LabReviewPanel documentId={id} />}
          {page.data ? <PageText p={page.data} source={source} onSelect={(sid) => go(pageNum, sid)} /> : <Skeleton className="h-96" />}
        </div>
      </div>
    </>
  );
}

function PageText({ p, source, onSelect }: { p: DocumentPage; source: string | null; onSelect: (id: string) => void }) {
  const target = p.passages.find((x) => x.id === source) ?? null;
  const before = target?.start != null ? p.text.slice(0, target.start) : p.text;
  const marked = target?.start != null && target.end != null ? p.text.slice(target.start, target.end) : null;
  const after = target?.end != null ? p.text.slice(target.end) : "";
  useEffect(() => {
    if (marked) document.getElementById("cited-passage")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [marked]);
  return (
    <div className="grid content-start gap-4">
      <Panel title="How this page was read">
        <p className="flex flex-wrap items-center gap-2 text-sm">
          {p.method === "ocr" ? (
            <>
              <Badge tone="warn"><ScanText className="mr-1 size-3.5" aria-hidden /> OCR</Badge>
              Scanned page read with OCR{p.ocr_confidence != null ? `, mean word confidence ${Math.round(p.ocr_confidence)}%` : ""}. Recognition errors are possible: check the image.
            </>
          ) : p.method === "text" ? (
            <><Badge tone="ok">Text layer</Badge> Text taken directly from the PDF.</>
          ) : (
            <><Badge tone="neutral">No text</Badge> No readable text was found on this page.</>
          )}
        </p>
        {p.headings.length > 0 && <p className="mt-2 text-sm text-muted">Sections: {p.headings.join(", ")}</p>}
        {p.table_count > 0 && <p className="mt-1 text-sm text-muted">{p.table_count} {p.table_count === 1 ? "table" : "tables"} on this page (indexed separately).</p>}
      </Panel>
      <Panel title="Extracted text" description={target ? "The cited passage is highlighted." : undefined}>
        <div className="max-h-[32rem] overflow-auto text-sm leading-relaxed whitespace-pre-line">
          {before}
          {marked && <mark id="cited-passage" className="rounded-lg bg-warn/30 px-0.5 text-fg">{marked}</mark>}
          {after}
        </div>
        {target && target.start == null && (
          <div className="mt-3 rounded-xl border border-warn/40 bg-warn/10 p-3 text-sm">
            <p className="font-medium">Cited {target.kind === "table" ? "table" : "passage"}</p>
            <p className="mt-1 whitespace-pre-line">{target.text}</p>
          </div>
        )}
      </Panel>
      <Panel title="Indexed passages on this page">
        <ul className="grid gap-2">
          {p.passages.map((x) => (
            <li key={x.id}>
              <button onClick={() => onSelect(x.id)} aria-pressed={x.id === target?.id}
                      className={cn("w-full rounded-xl border px-3 py-2 text-left text-sm hover:bg-surface", x.id === target?.id ? "border-warn" : "border-line")}>
                <span className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  {x.section_heading ?? "No section heading"} · {x.kind}
                  {x.extraction_method === "ocr" && <Badge tone="warn">OCR</Badge>}
                  {x.injection_suspected && <span className="inline-flex items-center gap-1 text-warn"><ShieldAlert className="size-3.5" aria-hidden /> instruction-like text, treated as data</span>}
                </span>
                <span className="mt-1 line-clamp-2 block">{x.text}</span>
              </button>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
