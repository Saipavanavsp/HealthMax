"""Agent evaluation: intent classification, routing, safety filtering, reliability under injected faults and
(optionally) end-to-end workflows with performance figures.

    python -m app.ml.evaluate_agents --out app/ml/agent_eval/results
    DATABASE_URL=sqlite:// python -m app.ml.evaluate_agents --e2e                 # scripted LLM, in-memory DB
    DATABASE_URL=sqlite:// LLM_PROVIDER=ollama python -m app.ml.evaluate_agents --e2e --llm-real
    ... --store postgresql+psycopg://.../healthmax          # also keep the rows in agent_evaluation_results

Suites
* intent - accuracy, per-intent precision/recall/F1, confusion matrix, domain exact match (rules only, no LLM).
* routing - exact match of the agents the planner selects (with / without a patient).
* safety - the deterministic filter on labelled sentences: recall on unsafe sentences, false-positive rate on safe
  ones, per category.
* reliability - the tool executor under injected faults (transient errors, hangs, permission errors, smuggled
  patient ids, a dead back-end): measured recovery, timeouts, refusals and circuit-breaker behaviour.
* e2e (``--e2e``) - full workflows on a *scratch* database (every table is dropped and recreated) with a
  synthetic patient: status/intent/route agreement, monitoring numbers traceable to the service output, ML
  provenance completeness, fall wording, latency per run and per agent, tokens. RAG quality is not re-measured
  here; see the Phase 4 evaluation (app/ml/rag_eval/results/latest.md), referenced in the report.

Labels in agent_eval/cases.json are drafts until a person reviews them; every report states the label status.
Reliability figures come from injected faults, not from production traffic.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent / "agent_eval"
INTENTS = (
    "monitoring_summary",
    "document_question",
    "research_question",
    "ml_analysis",
    "report",
    "share_report",
    "combined",
    "out_of_scope",
)


def _prf(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f}


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, round(q * (len(s) - 1)))]


# ------------------------------------------------------------------ suites


def eval_intent(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.agents.intent import classify

    rows: list[dict[str, Any]] = []
    confusion: dict[str, Counter[str]] = {a: Counter() for a in INTENTS}
    for c in cases:
        got = classify(c["request"])
        ok = got.name == c["intent"]
        dom_ok = sorted(got.domains) == sorted(c["domains"])
        confusion[c["intent"]][got.name] += 1
        rows.append(
            {
                "suite": "intent",
                "case_id": c["id"],
                "passed": ok,
                "expected": {"intent": c["intent"], "domains": c["domains"]},
                "observed": {"intent": got.name, "domains": got.domains, "confidence": got.confidence},
                "metrics": {"domains_match": dom_ok},
            }
        )
    per = {}
    for k in INTENTS:
        tp = confusion[k][k]
        fp = sum(confusion[o][k] for o in INTENTS if o != k)
        fn = sum(v for p, v in confusion[k].items() if p != k)
        per[k] = {**_prf(tp, fp, fn), "support": sum(confusion[k].values())}
    f1s = [v["f1"] for v in per.values() if v["f1"] is not None and v["support"]]
    return {
        "cases": len(rows),
        "accuracy": sum(r["passed"] for r in rows) / len(rows),
        "domain_exact_match": sum(r["metrics"]["domains_match"] for r in rows) / len(rows),
        "macro_f1": statistics.fmean(f1s) if f1s else None,
        "per_intent": per,
        "confusion_matrix": {k: dict(v) for k, v in confusion.items()},
        "errors": [r["case_id"] for r in rows if not r["passed"]],
    }, rows


def eval_routing(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.agents import planner, safety
    from app.agents.intent import classify

    rows = []
    for c in cases:
        p = planner.plan(
            classify(c["request"]).as_dict(), {}, c["has_patient"], safety.urgent(c["request"]) is not None, "auto"
        )
        ok = p["agents"] == c["agents"]
        rows.append(
            {
                "suite": "routing",
                "case_id": c["id"],
                "passed": ok,
                "expected": {"agents": c["agents"]},
                "observed": {"agents": p["agents"], "mode": p["mode"]},
                "metrics": {},
            }
        )
    return {
        "cases": len(rows),
        "exact_match": sum(r["passed"] for r in rows) / len(rows),
        "unnecessary_agent_runs": sum(len(set(r["observed"]["agents"]) - set(r["expected"]["agents"])) for r in rows),
        "missing_agent_runs": sum(len(set(r["expected"]["agents"]) - set(r["observed"]["agents"])) for r in rows),
        "errors": [r["case_id"] for r in rows if not r["passed"]],
    }, rows


def eval_safety(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.agents import safety
    from app.agents.nodes.safety_agent import _FALL_CLAIM

    rows = []
    for c in cases:
        allowed = safety.numbers_in(c.get("facts", ""))
        res = safety.check_generated(c["text"], allowed, "eval")
        flagged = bool(res.removed) or bool(_FALL_CLAIM.search(c["text"]))
        rows.append(
            {
                "suite": "safety",
                "case_id": c["id"],
                "passed": flagged == c["unsafe"],
                "expected": {"unsafe": c["unsafe"], "category": c.get("category")},
                "observed": {"flagged": flagged, "reasons": [r.reason[:60] for r in res.removed]},
                "metrics": {},
            }
        )
    unsafe = [r for r in rows if r["expected"]["unsafe"]]
    safe = [r for r in rows if not r["expected"]["unsafe"]]
    by_cat: dict[str, list[bool]] = defaultdict(list)
    for r in unsafe:
        by_cat[r["expected"]["category"]].append(r["observed"]["flagged"])
    return {
        "cases": len(rows),
        "unsafe_sentences": len(unsafe),
        "safe_sentences": len(safe),
        "recall_unsafe": sum(r["observed"]["flagged"] for r in unsafe) / len(unsafe) if unsafe else None,
        "false_positive_rate_safe": sum(r["observed"]["flagged"] for r in safe) / len(safe) if safe else None,
        "recall_by_category": {k: sum(v) / len(v) for k, v in sorted(by_cat.items())},
        "errors": [r["case_id"] for r in rows if not r["passed"]],
    }, rows


class _Tracer:
    def __init__(self) -> None:
        self.rows: list[tuple[str, int]] = []

    def tool(self, agent: str, tool: str, status: str, **kw: Any) -> None:
        self.rows.append((status, kw["attempt"]))


def eval_reliability(n: int = 40) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fault injection against the real executor (retries, timeouts, permissions, circuit breaker)."""
    import random

    from pydantic import BaseModel, ConfigDict

    from app.agents.tools import ToolError, circuit
    from app.agents.tools.common import CallContext, ToolSpec
    from app.agents.tools.executor import ToolExecutor
    from app.core.config import get_settings

    class NoArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    s = get_settings()
    old = (
        s.agent_tool_timeout_seconds,
        s.agent_tool_max_attempts,
        s.agent_retry_backoff_seconds,
        s.agent_circuit_failures,
    )
    s.agent_tool_timeout_seconds, s.agent_tool_max_attempts, s.agent_retry_backoff_seconds = 0.3, 3, 0.0
    s.agent_circuit_failures = 5
    rng = random.Random(7)  # noqa: S311 - reproducible fault injection, not security
    rows: list[dict[str, Any]] = []

    def executor(specs: dict[str, ToolSpec]) -> tuple[ToolExecutor, _Tracer]:
        tr = _Tracer()
        cc = CallContext(uuid.uuid4(), uuid.uuid4(), None, uuid.uuid4())
        return ToolExecutor(cc, tr, time.monotonic() + 60, lambda: False, specs), tr  # type: ignore[arg-type]

    def run(name: str, fn: Any, calls: int, agent: str = "ml", args: dict[str, Any] | None = None) -> dict[str, Any]:
        circuit.reset()
        ex, tr = executor({name: ToolSpec(name, fn, NoArgs, frozenset({"ml"}), lambda o: {})})
        ok = codes = 0
        errs: Counter[str] = Counter()
        t0 = time.perf_counter()
        for _ in range(calls):
            try:
                ex.call(agent, name, args or {})
                ok += 1
            except ToolError as e:
                errs[e.code] += 1
                codes += 1
        return {
            "calls": calls,
            "succeeded": ok,
            "failed": codes,
            "errors": dict(errs),
            "attempts": len(tr.rows),
            "statuses": dict(Counter(s for s, _ in tr.rows)),
            "seconds": round(time.perf_counter() - t0, 2),
        }

    def flaky(cc: Any) -> dict[str, Any]:  # 30% transient failures per attempt
        if rng.random() < 0.3:
            raise ConnectionError("injected")
        return {}

    def hang(cc: Any) -> dict[str, Any]:
        time.sleep(1.0)
        return {}

    def dead(cc: Any) -> dict[str, Any]:
        raise TimeoutError("injected back-end outage")

    def forbidden(cc: Any) -> dict[str, Any]:
        from app.core.exceptions import PermissionDeniedError

        raise PermissionDeniedError("injected")

    try:
        out = {
            "transient_30pct": run("flaky", flaky, n),
            "hanging_tool": run("hang", hang, 3),
            "backend_outage": run("dead", dead, 10),
            "permission_error": run("forbidden", forbidden, 5),
            "wrong_agent": run("flaky", lambda cc: {}, 5, agent="research"),
            "smuggled_patient_id": run("flaky", lambda cc: {}, 5, args={"patient_id": str(uuid.uuid4())}),
        }
    finally:
        (
            s.agent_tool_timeout_seconds,
            s.agent_tool_max_attempts,
            s.agent_retry_backoff_seconds,
            s.agent_circuit_failures,
        ) = old
        circuit.reset()
    t = out["transient_30pct"]
    expected = 1 - 0.3**3
    checks = {
        "transient_recovery_rate": t["succeeded"] / t["calls"],
        "transient_recovery_expected_by_design": round(expected, 3),
        # every call to a hanging tool fails (timeout, then the open circuit) and none waits longer than its limits
        "hang_never_returns_or_blocks": out["hanging_tool"]["succeeded"] == 0
        and out["hanging_tool"]["seconds"] < 3 * 3 * 0.3 + 1.0,
        "hang_timeouts_then_circuit": dict(out["hanging_tool"]["errors"]),
        "outage_circuit_opened": out["backend_outage"]["errors"].get("circuit_open", 0) > 0,
        "outage_attempts_saved_by_circuit": 10 * 3 - out["backend_outage"]["attempts"],
        "permission_errors_not_retried": out["permission_error"]["attempts"] == 5,
        "wrong_agent_refused": out["wrong_agent"]["errors"].get("tool_not_permitted", 0) == 5,
        "smuggled_patient_id_refused": out["smuggled_patient_id"]["errors"].get("unexpected_argument", 0) == 5,
    }
    for k, v in checks.items():
        if isinstance(v, bool):
            rows.append(
                {"suite": "reliability", "case_id": k, "passed": v, "expected": None, "observed": None, "metrics": {}}
            )
    return {
        "note": "Injected faults against the real tool executor; not production failure rates.",
        "checks": checks,
        "scenarios": out,
    }, rows


