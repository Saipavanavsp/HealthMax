"use client";

import { Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";

/** Inline script (rendered in <head>) that applies the saved theme before paint. */
export const themeInitScript = `(function(){try{var t=localStorage.getItem('hm-theme');if(t==='dark'||(!t&&matchMedia('(prefers-color-scheme: dark)').matches))document.documentElement.classList.add('dark')}catch(e){}})()`;

const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => listeners.delete(fn);
};
const isDark = () => document.documentElement.classList.contains("dark");

function setTheme(dark: boolean) {
  document.documentElement.classList.toggle("dark", dark);
  localStorage.setItem("hm-theme", dark ? "dark" : "light");
  listeners.forEach((l) => l());
}

/** Pill switch (sidebar): an accessible role="switch" with the moon/sun knob. */
export function ThemeSwitch({ className }: { className?: string }) {
  const dark = useSyncExternalStore(subscribe, isDark, () => false);
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Dark theme"
      onClick={() => setTheme(!dark)}
      className={cn(
        "relative inline-flex h-7 w-12 shrink-0 items-center rounded-full p-0.5 transition-colors",
        dark ? "bg-accent" : "bg-[#3b82f6]/80",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          "inline-flex size-6 items-center justify-center rounded-full bg-white text-[#1d2230] shadow transition-transform",
          dark ? "translate-x-5" : "translate-x-0",
        )}
      >
        {dark ? <Moon className="size-3.5" /> : <Sun className="size-3.5" />}
      </span>
    </button>
  );
}

export function ThemeToggle({ className }: { className?: string }) {
  const dark = useSyncExternalStore(subscribe, isDark, () => false);

  function toggle() {
    const next = !isDark();
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("hm-theme", next ? "dark" : "light");
    listeners.forEach((l) => l());
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      className={cn("inline-flex size-9 items-center justify-center rounded-full hover:bg-surface", className)}
    >
      {dark ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
    </button>
  );
}
