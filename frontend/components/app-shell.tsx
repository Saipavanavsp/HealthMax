"use client";

import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  ChevronRight,
  ClipboardList,
  FileText,
  Footprints,
  HeartPulse,
  HeartHandshake,
  LayoutGrid,
  LogOut,
  Menu,
  MessageSquareText,
  Ruler,
  Scale,
  Search,
  Settings,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  Users,
  Workflow,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { DropdownMenu } from "radix-ui";
import { useEffect, useId, useMemo, useState } from "react";
import { SafetyNotice } from "@/components/brand";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { useAuth } from "@/components/providers/auth-provider";
import { DoctorAvatar } from "@/components/doctor-avatar";
import { ThemeSwitch } from "@/components/theme-toggle";
import { cn, roleLabel } from "@/lib/utils";
import type { Role } from "@/types/api";

interface NavItem {
  section: string;
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  roles?: Role[];
  exact?: boolean;
  /** Extra search words for the top-bar page search. */
  keywords?: string;
  /** Render the assistant's doctor avatar instead of an icon. */
  avatar?: boolean;
}

// Only implemented pages are listed, grouped by what people come to do.
const PATIENT_DATA: Role[] = ["patient", "caregiver", "healthcare_professional"];
const CARERS: Role[] = ["caregiver", "healthcare_professional"];
const NAV: NavItem[] = [
  { section: "Overview", href: "/dashboard", label: "Dashboard", icon: LayoutGrid, keywords: "overview home" },
  { section: "Overview", href: "/care", label: "Care centre", icon: HeartHandshake, roles: CARERS, keywords: "patients" },
  { section: "Health", href: "/body", label: "Body and organs", icon: HeartPulse, roles: PATIENT_DATA, keywords: "heart lungs brain kidneys liver stomach legs organ" },
  { section: "Health", href: "/monitoring", label: "Health monitoring", icon: Activity, roles: PATIENT_DATA, exact: true, keywords: "vitals trends heart rate blood pressure" },
  { section: "Health", href: "/monitoring#readings", label: "Measurements", icon: Ruler, roles: PATIENT_DATA, keywords: "readings history add reading import csv" },
  { section: "Health", href: "/activity", label: "Activity recognition", icon: Footprints, roles: PATIENT_DATA, keywords: "walking har" },
  { section: "Health", href: "/fall-detection", label: "Fall-like events", icon: ShieldAlert, roles: PATIENT_DATA, keywords: "fall detection" },
  { section: "Health", href: "/anomalies", label: "Unusual changes", icon: TrendingUp, roles: PATIENT_DATA, keywords: "anomaly detection" },
  { section: "Records", href: "/documents", label: "Documents", icon: FileText, keywords: "upload pdf" },
  { section: "Records", href: "/knowledge", label: "Ask your documents", icon: MessageSquareText, keywords: "questions citations rag" },
  { section: "Records", href: "/reports", label: "Reports", icon: ClipboardList, keywords: "weekly summary print pdf" },
  { section: "Assistant", href: "/assistant", label: "AI assistant", icon: Bot, keywords: "chat agent doctor", avatar: true },
  { section: "Assistant", href: "/agents", label: "Agent workflows", icon: Workflow, keywords: "approvals runs trace" },
  { section: "Assistant", href: "/models", label: "Model performance", icon: BarChart3, exact: true, keywords: "ml metrics" },
  { section: "Assistant", href: "/models/evaluation", label: "Model evaluation", icon: Scale, keywords: "ml evaluation" },
  { section: "People", href: "/notifications", label: "Notifications", icon: Bell, keywords: "alerts" },
  { section: "People", href: "/settings#care-team", label: "Care team", icon: Users, roles: ["patient"], keywords: "share access caregiver clinician" },
  { section: "Account", href: "/settings", label: "Settings", icon: Settings, exact: true, keywords: "profile password sessions privacy" },
  { section: "Account", href: "/admin", label: "Administration", icon: ShieldCheck, roles: ["admin"], keywords: "users audit" },
];

