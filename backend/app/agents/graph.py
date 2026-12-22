"""LangGraph workflow definition and checkpoint persistence.

    START -> authorize --(denied)--------------------------------------------------------------> finalize
                 |
           classify_intent -> plan --(fan-out, one parallel step)--> monitoring | ml | document | research
                                  \\--(no data agents)--> aggregate <-------------------------------/
    aggregate (deferred: waits for every branch) -> report -> safety
    safety --(retry: regenerate overview once)--> report
           --(rejected)--> finalize          --(passed)--> prepare_action
    prepare_action --(approval needed)--> human_approval (interrupt) -> finalize -> END
                   \\---------------------------------------------------------> finalize

Checkpoints are written after every step. With PostgreSQL they survive restarts, so a paused (awaiting approval)
or interrupted workflow resumes from its last completed step. With SQLite (tests, quick local runs) an in-memory
saver is used. Checkpoints contain the workflow state (which includes health data), so they are deleted as soon
as a run reaches a final state; the result and trace stay in ``agent_runs`` / ``agent_run_events``.
"""

from __future__ import annotations

import threading
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy
from sqlalchemy.exc import OperationalError

from app.agents import nodes
from app.agents.nodes import actions, orchestration, safety_agent
from app.agents.state import AgentState
from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("app.agents")

_lock = threading.Lock()
_saver: BaseCheckpointSaver[Any] | None = None
_pool: Any = None
_graph: CompiledStateGraph[Any, Any, Any, Any] | None = None

# Node-level retries cover infrastructure hiccups inside a node (e.g. a dropped database connection while
# writing a trace row). Tool calls have their own retry loop with per-attempt tracing (see tools/executor.py).
_NODE_RETRY = RetryPolicy(max_attempts=2, initial_interval=0.2, retry_on=OperationalError)


def _postgres_conninfo(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _checkpoint_schema_current(pool: Any, migrations: int) -> bool:
    """True when the LangGraph checkpoint tables exist at the latest migration (read-only check)."""
    with pool.connection() as conn:
        exists = conn.execute("SELECT to_regclass('checkpoint_migrations') IS NOT NULL AS ok").fetchone()
        if not exists or not exists["ok"]:
            return False
        row = conn.execute("SELECT max(v) AS v FROM checkpoint_migrations").fetchone()
        return row is not None and row["v"] is not None and int(row["v"]) >= migrations - 1


def prepare_schema() -> None:
    """Create or migrate the checkpoint tables (run by the migration step as the schema owner)."""
    s = get_settings()
    if not s.database_url.startswith("postgresql"):
        return
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg import connect
    from psycopg.rows import dict_row

    with connect(_postgres_conninfo(s.database_url), autocommit=True, row_factory=dict_row) as conn:
        PostgresSaver(conn).setup()  # type: ignore[arg-type]


def close() -> None:
    """Close the checkpoint connection pool (graceful shutdown). The compiled graph is dropped with its saver."""
    reset()


def checkpointer() -> BaseCheckpointSaver[Any]:
    global _saver, _pool
    with _lock:
        if _saver is not None:
            return _saver
        s = get_settings()
        use_pg = s.agent_checkpointer == "postgres" or (
            s.agent_checkpointer == "auto" and s.database_url.startswith("postgresql")
        )
        if use_pg:
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            _pool = ConnectionPool(
                conninfo=_postgres_conninfo(s.database_url),
                min_size=1,
                max_size=8,
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": 0,
                    "row_factory": dict_row,
                    "connect_timeout": s.db_connect_timeout_seconds,
                },
                # Validate on checkout: after a PostgreSQL restart a pooled connection is dead, and the next workflow
                # failed with AdminShutdown (Phase 7 recovery finding P7-20).
                check=ConnectionPool.check_connection,
                open=True,
            )
            saver = PostgresSaver(_pool)  # type: ignore[arg-type]
            # setup() always issues CREATE TABLE IF NOT EXISTS, which a least-privilege runtime role may not run.
            # The migration step (python -m app.cli prepare-runtime, as the schema owner) creates the tables; at
            # runtime setup() runs only when they are missing or behind.
            if not _checkpoint_schema_current(_pool, len(saver.MIGRATIONS)):
                try:
                    saver.setup()
                except Exception as exc:
                    raise RuntimeError(
                        "Agent checkpoint tables are missing or out of date and this database role cannot create them. "
                        "Run `python -m app.cli prepare-runtime` as the schema owner (the migration role)."
                    ) from exc
            _saver = saver
            log.info("agents.checkpointer", kind="postgres")
        else:
            _saver = InMemorySaver()
            log.info("agents.checkpointer", kind="memory")
        return _saver


def build() -> StateGraph[Any, Any, Any, Any]:
    g: StateGraph[Any, Any, Any, Any] = StateGraph(AgentState)
    g.add_node("authorize", orchestration.authorize, retry_policy=_NODE_RETRY)
    g.add_node("classify_intent", orchestration.classify_intent, retry_policy=_NODE_RETRY)
    g.add_node("plan", orchestration.plan_tasks, retry_policy=_NODE_RETRY)
    for name, fn in nodes.DATA_AGENTS.items():
        g.add_node(name, fn, retry_policy=_NODE_RETRY)
    g.add_node("aggregate", orchestration.aggregate, defer=True)
    g.add_node("report", orchestration.report, retry_policy=_NODE_RETRY)
    g.add_node("safety", safety_agent.safety_node)  # no retry policy: a failure fails closed
    g.add_node("prepare_action", actions.prepare_action, retry_policy=_NODE_RETRY)
    g.add_node("human_approval", actions.human_approval)
    g.add_node("finalize", actions.finalize, retry_policy=_NODE_RETRY)

    g.add_edge(START, "authorize")
    g.add_conditional_edges("authorize", orchestration.after_authorize, ["classify_intent", "finalize"])
    g.add_edge("classify_intent", "plan")
    g.add_conditional_edges("plan", orchestration.route_after_plan, [*nodes.DATA_AGENTS, "aggregate", "finalize"])
    for name in nodes.DATA_AGENTS:
        g.add_edge(name, "aggregate")
    g.add_edge("aggregate", "report")
    g.add_edge("report", "safety")
    g.add_conditional_edges("safety", orchestration.route_after_safety, ["report", "prepare_action", "finalize"])
    g.add_conditional_edges("prepare_action", actions.route_after_prepare, ["human_approval", "finalize"])
    g.add_edge("human_approval", "finalize")
    g.add_edge("finalize", END)
    return g


def graph() -> CompiledStateGraph[Any, Any, Any, Any]:
    global _graph
    saver = checkpointer()
    with _lock:
        if _graph is None:
            _graph = build().compile(checkpointer=saver)
        return _graph


def mermaid() -> str:
    return build().compile().get_graph().draw_mermaid()


def delete_thread(run_id: str) -> None:
    try:
        checkpointer().delete_thread(run_id)
    except Exception as exc:  # noqa: BLE001 - best effort; never fail a request over cleanup
        log.warning("agents.checkpoint_delete_failed", run_id=run_id, error_type=type(exc).__name__)


def reset() -> None:
    """Tests: drop the cached graph and saver (e.g. after changing settings)."""
    global _saver, _graph, _pool
    with _lock:
        _graph = None
        _saver = None
        if _pool is not None:
            _pool.close()
            _pool = None
