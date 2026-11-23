# Phase 8.1 anatomy model assets

All seven organ views and the full-body view use anatomical models adapted from two openly licensed sources.
No placeholder geometry is presented as an anatomical model: the original simple shapes remain only as a
fallback, and the page labels them whenever they are shown (missing file, failed load).

The converted files are in `frontend/public/models/`. They are produced by a committed, repeatable script,
`frontend/scripts/anatomy/build-models.mjs`, from the downloaded sources. The sources themselves are not in the
repository. The credit is shown in the app under every 3D view, and served as `/models/ATTRIBUTION.txt`.

## Sources

### 1. BodyParts3D 4.0 (Database Center for Life Science, Japan)

| | |
| --- | --- |
| What it is | Polygon meshes of anatomical structures segmented from a full-body MRI of one adult male. One coordinate system for the whole body |
| Download | https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html — `isa_BP3D_4.0_obj_99.zip` (136 MB, OBJ, 2,234 meshes, the 99 % reduced release) and the IS-A and PART-OF element maps (`isa_element_parts.txt`, `partof_element_parts.txt`) |
| Archive checksum (SHA-256) | `40665852C49F218326590E204DB91064A1ECFC3C6F8CBD7BBBCAAC62C7CD409E` |
| Creator | The Database Center for Life Science (DBCLS) |
| Licence | Creative Commons Attribution 4.0 International, stated on the licensor's licence page (last updated 2025-02-27): https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html, and in the README of the release downloaded (`LATEST/README_e.html`) |
| Required credit | "BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International" |
| Used for | brain, stomach, kidneys, lower-limb muscles and bones, the skin of the full body, the great vessels of the heart model, and the true position of every organ in the body |

Licence note: the headers inside the individual OBJ files still carry the earlier notice "CC Attribution-Share
Alike 2.1 Japan". The licensor's current page and the release README both say CC BY 4.0. To satisfy both readings
the converted model files are released under **CC BY-SA 4.0** (share-alike applies to the model files only, not to
the application code). Both sources' licences permit this.

### 2. HuBMAP CCF 3D Reference Object Library v1.2 (Human Reference Atlas)

| | |
| --- | --- |
| What it is | Reference organ models built from the Visible Human male and female datasets, for the NIH Human Reference Atlas |
| Download | https://github.com/hubmapconsortium/ccf-releases/tree/main/v1.2/models — `VH_M_Heart.glb`, `VH_M_Lung.glb`, `VH_M_Liver.glb` (male) |
| Checksums (SHA-256) | Heart `B1237E7E765178E9357FD2EA7CCF19D55D0BF9CA55E187886635FEBE28244C70`; Lung `E64351B72B0BC5289A4DC32BA2B402B9C974F9EC0B1972BF06B436864F917913`; Liver `E94F18646D1B8F72CC45B92BDD67BBB4EB71D5BF954888BC8B8F8B52B3940B6A` |
| Creators | Models by Kristen Browne (3D Printing and Biovisualization program, NIAID). Source data: Visible Human Project, U.S. National Library of Medicine. Funding: NIH Common Fund, NIDDK, NIAID |
| Licence | "All CCF 3D reference objects are released under Attribution 4.0 International (CC BY 4.0)", https://hubmapconsortium.github.io/ccf/pages/ccf-3d-reference-library.html (the GitHub repository itself has no licence file; the library page is the licensor's statement) |
| Citation requested | Browne K, Schlehlein H, Herr BW II, Quardokus EM, Bueckle A, Börner K (2022). HuBMAP CCF 3D Reference Object Library v1.2. |
| Used for | heart (atria, ventricles, septum), lungs (five lobes, trachea, bronchi), liver |

Not used: the HRA brain (from the Allen Human Reference Atlas). A HuBMAP presentation mentioned a licensing
exception for it, and BodyParts3D's brain has the needed gyri.

## Which source each organ uses, and why

| Model | Source | Structures | Why this source |
| --- | --- | --- | --- |
| `brain.glb` | BodyParts3D | Cerebral cortex (frontal, parietal, temporal and occipital gyri, insula), cerebellum, brainstem (midbrain, pons, medulla) | Real gyri and sulci; consistent with the body. Interior structures (ventricles, white matter, internal capsule, deep nuclei) left out |
| `heart.glb` | HRA heart + BodyParts3D vessels | Ventricles and septum, right atrium, left atrium (HRA); ascending aorta and arch, pulmonary trunk with right and left pulmonary arteries, superior vena cava (BodyParts3D) | BodyParts3D has no ventricular wall (only blood-pool casts and atrial walls); the HRA heart has none of the great vessels. Valves and papillary muscles are inside and left out |
| `lungs.glb` | HRA | Right lung (upper, middle, lower lobe), left lung (upper, lower lobe), trachea, main and lobar bronchi | BodyParts3D has no lung tissue, only airway and vessel trees |
| `liver.glb` | HRA | Liver surface (capsule, bare area, diaphragmatic surface), falciform and round ligaments | Smooth closed surface with lobes; internal vessels and ducts left out |
| `stomach.glb` | BodyParts3D | Stomach (fundus, body, antrum, pylorus, cardia) | Only source with a stomach |
| `kidneys.glb` | BodyParts3D | Right and left kidney with the hilum | The HRA kidneys were tried first: their own orientation turned the right kidney's hilum forwards in this body. BodyParts3D kidneys are in the body's coordinates, hilum facing the spine |
| `legs.glb` | BodyParts3D (IS-A tree) | Gluteal muscles; quadriceps (rectus femoris, vastus lateralis, medialis, intermedius); hamstrings (biceps femoris long and short heads, semitendinosus, semimembranosus); adductor magnus and longus, sartorius, gracilis; gastrocnemius (both heads) and soleus; tibialis anterior; femur, patella, tibia, fibula. Left and right | Only source with lower-limb muscles |
| `body.glb` | BodyParts3D skin + light versions of the seven organs | Skin of the whole body; each organ at its true position | One body, so organs sit where they belong |

