"use client";

import { useSyncExternalStore } from "react";

/**
 * Resolved value of a CSS colour token (e.g. "--canvas"), kept current when the light/dark theme changes.
 * The 3D scenes paint this as their background: bloom post-processing makes a transparent canvas opaque,
 * so matching the page colour exactly keeps the canvas edge invisible in both themes.
 */
function subscribe(cb: () => void) {
  const obs = new MutationObserver(cb);
  obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => obs.disconnect();
}

export function useThemeColor(token: string, fallback = "#ffffff"): string {
  return useSyncExternalStore(
    subscribe,
    () => getComputedStyle(document.documentElement).getPropertyValue(token).trim() || fallback,
    () => fallback,
  );
}
