"""My Devices file import: a CSV file or an Apple Health export (``export.zip`` / ``export.xml``).

* Only a signed-in **patient** may import, and only into their own account: the patient is the signed-in user,
  never anything written in the file. Caregivers, professionals, hosts and admins get 403.
* ``preview`` reads the file and saves nothing; ``run`` imports it. Both are stateless: the browser sends the file
  again for the import, and the server deletes its temporary copy at the end of each request.
* Readings are written with the existing duplicate-safe bulk insert (same patient, metric, time and source = one
  reading), so importing the same file twice adds nothing the second time.
* For totals (steps, active minutes) Apple often has the same minutes from both the phone and the watch. To avoid
  counting them twice, only the app that recorded the most samples of that metric is imported; the others are
  counted as skipped and the preview says which app was used.
* The audit log records counts only - never values.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import PermissionDeniedError
from app.devices.apple_health import TYPES, RawRecord, UnsafeFileError, apple_unit, open_records, parse_apple_date
from app.models.health import MeasurementImport, MeasurementSource
from app.models.user import Role, User
from app.monitoring.catalog import METRICS, MetricType, PlausibilityError, check_plausible
from app.monitoring.csv_import import EARLIEST, FUTURE_TOLERANCE, CSVFormatError, parse_csv
from app.services import measurement_service as ms
from app.services.access_control import Access, get_accessible_patient
from app.services.context import RequestContext

BATCH = 5000
MAX_ERRORS = 20
SUMMED = (MetricType.STEPS, MetricType.ACTIVE_MINUTES)
APPLE_DEVICE_ID = "apple-health"
MB = 1024 * 1024


class ImportFileError(ms.BadRequestError):
    """The file as a whole was refused (wrong type, unsafe, malformed)."""


class FileTooLargeError(ms.BadRequestError):
    status_code = 413
    code = "file_too_large"


@dataclass(slots=True)
class MetricCount:
    count: int = 0
    first: datetime | None = None
    last: datetime | None = None

    def add(self, at: datetime) -> None:
        self.count += 1
        self.first = at if self.first is None or at < self.first else self.first
        self.last = at if self.last is None or at > self.last else self.last


@dataclass(slots=True)
class Scan:
    kind: str
    total: int = 0
    by_metric: dict[MetricType, MetricCount] = field(default_factory=dict)
    unsupported: int = 0
    unsupported_types: Counter[str] = field(default_factory=Counter)
    rejected: int = 0
    errors: list[dict[str, object]] = field(default_factory=list)
    sources: dict[MetricType, Counter[str]] = field(default_factory=dict)  # summed metrics: samples per app
    other_source: int = 0

    def reject(self, row: int, message: str) -> None:
        self.rejected += 1
        if len(self.errors) < MAX_ERRORS:
            self.errors.append({"row": row, "error": message})

    def chosen_sources(self) -> dict[MetricType, str]:
        return {m: c.most_common(1)[0][0] for m, c in self.sources.items() if c}


# ---------------------------------------------------------------- access


def owner(db: Session, actor: User) -> User:
    """The patient whose account receives the readings: always the signed-in patient."""
    if actor.role is not Role.PATIENT:
        raise PermissionDeniedError("Only a patient can upload device files, and only to their own account.")
    return get_accessible_patient(db, actor, actor.id, Access.WRITE)


# ---------------------------------------------------------------- file type


def detect_kind(filename: str, head: bytes) -> str:
    name = filename.lower().strip()
    if name.endswith(".zip"):
        if not head.startswith(b"PK\x03\x04"):
            raise ImportFileError("The file is named .zip but is not a zip file.")
        return "zip"
    if name.endswith(".xml"):
        if not head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
            raise ImportFileError("The file is named .xml but is not an XML file.")
        return "xml"
    if name.endswith(".csv"):
        if head.startswith(b"PK"):
            raise ImportFileError("The file is named .csv but is a zip file.")
        return "csv"
    raise ImportFileError("Upload a .csv file, or the Apple Health export.zip or export.xml file.")


# ---------------------------------------------------------------- reading


def _convert(rec: RawRecord, now: datetime) -> tuple[MetricType, float, datetime]:
    t = TYPES[rec.type]
    m = METRICS[t.metric]
    unit = apple_unit(rec.unit)
    conv = t.units.get(unit)
    if conv is None:
        raise ValueError(f"Unit '{rec.unit[:20]}' is not supported for {m.label}")
    try:
        raw = float(rec.value)
    except ValueError:
        raise ValueError(f"{m.label}: the value is not a number") from None
    value = check_plausible(t.metric, conv(raw))
    try:
        at = parse_apple_date(rec.start).astimezone(UTC).replace(microsecond=0)
    except ValueError:
        raise ValueError(f"{m.label}: the date is not readable") from None
    if at > now + FUTURE_TOLERANCE:
        raise ValueError(f"{m.label}: the date is in the future")
    if at < EARLIEST:
        raise ValueError(f"{m.label}: the date is before 1900")
    return t.metric, value, at


def _apple(
    path: Path, kind: str, now: datetime, chosen: dict[MetricType, str] | None
) -> Iterator[tuple[Scan, tuple[MetricType, float, datetime] | None]]:
    """Yield (scan so far, reading to save or None). ``chosen``: for summed metrics, the one app to import."""
    s = get_settings()
    scan = Scan(kind)
    records = open_records(path, kind, s.device_import_max_uncompressed_mb * MB, s.device_import_max_ratio)
    for idx, rec in enumerate(records, start=1):
        scan.total += 1
        t = TYPES.get(rec.type)
        if t is None:
            scan.unsupported += 1
            if len(scan.unsupported_types) < 30 or rec.type in scan.unsupported_types:
                scan.unsupported_types[rec.type[:80]] += 1
            yield scan, None
            continue
        try:
            metric, value, at = _convert(rec, now)
        except (ValueError, PlausibilityError) as exc:
            scan.reject(idx, str(exc))
            yield scan, None
            continue
        if metric in SUMMED:
            scan.sources.setdefault(metric, Counter())[rec.source_name] += 1
            if chosen is not None and chosen.get(metric) != rec.source_name:
                scan.other_source += 1
                yield scan, None
                continue
        scan.by_metric.setdefault(metric, MetricCount()).add(at)
        yield scan, (metric, value, at)
    yield scan, None


def _scan_apple(path: Path, kind: str, now: datetime, chosen: dict[MetricType, str] | None = None) -> Scan:
    scan = Scan(kind)
    for scan, _ in _apple(path, kind, now, chosen):  # noqa: B007 - the last value is the full scan
        pass
    return scan


def _read_csv(path: Path, patient: User) -> tuple[Scan, list[dict[str, Any]]]:
    limit = get_settings().device_import_max_csv_mb * MB
    if path.stat().st_size > limit:
        raise FileTooLargeError(f"CSV files can be up to {limit // MB} MB. Split the file into smaller files.")
    try:
        parsed = parse_csv(path.read_bytes(), ms.patient_tz(patient))
    except CSVFormatError as exc:
        raise ImportFileError(str(exc)) from exc
    scan = Scan("csv", total=parsed.total, rejected=parsed.rejected, errors=parsed.errors[:MAX_ERRORS])
    items = []
    for r in parsed.rows:
        scan.by_metric.setdefault(r.metric_type, MetricCount()).add(r.measured_at)
        items.append(
            {
                "metric_type": r.metric_type,
                "value": r.value,
                "unit": r.unit,
                "measured_at": r.measured_at,
                "source": MeasurementSource.DEVICE,
                "device_id": r.device_id,
                "notes": r.notes,
            }
        )
    return scan, items


# ---------------------------------------------------------------- results


def _summary(scan: Scan, chosen: dict[MetricType, str]) -> dict[str, Any]:
    notes = []
    for metric, app in chosen.items():
        others = sum(n for name, n in scan.sources.get(metric, Counter()).items() if name != app)
        if others:
            notes.append(
                f"{METRICS[metric].label}: only samples from '{app}' are used, so the same minutes are not counted "
                f"twice ({others} samples from other apps are skipped)."
            )
    if scan.kind != "csv":
        notes.append("Sleep and other Apple Health types are not imported (not supported in HealthMax).")
    return {
        "file_type": scan.kind,
        "total": scan.total,
        "metrics": [
            {
                "metric_type": m,
                "label": METRICS[m].label,
                "count": c.count,
                "first": c.first,
                "last": c.last,
            }
            for m, c in sorted(scan.by_metric.items(), key=lambda kv: list(METRICS).index(kv[0]))
        ],
        "unsupported": scan.unsupported,
        "unsupported_types": [{"type": t, "count": n} for t, n in scan.unsupported_types.most_common(10)],
        "rejected": scan.rejected,
        "errors": scan.errors,
        "notes": notes,
    }


def preview(db: Session, actor: User, path: Path, filename: str, now: datetime | None = None) -> dict[str, Any]:
    patient = owner(db, actor)
    kind = _kind(path, filename)
    now = now or datetime.now(UTC)
    try:
        if kind == "csv":
            scan, _items = _read_csv(path, patient)
            chosen: dict[MetricType, str] = {}
        else:
            scan = _scan_apple(path, kind, now)
            chosen = scan.chosen_sources()
            scan.other_source = sum(
                n for m, app in chosen.items() for name, n in scan.sources[m].items() if name != app
            )
            for m in chosen:  # the preview shows what would be imported: the chosen app only
                scan.by_metric[m].count -= sum(n for name, n in scan.sources[m].items() if name != chosen[m])
    except UnsafeFileError as exc:
        raise ImportFileError(str(exc)) from None
    out = _summary(scan, chosen)
    out["will_skip_other_app"] = scan.other_source
    return out


def run(
    db: Session, actor: User, path: Path, filename: str, ctx: RequestContext, now: datetime | None = None
) -> dict[str, Any]:
    patient = owner(db, actor)
    kind = _kind(path, filename)
    now = now or datetime.now(UTC)
    record = MeasurementImport(
        patient_id=patient.id,
        uploaded_by_id=actor.id,
        filename=_safe_name(filename),
        source=MeasurementSource.DEVICE,
        rows_total=0,
        rows_imported=0,
        rows_duplicate=0,
        rows_rejected=0,
    )
    db.add(record)
    db.flush()
    added = dup = 0

    def flush(items: list[dict[str, Any]]) -> None:
        nonlocal added, dup
        for it in items:
            it["import_id"] = record.id
        rows: list[dict[str, Any]] = []
        c, d = ms._bulk_insert(db, patient, actor, items, rows)
        added, dup = added + c, dup + d
        ms._notify_readings(db, patient, rows)

    try:
        if kind == "csv":
            scan, items = _read_csv(path, patient)
            chosen: dict[MetricType, str] = {}
            for i in range(0, len(items), BATCH):
                flush(items[i : i + BATCH])
        else:
            chosen = _scan_apple(path, kind, now).chosen_sources()  # first pass: which app to use for totals
            scan = Scan(kind)
            batch: list[dict[str, Any]] = []
            for scan, reading in _apple(path, kind, now, chosen):  # noqa: B007 - last value is the full scan
                if reading is None:
                    continue
                metric, value, at = reading
                batch.append(
                    {
                        "metric_type": metric,
                        "value": value,
                        "unit": METRICS[metric].unit,
                        "measured_at": at,
                        "source": MeasurementSource.DEVICE,
                        "device_id": APPLE_DEVICE_ID,
                        "notes": None,
                    }
                )
                if len(batch) >= BATCH:
                    flush(batch)
                    batch = []
            flush(batch)
    except UnsafeFileError as exc:
        db.rollback()
        raise ImportFileError(str(exc)) from None
    except Exception:
        db.rollback()
        raise

    record.rows_total = scan.total
    record.rows_imported = added
    record.rows_duplicate = dup
    record.rows_rejected = scan.rejected
    record.errors = scan.errors or None
    skipped = dup + scan.unsupported + scan.other_source
    ms._audit_access(
        db,
        actor,
        patient,
        "device.import",
        ctx,
        import_id=str(record.id),
        file_type=kind,
        added=added,
        skipped=skipped,
        rejected=scan.rejected,
    )
    db.commit()
    out = _summary(scan, chosen)
    out.update(
        import_id=record.id,
        added=added,
        skipped=skipped,
        duplicates=dup,
        skipped_other_app=scan.other_source,
    )
    return out


def _kind(path: Path, filename: str) -> str:
    with path.open("rb") as fh:
        head = fh.read(8)
    if not head:
        raise ImportFileError("The file is empty.")
    return detect_kind(filename, head)


def _safe_name(filename: str) -> str:
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(ch for ch in base if ch.isprintable())[:255] or "upload"
