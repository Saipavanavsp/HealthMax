"use client";

import { Environment, Lightformer, OrbitControls, useGLTF } from "@react-three/drei";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { Suspense, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { BODY_MODEL, HOTSPOT_OFFSET, PARTS, type BodyPart, type PartId } from "./parts";
import { useThemeColor } from "./theme-color";

/*
 * Original 3D scene for HealthMax. The glass body and organ shapes are simple placeholder geometry built here
 * (no third-party art). When a licensed .glb exists under /public/models/, it replaces the matching placeholder.
 * No network assets: lighting comes from local Lightformers, and Draco decoding is off (no CDN decoder).
 */

export type Quality = "high" | "light";

const DEFAULT_CAMERA = new THREE.Vector3(0, 0.0, 4.3);
const DEFAULT_TARGET = new THREE.Vector3(0, -0.08, 0);

interface SceneProps {
  selected: PartId | null;
  hovered: PartId | null;
  onSelect: (id: PartId) => void;
  onHover: (id: PartId | null) => void;
  quality: Quality;
  models: Record<string, boolean>;
  reducedMotion: boolean;
  /** DOM hotspot buttons rendered over the canvas by the parent; the scene moves them to follow each part. */
  hotspots: React.RefObject<Partial<Record<PartId, HTMLElement | null>>>;
}

export default function BodyScene(props: SceneProps) {
  const { quality } = props;
  const background = useThemeColor("--surface");
  return (
    <Canvas
      dpr={quality === "high" ? [1, 1.75] : 1}
      // Light mode renders only when something changes (selection, hover, resize), not 60 times a second.
      frameloop={quality === "high" ? "always" : "demand"}
      camera={{ position: DEFAULT_CAMERA.toArray(), fov: 34, near: 0.05, far: 50 }}
      gl={{ antialias: true, powerPreference: quality === "high" ? "high-performance" : "low-power" }}
    >
      <color attach="background" args={[background]} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[2, 3, 2]} intensity={1.4} />
      <directionalLight position={[-2, 1, -2]} intensity={0.5} color="#b4cddc" />
      <Environment resolution={128} frames={1}>
        <Lightformer form="rect" intensity={2.5} position={[0, 2, 3]} scale={[4, 2, 1]} />
        <Lightformer form="rect" intensity={1.2} color="#cfe3ee" position={[-3, 0, 1]} scale={[2, 4, 1]} />
        <Lightformer form="rect" intensity={0.8} color="#ffd6d6" position={[3, -1, 1]} scale={[2, 4, 1]} />
      </Environment>
      <Suspense fallback={null}>
        <Body {...props} />
      </Suspense>
      <CameraRig selected={props.selected} reducedMotion={props.reducedMotion} />
      <HotspotProjector hotspots={props.hotspots} />
      <OrbitControls
        makeDefault
        enableZoom={false}
        enablePan={false}
        enabled={quality === "high"}
        // No auto-rotation: moving targets are hard to select and distract from the cards (WCAG 2.2.2).
        minPolarAngle={Math.PI * 0.25}
        maxPolarAngle={Math.PI * 0.75}
      />
      {quality === "high" && (
        <EffectComposer>
          <Bloom mipmapBlur intensity={0.9} luminanceThreshold={0.35} luminanceSmoothing={0.2} />
        </EffectComposer>
      )}
    </Canvas>
  );
}

/**
 * Keeps the DOM hotspot buttons (owned by the parent, outside the canvas) over their parts:
 * projects each part's anchor to screen space every frame and hides buttons that fall behind the camera.
 * Plain DOM buttons stay in the normal accessibility tree and tab order, with no extra React roots.
 */
/** Position one DOM hotspot (imperative style write, outside React's render cycle). */
function placeHotspot(el: HTMLElement, visible: boolean, x: number, y: number) {
  el.style.visibility = visible ? "visible" : "hidden";
  if (visible) el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
}

function HotspotProjector({ hotspots }: { hotspots: SceneProps["hotspots"] }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    const map = hotspots.current;
    if (!map) return;
    for (const part of PARTS) {
      const el = map[part.id];
      if (!el) continue;
      const [ox, oy, oz] = HOTSPOT_OFFSET[part.id];
      v.set(part.position[0] + ox, part.position[1] + oy, part.position[2] + oz).project(camera);
      const visible = v.z < 1 && Math.abs(v.x) <= 1.05 && Math.abs(v.y) <= 1.05;
      placeHotspot(el, visible, ((v.x + 1) / 2) * size.width, ((1 - v.y) / 2) * size.height);
    }
  });
  return null;
}

