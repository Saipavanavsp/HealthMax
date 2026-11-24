"use client";

import { Environment, Lightformer, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { ANATOMY_LAYOUT, BODY_SCALE } from "./anatomy-layout";
import { LoadingReporter, ModelErrorBoundary, OrganModel, tissueMaterial, useAnatomyGltf, type ModelStatus, type Quality } from "./anatomy-model";
import { CameraCommands, CameraProbe, type CameraCommand } from "./camera-commands";
import { LIGHT_MODE_AMBIENT, usesEnvironmentLighting } from "./gpu";
import { ANATOMY_HOTSPOT, BODY_MODEL, HOTSPOT_OFFSET, PARTS, partById, type BodyPart, type PartId } from "./parts";
import { useThemeColor } from "./theme-color";

/*
 * The full-body explorer. With /public/models/body.glb (skin plus a light version of each organ in its true
 * position, from BodyParts3D and the HuBMAP HRA; see docs/phase8-1-model-assets.md) the anatomy is real; the
 * selected organ's detailed model is loaded on demand and replaces its light version. Without body.glb, or if it
 * fails to load, simple original placeholder shapes are shown and the page says so.
 * No network assets: lighting comes from local Lightformers; Draco and meshopt decoding are off.
 */

export type { Quality } from "./anatomy-model";

const DEFAULT_CAMERA = new THREE.Vector3(0, 0.0, 4.3);
const DEFAULT_TARGET = new THREE.Vector3(0, -0.08, 0);
const PAN_BOX = new THREE.Box3(new THREE.Vector3(-0.5, -1.05, -0.4), new THREE.Vector3(0.5, 1.05, 0.4));
const MIN_DISTANCE = 0.45;
const MAX_DISTANCE = 6;

/** Organs other organs sit inside or behind are drawn see-through so those stay visible. */
const BASE_OPACITY: Partial<Record<PartId, number>> = { lungs: 0.5, legs: 0.92 };

interface SceneProps {
  selected: PartId | null;
  hovered: PartId | null;
  onSelect: (id: PartId) => void;
  onHover: (id: PartId | null) => void;
  quality: Quality;
  models: Record<string, boolean>;
  reducedMotion: boolean;
  /** Which side of the body faces the viewer when no part is selected. */
  view?: "front" | "back";
  /** DOM hotspot buttons rendered over the canvas by the parent; the scene moves them to follow each part. */
  hotspots: React.RefObject<Partial<Record<PartId, HTMLElement | null>>>;
  command?: CameraCommand;
  resetToken?: number;
  /** Status of the model being loaded (the body, then each selected organ). */
  onStatus?: (s: ModelStatus) => void;
}

export default function BodyScene(props: SceneProps) {
  const { quality, models } = props;
  const background = useThemeColor("--surface");
  const anatomical = !!models[BODY_MODEL];
  const [bodyFailed, setBodyFailed] = useState(false);
  const real = anatomical && !bodyFailed;
  return (
    <Canvas
      dpr={quality === "high" ? [1, 1.75] : 1}
      // Frames are drawn only when something changes (selection, hover, rotation, resize), not 60 times a second:
      // the camera rig and the glow easing ask for frames while they move, and the controls do on every drag.
      frameloop="demand"
      camera={{ position: DEFAULT_CAMERA.toArray(), fov: 34, near: 0.02, far: 50 }}
      gl={{ antialias: true, powerPreference: quality === "high" ? "high-performance" : "low-power" }}
    >
      <color attach="background" args={[background]} />
      <hemisphereLight args={["#ffffff", "#d8cfcc", 0.75]} />
      <directionalLight position={[2, 3, 2.5]} intensity={1.35} />
      <directionalLight position={[-2, 1, -2.5]} intensity={0.6} color="#cfe3ee" />
      {usesEnvironmentLighting(quality) ? (
        <Environment resolution={128} frames={1}>
          <Lightformer form="rect" intensity={2.2} position={[0, 2, 3]} scale={[4, 2, 1]} />
          <Lightformer form="rect" intensity={1.1} color="#cfe3ee" position={[-3, 0, 1]} scale={[2, 4, 1]} />
          <Lightformer form="rect" intensity={0.8} color="#ffe1da" position={[3, -1, -1]} scale={[2, 4, 1]} />
        </Environment>
      ) : (
        <ambientLight intensity={LIGHT_MODE_AMBIENT} />
      )}
      {anatomical && !bodyFailed ? (
        <ModelErrorBoundary
          fallback={null}
          onError={() => {
            setBodyFailed(true);
            props.onStatus?.("error");
          }}
        >
          <Suspense fallback={<LoadingReporter onStatus={props.onStatus} />}>
            <AnatomicalBody {...props} />
          </Suspense>
        </ModelErrorBoundary>
      ) : (
        <PlaceholderBody {...props} />
      )}
      <CameraRig selected={props.selected} reducedMotion={props.reducedMotion} back={props.view === "back"} real={real} resetToken={props.resetToken ?? 0} />
      <HotspotProjector hotspots={props.hotspots} real={real} selected={props.selected} hovered={props.hovered} />
      <OrbitControls
        makeDefault
        enableZoom={false}
        enablePan={quality === "high"}
        screenSpacePanning
        enabled={quality === "high"}
        minDistance={MIN_DISTANCE}
        maxDistance={MAX_DISTANCE}
        // No auto-rotation: moving targets are hard to select and distract from the cards (WCAG 2.2.2).
        minPolarAngle={Math.PI * 0.2}
        maxPolarAngle={Math.PI * 0.8}
      />
      <CameraCommands command={props.command ?? null} minDistance={MIN_DISTANCE} maxDistance={MAX_DISTANCE} panBox={PAN_BOX} />
      <CameraProbe />
    </Canvas>
  );
}

/** Where a part sits, in scene units: its true position with the anatomical body, the placeholder layout otherwise. */
function partCentre(part: BodyPart, real: boolean): THREE.Vector3 {
  return new THREE.Vector3(...(real ? ANATOMY_LAYOUT[part.id].position : part.position));
}

/** Camera view of a selected part: from the side it is best seen from, at a distance that fits it. */
function partView(part: BodyPart, real: boolean, back: boolean) {
  const target = partCentre(part, real);
  if (!real) return { target, pos: target.clone().add(new THREE.Vector3(...part.camera)) };
  const size = Math.max(...ANATOMY_LAYOUT[part.id].size);
  const fromBack = part.preferredSide ? part.preferredSide === "back" : back;
  const dir = new THREE.Vector3(0.22, 0.12, fromBack ? -1 : 1).normalize();
  return { target, pos: target.clone().add(dir.multiplyScalar(size * 2.6 + 0.3)) };
}

/** Position one DOM hotspot (imperative style write, outside React's render cycle). */
function placeHotspot(el: HTMLElement, visible: boolean, x: number, y: number) {
  el.style.visibility = visible ? "visible" : "hidden";
  if (visible) el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
}

/**
 * Keeps the DOM hotspot buttons (owned by the parent, outside the canvas) over their parts: projects each part's
 * anchor (on the side facing the camera) to screen space whenever a frame is drawn, and hides buttons that fall
 * outside the view. Plain DOM buttons stay in the normal accessibility tree and tab order.
 */
/** Closest two hotspot centres may be, in CSS pixels (24 px buttons; WCAG 2.5.8 needs 24 px, with margin). */
const HOTSPOT_SPACING = 28;
/** Placement order when hotspots would collide: the most commonly chosen parts keep their button. */
const HOTSPOT_PRIORITY: PartId[] = ["heart", "lungs", "brain", "legs"];

function HotspotProjector({ hotspots, real, selected, hovered }: { hotspots: SceneProps["hotspots"]; real: boolean; selected: PartId | null; hovered: PartId | null }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    const map = hotspots.current;
    if (!map) return;
    // Frame callbacks run before the renderer updates the camera's matrices. After a one-step camera jump (reduced
    // motion, reset) only one frame is drawn, so project with up-to-date matrices or the buttons stay stale.
    camera.updateMatrixWorld();
    const facingFront = camera.position.z >= 0;
    // On small screens the organs crowd together: place buttons in priority order (selected, hovered, then the
    // usual order) and hide any that would land on one already placed. Hidden parts stay reachable through the
    // part buttons beside the view and the list view; zooming in brings them back.
    const order = [...new Set([selected, hovered, ...HOTSPOT_PRIORITY].filter((p): p is PartId => !!p))];
    const placed: [number, number][] = [];
    for (const id of order) {
      const part = partById(id);
      const el = map[part.id];
      if (!el) continue;
      if (real) {
        const l = ANATOMY_LAYOUT[part.id];
        const [fx, fy] = ANATOMY_HOTSPOT[part.id];
        v.set(l.position[0] + fx * l.size[0], l.position[1] + fy * l.size[1], l.position[2] + (facingFront ? 1 : -1) * l.size[2] * 0.42);
      } else {
        const [ox, oy, oz] = HOTSPOT_OFFSET[part.id];
        v.set(part.position[0] + ox, part.position[1] + oy, part.position[2] + oz);
      }
      v.project(camera);
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      const inView = v.z < 1 && Math.abs(v.x) <= 1.05 && Math.abs(v.y) <= 1.05;
      const clear = placed.every(([px, py]) => Math.hypot(px - x, py - y) >= HOTSPOT_SPACING);
      const visible = inView && clear;
      if (visible) placed.push([x, y]);
      placeHotspot(el, visible, x, y);
    }
  });
  return null;
}

