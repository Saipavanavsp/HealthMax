#!/usr/bin/env node
/**
 * Builds the anatomy models in frontend/public/models/ from two openly licensed sources:
 *
 *   BodyParts3D 4.0 (DBCLS), CC BY 4.0      https://dbarchive.biosciencedbc.jp/en/bodyparts3d/
 *   HuBMAP HRA CCF 3D Reference Object Library v1.2 (NIAID / NLM Visible Human), CC BY 4.0
 *                                            https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html
 *
 * The source files are NOT in the repository. Download them first (see docs/phase8-1-model-assets.md), then:
 *
 *   node scripts/anatomy/build-models.mjs \
 *     --bp3d <dir with isa_BP3D_4.0_obj_99/*.obj> --bp3d-partof <partof_element_parts.txt> \
 *     --bp3d-isa <isa_element_parts.txt> --hra <dir with VH_M_*.glb> --out public/models
 *
 * What it does, per organ: selects named structures, welds vertices, simplifies with meshoptimizer (error-bounded,
 * to a triangle budget), recomputes smooth normals, converts to the scene's axes (y up, the body faces +z, the
 * patient's left is +x), and writes a compact GLB (KHR_mesh_quantization: 16-bit positions, 8-bit normals) with
 * one node and one PBR material per structure group. It also writes body.glb (skin plus a light version of every
 * organ, each in its true position) and components/body-explorer/anatomy-layout.ts.
 *
 * Nothing is invented: every surface comes from the source meshes. The only geometric changes are welding,
 * simplification, recentring, uniform scaling and (for organs from the HRA set) fitting into the BodyParts3D
 * body so that all organs share one body. Pure Node; uses meshoptimizer (MIT), already installed via @types/three.
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(here, "..", "..", "package.json"));
const { MeshoptSimplifier } = await import(pathToFileURL(require.resolve("meshoptimizer")).href);
await MeshoptSimplifier.ready;

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, all) => (a.startsWith("--") ? [...acc, [a.slice(2), all[i + 1]]] : acc), []),
);
for (const k of ["bp3d", "bp3d-partof", "bp3d-isa", "hra", "out"]) if (!args[k]) throw new Error(`missing --${k}`);
const OUT = resolve(args.out);
const LAYOUT_TS = resolve(here, "..", "..", "components", "body-explorer", "anatomy-layout.ts");

// ---------------------------------------------------------------------------------------------------------------
// Sources
// ---------------------------------------------------------------------------------------------------------------

function readElementMap(file) {
  const map = new Map();
  for (const line of readFileSync(file, "utf8").split(/\r?\n/).slice(1)) {
    const [, name, fj] = line.split("\t");
    if (fj) (map.get(name) ?? map.set(name, []).get(name)).push(fj);
  }
  return map;
}
const partof = readElementMap(args["bp3d-partof"]);
const isa = readElementMap(args["bp3d-isa"]);

/** One BodyParts3D element: positions in mm, BP3D axes (x = patient's left, y = posterior, z = up). */
function readObj(fj) {
  const text = readFileSync(join(args.bp3d, `${fj}.obj`), "utf8");
  const name = /English name : (.*)/.exec(text)?.[1]?.trim() ?? fj;
  const pos = [];
  const idx = [];
  for (const l of text.split("\n")) {
    if (l.startsWith("v ")) {
      const [x, y, z] = l.trim().split(/\s+/).slice(1, 4).map(Number);
      pos.push(x / 1000, z / 1000, -y / 1000); // to metres, y up, anterior +z
    } else if (l.startsWith("f ")) {
      const f = l.trim().split(/\s+/).slice(1).map((t) => Number(t.split("/")[0]) - 1);
      for (let i = 1; i + 1 < f.length; i++) idx.push(f[0], f[i], f[i + 1]);
    }
  }
  return { name, pos: new Float32Array(pos), idx: new Uint32Array(idx) };
}