/** Eases the camera towards the selected part, then hands control back to the user. */
function CameraRig({ selected, reducedMotion }: { selected: PartId | null; reducedMotion: boolean }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const animating = useRef(false);
  const goal = useRef({ pos: DEFAULT_CAMERA.clone(), target: DEFAULT_TARGET.clone() });

  useEffect(() => {
    const part = selected ? PARTS.find((p) => p.id === selected)! : null;
    const target = part ? new THREE.Vector3(...part.position) : DEFAULT_TARGET.clone();
    const pos = part ? target.clone().add(new THREE.Vector3(...part.camera)) : DEFAULT_CAMERA.clone();
    goal.current = { pos, target };
    animating.current = true;
    if (reducedMotion && controls) {
      camera.position.copy(pos);
      controls.target.copy(target);
      controls.update();
      animating.current = false;
    }
  }, [selected, reducedMotion, camera, controls]);

  useFrame(({ invalidate }, delta) => {
    if (!animating.current || !controls) return;
    invalidate(); // keep frames coming until the camera arrives (on-demand mode)
    const k = 1 - Math.exp(-delta * 4);
    camera.position.lerp(goal.current.pos, k);
    controls.target.lerp(goal.current.target, k);
    controls.update();
    if (camera.position.distanceTo(goal.current.pos) < 0.005) animating.current = false;
  });
  return null;
}

function Body({ selected, hovered, onSelect, onHover, quality, models }: SceneProps) {
  return (
    <group>
      {models[BODY_MODEL] ? <GlbBody quality={quality} /> : <GlassBody quality={quality} />}
      {PARTS.map((part) => (
        <Part
          key={part.id}
          part={part}
          state={selected === part.id ? "selected" : hovered === part.id ? "hovered" : selected ? "dimmed" : "idle"}
          onSelect={onSelect}
          onHover={onHover}
          hasModel={!!models[part.model]}
          quality={quality}
        />
      ))}
    </group>
  );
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
        opacity: 0.78,
        depthWrite: false,
      })
    : new THREE.MeshStandardMaterial({ color: "#a9c0cf", transparent: true, opacity: 0.4, roughness: 0.2, metalness: 0.1, depthWrite: false });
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

/** A licensed body model from /public/models/body.glb, fitted to the scene and given the glass material. */
function GlbBody({ quality }: { quality: Quality }) {
  const { scene } = useGLTF(`/models/${BODY_MODEL}`, false);
  const material = useMemo(() => glassMaterial(quality), [quality]);
  const fitted = useMemo(() => fit(scene, 2.2, material), [scene, material]);
  return <primitive object={fitted} />;
}

/** Clone a model, give it one material, centre it and scale its largest side to `size`. */
function fit(source: THREE.Object3D, size: number, material: THREE.Material): THREE.Object3D {
  const obj = source.clone(true);
  obj.traverse((o) => {
    if ((o as THREE.Mesh).isMesh) (o as THREE.Mesh).material = material;
  });
  const box = new THREE.Box3().setFromObject(obj);
  const dims = box.getSize(new THREE.Vector3());
  const scale = size / Math.max(dims.x, dims.y, dims.z, 1e-6);
  const centre = box.getCenter(new THREE.Vector3());
  const wrapper = new THREE.Group();
  obj.position.sub(centre);
  wrapper.add(obj);
  wrapper.scale.setScalar(scale);
  return wrapper;
}

type PartState = "selected" | "hovered" | "dimmed" | "idle";
const GLOW: Record<PartState, number> = { selected: 3, hovered: 1.8, idle: 1.0, dimmed: 0.3 };