/** Eases the camera to the selected part (or the whole body), then hands control back to the user. */
function CameraRig({ selected, reducedMotion, back, real, resetToken }: { selected: PartId | null; reducedMotion: boolean; back: boolean; real: boolean; resetToken: number }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const invalidate = useThree((s) => s.invalidate);
  const animating = useRef(false);
  const goal = useRef({ pos: DEFAULT_CAMERA.clone(), target: DEFAULT_TARGET.clone() });

  useEffect(() => {
    const part = selected ? partById(selected) : null;
    const view = part ? partView(part, real, back) : { pos: DEFAULT_CAMERA.clone(), target: DEFAULT_TARGET.clone() };
    const target = view.target;
    const pos = !part && back ? view.pos.clone().setZ(-view.pos.z) : view.pos;
    goal.current = { pos, target };
    animating.current = true;
    if (reducedMotion && controls) {
      camera.position.copy(pos);
      controls.target.copy(target);
      controls.update();
      animating.current = false;
    }
    invalidate();
  }, [selected, reducedMotion, back, real, resetToken, camera, controls, invalidate]);

  useFrame(({ invalidate }, delta) => {
    if (!animating.current || !controls) return;
    invalidate(); // keep frames coming until the camera arrives (on-demand mode)
    const k = 1 - Math.exp(-delta * 4);
    // Front <-> back: swing around the body instead of passing through it.
    if (Math.sign(camera.position.z) !== Math.sign(goal.current.pos.z) && Math.abs(camera.position.x) < 1.2) camera.position.setX(camera.position.x + k * 3.2);
    camera.position.lerp(goal.current.pos, k);
    controls.target.lerp(goal.current.target, k);
    controls.update();
    if (camera.position.distanceTo(goal.current.pos) < 0.005) animating.current = false;
  });
  return null;
}