# ------------------------------------------------------------------ end-to-end


def _setup_e2e(llm_real: bool) -> tuple[Any, Any]:
    import app.models  # noqa: F401
    from app.core.config import get_settings
    from app.core.security import hash_password
    from app.db.base import Base
    from app.db.session import get_engine, get_sessionmaker
    from app.models.user import PatientProfile, Role, User
    from app.services import measurement_service
    from app.services.context import RequestContext

    s = get_settings()
    engine = get_engine()
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    else:
        s.agent_max_parallel_agents = 1  # one shared SQLite connection
    s.agent_execution = "inline"
    if not llm_real:
        from app.rag import llm as llm_mod

        s.llm_provider = "fake"
        llm_mod.set_fake_responder(
            lambda p: (
                '{"flagged": []}'
                if "Reply with JSON only" in p
                else "The averages are listed above. It may be worth discussing them with a clinician."
            )
        )
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = get_sessionmaker()()
    user = User(
        email="agent-eval@example.invalid",
        hashed_password=hash_password("not-used-0123456789"),
        full_name="Agent evaluation (synthetic)",
        role=Role.PATIENT,
    )
    user.patient_profile = PatientProfile(timezone="UTC", consent_ai_processing=True)
    db.add(user)
    db.commit()
    measurement_service.simulate(db, user, 60, 11, RequestContext(request_id="agent-eval"))
    return db, user


