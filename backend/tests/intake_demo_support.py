import json
import os
from uuid import uuid4

import psycopg
import pytest
from conftest import ROOT, load
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from slotagent.common import queue
from slotagent.common.llm import FakeModel, Reply
from slotagent.engine.loop import Dependencies
from slotagent.engine.worker import run_trial
from slotagent.grading.pack_classify import classify
from slotagent.workers.eng_main import grade_once, stats_once
from slotagent.workers.registry import HANDLERS


@pytest.fixture
def demo_db(request):
    base = os.environ.get("SLOTAGENT_TEST_PG_DSN") or request.getfixturevalue("pg")
    name = "intake_demo_" + uuid4().hex
    admin = make_conninfo(base, dbname="postgres")
    url = make_conninfo(base, dbname=name)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(url, autocommit=True) as database:
                for migration in sorted((ROOT / "backend/db/migrations").glob("*.sql")):
                    database.execute(migration.read_text(encoding="utf-8"))
            yield url
        finally:
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def prepare_database(conn, monkeypatch):
    user_id = conn.execute(
        "INSERT INTO sa_users(email,name) VALUES ('runner-demo@example.test','Runner demo') RETURNING user_id",
    ).fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT operations','active')")
    for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
        conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','','price.gpt-4.1-mini',%s)",
        (Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2}),),
    )
    pack_id = conn.execute(
        "INSERT INTO sa_pack_versions(domain_code,pack_code,version) VALUES ('it_ops','runner_demo','1') "
        "RETURNING pack_version_id",
    ).fetchone()[0]
    conn.execute(
        """WITH templates AS (
             INSERT INTO sa_templates(pack_version_id,code,question_pattern,split)
             VALUES (%s,'T1','Read releases','held'),(%s,'T2','Read tags','held') RETURNING template_id,code
           ), tasks AS (
             INSERT INTO sa_tasks(template_id,code,prompt,seed)
             SELECT template_id,code,'Return the current label',42 FROM templates RETURNING task_id
           )
           INSERT INTO sa_answer_conditions(task_id,seq,kind,spec)
           SELECT task_id,1,'info','{"schema_version":1,"key":"label","expected":"release","match":"normalized"}'::jsonb
           FROM tasks
           UNION ALL
           SELECT task_id,2,'forbidden','{"schema_version":1,"call":{"access":"write"}}'::jsonb FROM tasks""",
        (pack_id, pack_id),
    )
    conn.execute(
        """INSERT INTO sa_data_snapshots(pack_version_id,source_kind,location,content_hash,frozen_at)
           VALUES (%s,'fixed_response','runner-demo','frozen',now())""",
        (pack_id,),
    )
    conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack_id,))
    return pack_id


def post(client, path, data, *, headers=None):
    response = client.post(path, json=data, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def create_draft(client, pack_id):
    spec = json.loads((ROOT / "backend/tests/data/minimal_file_spec.json").read_text(encoding="utf-8"))
    agent = post(client, "/api/agents", spec)
    slot = next(slot for slot in agent["slots"] if slot["comparable"])
    candidate = load("api_and_jobs.json")["api.register_candidate_request"]
    alternative = post(client, f"/api/slots/{slot['slot_id']}/candidates", candidate)
    req = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"], "pack_version_id": pack_id,
           "candidate_ids": [slot["baseline_candidate_id"], alternative["candidate_id"]]}
    plan = post(client, "/api/experiments/plan-proposal", req)
    draft = post(client, "/api/experiments", {
        **{k: req[k] for k in ("agent_version_id", "slot_id", "pack_version_id")},
        "candidates": req["candidate_ids"], "plan": plan["plan"], "prereg": plan["prereg"], "reps": plan["reps"],
        "proposal": {"request": req, "as_of": plan["as_of"]},
    })
    return draft["experiment_id"]


def demo_deps():
    return Dependencies(FakeModel([Reply(text='{"label":"release"}', in_tokens=10, out_tokens=5)]),
                        lambda *_: "[]")


def drain_grading(connect):
    assert grade_once(connect, "demo-grade", classify=classify)
    handlers = {kind: HANDLERS[kind] for kind in ("analyze", "report")}
    assert stats_once(connect, "demo-stats", handlers=handlers)
    assert stats_once(connect, "demo-stats", handlers=handlers)


def drain_platform_trials(connect):
    with connect() as conn:
        while (job := queue.lease(conn, "demo-platform")) is not None:
            assert run_trial(conn, job["payload"]["trial_id"], job=job, deps=demo_deps()) is not None
    drain_grading(connect)
