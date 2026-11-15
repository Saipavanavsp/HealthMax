import type { MetricType } from "@/types/health";

export type PartId = "brain" | "heart" | "lungs" | "liver" | "stomach" | "kidneys" | "legs";

export interface BodyPart {
  id: PartId;
  label: string;
  /** Plain-language description of which readings relate to this part. Never a finding. */
  summary: string;
  /** Measurements (from /health/overview) shown for this part. Empty: no data source exists yet. */
  metrics: MetricType[];
  /** Extra data sources shown for this part. */
  extras?: ("anomaly" | "falls")[];
  /** Model file looked up under /public/models/. */
  model: string;
  /** Centre of the part in scene units (body is ~2 units tall, centred on the origin). */
  position: [number, number, number];
  /** Approximate size used to fit a .glb model into place. */
  size: number;
  /** Glow colour of the part. */
  color: string;
  /** Camera position when the part is selected (relative to the part). */
  camera: [number, number, number];
}

export const PARTS: BodyPart[] = [
  {
    id: "brain",
    label: "Brain",
    summary: "Sleep readings are shown here.",
    metrics: ["sleep_duration"],
    model: "brain.glb",
    position: [0, 0.86, 0.02],
    size: 0.26,
    color: "#c9a7ff",
    camera: [0.5, 0.15, 1.1],
  },
  {
    id: "heart",
    label: "Heart",
    summary: "Heart rate and blood pressure readings, and the latest unusual-change analysis.",
    metrics: ["heart_rate", "systolic_bp", "diastolic_bp"],
    extras: ["anomaly"],
    model: "heart.glb",
    position: [0.05, 0.34, 0.15],
    size: 0.2,
    color: "#ff2a2a",
    camera: [0.45, 0.1, 1.0],
  },
  {
    id: "lungs",
    label: "Lungs",
    summary: "Blood oxygen and breathing-rate readings.",
    metrics: ["spo2", "respiratory_rate"],
    model: "lungs.glb",
    position: [0, 0.38, 0.0],
    size: 0.42,
    color: "#ff8fa3",
    camera: [0.0, 0.1, 1.3],
  },
  {
    id: "liver",
    label: "Liver",
    summary: "HealthMax does not record any liver measurements.",
    metrics: [],
    model: "liver.glb",
    position: [-0.12, 0.13, 0.06],
    size: 0.24,
    color: "#d0573f",
    camera: [-0.5, 0.05, 1.1],
  },
  {
    id: "stomach",
    label: "Stomach",
    summary: "HealthMax does not record any stomach measurements.",
    metrics: [],
    model: "stomach.glb",
    position: [0.12, 0.1, 0.07],
    size: 0.2,
    color: "#ff9e6b",
    camera: [0.5, 0.05, 1.1],
  },
  {
    id: "kidneys",
    label: "Kidneys",
    summary: "HealthMax does not record any kidney measurements.",
    metrics: [],
    model: "kidneys.glb",
    position: [0, -0.02, -0.06],
    size: 0.28,
    color: "#b3263a",
    camera: [0.0, 0.05, -1.2],
  },
  {
    id: "legs",
    label: "Legs and muscles",
    summary: "Steps, active minutes and fall-like events waiting for review.",
    metrics: ["steps", "active_minutes"],
    extras: ["falls"],
    model: "legs.glb",
    position: [0, -0.62, 0.02],
    size: 0.9,
    color: "#c8323a",
    camera: [0.6, 0.0, 1.9],
  },
];

export const BODY_MODEL = "body.glb";

/** Where each part's hotspot button sits, relative to the part's centre (in front of the shape). */
export const HOTSPOT_OFFSET: Record<PartId, [number, number, number]> = {
  brain: [0, 0, 0.16],
  heart: [0, 0, 0.1],
  lungs: [-0.12, 0.02, 0.12],
  liver: [0, 0, 0.12],
  stomach: [0, 0, 0.1],
  kidneys: [0.1, 0, 0.14],
  legs: [0.11, 0.15, 0.12],
};

export const partById = (id: PartId) => PARTS.find((p) => p.id === id)!;
