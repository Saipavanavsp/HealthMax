"use client";

import { ContactShadows, Environment, Lightformer, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { LoadingReporter, ModelErrorBoundary, OrganModel, type ModelStatus, type Quality } from "./anatomy-model";
import { PlaceholderShape } from "./body-scene";
import { CameraCommands, CameraProbe, type CameraCommand } from "./camera-commands";
import { LIGHT_MODE_AMBIENT, usesEnvironmentLighting } from "./gpu";
import type { BodyPart } from "./parts";
import { useThemeColor } from "./theme-color";

export type { Quality } from "./anatomy-model";

const HOME = new THREE.Vector3(0, 0.12, 3.2);
const PAN_BOX = new THREE.Box3(new THREE.Vector3(-0.6, -0.6, -0.6), new THREE.Vector3(0.6, 0.6, 0.6));

/**
 * One organ, large and centred, for the dashboard stage and the organ pages. Shows the licensed anatomical model
 * when its file exists; otherwise (or if loading fails) a clearly labelled simplified shape. Drag to rotate,
 * right-drag or two fingers to pan; the toolbar zooms, rotates and resets. Renders on demand only.
 */
export default function OrganScene({
  part,
  hasModel,
  quality,
  background: bgMode = "page",
  command = null,
  resetToken = 0,
  reducedMotion = false,
  fill,
  onStatus,
}: {
  /** Largest side of the organ in scene units (the view is about 1.8 units tall). Smaller leaves room for cards. */
  fill?: number;
  part: BodyPart;
  hasModel: boolean;
  quality: Quality;
  /** "page": paint the page colour. "transparent": show what is behind. */
  background?: "page" | "transparent";
  command?: CameraCommand;
  resetToken?: number;
  reducedMotion?: boolean;
  onStatus?: (s: ModelStatus) => void;
}) {
  const transparent = bgMode === "transparent";
  const home = useMemo(() => (part.organView ? new THREE.Vector3(...part.organView).setLength(HOME.length()) : HOME.clone()), [part.organView]);
  const background = useThemeColor("--canvas");
  // Legs are tall and narrow; everything else is roughly as wide as it is high.
  const size = (fill ?? 1.45) * (part.id === "legs" ? 1.25 : 1);
  const placeholderMaterial = useMemo(
    () => new THREE.MeshPhysicalMaterial({ color: part.color, roughness: 0.35, clearcoat: 0.6, transparent: true, opacity: 0.9 }),
    [part.color],
  );
  useEffect(() => () => placeholderMaterial.dispose(), [placeholderMaterial]);
  const placeholder = (
    <group scale={1.2 / part.size}>
      <PlaceholderShape part={part} material={placeholderMaterial} />
    </group>
  );

  return (
    <Canvas
      dpr={quality === "high" ? [1, 1.75] : 1}
      // Nothing here animates on its own, so frames are drawn only when the camera or the scene changes.
      frameloop="demand"
      camera={{ position: home.toArray(), fov: 32, near: 0.05, far: 50 }}
      gl={{ antialias: true, alpha: transparent, powerPreference: quality === "high" ? "high-performance" : "low-power" }}
    >
      {!transparent && <color attach="background" args={[background]} />}
      <hemisphereLight args={["#ffffff", "#d9c8c4", 0.7]} />
      <directionalLight position={[2.5, 3, 3]} intensity={1.5} />
      <directionalLight position={[-3, 1, -2]} intensity={0.7} color="#cfe3ee" />
      {usesEnvironmentLighting(quality) ? (
        <Environment resolution={128} frames={1}>
          <Lightformer form="rect" intensity={2.2} position={[0, 2.5, 3]} scale={[5, 2, 1]} />
          <Lightformer form="rect" intensity={1.2} color="#cfe3ee" position={[-3, 0, 1]} scale={[2, 4, 1]} />
          <Lightformer form="rect" intensity={0.8} color="#ffe1da" position={[3, -1, 1]} scale={[2, 4, 1]} />
        </Environment>
      ) : (
        <ambientLight intensity={LIGHT_MODE_AMBIENT} />
      )}
      {hasModel ? (
        <ModelErrorBoundary key={part.model} fallback={placeholder} onError={() => onStatus?.("error")}>
          <Suspense fallback={<LoadingReporter onStatus={onStatus} />}>
            <OrganModel file={part.model} quality={quality} size={size} onReady={() => onStatus?.("ready")} />
          </Suspense>
        </ModelErrorBoundary>
      ) : (
        placeholder
      )}
      {quality === "high" && <ContactShadows position={[0, -size / 2 - 0.12, 0]} opacity={0.22} scale={3} blur={2.6} far={1.6} resolution={256} color="#5b3a3a" />}
      <OrbitControls
        makeDefault
        enableZoom={false}
        enablePan={quality === "high"}
        screenSpacePanning
        enabled={quality === "high"}
        minDistance={1.6}
        maxDistance={6}
        minPolarAngle={Math.PI * 0.12}
        maxPolarAngle={Math.PI * 0.88}
      />
      <CameraCommands command={command} minDistance={1.6} maxDistance={6} panBox={PAN_BOX} />
      <CameraProbe />
      {/* A different organ also returns the camera to that organ's starting view. */}
      <ResetCamera token={`${part.id}:${resetToken}`} reducedMotion={reducedMotion} home={home} />
    </Canvas>
  );
}

/** Eases the camera back to its starting position when `token` changes (jumps with reduced motion). */
function ResetCamera({ token, reducedMotion, home }: { token: string; reducedMotion: boolean; home: THREE.Vector3 }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const invalidate = useThree((s) => s.invalidate);
  const moving = useRef(false);
  const first = useRef(token);
  useEffect(() => {
    // The canvas starts at `home`; move only when the organ or the reset token changes afterwards.
    if (token === first.current || !controls) return;
    first.current = "";
    if (reducedMotion) {
      camera.position.copy(home);
      controls.target.set(0, 0, 0);
      controls.update();
    } else moving.current = true;
    invalidate();
  }, [token, reducedMotion, home, camera, controls, invalidate]);
  useFrame(({ invalidate: again }, delta) => {
    if (!moving.current || !controls) return;
    const k = 1 - Math.exp(-delta * 5);
    camera.position.lerp(home, k);
    controls.target.lerp(new THREE.Vector3(), k);
    controls.update();
    again();
    if (camera.position.distanceTo(home) < 0.003) moving.current = false;
  });
  return null;
}
