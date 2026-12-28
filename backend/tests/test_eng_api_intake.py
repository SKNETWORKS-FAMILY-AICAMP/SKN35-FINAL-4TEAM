"""① 등록·실험 초안 HTTP: 등록 → 후보 → plan-proposal → 초안 → 상태를 HTTP 로만 이어 봅니다."""

from contextlib import nullcontext

import pytest
from conftest import ROOT, load
from fastapi.testclient import TestClient
from requests.exceptions import ConnectionError
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app
from slotagent.common import contracts, tool_tokens
from slotagent.common.snapshot import build_config_snapshot
from slotagent.orchestrator.http import HttpBackend


def refused(response, status, code):
    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    contracts.validate("api", response.json(), part="error")


def locked_pack(conn) -> int:
    for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
        conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
    pack_id = conn.execute(
        "INSERT INTO sa_pack_versions (domain_code, pack_code, version) VALUES ('it_ops','api_intake','1') "
        "RETURNING pack_version_id"
    ).fetchone()[0]
    conn.execute(
        """WITH t AS (INSERT INTO sa_templates (pack_version_id, code, question_pattern, split)
                      VALUES (%s,'T1','List issues','held'), (%s,'T2','Read issue','held') RETURNING template_id, code)
           INSERT INTO sa_tasks (template_id, code, prompt, seed) SELECT template_id, code, 'Read issues', 1 FROM t""",
        (pack_id, pack_id),
    )
    conn.execute(
        "INSERT INTO sa_data_snapshots (pack_version_id, source_kind, location, content_hash, frozen_at) "
        "VALUES (%s,'fixed_response','api-intake','frozen',now())", (pack_id,),
    )
    conn.execute("UPDATE sa_pack_versions SET status='locked', locked_at=now() WHERE pack_version_id=%s", (pack_id,))
    return pack_id


