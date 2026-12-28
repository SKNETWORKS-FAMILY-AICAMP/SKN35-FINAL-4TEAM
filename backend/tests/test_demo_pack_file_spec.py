"""Published file examples must work with the real practice pack, not only tiny synthetic packs."""

import base64
import json
from contextlib import nullcontext

import httpx
import psycopg
import yaml
from conftest import ROOT
from fastapi.testclient import TestClient
from intake_demo_support import demo_db as demo_db
from intake_demo_support import post

from slotagent.api.eng_app import create_app
from slotagent.common import checks, contracts
from slotagent.intake import github_spec
from slotagent.packs.loader import load_pack

PACK = ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
EXAMPLES = ROOT / "frontend/public/examples"


def test_published_manifest_matches_real_practice_tools_and_scope():
    request = json.loads((EXAMPLES / "agent-spec.json").read_text(encoding="utf-8"))
    assert yaml.safe_load((EXAMPLES / "agent-spec.yaml").read_text(encoding="utf-8")) == request
    contracts.validate("api", request, part="register_agent_request")
    spec = request["version"]["spec"]
    manifest = json.loads((PACK / "practice/servers.json").read_text(encoding="utf-8"))
    assert spec["tools"] == manifest["tools"]
    assert spec["mcp_servers"][0]["version"] == manifest["version"]
    assert all(t.get("capabilities") for t in spec["tools"])
    assert all(t.get("write_mode") == "fake" for t in spec["tools"] if t["access"] == "write")
    checks.check_registration("spec_upload", spec)
    templates = json.loads((PACK / "pack.json").read_text(encoding="utf-8"))["templates"]
    assert set(checks.template_scope(spec["tools"], templates).values()) == {"in_scope"}


def test_published_files_direct_and_github_to_draft(demo_db, monkeypatch):
    """Real local DB and actual locked-pack definitions; GitHub transport is mocked, no model calls."""
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    with psycopg.connect(demo_db, autocommit=True) as conn:
        for name in ("0010_domain_it_ops.sql", "0001_settings_defaults.sql", "0003_settings_proposal.sql",
                     "0004_openai_price.sql", "0006_openai_price_gpt41.sql"):
            conn.execute((ROOT / "backend/db/seeds" / name).read_text(encoding="utf-8"))
        user_id = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES ('demo-pack@example.test','demo') RETURNING user_id"
        ).fetchone()[0]
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
        pack_id = load_pack(conn, PACK)
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack_id,))
        client = TestClient(create_app(lambda: nullcontext(conn)))
        for suffix in ("json", "yaml"):
            file = EXAMPLES / f"agent-spec.{suffix}"
            raw = file.read_bytes()
            for via_github in (False, True):
                data = raw.decode("utf-8")
                if via_github:
                    def response(req, content=raw, filename=file.name):
                        assert req.url.host == "api.github.com"
                        path = f"frontend/public/examples/{filename}"
                        return httpx.Response(200, json={"type": "file", "name": filename, "path": path,
                                                        "encoding": "base64", "size": len(content),
                                                        "content": base64.b64encode(content).decode()})

                    monkeypatch.setattr(github_spec, "_http", lambda: httpx.Client(
                        transport=httpx.MockTransport(response), trust_env=False, follow_redirects=False))
                    before = conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0]
                    imported = post(client, "/api/agent-spec/github", {
                        "repository": "example/slotagent", "ref": "dev", "path": f"frontend/public/examples/{file.name}"})
                    assert imported["filename"] == file.name and imported["content"] == data
                    assert conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0] == before
                    data = imported["content"]
                spec = json.loads(data) if suffix == "json" else yaml.safe_load(data)
                agent = post(client, "/api/agents", spec)
                slot = next(s for s in agent["slots"] if s["service"] == "github" and s["access"] == "read")
                assert slot["comparable"]
                auto = post(client, f"/api/slots/{slot['slot_id']}/candidates/auto", {"pack_version_id": pack_id})
                search = next(c for c in auto["candidates"] if c["label"] == "S")
                assert len(auto["candidates"]) == 1  # All read tools are needed, so no reduced candidate.
                req = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
                       "pack_version_id": pack_id, "candidate_ids": [slot["baseline_candidate_id"], search["candidate_id"]],
                       "split": "dev"}
                plan = post(client, "/api/experiments/plan-proposal", req)
                draft = post(client, "/api/experiments", {
                    **{k: req[k] for k in ("agent_version_id", "slot_id", "pack_version_id")},
                    "candidates": req["candidate_ids"], "reps": plan["reps"], "prereg": plan["prereg"],
                    "plan": plan["plan"], "proposal": {"request": req, "as_of": plan["as_of"]}})
                scopes = conn.execute("SELECT template_scope FROM sa_experiment_candidates WHERE experiment_id=%s",
                                      (draft["experiment_id"],)).fetchall()
                assert len(scopes) == 2 and all(len(s[0]) == 70 and set(s[0].values()) == {"in_scope"} for s in scopes)
                assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s",
                                    (draft["experiment_id"],)).fetchone() == ("draft",)
                assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status <> 'pending'",
                                    (draft["experiment_id"],)).fetchone()[0] == 0
                print(f"PASS: {suffix} {'GitHub' if via_github else 'direct'} -> auto candidate -> draft")



