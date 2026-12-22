/**
 * The single-use token of an e-mail link (`/reset-password#token=...`). It travels in the URL fragment, which
 * browsers never send to a server, so it does not reach proxy or access logs or a Referer header (P7-10).
 *
 * `readLinkToken` is pure (a `useSyncExternalStore` snapshot); `clearLinkToken` removes the token from the address
 * bar and history once it has been used.
 */
const TOKEN = /^[A-Za-z0-9_-]{16,128}$/;

export function readLinkToken(win: Pick<Window, "location"> = window): string | null {
  const hash = win.location.hash.startsWith("#") ? win.location.hash.slice(1) : win.location.hash;
  const token = new URLSearchParams(hash).get("token");
  return token && TOKEN.test(token) ? token : null;
}

export function clearLinkToken(win: Pick<Window, "location" | "history"> = window): void {
  if (win.location.hash) win.history.replaceState(null, "", win.location.pathname + win.location.search);
}

export const noSubscription = () => () => {};