function glassMaterial(quality: Quality): THREE.Material {
  return quality === "high"
    ? new THREE.MeshPhysicalMaterial({
        color: "#cfdde7",
        transmission: 1,
        thickness: 0.35,
        roughness: 0.06,
        ior: 1.3,
        clearcoat: 1,
        clearcoatRoughness: 0.1,
        attenuationColor: new THREE.Color("#7fa3b8"),
        attenuationDistance: 1.2,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      })
    : new THREE.MeshStandardMaterial({ color: "#a9c0cf", transparent: true, opacity: 0.28, roughness: 0.2, metalness: 0.1, depthWrite: false });
}

type PartState = "selected" | "hovered" | "dimmed" | "idle";
const ORGAN_GLOW: Record<PartState, number> = { selected: 1, hovered: 0.55, idle: 0, dimmed: 0 };

/** Pointer handlers shared by the anatomical and placeholder bodies. */
function partHandlers(id: (e: ThreeEvent<PointerEvent | MouseEvent>) => PartId | undefined, onSelect: (id: PartId) => void, onHover: (id: PartId | null) => void) {
  return {
    onClick: (e: ThreeEvent<MouseEvent>) => {
      const p = id(e);
      if (!p) return;
      e.stopPropagation();
      onSelect(p);
    },
    onPointerOver: (e: ThreeEvent<PointerEvent>) => {
      const p = id(e);
      if (!p) return;
      e.stopPropagation();
      onHover(p);
      document.body.style.cursor = "pointer";
    },
    onPointerOut: () => {
      onHover(null);
      document.body.style.cursor = "";
    },
  };
}

/**
 * The anatomical body: glass skin (not clickable, so the organs inside can be picked) and the light organs.
 * The selected organ glows softly and is swapped for its detailed model once that has loaded; the others stay
 * visible, a little fainter.
 */
