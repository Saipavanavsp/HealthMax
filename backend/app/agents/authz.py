"""Workflow-level authorization (the first graph node) on top of ``access_control.py``.

Every workflow is re-authorised when it starts and again when it resumes, so access revoked in the meantime takes
effect. Tool-level authorization (which agent may call which tool, bound to this workflow's patient) is enforced
by the tool executor; service-level authorization (care relationships, consent) by the services the tools call.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agents import AgentReport, ApprovalAction
from app.models.user import CareRelationship, RelationshipStatus, Role, User
from app.services.access_control import Access, can_access_patient


@dataclass(slots=True)
class Authorization:
    status: str  # granted | denied
    reason: str | None = None
    consent: dict[str, bool] = field(default_factory=dict)
    approver_id: uuid.UUID | None = None


def consent_of(patient: User | None) -> dict[str, bool]:
    p = patient.patient_profile if patient else None
    return {"ai_processing": bool(p and p.consent_ai_processing), "ai_memory": bool(p and p.consent_ai_memory)}


def approver_for(db: Session, requester: User, patient_id: uuid.UUID, action: str) -> uuid.UUID:
    """The one user whose decision counts. Sharing or exporting a patient's information: always the patient.
    Adding a report to the record: the requester if they are the patient or a professional with write access,
    otherwise (e.g. a caregiver) the patient."""
    if action in (ApprovalAction.SHARE_REPORT, ApprovalAction.EXPORT_REPORT):
        return patient_id
    if requester.id == patient_id or (
        requester.role is Role.PROFESSIONAL and can_access_patient(db, requester, patient_id, Access.WRITE)
    ):
        return requester.id
    return patient_id


def is_care_member(db: Session, patient_id: uuid.UUID, member_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(CareRelationship.id).where(
                CareRelationship.patient_id == patient_id,
                CareRelationship.member_id == member_id,
                CareRelationship.status == RelationshipStatus.ACTIVE,
            )
        )
        is not None
    )


def authorize(
    db: Session, requester: User | None, patient_id: uuid.UUID | None, intent: str, action: dict | None
) -> Authorization:
    if requester is None or not requester.is_active or requester.deleted_at is not None:
        return Authorization("denied", "The requesting account is no longer active.")
    patient = db.get(User, patient_id) if patient_id else None
    if patient_id is not None:
        if patient is None or patient.role is not Role.PATIENT or patient.deleted_at is not None:
            return Authorization("denied", "Patient not found.")
        if requester.role is Role.ADMIN:
            return Authorization("denied", "Administrators cannot run agents on patient data.")
        if not can_access_patient(db, requester, patient_id, Access.READ):
            return Authorization("denied", "You no longer have access to this patient's data.")
    consent = consent_of(patient)
    if action and patient_id is not None:
        kind = action.get("type")
        if kind == ApprovalAction.EXTERNAL_NOTIFICATION:
            return Authorization(
                "denied", "External notifications are not available: no channel is configured.", consent
            )
        if kind in (ApprovalAction.SHARE_REPORT, ApprovalAction.EXPORT_REPORT):
            report_id, recipient_id = action.get("report_id"), action.get("recipient_id")
            if not report_id or not recipient_id:
                return Authorization("denied", "Choose the report and the person to share it with.", consent)
            report = db.get(AgentReport, uuid.UUID(str(report_id)))
            if report is None or report.patient_id != patient_id or report.status == "blocked":
                return Authorization("denied", "Report not found.", consent)
            if requester.id not in (patient_id, report.created_by_id) and not (
                requester.role is Role.PROFESSIONAL and can_access_patient(db, requester, patient_id, Access.WRITE)
            ):
                return Authorization(
                    "denied",
                    "Only the patient, the report's author or a professional on the care team can propose sharing it.",
                    consent,
                )
            rid = uuid.UUID(str(recipient_id))
            if rid == patient_id or not is_care_member(db, patient_id, rid):
                return Authorization(
                    "denied", "Reports can only be shared with an active member of the patient's care team.", consent
                )
        return Authorization("granted", None, consent, approver_for(db, requester, patient_id, str(kind)))
    if action and patient_id is None:
        return Authorization("denied", "Choose a patient for this action.", consent)
    return Authorization("granted", None, consent)