/** Elements of a BodyParts3D concept, optionally filtered by element name. */
function bp3d(concepts, { tree = "partof", keep, drop, side } = {}) {
  const map = tree === "isa" ? isa : partof;
  const parts = [];
  for (const c of concepts) {
    const ids = map.get(c);
    if (!ids) throw new Error(`BodyParts3D concept not found: ${c}`);
    for (const fj of ids) {
      const m = readObj(fj);
      if (keep && !keep.test(m.name)) continue;
      if (drop && drop.test(m.name)) continue;
      if (side) {
        let sx = 0;
        for (let i = 0; i < m.pos.length; i += 3) sx += m.pos[i];
        // BP3D +x is the patient's left; keep the requested side only.
        if ((sx > 0 ? "left" : "right") !== side) continue;
      }
      parts.push(m);
    }
  }
  if (!parts.length) throw new Error(`no BodyParts3D elements for ${concepts.join(", ")}`);
  return parts;
}

/** Minimal GLB reader: meshes under nodes whose name matches, with world transforms applied. */
const glbCache = new Map();
function readGlb(file) {
  if (glbCache.has(file)) return glbCache.get(file);
  const buf = readFileSync(join(args.hra, file));
  if (buf.readUInt32LE(0) !== 0x46546c67) throw new Error(`${file} is not a GLB`);
  const jsonLen = buf.readUInt32LE(12);
  const gltf = JSON.parse(buf.subarray(20, 20 + jsonLen).toString("utf8"));
  const binStart = 20 + jsonLen + 8;
  const bin = buf.subarray(binStart, binStart + buf.readUInt32LE(20 + jsonLen));
  const out = { gltf, bin };
  glbCache.set(file, out);
  return out;
}
function accessorData(gltf, bin, i) {
  const a = gltf.accessors[i];
  const v = gltf.bufferViews[a.bufferView];
  const comps = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[a.type];
  const T = { 5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array, 5121: Uint8Array }[a.componentType];
  const stride = v.byteStride ?? comps * T.BYTES_PER_ELEMENT;
  const base = (v.byteOffset ?? 0) + (a.byteOffset ?? 0);
  const out = new (a.componentType === 5126 ? Float32Array : Uint32Array)(a.count * comps);
  const dv = new DataView(bin.buffer, bin.byteOffset);
  const get = { 5126: (o) => dv.getFloat32(o, true), 5125: (o) => dv.getUint32(o, true), 5123: (o) => dv.getUint16(o, true), 5121: (o) => dv.getUint8(o) }[a.componentType];
  for (let k = 0; k < a.count; k++) for (let c = 0; c < comps; c++) out[k * comps + c] = get(base + k * stride + c * T.BYTES_PER_ELEMENT);
  return out;
}
function mat4Mul(a, b) {
  const r = new Array(16).fill(0);
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) for (let k = 0; k < 4; k++) r[j * 4 + i] += a[k * 4 + i] * b[j * 4 + k];
  return r;
}
function nodeMatrix(n) {
  if (n.matrix) return n.matrix;
  const [x, y, z, w] = n.rotation ?? [0, 0, 0, 1];
  const [sx, sy, sz] = n.scale ?? [1, 1, 1];
  const [tx, ty, tz] = n.translation ?? [0, 0, 0];
  return [
    (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
    2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
    2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
    tx, ty, tz, 1,
  ];
}
/** All meshes in the subtrees of nodes whose name matches `under`, excluding node names matching `drop`. */
function hra(file, under, { drop } = {}) {
  const { gltf, bin } = readGlb(file);
  const parts = [];
  const visit = (ni, m, inside) => {
    const n = gltf.nodes[ni];
    const world = mat4Mul(m, nodeMatrix(n));
    if (drop && n.name && drop.test(n.name)) return;
    const hit = inside || (n.name && under.test(n.name));
    if (hit && n.mesh !== undefined) {
      for (const p of gltf.meshes[n.mesh].primitives) {
        if ((p.mode ?? 4) !== 4) continue;
        const src = accessorData(gltf, bin, p.attributes.POSITION);
        const pos = new Float32Array(src.length);
        for (let i = 0; i < src.length; i += 3) {
          const [x, y, z] = [src[i], src[i + 1], src[i + 2]];
          pos[i] = world[0] * x + world[4] * y + world[8] * z + world[12];
          pos[i + 1] = world[1] * x + world[5] * y + world[9] * z + world[13];
          pos[i + 2] = world[2] * x + world[6] * y + world[10] * z + world[14];
        }
        const idx = p.indices !== undefined ? accessorData(gltf, bin, p.indices) : Uint32Array.from({ length: pos.length / 3 }, (_, i) => i);
        parts.push({ name: n.name, pos, idx: Uint32Array.from(idx) });
      }
    }
    for (const c of n.children ?? []) visit(c, world, hit);
  };
  const scene = gltf.scenes[gltf.scene ?? 0];
  for (const r of scene.nodes) visit(r, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], false);
  if (!parts.length) throw new Error(`no HRA meshes under ${under} in ${file}`);
  return parts;
}

