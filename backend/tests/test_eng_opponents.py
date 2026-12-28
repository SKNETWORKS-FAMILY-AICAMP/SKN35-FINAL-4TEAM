"""① 비교 상대 에이전트 목록과 전체 공개 설정(SLOTAGENT_SHARE_ALL_AGENTS): 고르기 → 후보 → 실험 초안을 HTTP 로 이어 봅니다."""

import copy
from contextlib import nullcontext

from fastapi.testclient import TestClient
from test_eng_api_intake import locked_pack, refused
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app


def test_share_all_lets_others_agents_be_compared(agent_db_context, agent_request, monkeypatch):
    conn, me = agent_db_context
    other = conn.execute("INSERT INTO sa_users(email,name) VALUES ('opponent@example.test','남') RETURNING user_id").fetchone()[0]
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    monkeypatch.delenv("SLOTAGENT_SHARE_ALL_AGENTS", raising=False)

    def register(user, name, instructions, **spec):
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
        req = copy.deepcopy(agent_request)
        req["name"], req["version"]["instructions"] = name, instructions
        req["version"]["spec"].setdefault("runtime", {})["answer_tool"] = True
        req["version"]["spec"].update(spec)
        response = client.post("/api/agents", json=req)
        assert response.status_code == 200, response.text
        return response.json()

    tool = agent_request["version"]["spec"]["tools"][0]
    theirs = register(other, "남의 에이전트", "남의 비밀 지시문")
    # 도구 이름이 다른 역할을 쓰는 에이전트는 내 도구로 돌릴 수 없어 목록에서 빠짐
    tools = [{**t, "name": "only_theirs"} if t["name"] == tool["name"] else t for t in agent_request["version"]["spec"]["tools"]]
    unfit = register(other, "안 맞는 에이전트", "x", tools=tools, roles=[
        {"name": "one", "instructions": "a", "model": None, "tools": ["only_theirs"], "entry": True, "final": False},
        {"name": "two", "instructions": "b", "model": None, "tools": [t["name"] for t in tools[1:]], "entry": False, "final": True}],
        routing={"kind": "sequence"})
    second = register(me, "내 둘째", "둘째 지시문")
    mine = register(me, "내 첫째", "내 지시문")
    whole = next(s for s in mine["slots"] if s["service"] is None)
    url = f"/api/slots/{whole['slot_id']}"

    def names():
        response = client.get(f"{url}/opponents")
        assert response.status_code == 200, response.text
        assert "지시문" not in response.text
        return {o["name"]: (o["agent_version_id"], o["own"]) for o in response.json()["opponents"]}

    candidate = {"label": "B", "name": "남의 에이전트", "idempotency_key": "opponent-1", "component_spec": {
        "schema_version": 1, "kind": "whole_agent", "run_by": "engine", "agent_version_id": theirs["agent_version_id"]}}

    # 꺼져 있으면 동의 없는 남의 것은 안 보이고 등록도 안 됨
    assert names() == {"내 둘째": (second["agent_version_id"], True)}
    refused(client.post(f"{url}/candidates", json=candidate), 404, "not_found")

    monkeypatch.setenv("SLOTAGENT_SHARE_ALL_AGENTS", "1")
    found = names()
    assert found["남의 에이전트"] == (theirs["agent_version_id"], False) and found["내 둘째"][1]
    assert "내 첫째" not in found and "안 맞는 에이전트" not in found, unfit
    response = client.post(f"{url}/candidates", json=candidate)
    assert response.status_code == 200, response.text
    chosen = response.json()["candidate_id"]
    assert "지시문" not in client.get(f"{url}/candidates").text

    pack = locked_pack(conn)
    request = {"agent_version_id": mine["agent_version_id"], "slot_id": whole["slot_id"], "pack_version_id": pack,
               "candidate_ids": [whole["baseline_candidate_id"], chosen]}
    plan = client.post("/api/experiments/plan-proposal", json=request).json()
    create = {**{k: request[k] for k in ("agent_version_id", "slot_id", "pack_version_id")}, "candidates": request["candidate_ids"],
              "reps": plan["reps"], "prereg": plan["prereg"], "plan": plan["plan"],
              "proposal": {"request": request, "as_of": plan["as_of"]}}
    response = client.post("/api/experiments", json=create)
    assert response.status_code == 200, response.text
    rows = dict(conn.execute("""SELECT candidate_id, config_snapshot->>'instructions' FROM sa_experiment_candidates
                                WHERE experiment_id=%s""", (response.json()["experiment_id"],)).fetchall())
    assert rows == {whole["baseline_candidate_id"]: "내 지시문", chosen: "남의 비밀 지시문"}

    # 끄면 이미 등록한 후보도 새 실험에 못 씀. 도구 자리와 남의 자리는 거절
    monkeypatch.delenv("SLOTAGENT_SHARE_ALL_AGENTS")
    assert client.post("/api/experiments", json=create).status_code >= 400
    part = next(s for s in mine["slots"] if s["service"] is not None)
    refused(client.get(f"/api/slots/{part['slot_id']}/opponents"), 409, "wrong_slot")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(other))
    refused(client.get(f"{url}/opponents"), 404, "not_found")
