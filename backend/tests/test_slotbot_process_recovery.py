"""Abrupt API process exits against a disposable, persistent PostgreSQL fixture."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse
from uuid import uuid4

import psycopg
from conftest import ROOT
from eng_orch_fakes import FakeBrain
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_stats_analyze import bigger as bigger

from slotagent.api import eng_app, intake_chat
from slotagent.chatbot import history
from slotagent.orchestrator import graph, runtime
from slotagent.orchestrator.http import HttpBackend
from slotagent.reports import build as build_report
from slotagent.stats.analyze import analyze

CRASH = 73


def _assert_disposable(url: str) -> None:
    options = conninfo_to_dict(url)
    # Never permit the process-kill harness to point at a shared DB.
    assert options.get("host") in {"127.0.0.1", "localhost", "::1"} or urlparse(url).hostname in {"127.0.0.1", "localhost", "::1"}
    assert options["dbname"].startswith("eng_core_")


def _worker() -> None:
    request = json.load(sys.stdin)
    url = os.environ["DATABASE_URL"]
    _assert_disposable(url)
    app = eng_app.create_app(connect=lambda: psycopg.connect(url, autocommit=True))
    client = TestClient(app, raise_server_exceptions=False)

    @contextmanager
    def session(user_id):
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("SELECT pg_advisory_lock(hashtextextended('slotagent:web-chat', %s))", (user_id,))
            with runtime.checkpointer(url) as saver:
                yield conn, graph.build(HttpBackend(client), FakeBrain()).compile(checkpointer=saver)

    intake_chat._session = session
    if request["crash"] == "history":
        original = history.record_turn

        def kill_after_history(*args, **kwargs):
            original(*args, **kwargs)
            # History rows exist inside the outer transaction, but have not been
            # committed. os._exit bypasses cleanup, exception handlers and finally.
            os._exit(CRASH)

        history.record_turn = kill_after_history
    if request["crash"] == "draft":
        original_create = HttpBackend.create_experiment

        def kill_after_draft(self, req, create_key):
            original_create(self, req, create_key)
            # The actual product API has committed the draft; the graph's next
            # checkpoint and the request journal's completion have not.
            os._exit(CRASH)

        HttpBackend.create_experiment = kill_after_draft
    kwargs = {"json": request["body"]} if request["body"] is not None else {}
    response = client.request(request["method"], request["path"], **kwargs)
    print(json.dumps({"pid": os.getpid(), "status": response.status_code, "body": response.json()}, ensure_ascii=True))


def _proc(engine_db, owner, path, body=None, *, method="POST", crash=None, expected_status=200):
    _assert_disposable(engine_db)
    options = conninfo_to_dict(engine_db)
    database = quote(options.pop("dbname"), safe="")
    url = f"postgresql:///{database}?{urlencode(options)}"
    # Allow only OS runtime paths and the ephemeral DB config. No LLM/OAuth keys.
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "SYSTEMDRIVE", "COMSPEC", "TIKTOKEN_CACHE_DIR"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(DATABASE_URL=url, SLOTAGENT_USER_ID=str(owner), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    child = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                           input=json.dumps({"path": path, "body": body, "method": method, "crash": crash}),
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=90)
    if crash:
        assert child.returncode == CRASH, (child.returncode, child.stderr, child.stdout)
        return None
    assert child.returncode == 0, (child.returncode, child.stderr, child.stdout)
    output = json.loads(child.stdout.strip().splitlines()[-1])
    assert output["status"] == expected_status, output
    return output["body"]


def test_slotbot_restart_recovers_history_and_approval(bigger, engine_db):
    conn, build = bigger

    def outcome(label, template, task, rep):
        if label == "A":
            return {"success": rep == 0, "cost": 10}
        if label == "B":
            return {"success": True, "cost": 4}
        return {"success": False, "forbidden": (template, task, rep) == (5, 1, 1)}

    analysis_id = analyze(conn, build(outcome))
    experiment_id, owner = conn.execute(
        "SELECT experiment_id,created_by FROM sa_analyses JOIN sa_experiments USING(experiment_id) WHERE analysis_id=%s",
        (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    if not conn.execute("SELECT 1 FROM sa_settings WHERE key='power'").fetchone():
        for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
            conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))

    def messages(thread):
        return _proc(engine_db, owner, f"/api/chat/history/{thread}", method="GET")["messages"]

    def pending():
        return _proc(engine_db, owner, "/api/chat/history/pending", method="GET")["pending"]

    def count_experiments():
        return conn.execute("SELECT count(*) FROM sa_experiments WHERE created_by=%s", (owner,)).fetchone()[0]

    # First child exits normally; the next child recovers the same persisted context.
    first = _proc(engine_db, owner, "/api/chat/ask", {"text": "후보 B 비용", "experiment_id": experiment_id})
    thread = first["thread_id"]
    second = _proc(engine_db, owner, "/api/chat/ask", {"text": "아까 그 후보는?", "thread_id": thread})
    assert second["candidates"] == ["B"]
    assert second["sections"][0]["data"] == first["sections"][0]["data"]
    assert len(messages(thread)) == 6

    # Crash while the audit transaction is open. Pending intent and checkpoint
    # must survive, partial history must roll back; repeated replay writes once.
    request_id = uuid4().hex
    body = {"text": "후보 C 비용", "thread_id": thread, "request_id": request_id}
    _proc(engine_db, owner, "/api/chat/ask", body, crash="history")
    assert any(item["request_id"] == request_id for item in pending())
    assert len(messages(thread)) == 6
    recovered = _proc(engine_db, owner, f"/api/chat/history/recover/{request_id}")
    assert recovered["candidates"] == ["C"]
    assert _proc(engine_db, owner, "/api/chat/ask", body) == recovered
    assert len(messages(thread)) == 9
    assert not pending()

    # Real product API and fake planning LLM. Kill after goal approval, then
    # after draft creation + checkpoint, and recover each from a fresh process.
    agent_version_id, slot_id, pack_version_id = conn.execute(
        "SELECT agent_version_id,slot_id,pack_version_id FROM sa_experiments WHERE experiment_id=%s", (experiment_id,),
    ).fetchone()
    started = _proc(engine_db, owner, "/api/chat/threads", {"text": "비용 절감", "agent_version_id": agent_version_id,
                                                            "slot_id": slot_id, "pack_version_id": pack_version_id})
    approval = f"/api/chat/threads/{started['thread_id']}/answers"
    initial_count = count_experiments()
    goal = {"kind": "goal", "action": "approve"}
    _proc(engine_db, owner, approval, goal, crash="history")
    assert len(pending()) == 1
    plan = _proc(engine_db, owner, approval, goal)["pending"]
    assert plan["kind"] == "plan" and count_experiments() == initial_count, plan
    plan_body = {"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}
    _proc(engine_db, owner, approval, plan_body, crash="history")
    assert count_experiments() == initial_count + 1 and len(pending()) == 1
    draft = _proc(engine_db, owner, approval, plan_body)
    assert draft["pending"]["kind"] == "draft"
    assert _proc(engine_db, owner, approval, plan_body) == draft
    assert count_experiments() == initial_count + 1
    assert sum(row["function_name"] == "create_experiment" for row in messages(started["thread_id"])) == 1
    assert not pending()
    print("PASS: fresh process, rollback, question/goal/plan recovery, one draft and one audit record")

    # Kill after the product DB commits, but before the graph saves that result.
    # The request remains detectably pending and the retry must not create a duplicate.
    start2 = _proc(engine_db, owner, "/api/chat/threads", {"text": "비용 절감", "agent_version_id": agent_version_id,
                                                           "slot_id": slot_id, "pack_version_id": pack_version_id})
    approval2 = f"/api/chat/threads/{start2['thread_id']}/answers"
    plan2 = _proc(engine_db, owner, approval2, goal)["pending"]
    plan_body2 = {"kind": "plan", "action": "approve", "approval_hash": plan2["hash"]}
    before2 = count_experiments()
    _proc(engine_db, owner, approval2, plan_body2, crash="draft")
    assert count_experiments() == before2 + 1
    assert len(pending()) == 1
    recovered2 = _proc(engine_db, owner, approval2, plan_body2)
    assert recovered2["pending"]["kind"] == "draft"
    assert count_experiments() == before2 + 1
    assert not pending()
    assert sum(row["function_name"] == "create_experiment" for row in messages(start2["thread_id"])) == 1
    assert _proc(engine_db, owner, approval2, plan_body2) == recovered2
    print("PASS: crash before graph checkpoint; same draft and exactly one audit record")


if __name__ == "__main__":
    _worker()