function AnatomicalBody({ selected, hovered, onSelect, onHover, quality, models, onStatus }: SceneProps) {
  const { scene } = useAnatomyGltf(BODY_MODEL);
  const [detailed, setDetailed] = useState<PartId | null>(null);
  const { object, organs, skin } = useMemo(() => {
    const obj = scene.clone(true);
    const byOrgan: Partial<Record<PartId, { meshes: THREE.Mesh[]; materials: THREE.MeshStandardMaterial[] }>> = {};
    let skinMaterial: THREE.Material | null = null;
    obj.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const organ = m.userData.organ as PartId | undefined;
      if (!organ) {
        skinMaterial = glassMaterial(quality);
        m.material = skinMaterial;
        m.raycast = () => {}; // clicks go through the skin to the organs
        m.renderOrder = 10;
        return;
      }
      const mat = tissueMaterial(m.material as THREE.Material, quality, BASE_OPACITY[organ] ?? 1);
      mat.transparent = true; // so the others can fade a little while one is selected
      m.material = mat;
      const entry = (byOrgan[organ] ??= { meshes: [], materials: [] });
      entry.meshes.push(m);
      entry.materials.push(mat);
    });
    obj.scale.setScalar(BODY_SCALE);
    return { object: obj, organs: byOrgan, skin: skinMaterial as THREE.Material | null };
  }, [scene, quality]);

  useEffect(
    () => () => {
      skin?.dispose();
      Object.values(organs).forEach((o) => o?.materials.forEach((m) => m.dispose()));
    },
    [organs, skin],
  );
  useEffect(() => onStatus?.("ready"), [object, onStatus]);

  // The light version of an organ hides only once its detailed model is on screen.
  useEffect(() => {
    for (const [id, o] of Object.entries(organs)) o?.meshes.forEach((m) => m.layers.set(detailed === id && selected === id ? 1 : 0));
  }, [organs, detailed, selected]);

  // Ease glow and opacity; frames are requested only while something is still changing.
  useFrame(({ invalidate }, delta) => {
    const k = Math.min(1, delta * 6);
    for (const [id, o] of Object.entries(organs) as [PartId, { materials: THREE.MeshStandardMaterial[] }][]) {
      const state: PartState = selected === id ? "selected" : hovered === id ? "hovered" : selected ? "dimmed" : "idle";
      const glow = ORGAN_GLOW[state] * 0.45;
      const base = BASE_OPACITY[id] ?? 1;
      const opacity = state === "dimmed" ? base * 0.55 : base;
      for (const m of o.materials) {
        const dg = glow - m.emissiveIntensity;
        const dop = opacity - m.opacity;
        if (Math.abs(dg) < 0.002 && Math.abs(dop) < 0.002) continue;
        m.setValues({ emissiveIntensity: m.emissiveIntensity + dg * k, opacity: m.opacity + dop * k, depthWrite: opacity >= 0.99 });
        invalidate();
      }
    }
  });

  const part = selected ? partById(selected) : null;
  const handlers = partHandlers((e) => e.object.userData.organ as PartId | undefined, onSelect, onHover);
  return (
    <group>
      <primitive object={object} {...handlers} />
      {part && models[part.model] && (
        <ModelErrorBoundary key={part.id} fallback={null} onError={() => onStatus?.("error")}>
          <Suspense fallback={<LoadingReporter onStatus={onStatus} />}>
            <group position={ANATOMY_LAYOUT[part.id].position} scale={BODY_SCALE} {...partHandlers(() => part.id, onSelect, onHover)}>
              <OrganModel
                file={part.model}
                quality={quality}
                glow={1}
                opacity={BASE_OPACITY[part.id] ?? 1}
                onReady={() => {
                  setDetailed(part.id);
                  onStatus?.("ready");
                }}
              />
            </group>
          </Suspense>
        </ModelErrorBoundary>
      )}
    </group>
  );
}

/** Placeholder glass body with simple organ shapes, used only when body.glb is missing or fails to load. */
function PlaceholderBody({ selected, hovered, onSelect, onHover, quality }: SceneProps) {
  return (
    <group>
      <GlassBody quality={quality} />
      {PARTS.map((part) => (
        <Part
          key={part.id}
          part={part}
          state={selected === part.id ? "selected" : hovered === part.id ? "hovered" : selected ? "dimmed" : "idle"}
          onSelect={onSelect}
          onHover={onHover}
          quality={quality}
        />
      ))}
    </group>
  );
}

