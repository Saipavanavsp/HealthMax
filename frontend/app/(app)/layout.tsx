import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";

export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  // AppShell reads the URL (usePathname). On routes with dynamic params (e.g. /documents/[id]/view) that is only
  // known at request time, so with Cache Components it needs a Suspense boundary (static routes still prerender).
  return (
    <Suspense fallback={<div className="flex min-h-dvh items-center justify-center text-sm text-muted" role="status">Loading…</div>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
