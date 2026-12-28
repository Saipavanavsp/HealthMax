"""Import every model so ``Base.metadata`` is complete (Alembic, tests)."""

from app.models.agents import (
    AgentApproval,
    AgentEvaluationResult,
    AgentMemory,
    AgentReport,
    AgentReportShare,
    AgentRun,
    AgentRunEvent,
    AgentToolExecution,
)
from app.models.audit import AuditLog
from app.models.auth import AccountToken, AccountTokenPurpose, RefreshToken
from app.models.devices import LinkedDevice
from app.models.documents import (
    ChunkEmbedding,
    Document,
    DocumentCategory,
    DocumentChunk,
    DocumentPage,
    DocumentStatus,
    ExtractionStatus,
    RagQuery,
    Visibility,
)
from app.models.health import Measurement, MeasurementImport, MeasurementSource, MetricThreshold
from app.models.lab import ReportLabValue, ReportReview, ReviewStatus
from app.models.ml import (
    ActivityPrediction,
    AnomalyFinding,
    AnomalyRun,
    FallDetectionSettings,
    FallEvent,
    FallEventStatus,
    InputSource,
)
from app.models.notifications import (
    Notification,
    NotificationKind,
    NotificationPreference,
    NotificationSeverity,
)
from app.models.user import (
    CareRelationship,
    PatientProfile,
    ProfessionalProfile,
    RelationshipStatus,
    RelationshipType,
    Role,
    User,
    VerificationStatus,
)

__all__ = [
    "AccountToken",
    "AccountTokenPurpose",
    "ActivityPrediction",
    "AgentApproval",
    "AgentEvaluationResult",
    "AgentMemory",
    "AgentReport",
    "AgentReportShare",
    "AgentRun",
    "AgentRunEvent",
    "AgentToolExecution",
    "AnomalyFinding",
    "AnomalyRun",
    "AuditLog",
    "CareRelationship",
    "ChunkEmbedding",
    "Document",
    "DocumentCategory",
    "DocumentChunk",
    "DocumentPage",
    "DocumentStatus",
    "ExtractionStatus",
    "FallDetectionSettings",
    "FallEvent",
    "FallEventStatus",
    "InputSource",
    "LinkedDevice",
    "Measurement",
    "MeasurementImport",
    "MeasurementSource",
    "MetricThreshold",
    "Notification",
    "NotificationKind",
    "NotificationPreference",
    "NotificationSeverity",
    "PatientProfile",
    "ProfessionalProfile",
    "RagQuery",
    "RefreshToken",
    "RelationshipStatus",
    "RelationshipType",
    "ReportLabValue",
    "ReportReview",
    "ReviewStatus",
    "Role",
    "User",
    "VerificationStatus",
    "Visibility",
]