def test_register_to_draft_over_http(agent_db_context, agent_request, monkeypatch):
    conn, user_id = agent_db_context
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)

    monkeypatch.delenv("SLOTAGENT_USER_ID", raising=False)
    refused(client.post("/api/agents", json=agent_request), 501, "internal")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    refused(client.post("/api/agents", json={"name": "x"}), 422, "invalid_spec")
    refused(client.post("/api/agents", json=[1]), 422, "invalid_spec")

    response = client.post("/api/agents", json=agent_request)
    assert response.status_code == 200, response.text
    agent = contracts.validate("api", response.json(), part="register_agent_response")
    slot = next(s for s in agent["slots"] if s["comparable"])
    listed = next(a for a in client.get("/api/agents").json()["agents"] if a["agent_id"] == agent["agent_id"])
    assert listed["agent_version_id"] == agent["agent_version_id"]
    assert listed["tools"] == [t["name"] for t in agent_request["version"]["spec"]["tools"]]
    assert listed["slots"] == [{"id": s["slot_id"], "name": s["name"]} for s in agent["slots"] if s["comparable"]]

    candidate = load("api_and_jobs.json")["api.register_candidate_request"]
    refused(client.post("/api/slots/1/candidates", json={"label": "B"}), 422, "invalid_spec")
    refused(client.post(f"/api/slots/{2**62}/candidates", json=candidate), 404, "not_found")
    response = client.post(f"/api/slots/{slot['slot_id']}/candidates", json=candidate)
    assert response.status_code == 200, response.text
    candidate_id = response.json()["candidate_id"]

    pack_id = locked_pack(conn)
    proposal_req = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
                    "pack_version_id": pack_id, "candidate_ids": [slot["baseline_candidate_id"], candidate_id]}
    proposed = client.post("/api/experiments/plan-proposal", json=proposal_req).json()
    create = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"], "pack_version_id": pack_id,
              "candidates": proposal_req["candidate_ids"], "reps": proposed["reps"], "prereg": proposed["prereg"],
              "plan": proposed["plan"], "proposal": {"request": proposal_req, "as_of": proposed["as_of"]}}

    refused(client.post("/api/experiments", json={k: v for k, v in create.items() if k != "proposal"}),
            422, "invalid_spec")
    refused(client.post("/api/experiments", json={**create, "candidates": [candidate_id]}), 422, "invalid_spec")
    response = client.post("/api/experiments", json=create)
    assert response.status_code == 200, response.text
    draft = contracts.validate("api", response.json(), part="create_experiment_response")
    assert conn.execute("SELECT created_by, status FROM sa_experiments WHERE experiment_id=%s",
                        (draft["experiment_id"],)).fetchone() == (user_id, "draft")

    status = client.get(f"/api/experiments/{draft['experiment_id']}/status").json()
    assert (status["status"], status["trials"]["pending"]) == ("draft", 2 * 2 * proposed["reps"])

    # 후보 목록 (오케스트레이터 후보 고르기)
    listed = contracts.validate("api", client.get(f"/api/slots/{slot['slot_id']}/candidates").json(),
                                part="list_candidates_response")
    assert [(c["candidate_id"], c["is_baseline"]) for c in listed["candidates"]] == [
        (slot["baseline_candidate_id"], True), (candidate_id, False)]
    for row in listed["candidates"]:
        tokens = row["tool_tokens"]
        assert 0 < tokens["initial_tokens"] == tokens["max_tokens"]
        assert tokens["estimated_description_cost_krw"] is None
        assert tokens["observed_trial_cost_krw"] is None
    # Even without a tokenizer download, real candidate IDs remain available.
    def unavailable(_model):
        raise ConnectionError("tokenizer download unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(tool_tokens, "_encoding", unavailable)
        response = client.get(f"/api/slots/{slot['slot_id']}/candidates")
        assert response.status_code == 200, response.text
        offline = contracts.validate("api", response.json(), part="list_candidates_response")
        assert [(c["candidate_id"], c["is_baseline"]) for c in offline["candidates"]] == [
            (slot["baseline_candidate_id"], True), (candidate_id, False),
        ]
        assert all("tool_tokens" not in c for c in offline["candidates"])
    refused(client.get(f"/api/slots/{2**62}/candidates"), 404, "not_found")
    # 남의 슬롯은 없는 슬롯과 같은 404, 후보를 안 보여 줌
    stranger = conn.execute("INSERT INTO sa_users(email, name) VALUES ('stranger@x.test','s') RETURNING user_id"
                            ).fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
    response = client.get(f"/api/slots/{slot['slot_id']}/candidates")
    refused(response, 404, "not_found")
    assert "candidates" not in response.json()
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))

    # 남은 세 길도 같음. 내 자리로 만들면서 제안 출처에만 남의 자리를 넣는 것도 막음
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
    before = conn.execute("SELECT (SELECT count(*) FROM sa_candidates), (SELECT count(*) FROM sa_experiments)").fetchone()
    slot_url = f"/api/slots/{slot['slot_id']}/candidates"
    for path, body in ((slot_url, {**candidate, "label": "S"}), ("/api/experiments/plan-proposal", proposal_req),
                       ("/api/experiments", create), ("/api/experiments", {**create, "idempotency_key": "s"})):
        refused(client.post(path, json=body), 404, "not_found")
    theirs = client.post("/api/agents", json=agent_request).json()
    foreign = next(s["slot_id"] for s in theirs["slots"] if s["comparable"])
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    source = {**create["proposal"], "request": {**proposal_req, "slot_id": foreign}}
    refused(client.post("/api/experiments", json={**create, "proposal": source}), 404, "not_found")
    after = conn.execute("SELECT (SELECT count(*) FROM sa_candidates), (SELECT count(*) FROM sa_experiments)").fetchone()
    assert after == (before[0] + len(theirs["slots"]), before[1])   # 늘어난 후보는 남이 등록한 에이전트의 기준 후보뿐

    # 중복 방지 키: 같은 키·같은 요청 → 같은 실험, 같은 키·다른 요청 → 409, 다른 키 → 새 실험
    keyed = {**create, "idempotency_key": "thread-1:sha256:abc"}
    first = client.post("/api/experiments", json=keyed).json()
    assert client.post("/api/experiments", json=keyed).json() == first
    refused(client.post("/api/experiments", json={**keyed, "reps": keyed["reps"] + 1}), 409, "idempotency_conflict")
    other = client.post("/api/experiments", json={**create, "idempotency_key": "thread-2:x"}).json()
    assert len({draft["experiment_id"], first["experiment_id"], other["experiment_id"]}) == 3
    refused(client.post("/api/experiments", json={**create, "idempotency_key": "공백 있음"}), 422, "invalid_spec")
    # 다시 보낸 요청은 지금 상태를 돌려줌
    client.post(f"/api/experiments/{first['experiment_id']}/run")
    again = contracts.validate("api", client.post("/api/experiments", json=keyed).json(),
                               part="create_experiment_response")
    assert again["experiment_id"] == first["experiment_id"] and again["status"] != "draft"

    # 오케스트레이터 HttpBackend 로 같은 두 길: 재시작해 같은 create_key 로 다시 보내도 실험 하나
    backend = HttpBackend(client)
    assert backend.list_candidates(slot["slot_id"]) == listed["candidates"]
    key = "스레드 한글 공백:" + "x" * 300
    made = backend.create_experiment(create, key)
    assert backend.create_experiment(create, key) == made not in {first["experiment_id"], other["experiment_id"]}
    assert conn.execute("SELECT count(*) FROM sa_create_keys WHERE user_id=%s", (user_id,)).fetchone()[0] == 3
    candidate_url = f"/api/slots/{slot['slot_id']}/candidates"
    keyed_candidate = {**candidate, "label": "Y", "idempotency_key": "approved-draft-1"}
    created = client.post(candidate_url, json=keyed_candidate)
    assert created.status_code == 200, created.text
    assert client.post(candidate_url, json=keyed_candidate).json() == created.json()
    refused(client.post(candidate_url, json={**keyed_candidate, "label": "Z"}), 409, "idempotency_conflict")
    assert conn.execute(
        "SELECT count(*) FROM sa_candidates WHERE slot_id = %s AND label IN ('Y', 'Z')", (slot["slot_id"],),
    ).fetchone() == (1,)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
    refused(client.post(candidate_url, json=keyed_candidate), 404, "not_found")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))

    # DB 오류로 거절 → 시험 트랜잭션이 깨지므로 맨 끝에
    refused(client.post(f"/api/slots/{slot['slot_id']}/candidates", json=candidate), 409, "label_taken")


