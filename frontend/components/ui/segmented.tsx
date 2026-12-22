import { cn } from "@/lib/utils";

interface Option<T> {
  value: T;
  label: React.ReactNode;
}

/**
 * Pill segmented control. `kind="radio"` (default) is a radio group for choosing one value, such as a date
 * range; `kind="toggle"` is a group of pressed / unpressed buttons, for view switches such as Chart / Table.
 */
export function Segmented<T extends string | number | boolean>({
  label,
  options,
  value,
  onChange,
  kind = "radio",
  size = "sm",
  className,
}: {
  label: string;
  options: Option<T>[];
  value: T;
  onChange: (v: T) => void;
  kind?: "radio" | "toggle";
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <div
      role={kind === "radio" ? "radiogroup" : "group"}
      aria-label={label}
      className={cn("flex max-w-full gap-0.5 overflow-x-auto rounded-full bg-surface p-1 scrollbar-none", className)}
    >
      {options.map((o) => {
        const on = value === o.value;
        return (
          <button
            key={String(o.value)}
            type="button"
            {...(kind === "radio" ? { role: "radio", "aria-checked": on } : { "aria-pressed": on })}
            onClick={() => onChange(o.value)}
            className={cn(
              "pressable inline-flex shrink-0 items-center gap-1.5 rounded-full whitespace-nowrap",
              size === "sm" ? "h-7 px-3 text-xs" : "h-8 px-3.5 text-sm",
              on ? "bg-bg font-semibold text-fg shadow-card" : "text-muted hover:text-fg",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
