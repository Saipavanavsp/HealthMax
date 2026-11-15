"use client";

import { Activity, BarChart3, Bot, ClipboardList, FileText, HeartHandshake, Scale, Footprints, MessageSquareText, LayoutDashboard, ShieldAlert, TrendingUp, LogOut, Menu, Settings, ShieldCheck, Workflow, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo, SafetyNotice } from "@/components/brand";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { useAuth } from "@/components/providers/auth-provider";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn, roleLabel } from "@/lib/utils";
import type { Role } from "@/types/api";

interface NavItem {
  section: string;
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  roles?: Role[];
  exact?: boolean;
}

// Only implemented pages are listed, grouped by what people come to do.
const PATIENT_DATA: Role[] = ["patient", "caregiver", "healthcare_professional"];
const NAV: NavItem[] = [
  { section: "Overview", href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { section: "Overview", href: "/care", label: "Care centre", icon: HeartHandshake, roles: ["caregiver", "healthcare_professional"] },
  { section: "Overview", href: "/assistant", label: "AI assistant", icon: Bot },
  { section: "Health", href: "/monitoring", label: "Health monitoring", icon: Activity, roles: PATIENT_DATA },
  { section: "Health", href: "/anomalies", label: "Unusual changes", icon: TrendingUp, roles: PATIENT_DATA },
  { section: "Health", href: "/activity", label: "Activity recognition", icon: Footprints, roles: PATIENT_DATA },
  { section: "Health", href: "/fall-detection", label: "Fall-like events", icon: ShieldAlert, roles: PATIENT_DATA },
  { section: "Records", href: "/reports", label: "Reports", icon: ClipboardList },
  { section: "Records", href: "/documents", label: "Documents", icon: FileText },
  { section: "Records", href: "/knowledge", label: "Ask your documents", icon: MessageSquareText },
  { section: "AI and models", href: "/agents", label: "Agent workflows", icon: Workflow },
  { section: "AI and models", href: "/models", label: "Model performance", icon: BarChart3, exact: true },
  { section: "AI and models", href: "/models/evaluation", label: "Model evaluation", icon: Scale },
  { section: "Account", href: "/settings", label: "Settings", icon: Settings },
  { section: "Account", href: "/admin", label: "Administration", icon: ShieldCheck, roles: ["admin"] },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { status, user, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (status === "anonymous") router.replace("/login");
  }, [status, router]);

  if (status !== "authenticated" || !user) {
    return (
      <div className="flex min-h-dvh items-center justify-center text-sm text-muted" role="status">
        Checking your session…
      </div>
    );
  }

  const items = NAV.filter((n) => !n.roles || n.roles.includes(user.role));

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-bg focus:p-2">
        Skip to content
      </a>
      <aside
        className={cn(
          "print:hidden fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-sidebar text-sidebar-fg transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
        aria-label="Main navigation"
      >
        <div className="flex items-center justify-between px-5 py-5">
          <Logo href="/dashboard" className="text-white" />
          <button className="lg:hidden" onClick={() => setOpen(false)} aria-label="Close navigation">
            <X className="size-5" />
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto px-3 pb-3">
          {[...new Set(items.map((i) => i.section))].map((section) => (
          <div key={section} className="mb-3">
          <p className="px-3 pb-1 text-[11px] font-medium text-sidebar-fg/70">{section}</p>
          <ul className="grid gap-0.5">
            {items.filter((i) => i.section === section).map(({ href, label, icon: Icon, exact }) => {
              const active = pathname === href || (!exact && pathname.startsWith(`${href}/`));
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={() => setOpen(false)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-md px-3 py-2 text-sm",
                      active ? "bg-white/10 font-semibold text-white" : "hover:bg-white/5 hover:text-white",
                    )}
                  >
                    <Icon className="size-4" />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
          </div>
          ))}
        </nav>
        <div className="border-t border-white/10 px-5 py-4">
          <p className="truncate text-sm font-medium text-white">{user.full_name}</p>
          <p className="text-xs">{roleLabel(user.role)}</p>
          <div className="mt-3 flex items-center gap-1">
            <NotificationBell className="hidden lg:inline-flex" />
            <ThemeToggle />
            <button
              onClick={handleLogout}
              className="inline-flex h-9 items-center gap-2 rounded-md px-2 text-sm hover:bg-white/10"
            >
              <LogOut className="size-4" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-bg px-4 py-3 print:hidden lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open navigation" aria-expanded={open} className="inline-flex size-9 items-center justify-center rounded-md hover:bg-surface">
            <Menu className="size-5" />
          </button>
          <Logo href="/dashboard" />
          <NotificationBell className="ml-auto hover:bg-surface" />
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl min-w-0 flex-1 px-4 py-6 sm:px-8 sm:py-8 print:max-w-none print:p-0">
          {children}
        </main>
        <footer className="mx-auto w-full max-w-6xl px-4 pb-6 print:hidden sm:px-8">
          <SafetyNotice />
        </footer>
      </div>
    </div>
  );
}