// ---------------------------------------------------------------------------------------------------------------
// Geometry
// ---------------------------------------------------------------------------------------------------------------

function merge(parts) {
  const n = parts.reduce((a, p) => a + p.pos.length, 0);
  const pos = new Float32Array(n);
  const idx = new Uint32Array(parts.reduce((a, p) => a + p.idx.length, 0));
  let vo = 0, io = 0;
  for (const p of parts) {
    pos.set(p.pos, vo);
    for (let i = 0; i < p.idx.length; i++) idx[io + i] = p.idx[i] + vo / 3;
    vo += p.pos.length;
    io += p.idx.length;
  }
  return { pos, idx };
}

function bounds(pos) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) for (let k = 0; k < 3; k++) {
    min[k] = Math.min(min[k], pos[i + k]);
    max[k] = Math.max(max[k], pos[i + k]);
  }
  return { min, max, centre: min.map((v, k) => (v + max[k]) / 2), size: min.map((v, k) => max[k] - v) };
}

/** Merge coincident vertices (shared seams) so normals are smooth across element boundaries. */
function weld({ pos, idx }) {
  const b = bounds(pos);
  const eps = Math.max(...b.size) * 1e-6 || 1e-9;
  const key = new Map();
  const remap = new Uint32Array(pos.length / 3);
  const out = [];
  for (let i = 0; i < pos.length / 3; i++) {
    const k = `${Math.round(pos[i * 3] / eps)},${Math.round(pos[i * 3 + 1] / eps)},${Math.round(pos[i * 3 + 2] / eps)}`;
    let j = key.get(k);
    if (j === undefined) {
      j = out.length / 3;
      key.set(k, j);
      out.push(pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]);
    }
    remap[i] = j;
  }
  const ni = [];
  for (let t = 0; t < idx.length; t += 3) {
    const a = remap[idx[t]], b2 = remap[idx[t + 1]], c = remap[idx[t + 2]];
    if (a !== b2 && b2 !== c && a !== c) ni.push(a, b2, c);
  }
  return { pos: new Float32Array(out), idx: new Uint32Array(ni) };
}

function simplify(mesh, targetTris) {
  if (mesh.idx.length / 3 <= targetTris) return mesh;
  const [idx] = MeshoptSimplifier.simplify(mesh.idx, mesh.pos, 3, targetTris * 3, 0.02, []);
  // Drop vertices no longer referenced.
  const used = new Int32Array(mesh.pos.length / 3).fill(-1);
  const pos = [];
  const out = new Uint32Array(idx.length);
  for (let i = 0; i < idx.length; i++) {
    let j = used[idx[i]];
    if (j < 0) {
      j = used[idx[i]] = pos.length / 3;
      pos.push(mesh.pos[idx[i] * 3], mesh.pos[idx[i] * 3 + 1], mesh.pos[idx[i] * 3 + 2]);
    }
    out[i] = j;
  }
  return { pos: new Float32Array(pos), idx: out };
}