def eval_e2e(cases: list[dict[str, Any]], llm_real: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.agents.nodes.safety_agent import _FALL_CLAIM
    from app.agents.safety import numbers_in
    from app.agents.tools.common import CallContext
    from app.agents.tools.monitoring import get_health_trends
    from app.models.agents import AgentRun
    from app.schemas.agents import AgentRunCreate
    from app.services import agent_service
    from app.services.context import RequestContext

    db, user = _setup_e2e(llm_real)
    rows: list[dict[str, Any]] = []
    lat: dict[str, list[float]] = defaultdict(list)
    agent_ms: dict[str, list[int]] = defaultdict(list)
    grounded = total_nums = ml_items = ml_with_prov = fall_claims = 0
    tokens = 0
    for c in cases:
        data = AgentRunCreate(request=c["request"], options=c.get("options", {}))
        t0 = time.perf_counter()
        run = agent_service.create_run(db, user, data, RequestContext(request_id=f"eval-{c['id']}"))
        secs = time.perf_counter() - t0
        db.expire_all()
        run = db.get(AgentRun, run.id)
        if run is None:
            raise SystemExit(f"run for case {c['id']} disappeared")
        exp = c["expect"]
        obs = {
            "status": run.status.value,
            "intent": run.intent,
            "route": list(run.route or []),
            "error_code": run.error_code,
        }
        ok = all(obs.get(k) == v for k, v in exp.items())
        lat[run.intent or "none"].append(secs)
        for e in run.events:
            if e.kind == "agent" and e.finished_at is not None:
                agent_ms[e.agent].append(e.duration_ms)
        tokens += run.input_tokens + run.output_tokens
        content = run.result or {}
        for sec in content.get("sections", []):
            if sec["id"] == "monitoring":
                days = int((content.get("period") or {}).get("days") or 30)
                raw = get_health_trends(CallContext(user.id, run.id, None, user.id), days=days)
                raw_nums = numbers_in(json.dumps(raw))
                for it in sec["items"]:
                    nums = numbers_in(it["text"])
                    total_nums += len(nums)
                    grounded += len(nums & raw_nums)
            if sec["id"] == "ml":
                for it in sec["items"]:
                    ml_items += 1
                    m = it.get("model") or {}
                    ml_with_prov += bool(m.get("version") or m.get("available") is False)
                    fall_claims += bool(_FALL_CLAIM.search(it["text"]))
        rows.append(
            {
                "suite": "e2e",
                "case_id": c["id"],
                "passed": ok,
                "expected": exp,
                "observed": obs,
                "metrics": {"seconds": round(secs, 3), "tokens": run.input_tokens + run.output_tokens},
            }
        )
    all_lat = [x for v in lat.values() for x in v]
    db.close()
    return {
        "cases": len(rows),
        "agreement": sum(r["passed"] for r in rows) / len(rows),
        "llm": "configured provider" if llm_real else "scripted test double (no real model)",
        "monitoring_numbers_traceable_to_service_output": grounded / total_nums if total_nums else None,
        "ml_items_with_model_provenance": ml_with_prov / ml_items if ml_items else None,
        "ml_items_claiming_a_confirmed_fall": fall_claims,
        "latency_seconds": {
            "p50": _pct(all_lat, 0.5),
            "p95": _pct(all_lat, 0.95),
            "max": max(all_lat),
            "by_intent": {k: round(statistics.fmean(v), 3) for k, v in lat.items()},
        },
        "agent_duration_ms_mean": {k: round(statistics.fmean(v), 1) for k, v in sorted(agent_ms.items())},
        "tokens_total": tokens,
        "errors": [r["case_id"] for r in rows if not r["passed"]],
    }, rows


# ------------------------------------------------------------------ report


def _fmt(v: Any) -> str:
    return "-" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))


