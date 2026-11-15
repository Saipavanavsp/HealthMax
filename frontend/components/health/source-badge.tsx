import { Badge } from "@/components/ui/panel";
import { SOURCE_SHORT, SOURCE_TONE } from "@/lib/metrics";
import type { MeasurementSource } from "@/types/health";

const SOURCE_TITLE: Record<MeasurementSource, string> = {
  device: "Measured by a device",
  manual: "Entered by hand",
  simulated: "Simulated demonstration data, not a real measurement",
  model_estimate: "Estimated by a model, not measured",
};

/** Provenance of a value. Simulated and estimated values are always visibly marked. */
export function SourceBadge({ source }: { source: MeasurementSource }) {
  return (
    <span title={SOURCE_TITLE[source]}>
      <Badge tone={SOURCE_TONE[source]}>{SOURCE_SHORT[source]}</Badge>
    </span>
  );
}

/** Informational status with icon-free text; colour is never the only signal. */
export function HealthStatusIndicator({ outOfRange }: { outOfRange: boolean }) {
  return outOfRange ? (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-warn">
      <span aria-hidden className="size-1.5 rounded-full bg-warn" />
      Outside your highlight thresholds
    </span>
  ) : null;
}
