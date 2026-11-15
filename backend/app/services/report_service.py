"""Generated health-information reports: persistence, visibility, export, recording and sharing.

Visibility:
* draft - the author, the patient, and healthcare professionals with write access to the patient;
* recorded (after the approver agreed) - also everyone with read access to the patient (the care team);
* shared - also the named recipient, while they remain on the patient's care team.
Recording and sharing only happen in the workflow's finalisation after a valid, unexpired approval whose content
hash matches the report exactly.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.security import utcnow
from app.models.agents import AgentReport, AgentReportShare
from app.models.user import Role, User
from app.schemas.common import PageParams
from app.services.access_control import Access, can_access_patient, has_active_relationship


def content_hash(content: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def create(
    db: Session,
    author_id: uuid.UUID,
    patient_id: uuid.UUID | None,
    run_id: uuid.UUID | None,
    report_type: str,
    period_start: date | None,
    period_end: date | None,
    title: str,
    content: dict[str, Any],
) -> AgentReport:
    report = AgentReport(
        created_by_id=author_id,
        patient_id=patient_id,
        run_id=run_id,
        report_type=report_type,
        period_start=period_start,
        period_end=period_end,
        title=title[:200],
        content=content,
        content_hash=content_hash(content),
        status="draft",
    )
    db.add(report)
    db.commit()
    return report


def can_view(db: Session, actor: User, report: AgentReport) -> bool:
    if actor.id == report.created_by_id or (report.patient_id and actor.id == report.patient_id):
        return True
    if report.patient_id is None or actor.role is Role.ADMIN:
        return False
    if actor.role is Role.PROFESSIONAL and can_access_patient(db, actor, report.patient_id, Access.WRITE):
        return True
    if report.status == "recorded" and can_access_patient(db, actor, report.patient_id, Access.READ):
        return True
    share = db.scalar(
        select(AgentReportShare).where(
            AgentReportShare.report_id == report.id,
            AgentReportShare.recipient_id == actor.id,
            AgentReportShare.revoked_at.is_(None),
        )
    )
    return share is not None and has_active_relationship(db, report.patient_id, actor.id)


def get_visible(db: Session, actor: User, report_id: uuid.UUID) -> AgentReport:
    report = db.get(AgentReport, report_id)
    if report is None or not can_view(db, actor, report):
        raise NotFoundError("Report not found.")
    return report


def list_visible(db: Session, actor: User, params: PageParams, patient_id: uuid.UUID | None) -> tuple[list, int]:
    shared_ids = select(AgentReportShare.report_id).where(
        AgentReportShare.recipient_id == actor.id, AgentReportShare.revoked_at.is_(None)
    )
    stmt = (
        select(AgentReport)
        .where(
            or_(
                AgentReport.created_by_id == actor.id,
                AgentReport.patient_id == actor.id,
                AgentReport.id.in_(shared_ids),
                AgentReport.patient_id.is_not(None) & (AgentReport.patient_id == patient_id),
            )
        )
        .where(AgentReport.status != "blocked")
    )
    if patient_id is not None:
        stmt = stmt.where(AgentReport.patient_id == patient_id)
    rows = [r for r in db.scalars(stmt.order_by(AgentReport.created_at.desc())) if can_view(db, actor, r)]
    return rows[params.offset : params.offset + params.page_size], len(rows)


def shares_of(db: Session, report_id: uuid.UUID) -> list[AgentReportShare]:
    return list(
        db.scalars(
            select(AgentReportShare).where(
                AgentReportShare.report_id == report_id, AgentReportShare.revoked_at.is_(None)
            )
        )
    )


def record(db: Session, report: AgentReport) -> None:
    report.status, report.recorded_at = "recorded", utcnow()


def share(
    db: Session, report: AgentReport, recipient_id: uuid.UUID, shared_by: uuid.UUID, approval_id: uuid.UUID
) -> AgentReportShare:
    existing = db.scalar(
        select(AgentReportShare).where(
            AgentReportShare.report_id == report.id, AgentReportShare.recipient_id == recipient_id
        )
    )
    if existing is not None:
        existing.revoked_at, existing.approval_id = None, approval_id
        return existing
    s = AgentReportShare(
        report_id=report.id,
        patient_id=report.patient_id,
        recipient_id=recipient_id,
        shared_by_id=shared_by,
        approval_id=approval_id,
    )
    db.add(s)
    return s


def to_markdown(report: AgentReport) -> str:
    c = report.content
    lines = [
        f"# {report.title}",
        "",
        f"Patient: {report.patient_id or '-'}",
        f"Period: {report.period_start or '-'} to {report.period_end or '-'}",
        f"Generated: {c.get('generated_at')}",
        f"Report id: {report.id} (content SHA-256 {report.content_hash})",
        "",
    ]
    if c.get("narrative"):
        lines += [c["narrative"]["text"], ""]
    for sec in c.get("sections", []):
        lines += [f"## {sec['title']}", ""]
        if sec.get("note"):
            lines += [f"_{sec['note']}_", ""]
        lines += [f"- {i['text']} [{i['ref']}]" for i in sec.get("items", [])] + [""]
        if sec.get("answer"):
            lines += [
                f"- {f['text']} {' '.join('[' + x + ']' for x in f['citations'])}"
                for f in sec["answer"].get("facts", [])
            ] + [""]
    if c.get("missing_information"):
        lines += ["## Missing information", ""] + [f"- {m}" for m in c["missing_information"]] + [""]
    lines += ["## Data sources and provenance", ""] + [f"- {s}" for s in c.get("data_sources", [])] + [""]
    lines += ["## References", ""] + [f"- {r['ref']}: {r['description']}" for r in c.get("references", [])] + [""]
    lines += ["## Limitations", ""] + [f"- {x}" for x in c.get("limitations", [])] + [""]
    lines += [c.get("disclaimer", "")]
    return "\n".join(lines) + "\n"
