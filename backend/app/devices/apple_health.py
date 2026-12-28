"""Streaming reader for an Apple Health export (``export.zip`` or ``export.xml``).

Safety rules (the file comes from a user's phone, so treat it as hostile):

* **Zip**: every entry name is checked (no absolute paths, no ``..``, no drive letters, no NUL); encrypted entries
  are refused; each entry's declared uncompressed size and compression ratio are checked against the settings before
  anything is read; the bytes actually decompressed are counted while reading, so a lying header cannot get past the
  limit. Nothing is ever extracted to disk.
* **XML**: parsed with the standard expat parser directly (no DOM, constant memory). Entity declarations and external
  entities are refused outright, so "billion laughs" and external-entity (XXE) files fail. Apple's own export has an
  inline DTD with only element and attribute declarations, which is allowed.

Only the record types in :data:`TYPES` are read, and only into metrics the app already supports. Sleep is skipped:
Apple stores it as overlapping stages from several apps, and adding those up could count the same night twice.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO
from xml.parsers import expat

from app.monitoring.catalog import MetricType

READ_CHUNK = 1 << 16
MAX_ZIP_ENTRIES = 100_000
SMALL_ENTRY = 1 << 20  # entries under 1 MB may compress very well (e.g. empty CSVs); ratio is checked above it


class UnsafeFileError(ValueError):
    """The file is refused as a whole (unsafe zip, XML entities, too large, not an Apple Health export)."""


@dataclass(frozen=True, slots=True)
class AppleType:
    metric: MetricType
    units: dict[str, Callable[[float], float]]  # Apple unit -> converter into the catalog's canonical unit


def _same(v: float) -> float:
    return v


def _percent(v: float) -> float:
    return v * 100.0 if v <= 1.0 else v  # Apple stores SpO2 as a fraction (0.97)


def _f_to_c(v: float) -> float:
    return (v - 32.0) * 5.0 / 9.0


def _lb(v: float) -> float:
    return v * 0.45359237


def _mmol(v: float) -> float:
    return v * 18.016  # same factor as the metric catalog


_PER_MIN: dict[str, Callable[[float], float]] = {"count/min": _same}
TYPES: dict[str, AppleType] = {
    "HKQuantityTypeIdentifierHeartRate": AppleType(MetricType.HEART_RATE, _PER_MIN),
    "HKQuantityTypeIdentifierOxygenSaturation": AppleType(MetricType.SPO2, {"%": _percent}),
    "HKQuantityTypeIdentifierBloodPressureSystolic": AppleType(MetricType.SYSTOLIC_BP, {"mmHg": _same}),
    "HKQuantityTypeIdentifierBloodPressureDiastolic": AppleType(MetricType.DIASTOLIC_BP, {"mmHg": _same}),
    "HKQuantityTypeIdentifierRespiratoryRate": AppleType(MetricType.RESPIRATORY_RATE, _PER_MIN),
    "HKQuantityTypeIdentifierBodyTemperature": AppleType(MetricType.BODY_TEMPERATURE, {"degC": _same, "degF": _f_to_c}),
    "HKQuantityTypeIdentifierBloodGlucose": AppleType(MetricType.BLOOD_GLUCOSE, {"mg/dL": _same, "mmol/L": _mmol}),
    "HKQuantityTypeIdentifierBodyMass": AppleType(MetricType.WEIGHT, {"kg": _same, "lb": _lb}),
    "HKQuantityTypeIdentifierStepCount": AppleType(MetricType.STEPS, {"count": _same}),
    "HKQuantityTypeIdentifierAppleExerciseTime": AppleType(MetricType.ACTIVE_MINUTES, {"min": _same}),
}
# Apple writes glucose in mmol/L as "mmol<180.15588000005408>/L" (the molar mass is part of the unit string).
_MMOL = re.compile(r"^mmol<[\d.]+>/L$")


@dataclass(slots=True)
class RawRecord:
    type: str
    unit: str
    value: str
    start: str
    source_name: str


def apple_unit(unit: str) -> str:
    return "mmol/L" if _MMOL.match(unit) else unit


def parse_apple_date(raw: str) -> datetime:
    """Apple export dates look like ``2026-12-28 08:25:00 +0530``."""
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return datetime.fromisoformat(raw.strip())  # raises ValueError if not a date either


# ---------------------------------------------------------------- zip


def _unsafe_name(name: str) -> bool:
    if not name or "\x00" in name or "\\" in name:
        return True
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return True
    return any(part == ".." for part in name.split("/"))


def find_export_xml(zf: zipfile.ZipFile, max_uncompressed: int, max_ratio: int) -> zipfile.ZipInfo:
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise UnsafeFileError("The zip file has too many entries.")
    found: zipfile.ZipInfo | None = None
    for info in infos:
        if _unsafe_name(info.filename):
            raise UnsafeFileError("The zip file contains an unsafe file path and was refused.")
        if info.flag_bits & 0x1:
            raise UnsafeFileError("Encrypted zip files are not supported.")
        if info.file_size > max_uncompressed:
            raise UnsafeFileError("A file inside the zip is larger than the allowed size once unpacked.")
        if info.file_size > SMALL_ENTRY and info.file_size > max_ratio * max(info.compress_size, 1):
            raise UnsafeFileError("The zip file is compressed suspiciously well (a possible zip bomb) and was refused.")
        if not info.is_dir() and posixpath.basename(info.filename) == "export.xml":
            if found is not None:
                raise UnsafeFileError("The zip file contains more than one export.xml.")
            found = info
    if found is None:
        raise UnsafeFileError("This zip file is not an Apple Health export (export.xml was not found).")
    return found


class _CountingReader:
    """Read a zip member while counting the bytes actually decompressed."""

    def __init__(self, raw: IO[bytes], limit: int) -> None:
        self.raw = raw
        self.limit = limit
        self.read_bytes = 0

    def read(self, n: int) -> bytes:
        data = self.raw.read(n)
        self.read_bytes += len(data)
        if self.read_bytes > self.limit:
            raise UnsafeFileError("The export is larger than the allowed size once unpacked.")
        return data


# ---------------------------------------------------------------- xml


def _refuse_entities(*_args: object) -> None:
    raise UnsafeFileError("The XML file declares entities, which are not allowed.")


def _refuse_external(*_args: object) -> int:
    raise UnsafeFileError("The XML file refers to external entities, which are not allowed.")


def iter_records(stream: IO[bytes] | _CountingReader) -> Iterator[RawRecord]:
    """Yield every ``<Record>`` in an Apple Health XML stream, in file order, using constant memory."""
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.EntityDeclHandler = _refuse_entities
    parser.UnparsedEntityDeclHandler = _refuse_entities
    parser.ExternalEntityRefHandler = _refuse_external
    parser.buffer_text = False
    pending: list[RawRecord] = []
    state: dict[str, str | None] = {"root": None}

    def start(name: str, attrs: dict[str, str]) -> None:
        if state["root"] is None:
            state["root"] = name
            if name != "HealthData":
                raise UnsafeFileError("This XML file is not an Apple Health export.")
        if name == "Record":
            pending.append(
                RawRecord(
                    attrs.get("type", ""),
                    attrs.get("unit", ""),
                    attrs.get("value", ""),
                    attrs.get("startDate", ""),
                    attrs.get("sourceName", "")[:80],
                )
            )

    parser.StartElementHandler = start
    while True:
        chunk = stream.read(READ_CHUNK)
        try:
            parser.Parse(chunk, not chunk)
        except expat.ExpatError as exc:
            raise UnsafeFileError(f"The XML file is not well formed ({expat.ErrorString(exc.code)}).") from None
        yield from pending
        pending.clear()
        if not chunk:
            break
    if state["root"] is None:
        raise UnsafeFileError("The file is empty.")


def open_records(path: Path, kind: str, max_uncompressed: int, max_ratio: int) -> Iterator[RawRecord]:
    """``kind`` is ``zip`` or ``xml``."""
    if kind == "xml":
        with path.open("rb") as fh:
            yield from iter_records(fh)
        return
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise UnsafeFileError("The file is not a valid zip file.") from None
    with zf:
        info = find_export_xml(zf, max_uncompressed, max_ratio)
        with zf.open(info) as member:
            yield from iter_records(_CountingReader(member, min(info.file_size, max_uncompressed)))
