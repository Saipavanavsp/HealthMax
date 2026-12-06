"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";

/**
 * Publishes the camera's distance to its target on the canvas element (`data-camera-distance`) whenever a frame
 * is drawn, so tests can check zoom and reset without reading WebGL pixels. Costs nothing when idle.
 */
export function CameraProbe() {
  useFrame(({ camera, gl, controls }) => {
    const target = (controls as unknown as OrbitControlsImpl | null)?.target;
    if (target) gl.domElement.dataset.cameraDistance = camera.position.distanceTo(target).toFixed(3);
  });
  return null;
}

/** A camera action from the viewer toolbar. `n` changes on every press so the same action can repeat. */
export type CameraCommand = { type: "zoomIn" | "zoomOut" | "rotateLeft" | "rotateRight"; n: number } | null;

const Y = new THREE.Vector3(0, 1, 0);

/**
 * Applies toolbar actions to the orbit camera (inside the Canvas), within the same limits as the controls:
 * zoom changes the distance to the target (clamped), rotate turns the camera 30° around the vertical axis.
 * Also keeps panning inside `panBox` so the model cannot be dragged out of view.
 */
export function CameraCommands({
  command,
  minDistance,
  maxDistance,
  panBox,
}: {
  command: CameraCommand;
  minDistance: number;
  maxDistance: number;
  panBox?: THREE.Box3;
}) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const invalidate = useThree((s) => s.invalidate);

  useEffect(() => {
    if (!command || !controls) return;
    const offset = camera.position.clone().sub(controls.target);
    if (command.type === "zoomIn" || command.type === "zoomOut") {
      const len = THREE.MathUtils.clamp(offset.length() * (command.type === "zoomIn" ? 0.8 : 1.25), minDistance, maxDistance);
      offset.setLength(len);
    } else {
      offset.applyAxisAngle(Y, (command.type === "rotateLeft" ? -1 : 1) * (Math.PI / 6));
    }
    camera.position.copy(controls.target).add(offset);
    controls.update();
    invalidate();
    // Only a new press should act; the other values are read at that moment.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [command?.n, command?.type]);

  useEffect(() => {
    if (!controls || !panBox) return;
    const clamp = () => {
      const t = controls.target;
      const c = t.clone().clamp(panBox.min, panBox.max);
      if (!c.equals(t)) {
        camera.position.add(c.clone().sub(t));
        t.copy(c);
      }
    };
    controls.addEventListener("change", clamp);
    return () => controls.removeEventListener("change", clamp);
  }, [controls, panBox, camera]);

  return null;
}