/** Placeholder glass body: lathe torso, sphere head, capsule limbs (about 2 units tall). */
function GlassBody({ quality }: { quality: Quality }) {
  const material = useMemo(() => glassMaterial(quality), [quality]);
  const torso = useMemo(() => {
    // Radius profile from hips (bottom) to shoulders (top).
    const profile = [
      [0.0, -0.32], [0.2, -0.3], [0.24, -0.2], [0.22, -0.05], [0.2, 0.08], [0.22, 0.22], [0.27, 0.42], [0.28, 0.54], [0.22, 0.62], [0.08, 0.66], [0.0, 0.67],
    ].map(([r, y]) => new THREE.Vector2(r, y));
    return new THREE.LatheGeometry(profile, 48);
  }, []);
  useEffect(() => () => { torso.dispose(); material.dispose(); }, [torso, material]);
  return (
    <group>
      <mesh geometry={torso} material={material} scale={[1.15, 1, 0.62]} />
      <mesh material={material} position={[0, 0.88, 0]} scale={[0.85, 1, 0.92]}>
        <sphereGeometry args={[0.16, 48, 48]} />
      </mesh>
      <mesh material={material} position={[0, 0.7, 0]}>
        <cylinderGeometry args={[0.06, 0.07, 0.12, 24]} />
      </mesh>
      {[-1, 1].map((s) => (
        <group key={`arm${s}`}>
          <mesh material={material} position={[s * 0.36, 0.34, 0]} rotation={[0, 0, s * 0.18]}>
            <capsuleGeometry args={[0.055, 0.42, 8, 24]} />
          </mesh>
          <mesh material={material} position={[s * 0.43, -0.12, 0.04]} rotation={[0.1, 0, s * 0.08]}>
            <capsuleGeometry args={[0.045, 0.38, 8, 24]} />
          </mesh>
        </group>
      ))}
      {[-1, 1].map((s) => (
        <group key={`leg${s}`}>
          <mesh material={material} position={[s * 0.11, -0.58, 0]}>
            <capsuleGeometry args={[0.085, 0.4, 8, 24]} />
          </mesh>
          <mesh material={material} position={[s * 0.12, -1.02, 0]}>
            <capsuleGeometry args={[0.065, 0.36, 8, 24]} />
          </mesh>
        </group>
      ))}
    </group>
  );
}

const GLOW: Record<PartState, number> = { selected: 3, hovered: 1.8, idle: 1.0, dimmed: 0.3 };

/** One placeholder organ (simple original shape) in the placeholder body. */
function Part({
  part,
  state,
  onSelect,
  onHover,
  quality,
}: {
  part: BodyPart;
  state: PartState;
  onSelect: (id: PartId) => void;
  onHover: (id: PartId | null) => void;
  quality: Quality;
}) {
  const material = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: part.color,
        emissive: new THREE.Color(part.color),
        emissiveIntensity: GLOW.idle,
        roughness: 0.25,
        transmission: quality === "high" ? 0.35 : 0,
        thickness: 0.2,
        transparent: true,
        opacity: 0.92,
        toneMapped: false,
      }),
    [part.color, quality],
  );
  // The frame loop animates the material through a ref (three.js objects are mutable by design).
  const matRef = useRef(material);
  useEffect(() => {
    matRef.current = material;
    return () => material.dispose();
  }, [material]);

  // Ease the glow towards the state's level instead of jumping.
  useFrame(({ invalidate }, delta) => {
    const m = matRef.current;
    const goal = GLOW[state];
    if (Math.abs(goal - m.emissiveIntensity) > 0.01) invalidate(); // until the glow settles (on-demand mode)
    m.emissiveIntensity += (goal - m.emissiveIntensity) * Math.min(1, delta * 6);
    const base = part.id === "lungs" ? 0.5 : part.id === "legs" ? 0.55 : 0.92;
    m.opacity = state === "dimmed" ? base * 0.6 : base;
  });

  const handlers = partHandlers(() => part.id, onSelect, onHover);

  return (
    <group position={part.position} {...handlers}>
      <PlaceholderShape part={part} material={material} />
    </group>
  );
}

/**
 * Simple organ-like placeholder shapes (original geometry). They are a labelled fallback, used only when an
 * anatomical model file is missing or fails to load; the page always says when they are shown.
 */
