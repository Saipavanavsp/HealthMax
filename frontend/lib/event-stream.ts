/**
 * Live event stream client (Server-Sent Events over fetch).
 *
 * EventSource cannot send an Authorization header, so the stream is read with fetch and parsed here; the access
 * token is never put in a URL. The connection reconnects with back-off, refreshes the session on 401, and starts
 * again when the server says goodbye (it closes the stream before the access token expires).
 */
import { API_BASE, getAccessToken, refreshSession } from "@/lib/api-client";

export interface LiveEvent {
  type: string;
  data: Record<string, unknown>;
}

export type LiveStatus = "connecting" | "live" | "reconnecting" | "off";

/** Parse a chunk of SSE text; returns complete events and the unparsed remainder. */
export function parseSse(buffer: string): { events: LiveEvent[]; rest: string } {
  const events: LiveEvent[] = [];
  const blocks = buffer.split(/\r?\n\r?\n/);
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let type = "message";
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith(":")) continue; // comment / keep-alive
      if (line.startsWith("event:")) type = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) continue;
    try {
      events.push({ type, data: JSON.parse(data.join("\n")) as Record<string, unknown> });
    } catch {
      /* ignore malformed events */
    }
  }
  return { events, rest };
}

export function connectLive(onEvent: (e: LiveEvent) => void, onStatus: (s: LiveStatus) => void): () => void {
  let stopped = false;
  let controller: AbortController | null = null;
  let attempt = 0;

  const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

  async function run() {
    while (!stopped) {
      onStatus(attempt === 0 ? "connecting" : "reconnecting");
      controller = new AbortController();
      try {
        let token = getAccessToken();
        let res = await fetch(`${API_BASE}/stream`, {
          headers: { Authorization: `Bearer ${token ?? ""}`, Accept: "text/event-stream" },
          signal: controller.signal,
          cache: "no-store",
        });
        if (res.status === 401) {
          const t = await refreshSession();
          if (!t) { onStatus("off"); return; }
          token = t.access_token;
          res = await fetch(`${API_BASE}/stream`, {
            headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
            signal: controller.signal,
            cache: "no-store",
          });
        }
        if (!res.ok || !res.body) throw new Error(`stream ${res.status}`);
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parsed = parseSse(buffer);
          buffer = parsed.rest;
          for (const ev of parsed.events) {
            if (ev.type === "ready") { attempt = 0; onStatus("live"); }
            if (ev.type === "bye" && ev.data.reason === "session_ended") { stopped = true; onStatus("off"); return; }
            onEvent(ev);
          }
        }
      } catch {
        if (stopped) return;
      }
      if (stopped) return;
      attempt += 1;
      await sleep(Math.min(30_000, 500 * 2 ** Math.min(attempt, 6)));
    }
  }

  void run();
  return () => {
    stopped = true;
    controller?.abort();
    onStatus("off");
  };
}
