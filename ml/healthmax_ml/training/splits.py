"""Subject-disjoint splits and dataset versioning (leakage guards are enforced, not assumed)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class LeakageError(AssertionError):
    pass


@dataclass(frozen=True, slots=True)
class SubjectSplit:
    train: tuple[int, ...]
    val: tuple[int, ...]
    test: tuple[int, ...]

    def masks(self, subjects: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return (np.isin(subjects, self.train), np.isin(subjects, self.val), np.isin(subjects, self.test))


def assert_disjoint(**groups: object) -> None:
    sets = {k: set(np.asarray(v).tolist()) for k, v in groups.items()}  # type: ignore[call-overload]
    names = list(sets)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            common = sets[a] & sets[b]
            if common:
                raise LeakageError(f"subjects {sorted(common)} appear in both {a} and {b}")


def subject_split(
    subjects: np.ndarray, n_val: int, n_test: int, seed: int, fixed_test: list[int] | None = None
) -> SubjectSplit:
    """Deterministic split of unique subject ids. ``fixed_test`` keeps an official test split (UCI HAR)."""
    uniq = sorted(set(np.asarray(subjects).tolist()))
    rng = np.random.default_rng(seed)
    test = sorted(fixed_test) if fixed_test is not None else sorted(rng.permutation(uniq)[:n_test].tolist())
    rest = [s for s in uniq if s not in set(test)]
    val = sorted(rng.permutation(rest)[:n_val].tolist())
    train = sorted(s for s in rest if s not in set(val))
    split = SubjectSplit(tuple(train), tuple(val), tuple(test))
    assert_disjoint(train=split.train, val=split.val, test=split.test)
    return split


def synthetic_dataset_version(
    generator: str, params: Mapping[str, object], X: np.ndarray, y: np.ndarray, groups: np.ndarray, kinds: list[str]
) -> str:
    """Content hash of a generated dataset (P7-16): generator, parameters and every generated value, so it changes
    whenever the generator code or its parameters change what is produced."""
    h = hashlib.sha256()
    h.update(f"{generator}\n{sorted(params.items())}\n".encode())
    for arr, dtype in ((X, "<f4"), (y, "<i8"), (groups, "<i8")):
        a = np.ascontiguousarray(arr, dtype=dtype)
        h.update(f"{a.shape}".encode())
        h.update(a.tobytes())
    h.update("\n".join(kinds).encode())
    return f"sha256:{h.hexdigest()[:16]}"


def dataset_version(manifest: Path) -> str:
    """Content hash of a dataset's checksum manifest: changes whenever any data file changes."""
    import json

    files = json.loads(manifest.read_text())["files"]
    h = hashlib.sha256("\n".join(f"{k}:{v}" for k, v in sorted(files.items())).encode()).hexdigest()
    return f"sha256:{h[:16]}"