@pytest.mark.parametrize("value", ["", "abc", "-1"])
def test_user_must_be_a_number(value, monkeypatch):
    monkeypatch.setenv("SLOTAGENT_USER_ID", value)
    client = TestClient(create_app(lambda: nullcontext(None)), raise_server_exceptions=False)
    refused(client.post("/api/agents", json=load("api_and_jobs.json")["api.register_agent_request"]), 501, "internal")


def test_minimal_example_file_registers(agent_db_context, monkeypatch):
    import yaml

    conn, user_id = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    text = (ROOT / "frontend/public/examples/agent-minimal.yaml").read_text(encoding="utf-8")
    response = client.post("/api/agents", json=yaml.safe_load(text))
    assert response.status_code == 200, response.text
    assert [s["comparable"] for s in response.json()["slots"]] == [True]


@pytest.mark.parametrize("suffix", ["json", "yaml"])
def test_graph_example_files_register_with_their_edges(agent_db_context, monkeypatch, suffix):
    import json

    import yaml

    conn, user_id = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    text = (ROOT / f"frontend/public/examples/agent-graph.{suffix}").read_text(encoding="utf-8")
    request = json.loads(text) if suffix == "json" else yaml.safe_load(text)
    response = client.post("/api/agents", json=request)
    assert response.status_code == 200, response.text
    slot = next(s for s in response.json()["slots"] if s["service"] == "github" and s["access"] == "read")
    snap, _ = build_config_snapshot(conn, slot["baseline_candidate_id"])
    assert snap["routing"] == request["version"]["spec"]["routing"] and len(snap["routing"]["edges"]) == 3
    assert [r["name"] for r in snap["roles"]] == ["investigator", "reviewer", "operator"]
    request["version"]["spec"]["routing"]["edges"].pop()
    refused(client.post("/api/agents", json=request), 422, "invalid_spec")