export function PlaceholderShape({ part, material }: { part: BodyPart; material: THREE.Material }) {
  switch (part.id) {
    case "heart":
      return <HeartShape material={material} />;
    case "lungs":
      return (
        <group>
          {[-1, 1].map((s) => (
            <mesh key={s} material={material} position={[s * 0.115, 0, -0.03]} scale={[0.62, 1, 0.55]}>
              <sphereGeometry args={[0.15, 32, 32]} />
            </mesh>
          ))}
        </group>
      );
    case "brain":
      return (
        <group scale={[1, 0.82, 1.15]}>
          {[-1, 1].map((s) => (
            <mesh key={s} material={material} position={[s * 0.055, 0, 0]}>
              <icosahedronGeometry args={[0.085, 3]} />
            </mesh>
          ))}
        </group>
      );
    case "legs":
      return (
        <group>
          {[-1, 1].map((s) => (
            <group key={s}>
              <mesh material={material} position={[s * 0.11, 0.04, 0.01]}>
                <capsuleGeometry args={[0.04, 0.34, 6, 16]} />
              </mesh>
              <mesh material={material} position={[s * 0.12, -0.4, 0.01]}>
                <capsuleGeometry args={[0.03, 0.3, 6, 16]} />
              </mesh>
            </group>
          ))}
        </group>
      );
  }
}

/**
 * Placeholder heart (original geometry): a clear glass shell around a glowing core, with the great vessels
 * on top and thin bright coronary vessels between the two. The core uses the caller's material, so the
 * hover / selected glow of the body explorer still drives it.
 */
const HEART_R = 0.1;

/** Point on the heart surface for a unit direction: flat-ish base on top, tapering to an apex that leans to one side. */
function heartPoint(dir: THREE.Vector3, r = 1): THREE.Vector3 {
  const t = (1 - dir.y) / 2; // 0 at the base (top), 1 at the apex
  const taper = 1 - 0.6 * Math.pow(t, 1.7);
  const belly = 1 + 0.2 * Math.exp(-((dir.y - 0.2) ** 2) / 0.14); // widest just above the middle
  // A shallow groove down the front, between the ventricles.
  const groove = dir.z > 0 ? 1 - 0.07 * Math.exp(-((dir.x + 0.12 + 0.25 * t) ** 2) / 0.012) : 1;
  const k = taper * belly * groove;
  return new THREE.Vector3(
    (dir.x * k - 0.3 * t * t) * HEART_R * r,
    (dir.y > 0 ? dir.y * 0.95 : dir.y * 1.4) * HEART_R * r,
    dir.z * k * 0.82 * HEART_R * r,
  );
}

/** Direction from an azimuth (0 = front, positive towards +x) and a height (-1..1). */
function heartDir(az: number, y: number): THREE.Vector3 {
  const s = Math.sqrt(Math.max(0, 1 - y * y));
  return new THREE.Vector3(Math.sin(az) * s, y, Math.cos(az) * s);
}

