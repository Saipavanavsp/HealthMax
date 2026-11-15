"""CSV parsing and validation for measurement imports.

Expected format (long / tidy - one reading per row, header required)::

    measured_at,metric_type,value,unit,notes,device_id
    2026-11-01T08:00:00+05:30,heart_rate,72,bpm,,
    2026-11-01 08:05,body_temperature,98.6,°F,after walk,

* ``measured_at``: ISO 8601. Timestamps without an offset are interpreted in the
  patient's profile time zone.
* ``metric_type``: one of :class:`app.monitoring.catalog.MetricType`.
* ``unit``: optional; defaults to the canonical unit. Common alternatives are
  converted (°F, lb, mmol/L, min for sleep).

Rows are validated independently: bad rows are reported, good rows imported.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.monitoring.catalog import MetricType, get_metric, normalize

REQUIRED_COLUMNS = ("measured_at", "metric_type", "value")
OPTIONAL_COLUMNS = ("unit", "notes", "device_id")
MAX_ROWS = 50_000
MAX_REPORTED_ERRORS = 200
FUTURE_TOLERANCE = timedelta(minutes=5)
EARLIEST = datetime(1900, 1, 1, tzinfo=UTC)

TEMPLATE = (
    "measured_at,metric_type,value,unit,notes,device_id\n"
    "2026-01-15T08:00:00,heart_rate,72,bpm,,\n"
    "2026-01-15T08:00:00,systolic_bp,118,mmHg,,\n"
    "2026-01-15T08:00:00,diastolic_bp,76,mmHg,,\n"
    "2026-01-15T07:30:00,weight,165.4,lb,,\n"
    "2026-01-15T07:00:00,sleep_duration,7.2,h,,\n"
)


class CSVFormatError(ValueError):
    """The file as a whole cannot be processed (encoding, header, size)."""


@dataclass(slots=True)
class ParsedRow:
    row: int
    metric_type: MetricType
    value: float
    unit: str
    measured_at: datetime
    notes: str | None
    device_id: str | None


@dataclass(slots=True)
class ParseResult:
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[dict[str, object]] = field(default_factory=list)
    total: int = 0
    rejected: int = 0

    def reject(self, row: int, message: str) -> None:
        self.rejected += 1
        if len(self.errors) < MAX_REPORTED_ERRORS:
            self.errors.append({"row": row, "error": message})


def parse_timestamp(raw: str, default_tz: ZoneInfo, now: datetime | None = None) -> datetime:
    raw = raw.strip()
    if not raw:
        raise ValueError("measured_at is empty")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("measured_at is not an ISO 8601 date-time (e.g. 2026-01-15T08:00:00)") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=default_tz)
    dt = dt.astimezone(UTC).replace(microsecond=0)
    now = now or datetime.now(UTC)
    if dt > now + FUTURE_TOLERANCE:
        raise ValueError("measured_at is in the future")
    if dt < EARLIEST:
        raise ValueError("measured_at is before 1900")
    return dt


def parse_csv(content: bytes, default_tz: ZoneInfo, now: datetime | None = None) -> ParseResult:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVFormatError("The file is not UTF-8 encoded text.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise CSVFormatError("The file is empty.")
    header = [(h or "").strip().lower() for h in reader.fieldnames]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise CSVFormatError(f"Missing required column(s): {', '.join(missing)}.")
    reader.fieldnames = header

    result = ParseResult()
    for idx, raw_row in enumerate(reader, start=2):  # row 1 is the header
        if not any((v or "").strip() for k, v in raw_row.items() if k is not None):
            continue  # blank line
        result.total += 1
        if result.total > MAX_ROWS:
            raise CSVFormatError(f"The file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
        try:
            metric_raw = (raw_row.get("metric_type") or "").strip().lower()
            try:
                metric = MetricType(metric_raw)
            except ValueError:
                raise ValueError(f"Unknown metric_type '{metric_raw[:40]}'") from None
            value_raw = (raw_row.get("value") or "").strip()
            try:
                value_in = float(value_raw)
            except ValueError:
                raise ValueError("value is not a number") from None
            unit = (raw_row.get("unit") or "").strip() or None
            value = normalize(metric, value_in, unit)
            measured_at = parse_timestamp(raw_row.get("measured_at") or "", default_tz, now)
            notes = (raw_row.get("notes") or "").strip() or None
            if notes and len(notes) > 500:
                raise ValueError("notes is longer than 500 characters")
            device_id = (raw_row.get("device_id") or "").strip()[:128] or None
        except ValueError as exc:
            result.reject(idx, str(exc))
            continue
        result.rows.append(ParsedRow(idx, metric, value, get_metric(metric).unit, measured_at, notes, device_id))
    if result.total == 0:
        raise CSVFormatError("The file has a header but no data rows.")
    return result
