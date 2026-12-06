# Third-party material in this repository

HealthMax's own code has no licence file yet (the owner has not chosen one; see
[docs/publication-and-merge-review.md](docs/publication-and-merge-review.md)). The third-party material below keeps
its own licence.

| Material | Where | Source and licence | Changes |
|---|---|---|---|
| 3D anatomy models (`body`, `brain`, `heart`, `lungs`, `legs`) | `frontend/public/models/*.glb` | BodyParts3D 4.0 (c) The Database Center for Life Science, CC BY 4.0; HuBMAP CCF 3D Reference Object Library v1.2 (Browne et al., 2022), CC BY 4.0. The converted files are distributed under **CC BY-SA 4.0** | Selected, simplified, recoloured, positioned; full credits and reasons in [frontend/public/models/ATTRIBUTION.txt](frontend/public/models/ATTRIBUTION.txt) |
| Short activity recordings used by the demo | `ml/models/artifacts/har/*/demo_recordings.json` | UCI HAR dataset (Anguita et al., 2013), **CC BY 4.0** | Test-split windows selected for the demo; recorded in each artifact's metadata |
| Trained model files | `ml/models/artifacts/` | Trained by this project on UCI HAR (CC BY 4.0) and on synthetic signals ([docs/MODEL_CARD.md](docs/MODEL_CARD.md)) | - |
| UP-Fall and WISDM datasets | **Not in the repository** | Downloaded locally by `healthmax_ml.datasets.download`; UP-Fall has no explicit data licence and is never redistributed | - |
| Software dependencies | `backend/requirements*.lock`, `frontend/package-lock.json`, `ml/` lock files | Each package's own licence; CI publishes CycloneDX SBOMs of the images as build artifacts | - |

No endorsement by DBCLS, HuBMAP, NIH, the NLM or the UCI dataset authors is implied.