function isActive(item: NavItem, pathname: string): boolean {
  if (item.href.includes("#")) return false; // anchors inside a page never claim the page itself
  return pathname === item.href || (!item.exact && pathname.startsWith(`${item.href}/`));
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { status, user, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (status === "anonymous") router.replace("/login");
  }, [status, router]);

  const items = useMemo(() => (user ? NAV.filter((n) => !n.roles || n.roles.includes(user.role)) : []), [user]);

  if (status !== "authenticated" || !user) {
    return (
      <div className="flex min-h-dvh items-center justify-center text-sm text-muted" role="status">
        Checking your session…
      </div>
    );
  }

  // The most specific matching entry names the page (e.g. /models/evaluation over /models).
  const current =
    [...items].filter((i) => isActive(i, pathname)).sort((a, b) => b.href.length - a.href.length)[0] ??
    [...items].filter((i) => !i.href.includes("#") && pathname.startsWith(i.href)).sort((a, b) => b.href.length - a.href.length)[0];

  const assistant = items.find((i) => i.avatar);
  const railItems = items.filter((i) => !i.avatar);

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[6.5rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-md focus:bg-bg focus:p-2">
        Skip to content
      </a>
      {/*
        Navigation: a slim icon rail on large screens (labels become tooltips but stay the links' accessible
        names), a labelled drawer on small screens.
      */}
      <aside
        className={cn(
          "print:hidden fixed inset-y-0 left-0 z-40 w-72 p-3 transition-transform lg:sticky lg:top-0 lg:h-dvh lg:w-auto lg:translate-x-0 lg:py-4 lg:pr-0 lg:pl-4",
          open ? "translate-x-0" : "-translate-x-full",
        )}
        aria-label="Main navigation"
      >
        <div className="flex h-full flex-col rounded-[2rem] bg-sidebar lg:items-center">
          <div className="flex items-center justify-between px-5 pt-5 pb-3 lg:px-0 lg:pt-6">
            <Link href="/dashboard" aria-label="HealthMax home" className="inline-flex items-center gap-2 font-display text-lg font-medium">
              <svg viewBox="0 0 28 28" className="size-9" aria-hidden>
                <rect width="28" height="28" rx="9" fill="var(--bg)" />
                <path d="M4 15h5l2-6 3.5 11 2.5-7 1.5 2H24" fill="none" stroke="var(--accent)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <span className="lg:sr-only">HealthMax</span>
            </Link>
            <button className="inline-flex size-8 items-center justify-center rounded-full hover:bg-bg lg:hidden" onClick={() => setOpen(false)} aria-label="Close navigation">
              <X className="size-4" />
            </button>
          </div>
          {/* The assistant, as the doctor avatar, sits right under the logo. */}
          {assistant && (
            <Link
              href={assistant.href}
              onClick={() => setOpen(false)}
              aria-current={assistant === current ? "page" : undefined}
              className="group relative mx-3 mb-2 flex items-center gap-3 rounded-2xl px-2 py-1.5 text-sm hover:bg-bg lg:mx-0 lg:mb-3 lg:p-0 lg:hover:bg-transparent"
            >
              <DoctorAvatar className={cn("size-10 rounded-full shadow-card transition-transform group-hover:scale-105 lg:size-14", assistant === current ? "ring-2 ring-accent ring-offset-2 ring-offset-sidebar" : "ring-2 ring-bg")} />
              <span className="font-medium lg:sr-only">{assistant.label}</span>
              <span aria-hidden className="pointer-events-none absolute left-full z-50 ml-3 hidden rounded-lg bg-fg px-2.5 py-1 text-xs font-medium whitespace-nowrap text-bg shadow-card lg:group-hover:block lg:group-focus-visible:block">
                {assistant.label}
              </span>
            </Link>
          )}
          <nav className="flex-1 overflow-y-auto px-3 pb-3 lg:px-2 [scrollbar-width:thin]">
            {[...new Set(railItems.map((i) => i.section))].map((section) => (
              <div key={section} className="mb-2 lg:mb-0">
                <p className="px-3 pb-1 text-[11px] font-medium text-sidebar-fg/80 lg:sr-only">{section}</p>
                <ul className="grid gap-0.5 lg:justify-items-center lg:gap-1 lg:border-b lg:border-line/70 lg:py-1.5">
                  {railItems
                    .filter((i) => i.section === section)
                    .map((item) => {
                      const { href, label, icon: Icon } = item;
                      const active = item === current;
                      return (
                        <li key={href}>
                          <Link
                            href={href}
                            onClick={() => setOpen(false)}
                            aria-current={active ? "page" : undefined}
                            className={cn(
                              "group relative flex items-center gap-3 rounded-xl px-3 py-1.5 text-sm transition-colors",
                              "lg:size-11 lg:justify-center lg:rounded-full lg:p-0",
                              item.avatar && "lg:size-14",
                              active ? "bg-bg font-medium text-fg shadow-card" : "text-sidebar-fg hover:bg-bg hover:text-fg",
                            )}
                          >
                            {item.avatar ? (
                              <DoctorAvatar className={cn("size-8 rounded-full lg:size-12", active ? "ring-2 ring-accent" : "ring-2 ring-bg")} />
                            ) : (
                              <Icon className={cn("size-4 lg:size-[1.15rem]", active ? "text-fg" : "text-sidebar-fg group-hover:text-fg")} />
                            )}
                            <span className="lg:sr-only">{label}</span>
                            {/* Tooltip on hover and keyboard focus (large screens) */}
                            <span
                              aria-hidden
                              className="pointer-events-none absolute left-full z-50 ml-3 hidden rounded-lg bg-fg px-2.5 py-1 text-xs font-medium whitespace-nowrap text-bg shadow-card lg:group-hover:block lg:group-focus-visible:block"
                            >
                              {label}
                            </span>
                          </Link>
                        </li>
                      );
                    })}
                </ul>
              </div>
            ))}
          </nav>
          <div className="m-3 mt-0 grid gap-2 border-t border-line pt-3 lg:mx-0 lg:mb-5 lg:justify-items-center lg:border-0">
            <div className="flex items-center gap-2.5 px-2 lg:hidden">
              <span aria-hidden className="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-bg font-display text-xs font-medium text-fg">
                {initials(user.full_name)}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">{user.full_name}</p>
                <p className="truncate text-xs text-muted">{roleLabel(user.role)}</p>
              </div>
            </div>
            <button
              onClick={handleLogout}
              className="group relative inline-flex h-9 w-full items-center gap-2 rounded-xl px-3 text-sm text-muted hover:bg-bg hover:text-fg lg:size-11 lg:justify-center lg:rounded-full lg:p-0"
            >
              <LogOut className="size-4" aria-hidden />
              <span className="lg:sr-only">Sign out</span>
              <span aria-hidden className="pointer-events-none absolute left-full z-50 ml-3 hidden rounded-lg bg-fg px-2.5 py-1 text-xs font-medium whitespace-nowrap text-bg lg:group-hover:block">
                Sign out
              </span>
            </button>
            <ThemeSwitch />
          </div>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/30 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}

      <div className="flex min-w-0 flex-col">
        <Topbar
          current={current}
          items={items}
          user={user}
          navOpen={open}
          onOpenNav={() => setOpen(true)}
          onLogout={handleLogout}
        />
        <main id="main" className="mx-auto w-full max-w-7xl min-w-0 flex-1 px-4 pt-2 pb-8 sm:px-8 print:max-w-none print:p-0">
          {children}
        </main>
        <footer className="mx-auto w-full max-w-7xl px-4 pb-6 print:hidden sm:px-8">
          <SafetyNotice />
        </footer>
      </div>
    </div>
  );
}