function normals({ pos, idx }) {
  const n = new Float32Array(pos.length);
  for (let t = 0; t < idx.length; t += 3) {
    const [a, b, c] = [idx[t] * 3, idx[t + 1] * 3, idx[t + 2] * 3];
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; // area-weighted
    for (const v of [a, b, c]) { n[v] += nx; n[v + 1] += ny; n[v + 2] += nz; }
  }
  for (let i = 0; i < n.length; i += 3) {
    const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1;
    n[i] /= l; n[i + 1] /= l; n[i + 2] /= l;
  }
  return n;
}

/** Apply a similarity transform: p' = (p - from) * s + to. */
function place(mesh, from, s, to) {
  const pos = new Float32Array(mesh.pos.length);
  for (let i = 0; i < pos.length; i += 3) for (let k = 0; k < 3; k++) pos[i + k] = (mesh.pos[i + k] - from[k]) * s + to[k];
  return { ...mesh, pos };
}

// ---------------------------------------------------------------------------------------------------------------
// GLB writer (KHR_mesh_quantization)
// ---------------------------------------------------------------------------------------------------------------

function writeGlb(file, groups, { title, credit, sources }) {
  const chunks = [];
  let offset = 0;
  const views = [], accessors = [], meshes = [], nodes = [], materials = [];
  const push = (bytes, target) => {
    const pad = (4 - (offset % 4)) % 4;
    if (pad) { chunks.push(Buffer.alloc(pad)); offset += pad; }
    views.push({ buffer: 0, byteOffset: offset, byteLength: bytes.byteLength, ...(target ? { target } : {}) });
    chunks.push(Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength));
    offset += bytes.byteLength;
    return views.length - 1;
  };
  for (const g of groups) {
    const { pos, idx } = g.mesh;
    const nrm = normals(g.mesh);
    const b = bounds(pos);
    const half = Math.max(...b.size) / 2 || 1;
    const vcount = pos.length / 3;
    const qp = new Int16Array(vcount * 4); // stride 8 bytes (4-byte aligned)
    const qn = new Int8Array(vcount * 4); // stride 4 bytes
    const qmin = [32767, 32767, 32767], qmax = [-32767, -32767, -32767];
    for (let i = 0; i < vcount; i++) {
      for (let k = 0; k < 3; k++) {
        const q = Math.max(-32767, Math.min(32767, Math.round(((pos[i * 3 + k] - b.centre[k]) / half) * 32767)));
        qp[i * 4 + k] = q;
        qmin[k] = Math.min(qmin[k], q);
        qmax[k] = Math.max(qmax[k], q);
        qn[i * 4 + k] = Math.round(nrm[i * 3 + k] * 127);
      }
    }
    const pv = push(new Uint8Array(qp.buffer), 34962);
    views[pv].byteStride = 8;
    const nv = push(new Uint8Array(qn.buffer), 34962);
    views[nv].byteStride = 4;
    const big = vcount > 65535;
    const iv = push(big ? Uint32Array.from(idx) : Uint16Array.from(idx), 34963);
    accessors.push({ bufferView: pv, componentType: 5122, normalized: true, count: vcount, type: "VEC3", min: qmin, max: qmax });
    accessors.push({ bufferView: nv, componentType: 5120, normalized: true, count: vcount, type: "VEC3" });
    accessors.push({ bufferView: iv, componentType: big ? 5125 : 5123, count: idx.length, type: "SCALAR" });
    const a = accessors.length;
    materials.push({
      name: g.name,
      pbrMetallicRoughness: { baseColorFactor: [...hex(g.color), 1], metallicFactor: 0, roughnessFactor: g.roughness ?? 0.55 },
    });
    meshes.push({ name: g.name, primitives: [{ attributes: { POSITION: a - 3, NORMAL: a - 2 }, indices: a - 1, material: materials.length - 1 }] });
    nodes.push({
      name: g.name,
      mesh: meshes.length - 1,
      translation: b.centre.map((v) => +v.toFixed(6)),
      scale: [half, half, half].map((v) => +(v / 32767 * 32767).toFixed(6)),
      ...(g.extras ? { extras: g.extras } : {}),
    });
  }
  const root = { name: title, children: nodes.map((_, i) => i) };
  nodes.push(root);
  const bin = Buffer.concat(chunks);
  const gltf = {
    asset: {
      version: "2.0",
      generator: "HealthMax scripts/anatomy/build-models.mjs",
      // Sources, then the licence of this converted file (see docs/phase8-1-model-assets.md for why share-alike).
      copyright: `${credit}. Adapted (simplified, recoloured, repositioned) for HealthMax; this file: CC BY-SA 4.0.`,
    },
    extensionsUsed: ["KHR_mesh_quantization"],
    extensionsRequired: ["KHR_mesh_quantization"],
    scene: 0,
    scenes: [{ nodes: [nodes.length - 1] }],
    nodes,
    meshes,
    materials,
    accessors,
    bufferViews: views,
    buffers: [{ byteLength: bin.length }],
    extras: { title, sources },
  };
  let json = Buffer.from(JSON.stringify(gltf), "utf8");
  json = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 0x20)]);
  const binPadded = Buffer.concat([bin, Buffer.alloc((4 - (bin.length % 4)) % 4)]);
  const header = Buffer.alloc(12);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(12 + 8 + json.length + 8 + binPadded.length, 8);
  const jh = Buffer.alloc(8); jh.writeUInt32LE(json.length, 0); jh.writeUInt32LE(0x4e4f534a, 4);
  const bh = Buffer.alloc(8); bh.writeUInt32LE(binPadded.length, 0); bh.writeUInt32LE(0x004e4942, 4);
  writeFileSync(file, Buffer.concat([header, jh, json, bh, binPadded]));
  return { bytes: 12 + 8 + json.length + 8 + binPadded.length, tris: groups.reduce((a, g) => a + g.mesh.idx.length / 3, 0) };
}