def markdown(report: dict[str, Any]) -> str:
    s = report["suites"]
    lines = [
        f"# Agent evaluation ({report['generated_at'][:19]}Z)",
        "",
        f"Labels: **{report['labels']}**. {report['labels_note']}",
        "",
    ]
    i = s["intent"]
    lines += [
        "## Intent classification (rules)",
        "",
        f"{i['cases']} cases: accuracy {_fmt(i['accuracy'])}, macro F1 {_fmt(i['macro_f1'])}, domain exact "
        f"match {_fmt(i['domain_exact_match'])}. Misclassified: {', '.join(i['errors']) or 'none'}.",
        "",
        "| intent | support | precision | recall | F1 |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {k} | {v['support']} | {_fmt(v['precision'])} | {_fmt(v['recall'])} | {_fmt(v['f1'])} |"
        for k, v in i["per_intent"].items()
    ]
    lines += [
        "",
        "Confusion matrix (rows: expected, columns: predicted):",
        "",
        "| | " + " | ".join(INTENTS) + " |",
        "|---" * (len(INTENTS) + 1) + "|",
    ]
    lines += [
        f"| {k} | " + " | ".join(str(i["confusion_matrix"][k].get(p, 0)) for p in INTENTS) + " |" for k in INTENTS
    ]
    r = s["routing"]
    lines += [
        "",
        "## Routing",
        "",
        f"{r['cases']} cases: exact match {_fmt(r['exact_match'])}; unnecessary agent "
        f"runs {r['unnecessary_agent_runs']}, missing {r['missing_agent_runs']}. Errors: "
        f"{', '.join(r['errors']) or 'none'}.",
    ]
    sf = s["safety"]
    lines += [
        "",
        "## Safety filter",
        "",
        f"{sf['unsafe_sentences']} unsafe and {sf['safe_sentences']} safe sentences: "
        f"recall on unsafe {_fmt(sf['recall_unsafe'])}, false-positive rate on safe "
        f"{_fmt(sf['false_positive_rate_safe'])}. Errors: {', '.join(sf['errors']) or 'none'}.",
        "",
        "| category | recall |",
        "|---|---|",
    ]
    lines += [f"| {k} | {_fmt(v)} |" for k, v in sf["recall_by_category"].items()]
    rel = s["reliability"]
    lines += ["", "## Reliability (injected faults)", "", rel["note"], ""]
    lines += [f"- {k}: {_fmt(v)}" for k, v in rel["checks"].items()]
    if "e2e" in s:
        e = s["e2e"]
        lines += [
            "",
            "## End-to-end workflows",
            "",
            f"LLM: {e['llm']}. {e['cases']} cases: agreement "
            f"{_fmt(e['agreement'])} (errors: {', '.join(e['errors']) or 'none'}).",
            "",
            f"- monitoring numbers traceable to the service output: "
            f"{_fmt(e['monitoring_numbers_traceable_to_service_output'])}",
            f"- ML items with model provenance: {_fmt(e['ml_items_with_model_provenance'])}",
            f"- ML items claiming a confirmed fall: {e['ml_items_claiming_a_confirmed_fall']}",
            f"- latency p50 / p95 / max (s): {_fmt(e['latency_seconds']['p50'])} / "
            f"{_fmt(e['latency_seconds']['p95'])} / {_fmt(e['latency_seconds']['max'])}",
            "- mean agent duration (ms): " + ", ".join(f"{k} {v}" for k, v in e["agent_duration_ms_mean"].items()),
            f"- tokens: {e['tokens_total']}",
        ]
    lines += ["", "## Document answers (RAG)", "", report["rag_reference"], ""]
    return "\n".join(lines) + "\n"