function Part({
  part,
  state,
  onSelect,
  onHover,
  hasModel,
  quality,
}: {
  part: BodyPart;
  state: PartState;
  onSelect: (id: PartId) => void;
  onHover: (id: PartId | null) => void;
  hasModel: boolean;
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

  const handlers = {
    onClick: (e: ThreeEvent<MouseEvent>) => {
      e.stopPropagation();
      onSelect(part.id);
    },
    onPointerOver: (e: ThreeEvent<PointerEvent>) => {
      e.stopPropagation();
      onHover(part.id);
      document.body.style.cursor = "pointer";
    },
    onPointerOut: () => {
      onHover(null);
      document.body.style.cursor = "";
    },
  };

  return (
    <group position={part.position} {...handlers}>
      {hasModel ? (
        <Suspense fallback={<PlaceholderShape part={part} material={material} />}>
          <GlbPart part={part} material={material} />
        </Suspense>
      ) : (
        <PlaceholderShape part={part} material={material} />
      )}
    </group>
  );
}

export function GlbPart({ part, material }: { part: BodyPart; material: THREE.Material }) {
  const { scene } = useGLTF(`/models/${part.model}`, false);
  const fitted = useMemo(() => fit(scene, part.size, material), [scene, part.size, material]);
  return <primitive object={fitted} />;
}

/** Simple organ-like placeholder shapes (original geometry), shown until a .glb is added. */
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
    case "liver":
      return (
        <mesh material={material} rotation={[0, 0, 0.25]} scale={[1.45, 0.55, 0.7]}>
          <sphereGeometry args={[0.1, 32, 32]} />
        </mesh>
      );
    case "stomach":
      return (
        <mesh material={material} rotation={[0, 0, 1.9]}>
          <torusGeometry args={[0.06, 0.032, 16, 40, Math.PI * 1.3]} />
        </mesh>
      );
    case "kidneys":
      return (
        <group>
          {[-1, 1].map((s) => (
            <mesh key={s} material={material} position={[s * 0.09, 0, 0]} rotation={[0, 0, s * 0.2]} scale={[0.6, 1, 0.5]}>
              <sphereGeometry args={[0.06, 24, 24]} />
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
 * Placeholder heart (original geometry): an extruded, bevelled heart outline for the muscle,
 * tubes for the aortic arch, pulmonary trunk and vena cava, and thin glowing surface vessels.
 */
function HeartShape({ material }: { material: THREE.Material }) {
  const geo = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(0, -0.1);
    s.bezierCurveTo(-0.025, -0.065, -0.1, -0.025, -0.092, 0.03);
    s.bezierCurveTo(-0.085, 0.082, -0.025, 0.088, 0, 0.048);
    s.bezierCurveTo(0.022, 0.088, 0.085, 0.084, 0.092, 0.03);
    s.bezierCurveTo(0.1, -0.025, 0.025, -0.065, 0, -0.1);
    const muscle = new THREE.ExtrudeGeometry(s, { depth: 0.05, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.028, bevelSegments: 10, curveSegments: 40 });
    muscle.center();
    const tube = (pts: [number, number, number][], r: number) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p))), 32, r, 12, false);
    const vessels = [
      tube([[0.012, 0.03, 0], [0.004, 0.09, 0], [0.03, 0.135, -0.005], [0.07, 0.125, -0.01], [0.085, 0.09, -0.012]], 0.016), // aortic arch
      tube([[-0.025, 0.035, 0.02], [-0.035, 0.095, 0.02], [-0.065, 0.115, 0.005]], 0.012), // pulmonary trunk
      tube([[0.045, 0.03, -0.025], [0.05, 0.08, -0.025], [0.052, 0.13, -0.025]], 0.01), // superior vena cava
      tube([[0.03, 0.128, -0.006], [0.028, 0.16, -0.006]], 0.006), // branches off the arch
      tube([[0.05, 0.133, -0.008], [0.055, 0.165, -0.008]], 0.006),
      tube([[0.068, 0.126, -0.01], [0.08, 0.155, -0.01]], 0.006),
    ];
    const surface = [
      tube([[-0.01, 0.045, 0.062], [-0.02, 0.0, 0.07], [-0.008, -0.05, 0.06], [0.0, -0.085, 0.04]], 0.0035),
      tube([[-0.015, 0.02, 0.068], [-0.05, 0.01, 0.058], [-0.07, -0.02, 0.04]], 0.0028),
      tube([[-0.012, -0.02, 0.07], [0.03, -0.035, 0.064], [0.06, -0.01, 0.05]], 0.0028),
      tube([[0.02, 0.04, 0.066], [0.05, 0.02, 0.06], [0.07, 0.04, 0.045]], 0.0025),
    ];
    return { muscle, vessels, surface };
  }, []);
  const veinMaterial = useMemo(() => {
    const m = material.clone() as THREE.MeshPhysicalMaterial;
    m.color = new THREE.Color("#ffc4a3");
    m.emissive = new THREE.Color("#ffb08a");
    m.emissiveIntensity = 2.5;
    m.transmission = 0;
    m.opacity = 1;
    return m;
  }, [material]);
  useEffect(
    () => () => {
      geo.muscle.dispose();
      [...geo.vessels, ...geo.surface].forEach((g) => g.dispose());
      veinMaterial.dispose();
    },
    [geo, veinMaterial],
  );
  return (
    <group rotation={[0.15, -0.35, -0.38]}>
      <mesh geometry={geo.muscle} material={material} />
      {geo.vessels.map((g, i) => (
        <mesh key={`v${i}`} geometry={g} material={material} />
      ))}
      {geo.surface.map((g, i) => (
        <mesh key={`s${i}`} geometry={g} material={veinMaterial} />
      ))}
    </group>
  );
}