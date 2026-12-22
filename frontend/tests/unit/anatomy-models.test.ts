// @vitest-environment node
// (GLTFLoader checks `instanceof ArrayBuffer`, which fails across jsdom's separate realm; no DOM is needed here.)
import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import { ANATOMY_LAYOUT } from "@/components/body-explorer/anatomy-layout";
import { BODY_HERO_IMAGE, BODY_MODEL, PARTS } from "@/components/body-explorer/parts";

/*
 * The shipped anatomy models (Phase 8.1): every file referenced by the body explorer exists, parses with three.js,
 * contains real geometry within the size budget, carries its licence credit, and has a body layout entry.
 */

const MODELS_DIR = join(process.cwd(), "public", "models");
const files = [BODY_MODEL, ...PARTS.map((p) => p.model)];

function parse(file: string) {
  const buf = readFileSync(join(MODELS_DIR, file));
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  return new Promise<{ scene: THREE.Group; parser: { json: { asset: { copyright?: string }; extensionsRequired?: string[] } } }>((resolve, reject) =>
    new GLTFLoader().parse(ab, "", resolve as never, reject),
  );
}

describe("anatomy models", () => {
  it.each(files)("%s parses, has geometry and credits its source", async (file) => {
    expect(statSync(join(MODELS_DIR, file)).size).toBeLessThan(1.5 * 1024 * 1024);
    const gltf = await parse(file);
    let meshes = 0;
    let triangles = 0;
    gltf.scene.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      meshes++;
      triangles += (m.geometry.index?.count ?? 0) / 3;
      expect(m.geometry.getAttribute("position").count).toBeGreaterThan(0);
      expect(m.geometry.getAttribute("normal")).toBeTruthy();
    });
    expect(meshes).toBeGreaterThan(0);
    expect(triangles).toBeGreaterThan(1000);
    expect(triangles).toBeLessThan(120_000);
    // Only an extension three.js reads natively: no Draco or meshopt decoder (and so no WebAssembly) is needed.
    expect(gltf.parser.json.extensionsRequired ?? []).toEqual(["KHR_mesh_quantization"]);
    expect(gltf.parser.json.asset.copyright).toMatch(/BodyParts3D|HuBMAP/);
    expect(gltf.parser.json.asset.copyright).toMatch(/CC (Attribution 4\.0|BY 4\.0)/);
  });

  it("has a true body position for every part, inside the body", () => {
    for (const p of PARTS) {
      const l = ANATOMY_LAYOUT[p.id];
      expect(l, p.id).toBeTruthy();
      // The body is 2.1 units tall, centred on the origin.
      expect(Math.abs(l.position[1])).toBeLessThan(1.05);
      expect(Math.max(...l.size)).toBeGreaterThan(0.05);
    }
    // Anatomical order from top to bottom: heart and lungs above the legs. The heart sits
    // on the patient's left (positive x) of the lungs' centre line.
    expect(ANATOMY_LAYOUT.heart.position[1]).toBeGreaterThan(ANATOMY_LAYOUT.legs.position[1]);
    expect(ANATOMY_LAYOUT.lungs.position[1]).toBeGreaterThan(ANATOMY_LAYOUT.legs.position[1]);
    expect(ANATOMY_LAYOUT.heart.position[0]).toBeGreaterThan(ANATOMY_LAYOUT.lungs.position[0]);
  });

  it("ships only the parts HealthMax has readings for", () => {
    // Brain, liver, stomach and kidneys were removed.
    expect(PARTS.map((p) => p.id)).toEqual(["heart", "lungs", "legs"]);
    expect(PARTS.every((p) => p.metrics.length > 0)).toBe(true);
    expect(Object.keys(ANATOMY_LAYOUT).sort()).toEqual(["heart", "legs", "lungs"]);
    expect(existsSync(join(MODELS_DIR, "brain.glb"))).toBe(false);
    expect(existsSync(join(process.cwd(), "public", BODY_HERO_IMAGE.slice(1)))).toBe(true);
    for (const p of PARTS) {
      expect(existsSync(join(process.cwd(), "public", p.image.slice(1))), p.image).toBe(true);
    }
  });

  it("names each organ's parts", async () => {
    const names = async (f: string) => {
      const g = await parse(f);
      const out: string[] = [];
      g.scene.traverse((o) => (o as THREE.Mesh).isMesh && out.push(o.name));
      return out.join(" | ");
    };
    expect(await names("heart.glb")).toMatch(/Ventricles.*atrium.*Aorta.*Pulmonary_trunk/);
    expect(await names("lungs.glb")).toMatch(/Right_lung,_upper_lobe.*middle_lobe.*Left_lung,_lower_lobe.*Trachea_and_bronchi/);
    expect(await names("legs.glb")).toMatch(/Quadriceps.*Hamstrings.*Calf_muscles.*Bones/);
  });
});