function Topbar({
  current,
  items,
  user,
  navOpen,
  onOpenNav,
  onLogout,
}: {
  current: NavItem | undefined;
  items: NavItem[];
  user: { full_name: string; email: string; role: Role };
  navOpen: boolean;
  onOpenNav: () => void;
  onLogout: () => void;
}) {
  return (
    <header className="sticky top-0 z-20 bg-canvas/85 backdrop-blur-md print:hidden">
      <div className="mx-auto flex w-full max-w-7xl items-center gap-3 px-4 py-3 sm:px-8 lg:py-4">
        <button
          onClick={onOpenNav}
          aria-label="Open navigation"
          aria-expanded={navOpen}
          className="inline-flex size-9 items-center justify-center rounded-full bg-bg ring-1 ring-line hover:bg-surface lg:hidden"
        >
          <Menu className="size-4" />
        </button>
        <nav aria-label="Breadcrumb" className="min-w-0">
          <ol className="flex items-center gap-1.5 text-sm text-muted">
            <li className="hidden sm:block">HealthMax</li>
            {current && (
              <>
                <li aria-hidden className="hidden sm:block"><ChevronRight className="size-3.5" /></li>
                <li className="hidden sm:block">{current.section}</li>
                <li aria-hidden className="hidden sm:block"><ChevronRight className="size-3.5" /></li>
                <li aria-current="page" className="truncate font-medium text-fg">{current.label}</li>
              </>
            )}
          </ol>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <PageSearch items={items} />
          <NotificationBell className="rounded-full bg-bg ring-1 ring-line hover:bg-surface" />
          <AccountMenu user={user} onLogout={onLogout} />
        </div>
      </div>
    </header>
  );
}

