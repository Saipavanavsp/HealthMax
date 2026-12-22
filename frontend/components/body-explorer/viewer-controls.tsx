"use client";

import { AlertTriangle, Loader2, Maximize, RotateCcw, RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { cn } from "@/lib/utils";
import type { ModelStatus } from "./anatomy-model";
import type { CameraCommand } from "./camera-commands";

/**
 * Buttons for the 3D view: zoom, rotate and reset. They work with the keyboard and screen readers, and are the
 * only way to zoom: the mouse wheel keeps scrolling the page.
 */
export function ViewerToolbar({
  subject,
  onCommand,
  onReset,
  className,
}: {
  /** What is shown, for the button names ("the heart", "the body"). */
  subject: string;
  onCommand: (type: NonNullable<CameraCommand>["type"]) => void;
  onReset: () => void;
  className?: string;
}) {
  const buttons = [
    { type: "zoomIn" as const, label: `Zoom in on ${subject}`, Icon: ZoomIn },
    { type: "zoomOut" as const, label: `Zoom out from ${subject}`, Icon: ZoomOut },
    { type: "rotateLeft" as const, label: `Rotate ${subject} left`, Icon: RotateCcw },
    { type: "rotateRight" as const, label: `Rotate ${subject} right`, Icon: RotateCw },
  ];
  const cls = "pressable inline-flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface hover:text-fg";
  return (
    <div role="toolbar" aria-label="3D view controls" className={cn("glass inline-flex items-center gap-0.5 rounded-full p-1", className)}>
      {buttons.map(({ type, label, Icon }) => (
        <button key={type} type="button" aria-label={label} title={label} onClick={() => onCommand(type)} className={cls}>
          <Icon className="size-4" aria-hidden />
        </button>
      ))}
      <button type="button" aria-label="Reset the 3D view" title="Reset the 3D view" onClick={onReset} className={cls}>
        <Maximize className="size-4" aria-hidden />
      </button>
    </div>
  );
}

/** Loading and failure states of a model, announced to screen readers. */
export function ModelStatusNote({ status, subject, onRetry, className }: { status: ModelStatus | null; subject: string; onRetry: () => void; className?: string }) {
  if (status === "loading") {
    return (
      <p role="status" className={cn("glass inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs", className)}>
        <Loader2 className="size-3.5 animate-spin" aria-hidden /> Loading the 3D model of {subject}…
      </p>
    );
  }
  if (status === "error") {
    return (
      <div role="alert" className={cn("glass flex max-w-sm items-start gap-2 rounded-2xl px-3 py-2 text-xs", className)}>
        <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" aria-hidden />
        <span>
          The 3D model of {subject} could not be loaded, so a simplified shape is shown.{" "}
          <button type="button" onClick={onRetry} className="font-semibold text-trace underline-offset-2 hover:underline">
            Try again
          </button>
        </span>
      </div>
    );
  }
  // "ready" and "not started" need no message; keep an empty live region so later changes are announced.
  return <p role="status" className="sr-only" />;
}

/** The note required on every 3D anatomy view. */
export const ANATOMY_NOTE = "3D anatomy is an educational visualization and does not represent a personalized medical scan.";

/**
 * Credit for the 3D anatomy models, required by their CC BY 4.0 licences (sources, licence, and that the models
 * were modified). Full details: docs/phase8-1-model-assets.md and /models/ATTRIBUTION.txt.
 */
export function AnatomyCredit({ className }: { className?: string }) {
  const a = "underline underline-offset-2 hover:no-underline";
  return (
    <span className={className}>
      3D anatomy adapted from{" "}
      <a className={a} href="https://dbarchive.biosciencedbc.jp/en/bodyparts3d/" target="_blank" rel="noopener noreferrer">
        BodyParts3D
      </a>{" "}
      © The Database Center for Life Science and the{" "}
      <a className={a} href="https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html" target="_blank" rel="noopener noreferrer">
        HuBMAP HRA 3D Reference Object Library
      </a>{" "}
      (NIAID; NLM Visible Human Project), both{" "}
      <a className={a} href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">
        CC BY 4.0
      </a>

      ; simplified and recoloured for HealthMax (converted files{" "}
      <a className={a} href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noopener noreferrer">
        CC BY-SA 4.0
      </a>
      ).
    </span>
  );
}
