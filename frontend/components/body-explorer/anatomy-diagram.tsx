"use client";

import { motion, useReducedMotion } from "framer-motion";
import Image from "next/image";
import { cn } from "@/lib/utils";
import { BODY_DIAGRAM_HOTSPOTS, BODY_HERO_IMAGE, PARTS, type BodyPart, type PartId } from "./parts";

interface BodyDiagramProps {
  mode: "body";
  selectedPart?: PartId | null;
  hoveredPart?: PartId | null;
  onSelectPart?: (id: PartId) => void;
  onHoverPart?: (id: PartId | null) => void;
  className?: string;
}

interface OrganDiagramProps {
  mode: "organ";
  part: BodyPart;
  className?: string;
}

/**
 * High-resolution studio glass-and-glow anatomical diagram.
 * - `mode="body"` shows the translucent human upper-body figure with interactive hotspots for Heart, Lungs, and Legs.
 * - `mode="organ"` shows the dedicated translucent glass diagram for Heart, Lungs, or Legs.
 */
export function AnatomyDiagram(props: BodyDiagramProps | OrganDiagramProps) {
  const reduced = !!useReducedMotion();

  if (props.mode === "body") {
    const { selectedPart, hoveredPart, onSelectPart, onHoverPart, className } = props;
    return (
      <div className={cn("relative flex size-full items-center justify-center select-none", className)}>
        {/* Ambient crimson-amber core glow behind the chest */}
        <div
          aria-hidden
          className="heart-glow pointer-events-none absolute top-[44%] left-1/2 aspect-square w-[58%] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[radial-gradient(circle,rgba(255,68,45,0.28)_0%,rgba(255,42,42,0.08)_50%,transparent_72%)] blur-2xl"
        />
        <motion.div
          key="diagram-body"
          initial={reduced ? false : { opacity: 0, scale: 0.97 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={reduced ? undefined : { opacity: 0, scale: 0.98 }}
          transition={{ duration: 0.35, ease: "easeOut" }}
          className="relative aspect-[3/4] h-full max-h-full w-auto max-w-full"
        >
          <Image
            src={BODY_HERO_IMAGE}
            alt="Translucent glass human upper-body diagram with glowing cardiovascular network (educational illustration, not your anatomy)"
            fill
            priority
            sizes="(max-width: 1024px) 100vw, 45vw"
            className="object-contain object-bottom drop-shadow-[0_18px_36px_rgba(15,23,42,0.16)] [mask-image:linear-gradient(to_bottom,black_80%,transparent_100%)]"
            draggable={false}
          />
          {PARTS.map((p) => {
            const spot = BODY_DIAGRAM_HOTSPOTS[p.id];
            const active = selectedPart === p.id || hoveredPart === p.id;
            return (
              <button
                key={p.id}
                type="button"
                aria-label={`${p.label}: show readings`}
                aria-pressed={selectedPart === p.id}
                onClick={() => onSelectPart?.(p.id)}
                onMouseEnter={() => onHoverPart?.(p.id)}
                onMouseLeave={() => onHoverPart?.(null)}
                onFocus={() => onHoverPart?.(p.id)}
                onBlur={() => onHoverPart?.(null)}
                style={{ left: `${spot.x}%`, top: `${spot.y}%` }}
                className={cn(
                  "group absolute flex size-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border transition-all duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                  active
                    ? "scale-115 border-white bg-white shadow-[0_0_20px_rgba(255,255,255,0.95)]"
                    : "border-white/85 bg-white/40 shadow-[0_0_14px_rgba(255,90,70,0.45)] backdrop-blur-md hover:scale-115 hover:bg-white/80",
                )}
              >
                <span
                  aria-hidden
                  className={cn("size-2.5 rounded-full transition-colors", active ? "bg-accent" : "bg-white")}
                />
                <span className="pointer-events-none absolute left-full ml-2 hidden rounded-full border border-white/70 bg-white/85 px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap text-[#1a1a2e] shadow-card backdrop-blur-md group-hover:inline-block group-focus-visible:inline-block dark:border-white/15 dark:bg-[#17171a]/90 dark:text-[#f1f1f3]">
                  {p.label}
                </span>
              </button>
            );
          })}
        </motion.div>
      </div>
    );
  }

  const { part, className } = props;
  const aspectCls = part.aspect === "portrait" ? "aspect-[3/4]" : "aspect-square";

  return (
    <div className={cn("relative flex size-full items-center justify-center select-none", className)}>
      {/* Soft luminous aura matching the organ */}
      <div
        aria-hidden
        className="heart-glow pointer-events-none absolute top-1/2 left-1/2 aspect-square w-[68%] -translate-x-1/2 -translate-y-1/2 rounded-full opacity-25 blur-3xl transition-colors duration-500"
        style={{ background: part.color }}
      />
      <motion.div
        key={`diagram-${part.id}`}
        initial={reduced ? false : { opacity: 0, scale: 0.96 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={reduced ? undefined : { opacity: 0, scale: 0.97 }}
        transition={{ duration: 0.35, ease: "easeOut" }}
        className={cn("relative h-full max-h-full w-auto max-w-full", aspectCls)}
      >
        <Image
          src={part.image}
          alt={`Translucent glass anatomical diagram of the human ${part.label.toLowerCase()} (educational illustration, not your anatomy)`}
          fill
          priority
          sizes="(max-width: 1024px) 100vw, 42vw"
          className="object-contain drop-shadow-[0_20px_38px_rgba(20,16,28,0.18)]"
          draggable={false}
        />
        {part.diagramHotspots.map((spot) => (
          // A labelled marker on the picture, not a control: role="img" makes the aria-label valid (axe
          // aria-prohibited-attr) and announces each structure's name.
          <div
            key={spot.label}
            role="img"
            title={spot.label}
            style={{ left: `${spot.x}%`, top: `${spot.y}%` }}
            className="group pointer-events-auto absolute flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-white/90 bg-white/45 shadow-[0_0_16px_rgba(255,255,255,0.8)] backdrop-blur-sm transition-transform hover:scale-115"
            aria-label={spot.label}
          >
            <span aria-hidden className="size-2 rounded-full bg-white shadow-[0_0_6px_rgba(255,255,255,0.9)]" />
            <span className="pointer-events-none absolute bottom-full mb-1.5 hidden rounded-full border border-white/70 bg-white/88 px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap text-[#1a1a2e] shadow-card backdrop-blur-md group-hover:inline-block dark:border-white/15 dark:bg-[#17171a]/90 dark:text-[#f1f1f3]">
              {spot.label}
            </span>
          </div>
        ))}
      </motion.div>
    </div>
  );
}
