"""agent orchestration v2: run events and tool executions, bound approvals, reports, shares, evaluations

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-14

* agent_runs: request text, conversation, intent, report type and period, authorization/consent/safety/approval
  status, idempotency key (unique per requester) and request hash, retry count; new task and status values.
* agent_steps becomes agent_run_events (+ finished_at); tool attempts move to agent_tool_executions.
* agent_approvals: bound to action, approver, patient, recipient, report, content hash and expiry; ``expired``.
* agent_reports, agent_report_shares, agent_evaluation_results.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONT = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
TZ = sa.DateTime(timezone=True)

OLD_TASKS = ("health_summary", "report", "question", "ml_check")
NEW_TASKS = ("auto", "monitoring", "document", "research", "ml_analysis", "report", "share_report", "combined",
             "health_summary", "question", "ml_check")
OLD_STATUS = ("queued", "running", "awaiting_approval", "completed", "rejected", "failed", "cancelled")
NEW_STATUS = ("queued", "running", "awaiting_approval", "completed", "rejected", "blocked", "expired", "failed",
              "cancelled")
OLD_APPROVAL = ("pending", "approved", "rejected")
NEW_APPROVAL = ("pending", "approved", "rejected", "expired")
ACTIONS = ("record_report", "share_report", "export_report", "external_notification")


def _check(values: Sequence[str], column: str) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _replace_check(table: str, name: str, values: Sequence[str], column: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, _check(values, column))


def upgrade() -> None:
    # ---- agent_runs
    _replace_check("agent_runs", "agent_task", NEW_TASKS, "task")
    _replace_check("agent_runs", "agent_run_status", NEW_STATUS, "status")
    op.add_column("agent_runs", sa.Column("conversation_id", sa.Uuid()))
    op.add_column("agent_runs", sa.Column("request", sa.Text()))
    op.add_column("agent_runs", sa.Column("intent", sa.String(32)))
    op.add_column("agent_runs", sa.Column("report_type", sa.String(32)))
    op.add_column("agent_runs", sa.Column("period_start", sa.Date()))
    op.add_column("agent_runs", sa.Column("period_end", sa.Date()))
    op.add_column("agent_runs", sa.Column("authorization_status", sa.String(32)))
    op.add_column("agent_runs", sa.Column("consent_status", JSONT))
    op.add_column("agent_runs", sa.Column("safety_outcome", sa.String(32)))
    op.add_column("agent_runs", sa.Column("human_approval_status", sa.String(32)))
    op.add_column("agent_runs", sa.Column("idempotency_key", sa.String(64)))
    op.add_column("agent_runs", sa.Column("request_hash", sa.String(64)))
    op.add_column("agent_runs", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE agent_runs SET request = question WHERE request IS NULL")
    op.execute("UPDATE agent_runs SET safety_outcome = safety->>'verdict' WHERE safety IS NOT NULL")
    op.create_index(op.f("ix_agent_runs_conversation_id"), "agent_runs", ["conversation_id"])
    op.create_index("uq_agent_runs_idempotency", "agent_runs", ["requested_by_id", "idempotency_key"], unique=True,
                    postgresql_where=sa.text("idempotency_key IS NOT NULL"))

    # ---- agent_steps -> agent_run_events (+ finished_at); tool attempts -> agent_tool_executions
    op.rename_table("agent_steps", "agent_run_events")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT pk_agent_steps TO pk_agent_run_events")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT fk_agent_steps_run_id_agent_runs "
               "TO fk_agent_run_events_run_id_agent_runs")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT uq_agent_steps_run_seq TO uq_agent_run_events_run_seq")
    op.execute("ALTER INDEX ix_agent_steps_run_id RENAME TO ix_agent_run_events_run_id")
    op.add_column("agent_run_events", sa.Column("finished_at", TZ))
    op.execute("UPDATE agent_run_events SET finished_at = started_at + duration_ms * interval '1 millisecond' "
               "WHERE status <> 'running'")

    op.create_table(
        "agent_tool_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(40), nullable=False),
        sa.Column("tool", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("started_at", TZ, nullable=False),
        sa.Column("finished_at", TZ),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error_type", sa.String(64)),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("arguments", JSONT, nullable=False),
        sa.Column("result_summary", JSONT, nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], name=op.f("fk_agent_tool_executions_run_id_agent_runs"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_tool_executions")),
        sa.UniqueConstraint("run_id", "seq", name="uq_agent_tool_executions_run_seq"),
    )
    op.create_index(op.f("ix_agent_tool_executions_run_id"), "agent_tool_executions", ["run_id"])
    op.create_index(op.f("ix_agent_tool_executions_tool"), "agent_tool_executions", ["tool"])
    op.execute(
        "INSERT INTO agent_tool_executions (id, run_id, seq, agent, tool, status, attempt, started_at, finished_at, "
        "duration_ms, error_type, input_tokens, output_tokens, arguments, result_summary) "
        "SELECT id, run_id, row_number() OVER (PARTITION BY run_id ORDER BY seq), agent, name, status, attempt, "
        "started_at, finished_at, duration_ms, error_type, input_tokens, output_tokens, '{}'::jsonb, detail "
        "FROM agent_run_events WHERE kind = 'tool'"
    )
    op.execute("DELETE FROM agent_run_events WHERE kind = 'tool'")

    # ---- reports (before approvals, which reference them)
    op.create_table(
        "agent_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("patient_id", sa.Uuid()),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("report_type", sa.String(32), nullable=False),
        sa.Column("period_start", sa.Date()),
        sa.Column("period_end", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", JSONT, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("recorded_at", TZ),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], name=op.f("fk_agent_reports_run_id_agent_runs"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"], name=op.f("fk_agent_reports_patient_id_users"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name=op.f("fk_agent_reports_created_by_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_reports")),
    )
    op.create_index(op.f("ix_agent_reports_patient_id"), "agent_reports", ["patient_id"])
    op.create_index(op.f("ix_agent_reports_created_by_id"), "agent_reports", ["created_by_id"])
    op.create_index(op.f("ix_agent_reports_created_at"), "agent_reports", ["created_at"])

    # ---- approvals: bindings and expiry
    _replace_check("agent_approvals", "approval_status", NEW_APPROVAL, "status")
    op.add_column("agent_approvals", sa.Column("action", sa.Enum(*ACTIONS, name="approval_action", native_enum=False,
                                                                 create_constraint=True, length=32),
                                               nullable=False, server_default="record_report"))
    op.add_column("agent_approvals", sa.Column("approver_user_id", sa.Uuid()))
    op.add_column("agent_approvals", sa.Column("patient_id", sa.Uuid()))
    op.add_column("agent_approvals", sa.Column("recipient_user_id", sa.Uuid()))
    op.add_column("agent_approvals", sa.Column("report_id", sa.Uuid()))
    op.add_column("agent_approvals", sa.Column("data_hash", sa.String(64)))
    op.add_column("agent_approvals", sa.Column("sensitivity", sa.String(16), nullable=False, server_default="high"))
    op.add_column("agent_approvals", sa.Column("reason", sa.Text()))
    op.add_column("agent_approvals", sa.Column("expires_at", TZ))
    op.create_foreign_key(op.f("fk_agent_approvals_approver_user_id_users"), "agent_approvals", "users",
                          ["approver_user_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key(op.f("fk_agent_approvals_patient_id_users"), "agent_approvals", "users", ["patient_id"],
                          ["id"], ondelete="CASCADE")
    op.create_foreign_key(op.f("fk_agent_approvals_recipient_user_id_users"), "agent_approvals", "users",
                          ["recipient_user_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key(op.f("fk_agent_approvals_report_id_agent_reports"), "agent_approvals", "agent_reports",
                          ["report_id"], ["id"], ondelete="CASCADE")
    op.create_index(op.f("ix_agent_approvals_approver_user_id"), "agent_approvals", ["approver_user_id"])
    # v1 approvals were not bound to one approver; pending ones are closed rather than left open to anyone.
    op.execute("UPDATE agent_approvals a SET patient_id = r.patient_id FROM agent_runs r WHERE r.id = a.run_id")
    op.execute("UPDATE agent_approvals SET status = 'expired', note = COALESCE(note, 'Closed by an upgrade: v1 "
               "approvals were not bound to an approver.') WHERE status = 'pending'")
    op.execute("UPDATE agent_runs SET status = 'expired', human_approval_status = 'expired', result = NULL "
               "WHERE status = 'awaiting_approval'")

    op.create_table(
        "agent_report_shares",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("shared_by_id", sa.Uuid()),
        sa.Column("approval_id", sa.Uuid()),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("revoked_at", TZ),
        sa.ForeignKeyConstraint(["report_id"], ["agent_reports.id"],
                                name=op.f("fk_agent_report_shares_report_id_agent_reports"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"], name=op.f("fk_agent_report_shares_patient_id_users"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipient_id"], ["users.id"],
                                name=op.f("fk_agent_report_shares_recipient_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shared_by_id"], ["users.id"],
                                name=op.f("fk_agent_report_shares_shared_by_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approval_id"], ["agent_approvals.id"],
                                name=op.f("fk_agent_report_shares_approval_id_agent_approvals"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_report_shares")),
        sa.UniqueConstraint("report_id", "recipient_id", name="uq_agent_report_shares_report_recipient"),
    )
    op.create_index(op.f("ix_agent_report_shares_report_id"), "agent_report_shares", ["report_id"])
    op.create_index(op.f("ix_agent_report_shares_recipient_id"), "agent_report_shares", ["recipient_id"])

    op.create_table(
        "agent_evaluation_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.String(40), nullable=False),
        sa.Column("suite", sa.String(32), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("expected", JSONT),
        sa.Column("observed", JSONT),
        sa.Column("metrics", JSONT),
        sa.Column("labels_status", sa.String(16), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_evaluation_results")),
    )
    op.create_index(op.f("ix_agent_evaluation_results_evaluation_id"), "agent_evaluation_results", ["evaluation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_evaluation_results_evaluation_id"), table_name="agent_evaluation_results")
    op.drop_table("agent_evaluation_results")
    op.drop_index(op.f("ix_agent_report_shares_recipient_id"), table_name="agent_report_shares")
    op.drop_index(op.f("ix_agent_report_shares_report_id"), table_name="agent_report_shares")
    op.drop_table("agent_report_shares")

    op.drop_index(op.f("ix_agent_approvals_approver_user_id"), table_name="agent_approvals")
    for fk in ("report_id_agent_reports", "recipient_user_id_users", "patient_id_users", "approver_user_id_users"):
        op.drop_constraint(op.f(f"fk_agent_approvals_{fk}"), "agent_approvals", type_="foreignkey")
    op.drop_constraint(op.f("ck_agent_approvals_approval_action"), "agent_approvals", type_="check")
    for col in ("expires_at", "reason", "sensitivity", "data_hash", "report_id", "recipient_user_id", "patient_id",
                "approver_user_id", "action"):
        op.drop_column("agent_approvals", col)
    op.execute("UPDATE agent_approvals SET status = 'rejected' WHERE status = 'expired'")
    _replace_check("agent_approvals", "approval_status", OLD_APPROVAL, "status")

    op.drop_index(op.f("ix_agent_reports_created_at"), table_name="agent_reports")
    op.drop_index(op.f("ix_agent_reports_created_by_id"), table_name="agent_reports")
    op.drop_index(op.f("ix_agent_reports_patient_id"), table_name="agent_reports")
    op.drop_table("agent_reports")

    op.execute(
        "INSERT INTO agent_run_events (id, run_id, seq, agent, kind, name, status, attempt, started_at, finished_at, "
        "duration_ms, error_type, input_tokens, output_tokens, detail) "
        "SELECT id, run_id, seq + 100000, agent, 'tool', tool, status, attempt, started_at, finished_at, duration_ms, "
        "error_type, input_tokens, output_tokens, result_summary FROM agent_tool_executions"
    )
    op.drop_index(op.f("ix_agent_tool_executions_tool"), table_name="agent_tool_executions")
    op.drop_index(op.f("ix_agent_tool_executions_run_id"), table_name="agent_tool_executions")
    op.drop_table("agent_tool_executions")
    op.drop_column("agent_run_events", "finished_at")
    op.execute("ALTER INDEX ix_agent_run_events_run_id RENAME TO ix_agent_steps_run_id")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT uq_agent_run_events_run_seq TO uq_agent_steps_run_seq")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT fk_agent_run_events_run_id_agent_runs "
               "TO fk_agent_steps_run_id_agent_runs")
    op.execute("ALTER TABLE agent_run_events RENAME CONSTRAINT pk_agent_run_events TO pk_agent_steps")
    op.rename_table("agent_run_events", "agent_steps")

    op.drop_index("uq_agent_runs_idempotency", table_name="agent_runs")
    op.drop_index(op.f("ix_agent_runs_conversation_id"), table_name="agent_runs")
    op.execute("UPDATE agent_runs SET question = request WHERE question IS NULL AND request IS NOT NULL")
    for col in ("retry_count", "request_hash", "idempotency_key", "human_approval_status", "safety_outcome",
                "consent_status", "authorization_status", "period_end", "period_start", "report_type", "intent",
                "request", "conversation_id"):
        op.drop_column("agent_runs", col)
    op.execute("UPDATE agent_runs SET status = 'failed' WHERE status IN ('blocked', 'expired')")
    op.execute("UPDATE agent_runs SET task = CASE task WHEN 'monitoring' THEN 'health_summary' "
               "WHEN 'combined' THEN 'health_summary' WHEN 'ml_analysis' THEN 'ml_check' "
               "WHEN 'share_report' THEN 'report' WHEN 'report' THEN 'report' WHEN 'health_summary' THEN "
               "'health_summary' WHEN 'ml_check' THEN 'ml_check' ELSE 'question' END")
    _replace_check("agent_runs", "agent_run_status", OLD_STATUS, "status")
    _replace_check("agent_runs", "agent_task", OLD_TASKS, "task")