/** Jump to a page by name; anything else is handed to document search (pre-filled, not run). */
function PageSearch({ items }: { items: NavItem[] }) {
  const router = useRouter();
  const listId = useId();
  const [q, setQ] = useState("");
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  const term = q.trim().toLowerCase();
  const matches = term
    ? items.filter((i) => `${i.label} ${i.section} ${i.keywords ?? ""}`.toLowerCase().includes(term)).slice(0, 6)
    : [];
  const options = term ? [...matches.map((m) => ({ key: m.href, label: m.label, hint: m.section, href: m.href })), { key: "docs", label: `Search documents for “${q.trim()}”`, hint: "Documents", href: `/documents/search?q=${encodeURIComponent(q.trim())}` }] : [];
  const showList = focused && options.length > 0;

  function go(href: string) {
    setQ("");
    setFocused(false);
    router.push(href);
  }

  return (
    <div className="relative hidden md:block">
      <form
        role="search"
        aria-label="Search HealthMax"
        onSubmit={(e) => {
          e.preventDefault();
          const opt = options[active] ?? options[0];
          if (opt) go(opt.href);
        }}
      >
        <label htmlFor="global-search" className="sr-only">Search pages and documents</label>
        <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <input
          id="global-search"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList ? `${listId}-${active}` : undefined}
          value={q}
          maxLength={200}
          placeholder="Search"
          onChange={(e) => {
            setQ(e.target.value);
            setActive(0);
          }}
          onFocus={() => setFocused(true)}
          onBlur={() => setTimeout(() => setFocused(false), 120)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => Math.min(a + 1, options.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => Math.max(a - 1, 0));
            } else if (e.key === "Escape") {
              setQ("");
            }
          }}
          className="h-9 w-56 rounded-full border border-line bg-bg pr-3 pl-9 text-sm placeholder:text-muted focus-visible:outline-2 focus-visible:outline-ring xl:w-72"
        />
      </form>
      {showList && (
        <ul id={listId} role="listbox" aria-label="Search suggestions" className="absolute right-0 mt-2 w-80 overflow-hidden rounded-2xl border border-line bg-bg p-1.5 shadow-card">
          {options.map((o, i) => (
            <li
              key={o.key}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault();
                go(o.href);
              }}
              onMouseEnter={() => setActive(i)}
              className={cn("flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-sm", i === active && "bg-surface")}
            >
              <span className="truncate">{o.label}</span>
              <span className="shrink-0 text-xs text-muted">{o.hint}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function AccountMenu({ user, onLogout }: { user: { full_name: string; email: string; role: Role }; onLogout: () => void }) {
  const router = useRouter();
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label={`Account menu for ${user.full_name}`}
        className="inline-flex size-9 items-center justify-center rounded-full bg-brand font-display text-sm font-medium text-brand-fg hover:opacity-85"
      >
        {initials(user.full_name)}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} className="z-50 w-64 rounded-2xl border border-line bg-bg p-1.5 text-sm shadow-card">
          <div className="px-3 py-2">
            <p className="truncate font-medium">{user.full_name}</p>
            <p className="truncate text-xs text-muted">{user.email}</p>
            <p className="mt-0.5 text-xs text-muted">{roleLabel(user.role)}</p>
          </div>
          <DropdownMenu.Separator className="my-1 h-px bg-line" />
          {[
            { href: "/settings", label: "Profile and settings" },
            { href: "/settings#sessions", label: "Sessions and devices" },
            { href: "/notifications", label: "Notification preferences" },
          ].map((m) => (
            <DropdownMenu.Item key={m.href} onSelect={() => router.push(m.href)} className="cursor-pointer rounded-xl px-3 py-2 outline-none data-highlighted:bg-surface">
              {m.label}
            </DropdownMenu.Item>
          ))}
          <DropdownMenu.Separator className="my-1 h-px bg-line" />
          <DropdownMenu.Item onSelect={onLogout} className="flex cursor-pointer items-center gap-2 rounded-xl px-3 py-2 outline-none data-highlighted:bg-surface">
            <LogOut className="size-4" aria-hidden /> Sign out of HealthMax
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