function hex(h) {
  const n = parseInt(h.slice(1), 16);
  // sRGB hex -> linear (glTF baseColorFactor is linear).
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => +Math.pow(c / 255, 2.2).toFixed(4));
}

// ---------------------------------------------------------------------------------------------------------------
// Organs
// ---------------------------------------------------------------------------------------------------------------

const BP3D = "BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution 4.0 International";
const HRA = "HuBMAP CCF 3D Reference Object Library v1.2 (Kristen Browne, NIAID; Visible Human Project, NLM), CC BY 4.0";

/** BodyParts3D reference box of each organ: true position in the body, used to place every organ in body.glb. */
function reference(concepts, opts) {
  return bounds(merge(bp3d(concepts, opts)).pos);
}

/** A box with the given centre and size. */
const box = (centre, size) => ({ centre, size, min: centre.map((c, k) => c - size[k] / 2), max: centre.map((c, k) => c + size[k] / 2) });

const BRAIN_SURFACE = /gyrus|lobule|occipital lobe|insula/i;
const BRAIN_HIDDEN = /white matter|ventricle|capsule|hypothalamus|hippocampus|colliculus|pineal|habenula|tuber|aqueduct|parahippocampal|fusiform|cingulate/i;

const ORGANS = [
  {
    id: "brain",
    title: "Human brain",
    credit: BP3D,
    sources: ["BodyParts3D 4.0: brain (FMA50801), cerebellum, brainstem"],
    ref: () => reference(["brain"], { keep: /gyrus|lobule|occipital lobe|insula|cerebellum|pons|midbrain|medulla/i }),
    groups: () => [
      { name: "Cerebral cortex", color: "#d9a39e", roughness: 0.62, parts: bp3d(["brain"], { keep: BRAIN_SURFACE, drop: BRAIN_HIDDEN }), budget: 70000, lod: 9000 },
      { name: "Cerebellum", color: "#cf918b", roughness: 0.6, parts: bp3d(["brain"], { keep: /^Cerebellum$/ }), budget: 18000, lod: 2000 },
      { name: "Brainstem", color: "#c9a596", roughness: 0.6, parts: bp3d(["brain"], { keep: /^(Pons|Midbrain|Medulla oblongata)$/ }), budget: 8000, lod: 800 },
    ],
  },
  {
    id: "heart",
    title: "Human heart",
    credit: `${HRA}; ${BP3D}`,
    sources: [
      "HRA v1.2 VH_M_Heart.glb: atria, ventricles, interventricular septum",
      "BodyParts3D 4.0: ascending aorta, arch of aorta, pulmonary trunk, right and left pulmonary artery (main trunks), superior vena cava",
    ],
    ref: () => reference(["heart"], { keep: /^(Wall of (right|left) atrium|Cavity of (right|left) ventricle)$/ }),
    hra: true,
    groups: () => [
      { name: "Ventricles", color: "#a8323a", roughness: 0.5, parts: hra("VH_M_Heart.glb", /^VH_M_heart_(right|left)_ventricle$|^VH_M_interventricular_septum$/), budget: 26000, lod: 3000 },
      { name: "Right atrium", color: "#8f3b5a", roughness: 0.52, parts: hra("VH_M_Heart.glb", /^VH_M_right_cardiac_atrium$/), budget: 18000, lod: 2000 },
      { name: "Left atrium", color: "#b0443f", roughness: 0.52, parts: hra("VH_M_Heart.glb", /^VH_M_left_cardiac_atrium$/), budget: 14000, lod: 1500 },
      // Great vessels are not in the HRA heart; they come from BodyParts3D, already in body coordinates.
      { name: "Aorta", color: "#c23b36", roughness: 0.45, parts: bp3d(["ascending aorta", "arch of aorta"]), budget: 4000, lod: 500, bp3d: true },
      {
        name: "Pulmonary trunk and arteries",
        color: "#5b6fae",
        roughness: 0.45,
        parts: [...bp3d(["pulmonary trunk"]), ...bp3d(["right pulmonary artery"], { keep: /^Right pulmonary artery$/i }), ...bp3d(["left pulmonary artery"], { keep: /^Left pulmonary artery$/i })],
        budget: 4000,
        lod: 500,
        bp3d: true,
      },
      { name: "Superior vena cava", color: "#4f64a0", roughness: 0.45, parts: bp3d(["superior vena cava"]), budget: 1500, lod: 200, bp3d: true },
    ],
  },
  {
    id: "lungs",
    title: "Human lungs",
    credit: HRA,
    sources: ["HRA v1.2 VH_M_Lung.glb: five lobes, trachea, main and lobar bronchi"],
    // BodyParts3D has no lung tissue, only airways and vessels, so the lungs are fitted inside the rib cage:
    // its centre and inner width and depth (about 86 % of the outer box), with the height of the airway tree.
    ref: () => {
      const rib = reference(["rib cage"]);
      const air = reference(["right lung", "left lung", "trachea"]);
      return box([rib.centre[0], air.centre[1], rib.centre[2]], [rib.size[0] * 0.86, air.size[1], rib.size[2] * 0.86]);
    },
    fit: "contain",
    hra: true,
    groups: () => {
      // Lobe surfaces only: airways inside the lobe ("…_bronchus") and the hilum are left out.
      const lobe = (re) => hra("VH_M_Lung.glb", re, { drop: /hilum|bronchus$/i });
      return [
        { name: "Right lung, upper lobe", color: "#d99aa0", roughness: 0.7, parts: lobe(/^VH_M_lungs_R_upper_lobe$/), budget: 12000, lod: 1200 },
        { name: "Right lung, middle lobe", color: "#cf8d94", roughness: 0.7, parts: lobe(/^VH_M_lungs_R_middle_lobe$/), budget: 7000, lod: 700 },
        { name: "Right lung, lower lobe", color: "#d4949a", roughness: 0.7, parts: lobe(/^VH_M_lungs_R_lower_lobe$/), budget: 12000, lod: 1200 },
        { name: "Left lung, upper lobe", color: "#d99aa0", roughness: 0.7, parts: lobe(/^VH_M_lungs_L_upper_lobe$/), budget: 12000, lod: 1200 },
        { name: "Left lung, lower lobe", color: "#d4949a", roughness: 0.7, parts: lobe(/^VH_M_lungs_L_lower_lobe$/), budget: 12000, lod: 1200 },
        {
          name: "Trachea and bronchi",
          color: "#e6d8c8",
          roughness: 0.55,
          parts: [...hra("VH_M_Lung.glb", /^VH_M_trachea$/), ...hra("VH_M_Lung.glb", /^VH_M_(left|right)_main_bronchus$|^VH_M_lobar_bronchus_[LR]$/)],
          budget: 12000,
          lod: 1200,
        },
      ];
    },
  },
  // The liver, stomach and kidneys were removed: HealthMax has no readings for them (no measurement type exists).
  {
    id: "legs",
    title: "Lower-limb muscles and bones",
    credit: BP3D,
    sources: ["BodyParts3D 4.0 (IS-A tree): thigh, leg and gluteal muscles; femur, patella, tibia, fibula"],
    ref: () => reference(["femur", "tibia", "fibula", "gluteus maximus", "soleus"], { tree: "isa" }),
    groups: () => {
      const m = (names) => bp3d(names, { tree: "isa" });
      return [
        { name: "Gluteal muscles", color: "#a9443f", roughness: 0.55, parts: m(["gluteus maximus", "gluteus medius"]), budget: 9000, lod: 900 },
        { name: "Quadriceps", color: "#b84b45", roughness: 0.55, parts: m(["rectus femoris", "vastus lateralis", "vastus medialis", "vastus intermedius"]), budget: 16000, lod: 1600 },
        { name: "Hamstrings", color: "#a8423e", roughness: 0.55, parts: m(["long head of biceps femoris", "short head of biceps femoris", "semitendinosus", "semimembranosus"]), budget: 12000, lod: 1200 },
        { name: "Adductors, sartorius and gracilis", color: "#b0504a", roughness: 0.55, parts: m(["adductor magnus", "adductor longus", "sartorius", "gracilis"]), budget: 12000, lod: 1200 },
        { name: "Calf muscles", color: "#a6413d", roughness: 0.55, parts: m(["medial head of gastrocnemius", "lateral head of gastrocnemius", "soleus"]), budget: 12000, lod: 1200 },
        { name: "Shin muscles", color: "#b24a44", roughness: 0.55, parts: m(["tibialis anterior"]), budget: 4000, lod: 400 },
        { name: "Bones", color: "#e8dccb", roughness: 0.5, parts: m(["femur", "patella", "tibia", "fibula"]), budget: 14000, lod: 1400 },
      ];
    },
  },
];