function HeartShape({ material }: { material: THREE.Material }) {
  const geo = useMemo(() => {
    const muscle = new THREE.SphereGeometry(1, 72, 72);
    const pos = muscle.attributes.position as THREE.BufferAttribute;
    const v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).normalize();
      const p = heartPoint(v);
      pos.setXYZ(i, p.x, p.y, p.z);
    }
    muscle.computeVertexNormals();
    const tube = (pts: THREE.Vector3[], r: number) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 40, r, 12, false);
    const at = (p: [number, number, number][]) => p.map((q) => new THREE.Vector3(...q));
    // Great vessels: [path, radius].
    const vessels: [THREE.Vector3[], number][] = [
      [at([[0.0, 0.03, 0.0], [-0.004, 0.1, 0.0], [0.02, 0.15, -0.006], [0.062, 0.148, -0.014], [0.082, 0.105, -0.02], [0.084, 0.05, -0.024]]), 0.019], // aortic arch
      [at([[-0.03, 0.03, 0.03], [-0.04, 0.095, 0.03], [-0.075, 0.125, 0.012], [-0.105, 0.128, -0.005]]), 0.015], // pulmonary trunk
      [at([[0.058, 0.02, -0.02], [0.062, 0.09, -0.024], [0.064, 0.165, -0.026]]), 0.012], // superior vena cava
      [at([[0.012, 0.15, -0.004], [0.006, 0.19, -0.004]]), 0.007], // branches off the arch
      [at([[0.036, 0.156, -0.009], [0.038, 0.196, -0.009]]), 0.007],
      [at([[0.058, 0.15, -0.013], [0.072, 0.186, -0.013]]), 0.007],
    ];
    const shellVessels = vessels.map(([p, r]) => tube(p, r));
    const coreVessels = vessels.map(([p, r]) => tube(p, r * 0.5));
    // Coronary vessels, drawn on the surface as [azimuth, height] paths.
    const on = (path: [number, number][], r: number) => tube(path.map(([az, y]) => heartPoint(heartDir(az, y), 0.83)), r * 0.55);
    const surface = [
      on([[-0.2, 0.7], [-0.25, 0.3], [-0.3, -0.2], [-0.2, -0.6], [0.0, -0.92]], 0.0034), // down the front groove
      on([[-0.25, 0.3], [-0.6, 0.1], [-0.95, -0.25], [-1.1, -0.55]], 0.0026),
      on([[-0.3, -0.15], [-0.65, -0.4], [-0.75, -0.7]], 0.0022),
      on([[-0.3, -0.2], [0.05, -0.4], [0.3, -0.7]], 0.0022),
      on([[0.25, 0.65], [0.7, 0.45], [1.1, 0.15], [1.3, -0.3]], 0.0032), // right side
      on([[0.7, 0.45], [0.6, 0.0], [0.5, -0.5], [0.35, -0.8]], 0.0026),
      on([[0.6, 0.0], [0.95, -0.2], [1.05, -0.5]], 0.002),
      on([[-0.3, 0.7], [-0.9, 0.55], [-1.5, 0.3], [-1.9, -0.1]], 0.003), // around the left
      on([[0.1, 0.2], [0.2, -0.15], [0.12, -0.45]], 0.002),
    ];
    return { muscle, shellVessels, coreVessels, surface };
  }, []);
  // Clear glass: mostly reflections and a faint tint, so the core shows through.
  const shell = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: "#c2283a",
        roughness: 0.04,
        metalness: 0,
        clearcoat: 1,
        clearcoatRoughness: 0.04,
        envMapIntensity: 1.6,
        transparent: true,
        opacity: 0.34,
        depthWrite: false,
      }),
    [],
  );
  const veinMaterial = useMemo(
    () => new THREE.MeshStandardMaterial({ color: "#ffc59a", emissive: new THREE.Color("#ff8a3d"), emissiveIntensity: 2.2, roughness: 0.4, toneMapped: false }),
    [],
  );
  useEffect(
    () => () => {
      geo.muscle.dispose();
      [...geo.shellVessels, ...geo.coreVessels, ...geo.surface].forEach((g) => g.dispose());
      shell.dispose();
      veinMaterial.dispose();
    },
    [geo, shell, veinMaterial],
  );
  // Atria: two rounded chambers on the base.
  const atria: { p: [number, number, number]; r: number }[] = [
    { p: [0.062, 0.062, -0.012], r: 0.04 },
    { p: [-0.05, 0.066, 0.006], r: 0.032 },
  ];
  return (
    <group rotation={[0.12, -0.3, -0.32]} position={[0.008, -0.02, 0]} scale={0.68}>
      {/* Glowing core */}
      <mesh geometry={geo.muscle} material={material} scale={0.78} renderOrder={0} />
      {atria.map((a, i) => (
        <mesh key={`ac${i}`} material={material} position={a.p} renderOrder={0}>
          <sphereGeometry args={[a.r * 0.72, 32, 32]} />
        </mesh>
      ))}
      {geo.coreVessels.map((g, i) => (
        <mesh key={`cv${i}`} geometry={g} material={material} renderOrder={0} />
      ))}
      {geo.surface.map((g, i) => (
        <mesh key={`s${i}`} geometry={g} material={veinMaterial} renderOrder={1} />
      ))}
      {/* Glass shell */}
      <mesh geometry={geo.muscle} material={shell} renderOrder={2} />
      {atria.map((a, i) => (
        <mesh key={`as${i}`} material={shell} position={a.p} renderOrder={2}>
          <sphereGeometry args={[a.r, 32, 32]} />
        </mesh>
      ))}
      {geo.shellVessels.map((g, i) => (
        <mesh key={`sv${i}`} geometry={g} material={shell} renderOrder={2} />
      ))}
    </group>
  );
}
