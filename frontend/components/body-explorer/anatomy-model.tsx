"use client";

import { useGLTF } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { Component, useEffect, useMemo, useRef, type ReactNode } from "react";
import * as THREE from "three";

/*
 * Licensed anatomy models (see docs/phase8-1-model-assets.md), loaded on demand from /public/models/.
 * useGLTF caches each file for the session, so selecting an organ again does not download it again.
 * Draco and meshopt decoding are both off: the files use only KHR_mesh_quantization, which three.js reads natively,
 * and meshopt's WebAssembly decoder would need a looser Content-Security-Policy.
 */

export type Quality = "high" | "light";
export type ModelStatus = "loading" | "ready" | "error";

export const modelUrl = (file: string) => `/models/${file}`;

export function useAnatomyGltf(file: string) {
  return useGLTF(modelUrl(file), false, false);
}

/** Forget a file (after a failed load) so a retry fetches it again. */
export function clearAnatomyModel(file: string) {
  useGLTF.clear(modelUrl(file));
}

/** Tissue-like material from the model's own colour: soft, slightly glossy, never neon. */
export function tissueMaterial(source: THREE.Material, quality: Quality, opacity = 1): THREE.MeshStandardMaterial {
  const src = source as THREE.MeshStandardMaterial;
  const base = {
    color: src.color?.clone() ?? new THREE.Color("#c9a0a0"),
    roughness: src.roughness ?? 0.55,
    metalness: 0,
    emissive: new THREE.Color(src.color ?? "#000"),
    emissiveIntensity: 0,
    transparent: opacity < 1,
    opacity,
    depthWrite: opacity >= 1,
    envMapIntensity: 0.9,
  };
  return quality === "high"
    ? new THREE.MeshPhysicalMaterial({ ...base, clearcoat: 0.35, clearcoatRoughness: 0.45, sheen: 0.25, sheenRoughness: 0.6, sheenColor: new THREE.Color("#ffe6e2") })
    : new THREE.MeshStandardMaterial(base);
}

/** Bounding box of an object in its parent's space. */
export function boxOf(obj: THREE.Object3D) {
  return new THREE.Box3().setFromObject(obj);
}

/**
 * One organ model, centred on the origin and scaled so its largest side is `size` scene units.
 * `glow` (0 to 1) eases the emissive highlight; frames are requested only while it moves (on-demand rendering).
 */
export function OrganModel({
  file,
  quality,
  size,
  glow = 0,
  opacity = 1,
  onReady,
}: {
  file: string;
  quality: Quality;
  size?: number;
  glow?: number;
  opacity?: number;
  onReady?: () => void;
}) {
  const { scene } = useAnatomyGltf(file);
  const { object, materials } = useMemo(() => {
    const obj = scene.clone(true);
    const mats: THREE.MeshStandardMaterial[] = [];
    obj.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const mat = tissueMaterial(m.material as THREE.Material, quality, opacity);
      m.material = mat;
      mats.push(mat);
    });
    if (size) {
      const box = boxOf(obj);
      const dims = box.getSize(new THREE.Vector3());
      const centre = box.getCenter(new THREE.Vector3());
      const s = size / Math.max(dims.x, dims.y, dims.z, 1e-6);
      obj.position.copy(centre.multiplyScalar(-s));
      obj.scale.setScalar(s);
    }
    return { object: obj, materials: mats };
  }, [scene, quality, size, opacity]);

  // Materials are ours (geometry stays in the shared cache): dispose them when the model goes away.
  useEffect(() => () => materials.forEach((m) => m.dispose()), [materials]);
  // Report "ready" once per loaded model; callers often pass a new inline callback on every render.
  const ready = useRef(onReady);
  useEffect(() => {
    ready.current = onReady;
  }, [onReady]);
  useEffect(() => ready.current?.(), [object]);
  useGlow(materials, glow);
  return <primitive object={object} />;
}

/** Ease the emissive highlight of some materials towards `goal`, asking for frames only until it settles. */
export function useGlow(materials: THREE.MeshStandardMaterial[], goal: number) {
  const ref = useRef(materials);
  useEffect(() => {
    ref.current = materials;
  }, [materials]);
  useFrame(({ invalidate }, delta) => {
    const target = goal * 0.45;
    for (const m of ref.current) {
      const d = target - m.emissiveIntensity;
      if (Math.abs(d) < 0.002) continue;
      m.setValues({ emissiveIntensity: m.emissiveIntensity + d * Math.min(1, delta * 6) });
      invalidate();
    }
  });
}

/** Reports "loading" while its Suspense boundary is waiting for a model. */
export function LoadingReporter({ onStatus }: { onStatus?: (s: ModelStatus) => void }) {
  useEffect(() => onStatus?.("loading"), [onStatus]);
  return null;
}

/**
 * Catches a model that fails to load (missing, corrupt, network error) and shows the fallback instead,
 * so the rest of the scene keeps working. The page shows the error state and offers a retry.
 */
export class ModelErrorBoundary extends Component<{ fallback: ReactNode; onError?: (e: Error) => void; children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error) {
    this.props.onError?.(error);
  }
  render() {
    return this.state.error ? this.props.fallback : this.props.children;
  }
}