// ---------------------------------------------------------------------------------------------------------------
// Build
// ---------------------------------------------------------------------------------------------------------------

mkdirSync(OUT, { recursive: true });
const skin = weld(merge(bp3d(["skin"])));
const body = bounds(skin.pos);
const bodyHeight = body.size[1];
const report = [];
const bodyGroups = [{ name: "Skin", color: "#cfdde7", roughness: 0.3, mesh: simplify(skin, 36000) }];
const layout = {};

for (const organ of ORGANS) {
  const t0 = Date.now();
  const ref = organ.ref();
  const groups = organ.groups();
  // Organs from the HRA set are fitted, keeping proportions, into the BodyParts3D box of the same organ: largest
  // side matched, or ("contain") the whole model inside the box. Groups taken from BodyParts3D (`bp3d: true`) are
  // already in body coordinates and stay where they are.
  if (organ.hra) {
    const fromHra = groups.filter((g) => !g.bp3d);
    const b = bounds(merge(fromHra.flatMap((g) => g.parts)).pos);
    const s = organ.fit === "contain" ? Math.min(...ref.size.map((v, k) => v / b.size[k])) : Math.max(...ref.size) / Math.max(...b.size);
    for (const g of fromHra) g.parts = g.parts.map((p) => place(p, b.centre, s, ref.centre));
  }
  const built = groups.map((g) => ({ ...g, mesh: weld(merge(g.parts)) }));
  const srcTris = built.reduce((a, g) => a + g.mesh.idx.length / 3, 0);
  // Detailed organ file: centred on the organ.
  const organCentre = bounds(merge(built.map((g) => g.mesh)).pos).centre;
  const detailed = built.map((g) => ({ ...g, mesh: place(simplify(g.mesh, g.budget), organCentre, 1, [0, 0, 0]) }));
  const res = writeGlb(join(OUT, `${organ.id}.glb`), detailed, { title: organ.title, credit: organ.credit, sources: organ.sources });
  // Light version for body.glb, in its true place in the body.
  for (const g of built) bodyGroups.push({ name: `${organ.id}: ${g.name}`, color: g.color, roughness: g.roughness, mesh: simplify(g.mesh, g.lod), extras: { organ: organ.id } });
  const ob = bounds(merge(built.map((g) => g.mesh)).pos);
  layout[organ.id] = { centre: ob.centre.map((v, k) => v - body.centre[k]), size: ob.size };
  report.push({ organ: organ.id, sourceTris: Math.round(srcTris), tris: Math.round(res.tris), kB: +(res.bytes / 1024).toFixed(0), seconds: (Date.now() - t0) / 1000 });
}

