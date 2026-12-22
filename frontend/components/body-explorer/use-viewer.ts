"use client";

import { useCallback, useState } from "react";
import type { ModelStatus } from "./anatomy-model";
import type { CameraCommand } from "./camera-commands";

/**
 * DOM-side state of a 3D viewer: toolbar commands, reset, model loading status and retry.
 * Lives outside the lazy 3D chunk (no three.js import) so pages can use it before the canvas has loaded.
 */
export function useViewer(file: string) {
  const [command, setCommand] = useState<CameraCommand>(null);
  const [resetToken, setResetToken] = useState(0);
  const [statusFor, setStatusFor] = useState<{ file: string; status: ModelStatus } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const send = useCallback((type: NonNullable<CameraCommand>["type"]) => setCommand((c) => ({ type, n: (c?.n ?? 0) + 1 })), []);
  const reset = useCallback(() => setResetToken((t) => t + 1), []);
  // Unchanged status keeps the same state object, so repeated reports cause no re-render.
  const setStatus = useCallback(
    (status: ModelStatus) => setStatusFor((prev) => (prev?.file === file && prev.status === status ? prev : { file, status })),
    [file],
  );
  const retry = useCallback(async () => {
    // Forget the failed download so the next attempt fetches the file again.
    const { clearAnatomyModel } = await import("./anatomy-model");
    clearAnatomyModel(file);
    setStatusFor(null);
    setAttempt((a) => a + 1);
  }, [file]);
  // A status reported for another organ (before the switch) does not apply to this one.
  const status = statusFor?.file === file ? statusFor.status : null;
  return { command, send, resetToken, reset, status, setStatus, attempt, retry };
}
