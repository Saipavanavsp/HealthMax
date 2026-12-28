"use client";

import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  CalendarDays,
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
  PanelLeftClose,
  PanelLeftOpen,
  Ruler,
  Scale,
  Search,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  TrendingUp,
  Users,
  Workflow,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { DropdownMenu, Tooltip } from "radix-ui";
import { Suspense, use, useEffect, useId, useMemo, useState, useSyncExternalStore } from "react";
import { SafetyNotice } from "@/components/brand";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { useAuth } from "@/components/providers/auth-provider";
import { DoctorAvatar } from "@/components/doctor-avatar";
import { ThemeSwitch, ThemeToggle } from "@/components/theme-toggle";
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
  { section: "Health", href: "/body", label: "Body explorer", icon: HeartPulse, roles: PATIENT_DATA, keywords: "heart lungs legs organ 3d body and organs" },
  { section: "Health", href: "/monitoring", label: "Health monitoring", icon: Activity, roles: PATIENT_DATA, exact: true, keywords: "vitals trends heart rate blood pressure" },
  { section: "Health", href: "/monitoring#readings", label: "Measurements", icon: Ruler, roles: PATIENT_DATA, keywords: "readings history add reading import csv" },
  { section: "Health", href: "/devices", label: "My Devices", icon: Smartphone, roles: ["patient"], keywords: "apple health upload export zip csv link device watch phone sync" },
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

// Whether the sidebar is pinned open on large screens (kept in localStorage, shared by every mounted shell).
const PIN_KEY = "hm-nav-pinned";
const pinListeners = new Set<() => void>();
const subscribePinned = (fn: () => void) => {
  pinListeners.add(fn);
  return () => pinListeners.delete(fn);
};
function readPinned(): boolean {
  try {
    return localStorage.getItem(PIN_KEY) === "1";
  } catch {
    return false;
  }
}
function setPinned(value: boolean) {
  try {
    localStorage.setItem(PIN_KEY, value ? "1" : "0");
  } catch {
    // Storage unavailable: the choice simply lasts for this page.
  }
  pinListeners.forEach((l) => l());
}