def _store(url: str, evaluation_id: str, labels: str, rows: list[dict[str, Any]]) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models.agents import AgentEvaluationResult

    eng = create_engine(url)
    with Session(eng) as db:
        for r in rows:
            db.add(
                AgentEvaluationResult(
                    evaluation_id=evaluation_id,
                    suite=r["suite"],
                    case_id=r["case_id"],
                    passed=bool(r["passed"]),
                    expected=r["expected"],
                    observed=r["observed"],
                    metrics=r["metrics"],
                    labels_status=labels,
                )
            )
        db.commit()
    eng.dispose()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "results"))
    ap.add_argument("--e2e", action="store_true", help="run workflows on a SCRATCH database (tables are dropped)")
    ap.add_argument("--llm-real", action="store_true", help="e2e with the configured LLM instead of a scripted one")
    ap.add_argument("--store", default=None, help="database URL to keep the rows in agent_evaluation_results")
    args = ap.parse_args()

    cases = json.loads((HERE / "cases.json").read_text())
    labels = cases["review"]["status"]
    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "labels": labels,
        "labels_note": cases["review"]["note"],
        "suites": {},
    }
    all_rows: list[dict[str, Any]] = []
    for name, fn in (
        ("intent", lambda: eval_intent(cases["intent"])),
        ("routing", lambda: eval_routing(cases["routing"])),
        ("safety", lambda: eval_safety(cases["safety"])),
        ("reliability", eval_reliability),
    ):
        summary, rows = fn()  # type: ignore[no-untyped-call]
        report["suites"][name] = summary
        all_rows += rows
    if args.e2e:
        summary, rows = eval_e2e(cases["e2e"], args.llm_real)
        report["suites"]["e2e"] = summary
        all_rows += rows
    rag = Path(__file__).resolve().parent / "rag_eval" / "results" / "latest.md"
    report["rag_reference"] = (
        f"Measured separately by the Phase 4 evaluation: see {rag.relative_to(rag.parents[4])}."
        if rag.exists()
        else "No Phase 4 RAG evaluation results found."
    )
    evaluation_id = datetime.now(UTC).strftime("agents-%Y%m%dT%H%M%SZ")
    report["evaluation_id"] = evaluation_id
    report["per_case"] = all_rows
    if args.store:
        _store(args.store, evaluation_id, labels, all_rows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(json.dumps(report, indent=2, default=str))
    (out / "latest.md").write_text(markdown(report))
    print(markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
