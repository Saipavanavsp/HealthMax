set -e
cp -r /src /work && cd /work
pip install -q -e ".[dev]" -c requirements.lock 2>&1 | tail -n 2
python -c "import importlib.util as u; print('torch installed:', u.find_spec('torch') is not None)"
ruff check healthmax_ml tests && ruff format --check healthmax_ml tests
mypy healthmax_ml --exclude 'healthmax_ml/training/' | tail -n 1
pytest -p no:cacheprovider -rs 2>&1 | tail -n 4
python - <<'PY'
from pathlib import Path
from healthmax_ml.models.registry import ArtifactStore
s = ArtifactStore(Path("models/artifacts"))
for name in ("har", "fall"):
    meta = s.metadata(name)
    for f in meta["files"]:
        s.verified_path(name, f)
    print(name, meta["version"], "ok:", ", ".join(meta["files"]))
PY