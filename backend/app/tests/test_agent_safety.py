"""Unit tests: safety rules, intent classification, planning, state validation, tool executor (permissions, strict
arguments, retries, circuit breaker), trace scrubbing, template text, telemetry guards."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

import pytest

from app.agents import intent as intent_mod
from app.agents import planner, safety
from app.agents.nodes.monitoring import metric_text
from app.agents.nodes.report import _next_steps
from app.agents.nodes.safety_agent import _FALL_CLAIM, review
from app.agents.state import InvalidStateUpdate, validate_update
from app.agents.tools import SPECS, ToolError, circuit
from app.agents.tools.common import Args, CallContext, ToolSpec
from app.agents.tools.executor import ToolExecutor
from app.agents.tracing import _scrub, argument_kinds
from app.core.config import get_settings

# ------------------------------------------------------------------ safety rules


def test_generated_text_filter_removes_diagnosis_treatment_certainty_and_unknown_numbers() -> None:
    text = (
        "Heart rate averaged 72.4 bpm over the period. You have hypertension. "
        "Stop taking your blood pressure medication. Take 20 mg of aspirin daily. "
        "This looks completely normal. Weight reached 999 kg. It may be worth discussing with a clinician."
    )
    res = safety.check_generated(text, allowed_numbers={"72.4"}, section="overview")
    assert res.kept == "Heart rate averaged 72.4 bpm over the period. It may be worth discussing with a clinician."
    reasons = [r.reason for r in res.removed]
    assert len(res.removed) == 5
    assert sum("diagnos" in r for r in reasons) == 1
    assert sum("medication or treatment" in r for r in reasons) == 2
    assert sum("certainty" in r for r in reasons) == 1
    assert any("999" in r for r in reasons)


def test_concentration_units_are_not_mistaken_for_doses() -> None:
    assert safety.violations("Blood glucose: average 91.6 mg/dL from 30 readings.") == []
    assert safety.violations("Give 500 mg twice a day.") == ["treatment_recommendation"]


def test_numbers_are_normalised_before_grounding() -> None:
    assert safety.numbers_in("72.0 bpm, +3.50% and 1,200 steps") == {"72", "3.5", "1200"}


def test_citation_verification_drops_unresolvable_facts() -> None:
    facts = [{"text": "a", "citations": ["S1"]}, {"text": "b", "citations": ["S9"]}, {"text": "c", "citations": []}]
    kept, removed = safety.verify_citations(facts, [{"id": "S1"}])
    assert [f["text"] for f in kept] == ["a"] and len(removed) == 2


def test_urgent_and_treatment_question_detection() -> None:
    assert safety.urgent(None, "I have crushing chest pain") is not None
    assert safety.urgent("How was my sleep this month?") is None
    assert safety.asks_for_treatment_decision("Should I stop taking my insulin when my glucose is low?")
    assert not safety.asks_for_treatment_decision("What resting heart rate was considered typical?")


def test_fall_like_events_are_never_described_as_confirmed_falls() -> None:
    for bad in (
        "The patient had a fall on Monday.",
        "A fall was confirmed.",
        "She fell twice.",
        "Two confirmed falls were recorded.",
    ):
        assert _FALL_CLAIM.search(bad), bad
    for ok in (
        "2 fall-like events are waiting for a person to review them.",
        "No fall-like events are waiting for review (3 recorded in total).",
    ):
        assert not _FALL_CLAIM.search(ok), ok


def test_template_text_never_trips_the_safety_rules() -> None:
    period = {"start": "2026-10-15", "end": "2026-11-13", "days": 30}
    metric = {
        "label": "Heart rate",
        "unit": "bpm",
        "mean": 72.4,
        "min": 55,
        "max": 120,
        "count": 300,
        "days_with_data": 30,
        "above_high": 4,
        "below_low": 1,
        "threshold_high": 100,
        "threshold_low": 50,
        "change_percent": 3.2,
        "includes_simulated": True,
        "includes_estimates": True,
    }
    text = metric_text(metric, period)
    assert safety.violations(text) == [] and not _FALL_CLAIM.search(text)
    assert "Includes simulated data" in text and "4 above the upper threshold of 100 bpm" in text
    assert "model estimates, which are not measurements" in text
    outs = {
        "ml": {"outputs": {"fall_history": {"pending_review": 2}, "anomaly": {"flagged_days": 3}}},
        "monitoring": {"metrics": [metric]},
    }
    steps = _next_steps(outs)
    assert len(steps) == 3 and all(safety.violations(s) == [] for s in steps)


def _content(pid: str | None, **kw: Any) -> dict[str, Any]:
    base = {
        "kind": "answer",
        "title": "t",
        "report_type": None,
        "patient_id": pid,
        "period": {"start": "2026-11-01", "end": "2026-11-07", "days": 7},
        "generated_at": "x",
        "data_sources": [],
        "model_versions": {},
        "references": [],
        "limitations": [],
        "disclaimer": "d",
        "notices": [],
        "next_steps": [],
        "sections": [],
    }
    return {**base, **kw}


def test_safety_review_rejects_cross_patient_data_and_missing_fields() -> None:
    pid = str(uuid.uuid4())
    state: dict[str, Any] = {
        "patient_id": pid,
        "report_content": _content(pid),
        "plan": {"mode": "answer"},
        "monitoring_results": {"status": "ok", "patient_ids_seen": [pid, str(uuid.uuid4())]},
    }
    _, res = review(state, None)  # type: ignore[arg-type]
    assert res["verdict"] == "rejected" and "cross_patient_data" in res["blocking"]

    state = {"patient_id": pid, "report_content": {"kind": "answer", "patient_id": pid}, "plan": {"mode": "answer"}}
    _, res = review(state, None)  # type: ignore[arg-type]
    assert res["verdict"] == "rejected" and "missing_required_fields" in res["blocking"]


def test_safety_review_drops_unverified_pages_and_uncited_facts_and_discloses_conflicts() -> None:
    sec = {
        "id": "document",
        "title": "Docs",
        "items": [],
        "answer": {
            "mode": "generated",
            "facts": [{"text": "A", "citations": ["S1"]}, {"text": "B", "citations": ["S2"]}],
            "explanation": None,
            "sources": [
                {"id": "S1", "page_verified": True, "document_title": "x", "page": 1},
                {"id": "S2", "page_verified": False, "document_title": "y", "page": 9},
            ],
        },
    }
    state: dict[str, Any] = {
        "patient_id": None,
        "report_content": _content(None, sections=[sec]),
        "plan": {"mode": "answer"},
        "research_results": {"conflicts": [{"a": {}, "b": {}}]},
    }
    content, res = review(state, None)  # type: ignore[arg-type]
    ans = content["sections"][0]["answer"]
    assert [f["text"] for f in ans["facts"]] == ["A"] and [s["id"] for s in ans["sources"]] == ["S1"]
    assert res["verdict"] == "passed_with_changes"
    assert any("do not fully agree" in n for n in content["notices"])


def test_safety_review_requests_one_retry_for_an_unsafe_overview() -> None:
    content = _content(
        None,
        narrative={"text": "Average 5 steps. You have diabetes."},
        sections=[{"id": "monitoring", "title": "M", "items": [{"ref": "M1", "text": "Average 5."}]}],
    )
    state: dict[str, Any] = {
        "patient_id": None,
        "report_content": content,
        "plan": {"mode": "report"},
        "retry_count": 0,
    }
    _, res = review(state, None)  # type: ignore[arg-type]
    assert res["verdict"] == "retry"
    state["retry_count"] = get_settings().agent_report_retries
    cleaned, res = review(state, None)  # type: ignore[arg-type]
    assert res["verdict"] == "passed_with_changes" and cleaned["narrative"]["text"] == "Average 5 steps."


# ------------------------------------------------------------------ intent and planning


@pytest.mark.parametrize(
    ("request_text", "intent", "domains"),
    [
        ("How has my heart rate been this week?", "monitoring_summary", ["monitoring"]),
        ("What does my discharge letter say about follow-up?", "document_question", ["document"]),
        ("Is there evidence from studies on hand washing?", "research_question", ["research"]),
        ("Were there any fall-like events recently?", "ml_analysis", ["ml"]),
        ("Generate my weekly report", "report", ["ml", "monitoring"]),
        ("Share my last report with my doctor", "share_report", []),
        ("Tell me a joke", "out_of_scope", []),
        (
            "Compare my blood pressure readings with what the guidelines recommend",
            "combined",
            ["monitoring", "research"],
        ),
    ],
)
def test_intent_classification(request_text: str, intent: str, domains: list[str]) -> None:
    got = intent_mod.classify(request_text)
    assert got.name == intent and sorted(got.domains) == sorted(domains)


def test_intent_period_report_type_and_treatment_requests() -> None:
    assert intent_mod.classify("Summarise my readings from the last 14 days").period_days == 14
    weekly = intent_mod.classify("Weekly report please")
    assert weekly.report_type == "weekly" and weekly.ml_models == ["anomaly", "fall", "activity"]
    assert intent_mod.classify("Monthly report").report_type == "monthly"
    assert intent_mod.classify("Report on unusual changes").report_type == "anomaly"
    t = intent_mod.classify("Should I stop taking my medication?")
    assert t.treatment_request and t.name == "document_question"
    explicit = intent_mod.classify("anything", "report", {"report_type": "document_research"})
    assert explicit.method == "explicit" and sorted(explicit.domains) == ["document", "research"]


def test_planner_runs_only_needed_agents_in_parallel_and_proposes_actions() -> None:
    p = planner.plan(intent_mod.classify("Generate my weekly report").as_dict(), {}, True, False, "auto")
    assert p["agents"] == ["monitoring", "ml"] and p["parallel"] and p["action"] is None
    p = planner.plan(
        intent_mod.classify("weekly report").as_dict(), {"record_to_patient_record": True}, True, False, "auto"
    )
    assert p["action"] == {"type": "record_report"}
    p = planner.plan(intent_mod.classify("How is my heart rate?").as_dict(), {}, False, False, "auto")
    assert p["agents"] == [] and p["notes"]  # no patient: patient agents dropped
    assert planner.plan(intent_mod.classify("chest pain").as_dict(), {}, True, True, "auto")["mode"] == "urgent"
    p = planner.plan(
        intent_mod.classify("x", "share_report").as_dict(),
        {"report_id": "r", "recipient_id": "u"},
        True,
        False,
        "share_report",
    )
    assert p["mode"] == "share" and p["action"]["type"] == "share_report"


# ------------------------------------------------------------------ state validation


def test_state_updates_are_validated_and_minimised() -> None:
    validate_update("x", {"monitoring_results": {"status": "ok", "agent": "monitoring", "facts": []}})
    with pytest.raises(InvalidStateUpdate):
        validate_update("x", {"unknown_key": 1})
    with pytest.raises(InvalidStateUpdate):
        validate_update("x", {"monitoring_results": {"status": "great", "agent": "monitoring"}})
    with pytest.raises(InvalidStateUpdate):  # raw signals never enter the checkpointed state
        validate_update("x", {"ml_results": {"status": "ok", "agent": "ml", "acc": [[0, 0, 1]]}})
    with pytest.raises(InvalidStateUpdate):  # full passages stay in the database
        validate_update("x", {"report_content": {"sections": [{"answer": {"sources": [{"id": "S1", "text": "x"}]}}]}})


# ------------------------------------------------------------------ tool executor


class _FakeTracer:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def tool(self, agent: str, tool: str, status: str, **kw: Any) -> None:
        self.rows.append(
            {
                "agent": agent,
                "tool": tool,
                "status": status,
                "attempt": kw["attempt"],
                "error_type": kw.get("error_type"),
                "args": argument_kinds(kw["args"]),
            }
        )


class _EchoArgs(Args):
    n: int = 1


def _executor(specs: dict[str, ToolSpec], deadline_s: float = 10) -> tuple[ToolExecutor, _FakeTracer]:
    tr = _FakeTracer()
    cc = CallContext(user_id=uuid.uuid4(), run_id=uuid.uuid4(), request_id=None, patient_id=uuid.uuid4())
    return ToolExecutor(cc, tr, time.monotonic() + deadline_s, lambda: False, specs), tr  # type: ignore[arg-type]


def test_executor_enforces_agent_permissions_and_strict_arguments() -> None:
    spec = ToolSpec("echo", lambda cc, n=1: {"n": n}, _EchoArgs, frozenset({"monitoring"}), lambda o: o)
    ex, tr = _executor({"echo": spec})
    assert ex.call("monitoring", "echo", {"n": 2}) == {"n": 2}
    with pytest.raises(ToolError) as e1:
        ex.call("research", "echo", {})
    assert e1.value.code == "tool_not_permitted"
    with pytest.raises(ToolError) as e2:  # an agent cannot point a tool at another patient
        ex.call("monitoring", "echo", {"patient_id": str(uuid.uuid4())})
    assert e2.value.code == "unexpected_argument"
    with pytest.raises(ToolError) as e3:
        ex.call("monitoring", "drop_database", {})
    assert e3.value.code == "unknown_tool"
    assert [r["status"] for r in tr.rows] == ["ok", "denied", "denied", "denied"]
    assert tr.rows[2]["args"] == {"patient_id": "text(36)"}  # values are never traced


def test_no_tool_changes_records_permissions_or_thresholds_and_tools_take_no_patient_id() -> None:
    for name, spec in SPECS.items():
        assert "patient_id" not in spec.args.model_fields, name
        assert not any(w in name for w in ("update", "delete", "set_", "grant", "write")), name
    assert SPECS["create_report"].agents == frozenset({"prepare_action"})  # drafts only, after safety


def test_executor_retries_transient_errors_and_opens_the_circuit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_tool_max_attempts", 3)
    monkeypatch.setattr(get_settings(), "agent_circuit_failures", 3)
    calls = {"n": 0}

    def flaky(cc: Any, n: int = 1) -> dict[str, Any]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("reset")
        return {"n": n}

    ex, tr = _executor({"flaky": ToolSpec("flaky", flaky, _EchoArgs, frozenset({"ml"}), lambda o: o)})
    assert ex.call("ml", "flaky", {}) == {"n": 1}
    assert [(r["attempt"], r["status"]) for r in tr.rows] == [(1, "error"), (2, "ok")]

    def down(cc: Any, n: int = 1) -> dict[str, Any]:
        raise TimeoutError("backend down")

    circuit.reset()
    ex, tr = _executor({"down": ToolSpec("down", down, _EchoArgs, frozenset({"ml"}), lambda o: o)})
    with pytest.raises(ToolError):
        ex.call("ml", "down", {})
    assert circuit.state("down") == "open"
    with pytest.raises(ToolError) as e:
        ex.call("ml", "down", {})
    assert e.value.code == "circuit_open" and tr.rows[-1]["status"] == "circuit_open"
    circuit.reset()


def test_executor_times_out_slow_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_tool_timeout_seconds", 0.2)
    monkeypatch.setattr(get_settings(), "agent_tool_max_attempts", 2)
    ex, tr = _executor(
        {"slow": ToolSpec("slow", lambda cc, n=1: time.sleep(1) or {}, _EchoArgs, frozenset({"ml"}), lambda o: o)}
    )
    with pytest.raises(ToolError) as e:
        ex.call("ml", "slow", {})
    assert e.value.code == "tool_timeout" and [r["status"] for r in tr.rows] == ["timeout", "timeout"]
    circuit.reset()


# ------------------------------------------------------------------ tracing and telemetry


def test_trace_detail_scrub_keeps_only_short_operational_values() -> None:
    out = _scrub(
        {
            "metrics": 3,
            "ok": True,
            "version": "20261113T1231Z",
            "text": "x" * 200,
            "nested": {"value": 1},
            "names": ["robust_z", "autoencoder"],
        }
    )
    assert out == {"metrics": 3, "ok": True, "version": "20261113T1231Z", "names": ["robust_z", "autoencoder"]}


def test_langsmith_tracing_is_disabled_unless_approved(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import telemetry

    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setattr(get_settings(), "langsmith_tracing_approved", False)
    assert telemetry.guard_langsmith() is True and os.environ["LANGCHAIN_TRACING_V2"] == "false"
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setattr(get_settings(), "langsmith_tracing_approved", True)
    assert telemetry.guard_langsmith() is False and os.environ["LANGCHAIN_TRACING_V2"] == "true"


def test_external_llm_is_blocked_without_processing_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agents.nodes import orchestration
    from app.core.config import Settings

    monkeypatch.setattr(Settings, "llm_is_external", property(lambda self: True))
    monkeypatch.setattr(get_settings(), "llm_external_processing_approved", False)
    allowed, note = orchestration.llm_policy(None)
    assert allowed is False and note and "external" in note
    monkeypatch.setattr(get_settings(), "llm_external_processing_approved", True)
    assert orchestration.llm_policy(None)[0] is True
