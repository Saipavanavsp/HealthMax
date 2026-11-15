"use client";

import { Environment, Lightformer, OrbitControls } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { Suspense, useEffect, useMemo } from "react";
import * as THREE from "three";
import { GlbPart, PlaceholderShape, type Quality } from "./body-scene";
import type { BodyPart } from "./parts";
import { useThemeColor } from "./theme-color";

/**
 * One organ, large and centred, for the organ dashboards: glass with an inner glow, drag to rotate.
 * Uses the same original placeholder geometry as the body explorer, or the part's .glb when it exists.
 */
export default function OrganScene({ part, hasModel, quality }: { part: BodyPart; hasModel: boolean; quality: Quality }) {
  // Scale the organ so its largest side fills roughly the same share of the view for every part.
  const scale = 0.95 / part.size;
  const background = useThemeColor("--canvas");
  const material = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: part.color,
        emissive: new THREE.Color(part.color),
        emissiveIntensity: 0.55,
        roughness: 0.12,
        transmission: quality === "high" ? 0.55 : 0,
        thickness: 0.4,
        ior: 1.35,
        clearcoat: 1,
        clearcoatRoughness: 0.08,
        transparent: true,
        opacity: 0.92,
        toneMapped: false,
      }),
    [part.color, quality],
  );
  useEffect(() => () => material.dispose(), [material]);

  return (
    <Canvas
      dpr={quality === "high" ? [1, 1.75] : 1}
      frameloop={quality === "high" ? "always" : "demand"}
      camera={{ position: [0, 0, 3.2], fov: 32 }}
      gl={{ antialias: true }}
    >
      <color attach="background" args={[background]} />
      <ambientLight intensity={0.6} />
      <directionalLight position={[2, 3, 3]} intensity={1.6} />
      <directionalLight position={[-3, -1, -2]} intensity={0.6} color="#b4cddc" />
      <Environment resolution={128} frames={1}>
        <Lightformer form="rect" intensity={3} position={[0, 2, 3]} scale={[4, 2, 1]} />
        <Lightformer form="rect" intensity={1.5} color="#cfe3ee" position={[-3, 0, 1]} scale={[2, 4, 1]} />
        <Lightformer form="ring" intensity={2} color="#ffd2c2" position={[2, -1, 2]} scale={1.5} />
      </Environment>
      <group scale={scale}>
        {hasModel ? (
          <Suspense fallback={<PlaceholderShape part={part} material={material} />}>
            <GlbPart part={part} material={material} />
          </Suspense>
        ) : (
          <PlaceholderShape part={part} material={material} />
        )}
      </group>
      <OrbitControls makeDefault enableZoom={false} enablePan={false} enabled={quality === "high"} />
      {quality === "high" && (
        <EffectComposer>
          <Bloom mipmapBlur intensity={0.9} luminanceThreshold={0.75} luminanceSmoothing={0.2} />
        </EffectComposer>
      )}
    </Canvas>
  );
}
