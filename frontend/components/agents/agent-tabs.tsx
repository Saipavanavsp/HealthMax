"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const TABS = [
  { href: "/agents", label: "Workflows" },
  { href: "/agents/approvals", label: "Approvals" },
  { href: "/agents/performance", label: "Performance" },
];

export function AgentTabs() {
  const pathname = usePathname();
  return (
    <nav aria-label="Agent workflow sections" className="mb-6 flex gap-1 border-b border-line">
      {TABS.map((t) => {
        const active = pathname === t.href;
        return (
          <Link
            key={t.href}
            href={t.href}
            aria-current={active ? "page" : undefined}
            className={cn("-mb-px border-b-2 px-3 py-2 text-sm", active ? "border-trace font-semibold" : "border-transparent text-muted hover:text-fg")}
          >
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
