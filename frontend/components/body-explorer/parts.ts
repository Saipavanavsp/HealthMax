import type { MetricType } from "@/types/health";

// Only parts HealthMax has readings for. The liver, stomach and kidneys were removed: no measurement type exists for
// them, so they only ever showed "No data available yet".
export type PartId = "brain" | "heart" | "lungs" | "legs";

export interface BodyPart {
  id: PartId;
  label: string;
  /** Plain-language description of which readings relate to this part. Never a finding. */
  summary: string;
  /** General, non-diagnostic explanation of what the linked measurements are. */
  about: string;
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
  /** Camera position when the part is selected (relative to the part; placeholder body only). */
  camera: [number, number, number];
  /** Side the anatomical body is viewed from when this part is selected (default: the side currently shown). */
  preferredSide?: "front" | "back";
  /** Direction the organ view starts from (default: the front, slightly above). x = patient's left, z = front. */
  organView?: [number, number, number];
}

/**
 * Where each part's hotspot button sits on the anatomical body, as fractions of the part's size from its centre
 * (x = patient's left, y = up). At the whole-body view the chest and abdomen span only about 120 px, so the points
 * are spread to keep at least 30 px between neighbouring 24 px buttons (WCAG 2.5.8 target size), each still on its
 * organ: upper right lung, heart, right thigh.
 */
export const ANATOMY_HOTSPOT: Record<PartId, [number, number]> = {
  brain: [0, 0.1],
  heart: [0.16, -0.14],
  lungs: [-0.42, 0.47],
  legs: [-0.26, 0.22],
};

export const PARTS: BodyPart[] = [
  {
    id: "brain",
    label: "Brain",
    summary: "Sleep readings are shown here.",
    about: "Sleep duration is the time recorded asleep each night. How much sleep a person needs differs between people and changes with age.",
    metrics: ["sleep_duration"],
    model: "brain.glb",
    // Three-quarter view from the left: lobes, gyri, cerebellum and brainstem are all visible.
    organView: [0.8, 0.35, 0.7],
    position: [0, 0.86, 0.02],
    size: 0.26,
    color: "#c9a7ff",
    camera: [0.5, 0.15, 1.1],
  },
  {
    id: "heart",
    label: "Heart",
    summary: "Heart rate and blood pressure readings, and the latest unusual-change analysis.",
    about: "Heart rate is the number of beats per minute; it rises with activity and falls at rest. Blood pressure is written as two numbers: the pressure when the heart beats (systolic) over the pressure between beats (diastolic).",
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
    about: "Blood oxygen (SpO2) is the share of oxygen carried by the blood, as estimated by a sensor on the skin. Breathing rate is the number of breaths per minute.",
    metrics: ["spo2", "respiratory_rate"],
    model: "lungs.glb",
    position: [0, 0.38, 0.0],
    size: 0.42,
    color: "#ff8fa3",
    camera: [0.0, 0.1, 1.3],
  },
  {
    id: "legs",
    label: "Legs and muscles",
    summary: "Steps, active minutes and fall-like events waiting for review.",
    about: "Steps and active minutes are daily totals from a motion sensor or entered by hand. Fall-like events are movements a model flagged as possibly a fall; each one needs a person to review it.",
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
  legs: [0.11, 0.15, 0.12],
};

export const partById = (id: PartId) => PARTS.find((p) => p.id === id)!;