## Changes made (all by the build script)

1. Select the named structures above (by BodyParts3D concept and element name, or HRA node name).
2. Convert axes to the scene's: y up, the body faces +z, the patient's left is +x (BodyParts3D: x left, y
   posterior, z up). This is a rotation; nothing is mirrored. Millimetres to metres.
3. Weld coincident vertices so surfaces are smooth across element seams.
4. Simplify with meshoptimizer (MIT; already installed as a dependency of `@types/three`): error-bounded, to a
   per-structure triangle budget. Normals recomputed.
5. Fit HRA organs (heart, lungs, liver), keeping proportions, into the box of the same organ in the BodyParts3D
   body. The lungs, which BodyParts3D only has as airways, are fitted inside the rib cage. Placement is
   approximate where two sources meet: the joins between the HRA heart and the BodyParts3D great vessels.
6. Recolour each structure group (PBR base colour, roughness; no textures).
7. Write GLB with `KHR_mesh_quantization` (16-bit positions, 8-bit normals, 16- or 32-bit indices). three.js
   reads this natively, so no Draco or meshopt decoder (and no WebAssembly, which the site's security policy
   would block) is needed. Each file carries its sources and licence in `asset.copyright`.
8. Write `components/body-explorer/anatomy-layout.ts`: every organ's true position and size in the scene.

Nothing is invented: every surface comes from the source meshes. The models are a generic adult body (both
sources are male), not anyone's anatomy, and the app says so under every 3D view.

## Files

| File | Triangles (selected source → shipped) | Meshes | Size | gzip | SHA-256 (first 16) |
| --- | --- | --- | --- | --- | --- |
| `brain.glb` | 182,490 → 95,996 | 3 | 1,156,104 B | 846,634 B | `48453422AA0B1590` |
| `heart.glb` | 135,230 → 63,650 | 6 | 768,984 B | 572,418 B | `AEC51DEB3666F6B2` |
| `lungs.glb` | 35,899 → 25,878 | 6 | 319,180 B | 229,471 B | `034AD3EA954D70BC` |
| `liver.glb` | 38,708 → 24,381 | 2 | 297,180 B | 218,069 B | `61FC2C7D766797D7` |
| `stomach.glb` | 1,810 → 1,810 | 1 | 23,228 B | 17,221 B | `03BC4D514256BEF5` |
| `kidneys.glb` | 5,292 → 5,292 | 2 | 65,972 B | 48,811 B | `2CB861FE4C3B3C59` |
| `legs.glb` | 152,760 → 77,506 | 7 | 937,852 B | 639,587 B | `36B446BA0C6F022B` |
| `body.glb` | 203,382 (skin) → 75,885 incl. organs | 28 | 940,608 B | 693,411 B | `902185FA6C900CBA` |
| **Total** | | | **4,509,108 B** | | |

Only `body.glb` is downloaded when the body explorer opens; a detailed organ is downloaded when it is chosen.
The dashboard downloads the organ shown on its stage.

Optimisation considered and not done: meshopt compression would make the files roughly 3–4 times smaller, but its
decoder is WebAssembly, and the production Content-Security-Policy (`script-src 'self' 'unsafe-inline'`) would
need `'wasm-unsafe-eval'`. That is a security decision for the project, not part of a model upgrade.

## Rebuilding

```bash
# 1. Download (see the URLs above) into a folder outside the repository, e.g. ~/anatomy-src:
#    BodyParts3D: isa_BP3D_4.0_obj_99.zip (unzip), isa_element_parts.txt, partof_element_parts.txt
#    HRA v1.2:    VH_M_Heart.glb, VH_M_Lung.glb, VH_M_Liver.glb
# 2. Build:
cd frontend
node scripts/anatomy/build-models.mjs \
  --bp3d ~/anatomy-src/isa_BP3D_4.0_obj_99 \
  --bp3d-partof ~/anatomy-src/partof_element_parts.txt \
  --bp3d-isa ~/anatomy-src/isa_element_parts.txt \
  --hra ~/anatomy-src --out public/models
```

The build takes about 3 seconds and also rewrites `anatomy-layout.ts`. `tests/unit/anatomy-models.test.ts` checks
every file: it parses with three.js, has geometry within budget, needs no decoder, and carries its credit.

## Assets still requiring licensing or manual acquisition

None for the seven organ views and the full body. To use different models (for example sculpted, textured ones
from Sketchfab or a commercial library), check each model's licence for redistribution inside a repository and
add its credit here. Sketchfab downloads need a signed-in account and could not be fetched in this work.