// body.glb: centred on the body.
const bodyRes = writeGlb(
  join(OUT, "body.glb"),
  bodyGroups.map((g) => ({ ...g, mesh: place(g.mesh, body.centre, 1, [0, 0, 0]) })),
  { title: "Human body: skin and organs", credit: `${BP3D}; ${HRA}`, sources: ["BodyParts3D 4.0 skin (FMA7163)", "light versions of the seven organ models"] },
);
report.push({ organ: "body", sourceTris: Math.round(skin.idx.length / 3), tris: Math.round(bodyRes.tris), kB: +(bodyRes.bytes / 1024).toFixed(0) });

// anatomy-layout.ts: true positions in scene units (body scaled to SCENE_HEIGHT, centred on the origin).
const SCENE_HEIGHT = 2.1;
const k = SCENE_HEIGHT / bodyHeight;
const r3 = (v) => v.map((x) => +(x * k).toFixed(4));
const ts = `// Generated by scripts/anatomy/build-models.mjs. Do not edit by hand.
// True organ positions from BodyParts3D, in scene units: the body is ${SCENE_HEIGHT} units tall and centred on the origin,
// y is up, the body faces +z and the patient's left is +x.

/** Scale that turns body.glb (metres) into scene units. */
export const BODY_SCALE = ${+k.toFixed(6)};

export const ANATOMY_LAYOUT = {
${Object.entries(layout).map(([id, l]) => `  ${id}: { position: [${r3(l.centre).join(", ")}] as [number, number, number], size: [${r3(l.size).join(", ")}] as [number, number, number] },`).join("\n")}
} as const;
`;
writeFileSync(LAYOUT_TS, ts);
console.table(report);
console.log(`layout written to ${LAYOUT_TS}`);