/** Tooltip naming a compact-rail item (large screens only; the drawer and the pinned rail show labels). */
function RailTip({ label, show, children }: { label: string; show: boolean; children: React.ReactElement }) {
  if (!show) return children;
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content side="right" sideOffset={10} className="z-50 hidden rounded-lg bg-fg px-2.5 py-1.5 text-xs font-medium text-bg shadow-card lg:block">
          {label}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

const neverSettles = new Promise<never>(() => {});

/**
 * Renders the page segment on the server only, before a session exists. The server has no session, so pages render
 * their loading state there (all data comes from authenticated client API calls). In the browser this suspends: during
 * hydration React keeps the hidden server HTML without mounting it, so the page runs no effects and makes no requests
 * until AppShell re-renders it inside the authenticated shell.
 */
function ServerRenderOnly({ children }: { children: React.ReactNode }) {
  if (typeof window !== "undefined") use(neverSettles);
  return children;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { status, user, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  // Large screens: a compact icon rail with tooltips, or pinned open with labels (remembered in this browser).
  const pinned = useSyncExternalStore(subscribePinned, readPinned, () => false);
  const afterNavigate = () => setOpen(false);

  useEffect(() => {
    if (status === "anonymous") router.replace("/login");
  }, [status, router]);

  const items = useMemo(() => (user ? NAV.filter((n) => !n.roles || n.roles.includes(user.role)) : []), [user]);

  if (status !== "authenticated" || !user) {
    return (
      <>
        <div className="flex min-h-dvh items-center justify-center text-sm text-muted" role="status">
          Checking your session…
        </div>
        {/* Keep the page segment in the server render so Next.js can validate instant navigation (an omitted
            segment is "dropped from rendering"). See ServerRenderOnly: in the browser it never mounts here. */}
        <div hidden>
          <Suspense fallback={null}>
            <ServerRenderOnly>{children}</ServerRenderOnly>
          </Suspense>
        </div>
      </>
    );
  }

  // The most specific matching entry names the page (e.g. /models/evaluation over /models).
  const current =
    [...items].filter((i) => isActive(i, pathname)).sort((a, b) => b.href.length - a.href.length)[0] ??
    [...items].filter((i) => !i.href.includes("#") && pathname.startsWith(i.href)).sort((a, b) => b.href.length - a.href.length)[0];

  const assistant = items.find((i) => i.avatar);
  const railItems = items.filter((i) => !i.avatar);
  // Labels are always in the accessibility tree; on the compact rail they are visually hidden.
  const label = "lg:group-data-[pinned=false]/rail:sr-only";

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className={cn("min-h-dvh lg:grid lg:transition-[grid-template-columns] lg:duration-200", pinned ? "lg:grid-cols-[16.5rem_1fr]" : "lg:grid-cols-[5.5rem_1fr]")}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-xl focus:bg-bg focus:p-2">
        Skip to content
      </a>
      {/*
        Navigation. Large screens: an icon rail with tooltips that can be pinned open to show labels (the page
        makes room for it). Small screens: a drawer.
      */}
      <aside
        className={cn(
          "print:hidden fixed inset-y-0 left-0 z-40 w-72 p-3 transition-transform lg:sticky lg:top-0 lg:z-40 lg:h-dvh lg:w-auto lg:translate-x-0 lg:p-2.5",
          open ? "translate-x-0" : "-translate-x-full",
        )}
        aria-label="Main navigation"
      >
        <Tooltip.Provider delayDuration={150} skipDelayDuration={300}>
          <div
            data-pinned={pinned}
            className={cn(
              "glass group/rail flex h-full flex-col overflow-hidden lg:absolute lg:inset-y-2.5 lg:left-2.5 lg:rounded-[2rem] lg:transition-[width] lg:duration-200 lg:ease-out",
              pinned ? "lg:w-[15.25rem]" : "lg:w-[4.25rem]",
            )}
          >
            <div className="flex items-center justify-between px-3 pt-4 pb-2 lg:px-[0.875rem]">
              <Link href="/dashboard" aria-label="HealthMax home" className="inline-flex items-center gap-3 font-display text-lg font-medium whitespace-nowrap">
                <svg viewBox="0 0 28 28" className="size-10 shrink-0" aria-hidden>
                  <rect width="28" height="28" rx="9" fill="var(--surface)" />
                  <path d="M4 15h5l2-6 3.5 11 2.5-7 1.5 2H24" fill="none" stroke="var(--accent)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span className={label}>HealthMax</span>
              </Link>
              <button className="inline-flex size-8 items-center justify-center rounded-full hover:bg-surface lg:hidden" onClick={afterNavigate} aria-label="Close navigation">
                <X className="size-4" />
              </button>
            </div>
            {/* The assistant, as the doctor avatar, sits right under the logo. */}
            {assistant && (
              <RailTip label={assistant.label} show={!pinned}>
                <Link
                  href={assistant.href}
                  onClick={afterNavigate}
                  aria-current={assistant === current ? "page" : undefined}
                  className="mx-2 mb-1 flex min-w-0 items-center gap-3 overflow-hidden rounded-xl px-1 py-1.5 text-sm whitespace-nowrap hover:bg-surface lg:px-[0.375rem]"
                >
                  <DoctorAvatar className={cn("size-10 shrink-0 rounded-full", assistant === current ? "ring-2 ring-accent ring-offset-2 ring-offset-sidebar" : "ring-1 ring-line")} />
                  <span className={cn("font-medium", label)}>{assistant.label}</span>
                </Link>
              </RailTip>
            )}
            <nav className="flex-1 overflow-x-hidden overflow-y-auto px-2 pb-2 scrollbar-none">
              {[...new Set(railItems.map((i) => i.section))].map((section) => (
                <div key={section} className="border-b border-line/70 py-1.5 last:border-0">
                  <p className={cn("px-3 pt-1 pb-1 text-[11px] font-semibold tracking-wide whitespace-nowrap text-sidebar-fg/80 uppercase", label)}>{section}</p>
                  <ul className="grid min-w-0 grid-cols-1 gap-0.5">
                    {railItems
                      .filter((i) => i.section === section)
                      .map((item) => {
                        const { href, icon: Icon } = item;
                        const active = item === current;
                        return (
                          <li key={href}>
                            <RailTip label={item.label} show={!pinned}>
                              <Link
                                href={href}
                                onClick={afterNavigate}
                                aria-current={active ? "page" : undefined}
                                className={cn(
                                  "pressable relative flex h-10 min-w-0 items-center gap-3 overflow-hidden rounded-xl px-3 text-sm whitespace-nowrap lg:px-[0.9375rem]",
                                  active ? "bg-fg font-medium text-bg" : "text-sidebar-fg hover:bg-surface hover:text-fg",
                                )}
                              >
                                {/* Active-page marker: the one red mark in the navigation. */}
                                {active && <span aria-hidden className="absolute top-1/2 left-0 h-4 w-1 -translate-y-1/2 rounded-r-full bg-accent" />}
                                <Icon className="size-[1.125rem] shrink-0" />
                                <span className={label}>{item.label}</span>
                              </Link>
                            </RailTip>
                          </li>
                        );
                      })}
                  </ul>
                </div>
              ))}
            </nav>
            <div className="grid gap-1 border-t border-line p-2 pb-3">
              <div className="flex items-center gap-2.5 px-2 py-1 lg:hidden">
                <span aria-hidden className="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-surface font-display text-xs font-semibold text-fg">
                  {initials(user.full_name)}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-fg">{user.full_name}</p>
                  <p className="truncate text-xs text-muted">{roleLabel(user.role)}</p>
                </div>
                <ThemeSwitch />
              </div>
              <RailTip label={pinned ? "Collapse sidebar" : "Keep sidebar open"} show={!pinned}>
                <button
                  type="button"
                  onClick={() => setPinned(!pinned)}
                  aria-pressed={pinned}
                  aria-label="Keep sidebar open"
                  className="pressable hidden h-10 w-full min-w-0 items-center gap-3 overflow-hidden rounded-xl px-[0.9375rem] text-sm whitespace-nowrap text-muted hover:bg-surface hover:text-fg lg:flex"
                >
                  {pinned ? <PanelLeftClose className="size-[1.125rem] shrink-0" aria-hidden /> : <PanelLeftOpen className="size-[1.125rem] shrink-0" aria-hidden />}
                  <span aria-hidden className={label}>Collapse sidebar</span>
                </button>
              </RailTip>
              <RailTip label="Sign out" show={!pinned}>
                <button
                  onClick={handleLogout}
                  className="pressable flex h-10 w-full min-w-0 items-center gap-3 overflow-hidden rounded-xl px-3 text-sm whitespace-nowrap text-muted hover:bg-surface hover:text-fg lg:px-[0.9375rem]"
                >
                  <LogOut className="size-[1.125rem] shrink-0" aria-hidden />
                  <span className={label}>Sign out</span>
                </button>
              </RailTip>
            </div>
          </div>
        </Tooltip.Provider>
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
  user: AccountUser;
  navOpen: boolean;
  onOpenNav: () => void;
  onLogout: () => void;
}) {
  return (
    <header className="sticky top-0 z-20 bg-canvas/50 backdrop-blur-xl print:hidden">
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
          <Link
            href="/monitoring"
            aria-label={`Trends by date (today is ${todayLabel.format(new Date())})`}
            title="Trends by date"
            className="inline-flex size-9 items-center justify-center rounded-full border border-elevated-line bg-bg/85 text-fg shadow-sm backdrop-blur-md hover:bg-surface"
          >
            <CalendarDays className="size-4" aria-hidden />
          </Link>
          <NotificationBell className="rounded-full border border-elevated-line bg-bg/85 shadow-sm backdrop-blur-md hover:bg-surface" />
          <ThemeToggle className="hidden border border-elevated-line bg-bg/85 shadow-sm backdrop-blur-md sm:inline-flex" />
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
          className="h-9 w-56 rounded-full border border-elevated-line bg-bg/85 pr-3 pl-9 text-sm shadow-sm backdrop-blur-md placeholder:text-muted focus-visible:outline-2 focus-visible:outline-ring xl:w-72"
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

interface AccountUser {
  full_name: string;
  email: string;
  role: Role;
  patient_profile?: { date_of_birth: string | null } | null;
}

const todayLabel = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" });

/** Whole years since a date of birth (from the profile; nothing is shown when it is not set). */
function ageFrom(dob: string | null | undefined): number | null {
  if (!dob) return null;
  const b = new Date(`${dob}T00:00:00`);
  const n = new Date();
  let a = n.getFullYear() - b.getFullYear();
  if (n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) a--;
  return a >= 0 && a < 130 ? a : null;
}

function AccountMenu({ user, onLogout }: { user: AccountUser; onLogout: () => void }) {
  const age = ageFrom(user.patient_profile?.date_of_birth);
  const router = useRouter();
  return (
    <DropdownMenu.Root>
      {/* The accessible name is built from the visible text (WCAG 2.5.3), led by a visually hidden "Account menu:". */}
      <DropdownMenu.Trigger className="inline-flex items-center gap-2.5 rounded-full p-0.5 hover:bg-bg md:pr-3">
        <span className="sr-only">Account menu: </span>
        <span className="sr-only md:hidden">{user.full_name}</span>
        <span aria-hidden className="inline-flex size-9 items-center justify-center rounded-full bg-brand font-display text-sm font-semibold text-brand-fg">
          {initials(user.full_name)}
        </span>
        <span className="hidden text-left leading-tight md:block">
          <span className="block text-sm font-semibold text-fg">{user.full_name}</span>
          <span className="block text-xs text-muted">
            {roleLabel(user.role)}
            {age !== null && ` · ${age} years`}
          </span>
        </span>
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