def test_published_pack_chat_approval_to_pdf(demo_db, monkeypatch):
    """A real locked practice pack, real approval/storage/worker/PDF APIs, no paid LLM."""
    from contextlib import contextmanager

    from eng_orch_fakes import FakeBrain
    from intake_demo_support import drain_platform_trials

    from slotagent.api import chat, intake_chat
    from slotagent.orchestrator import graph
    from slotagent.orchestrator.http import HttpBackend

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: demo_db)
    with connect() as conn:
        for name in ("0010_domain_it_ops.sql", "0001_settings_defaults.sql", "0003_settings_proposal.sql",
                     "0004_openai_price.sql", "0006_openai_price_gpt41.sql"):
            conn.execute((ROOT / "backend/db/seeds" / name).read_text(encoding="utf-8"))
        owner = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES ('pack-chat@example.test','pack-chat') RETURNING user_id"
        ).fetchone()[0]
        pack_id = load_pack(conn, PACK)
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s",
                     (pack_id,))
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    client = TestClient(create_app(connect))
    agent = post(client, "/api/agents", json.loads((EXAMPLES / "agent-spec.json").read_text(encoding="utf-8")))
    slot = next(s for s in agent["slots"] if s["service"] == "github" and s["access"] == "read")
    post(client, f"/api/slots/{slot['slot_id']}/candidates/auto", {"pack_version_id": pack_id})

    @contextmanager
    def session(_):
        with connect() as conn, chat.runtime.checkpointer(demo_db) as saver:
            yield conn, graph.build(HttpBackend(client), FakeBrain()).compile(checkpointer=saver)

    monkeypatch.setattr(intake_chat, "_session", session)
    started = post(client, "/api/chat/threads", {
        "text": "성공률을 유지하면서 비용을 절감하는 비교 실험을 설계해 줘",
        "agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
        "pack_version_id": pack_id, "split": "dev",
    })
    assert started["pending"]["kind"] == "goal"
    path = f"/api/chat/threads/{started['thread_id']}/answers"
    plan = post(client, path, {"kind": "goal", "action": "approve"})["pending"]
    assert plan["kind"] == "plan", plan
    assert plan["summary"]["split"] == "dev" and plan["summary"]["n_tasks"] == 150
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM sa_experiments").fetchone()[0] == 0
    approval = {"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}
    response = post(client, path, approval)
    draft = response["pending"]
    assert draft["kind"] == "draft", draft
    experiment = draft["experiment_id"]
    assert post(client, path, approval) == response
    with connect() as conn:
        row = conn.execute("SELECT status, pack_version_id, created_by FROM sa_experiments WHERE experiment_id=%s",
                           (experiment,)).fetchone()
        assert row == ("draft", pack_id, owner)
        assert conn.execute("SELECT count(*) FROM sa_experiments").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status <> 'pending'",
                            (experiment,)).fetchone()[0] == 0
    history = client.get(f"/api/chat/history/{started['thread_id']}")
    assert history.status_code == 200
    assert sum(m["function_name"] == "create_experiment" for m in history.json()["messages"]) == 1
    print("PASS: actual pack selected -> chat goal approval -> plan approval -> persistent draft (no run yet)")
    quote_path = f"/api/experiments/{experiment}/run-quote"
    approval_path = f"/api/experiments/{experiment}/run-approved"
    quote_response = client.get(quote_path)
    assert quote_response.status_code == 200, quote_response.text
    quote = quote_response.json()
    assert quote["trials"] == plan["summary"]["trials"]
    assert 0 < quote["estimated_krw"][0] <= quote["estimated_krw"][1]
    amount = quote["estimated_krw"][1] + 1000
    approval = {"quote_id": quote["quote_id"], "budget_krw": amount, "confirmed": True}
    for invalid in ({"confirmed": False}, {"quote_id": "sha256:" + "0" * 64}, {"budget_krw": 1}):
        rejected = client.post(approval_path, json={**approval, **invalid})
        assert rejected.status_code >= 400, rejected.text
    assert client.get(f"/api/experiments/{experiment}/status").json()["status"] == "draft"
    run = client.post(approval_path, json=approval)
    assert run.status_code == 200, run.text
    assert client.post(approval_path, json=approval).json() == run.json()
    assert client.get(f"/api/experiments/{experiment}/status").json()["budget_krw"] == amount
    # Synthetic model answers exercise real evaluation data and report plumbing,
    # not model quality. Explicit run follows approval, with no external model/tool calls.
    drain_platform_trials(connect)
    status = client.get(f"/api/experiments/{experiment}/status").json()
    assert status["status"] == "done" and status["trials"]["finished"] == status["trials_total"] > 0
    final = client.get(f"/api/experiments/{experiment}/results?final=true")
    assert final.status_code == 200, final.text
    report_id = final.json()["primary_report_id"]
    with connect() as conn:
        assert conn.execute("SELECT experiment_id FROM sa_reports WHERE report_id=%s",
                            (report_id,)).fetchone() == (experiment,)
    answer = post(client, f"/api/chat/experiments/{experiment}/questions", {"text": "실험 결과 요약"})
    assert report_id in answer["report_ids"]
    pdf = client.get(f"/api/reports/{report_id}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    print("PASS: same experiment completed -> SlotBot result -> persisted report -> PDF")
