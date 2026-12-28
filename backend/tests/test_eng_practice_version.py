"""① 도구가 연습 서버와 다른 에이전트도 도구만 연습 도구로 바꾼 새 버전으로 이어 갈 수 있고, 화면에는 최신 팩만 보입니다 (12/28)."""
import copy
import json
from contextlib import nullcontext
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_eng_api_intake import refused
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app
from slotagent.common import checks, contracts
from slotagent.common.snapshot import DEFAULT_RUNTIME, build_config_snapshot
from slotagent.engine.eng_tool_check import _mismatch, _practice_roles, _practice_tools, pack_fit, practice_spec

ROOT = Path(__file__).resolve().parents[2]
CODE, VERSION = "it_ops", "v0.5-350-1224-grading-review1"


@pytest.fixture
def api(agent_db_context, monkeypatch):
    conn, user = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    return TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False), conn


def lock(conn, version, code=CODE, days=0, held=0, dev=0):
    pack, = conn.execute("INSERT INTO sa_pack_versions (domain_code, pack_code, version) VALUES ('it_ops',%s,%s) RETURNING pack_version_id",
                         (code, version)).fetchone()
    for split, count in (("held", held), ("dev", dev)):   # 목록에 나오려면 최종 평가(held) 문항이 있어야 함
        if count:
            conn.execute("WITH t AS (INSERT INTO sa_templates (pack_version_id, code, question_pattern, split, required_capabilities) "
                         "VALUES (%s,%s,'질문 틀',%s,'[]') RETURNING template_id) "
                         "INSERT INTO sa_tasks (template_id, code, prompt, seed) SELECT template_id, %s || '-' || n, '문항', 1 "
                         "FROM t, generate_series(1, %s) n", (pack, split.upper(), split, split.upper(), count))
    conn.execute("INSERT INTO sa_data_snapshots (pack_version_id, source_kind, location, content_hash, frozen_at) "
                 "VALUES (%s,'fixed_response','x','frozen',now())", (pack,))
    conn.execute("UPDATE sa_pack_versions SET status='locked', locked_at=now()+make_interval(days=>%s) WHERE pack_version_id=%s", (days, pack))
    return pack


def fit_of(client, slot, pack):
    return next(f["fit"] for f in client.get(f"/api/slots/{slot}/pack-fit").json()["fits"] if f["pack_version_id"] == pack)


def test_mismatched_agent_continues_with_practice_tools(api, agent_request):
    client, conn = api
    pack = lock(conn, VERSION)
    first = client.post("/api/agents", json=agent_request).json()
    slot = first["slots"][0]["slot_id"]
    assert (before := fit_of(client, slot, pack))["matched"] < before["read_tools"]
    url = f"/api/slots/{slot}/practice-version"
    response = client.post(url, json={"pack_version_id": pack})
    assert response.status_code == 200, response.text
    made = contracts.validate("api", response.json(), part="register_agent_response")
    assert made["agent_id"] == first["agent_id"] and made["agent_version_id"] != first["agent_version_id"]

    rows = conn.execute("SELECT version_no, model, model_provider, temperature, instructions, control_level, connection_type, spec "
                        "FROM sa_agent_versions WHERE agent_id=%s ORDER BY version_no", (first["agent_id"],)).fetchall()
    assert [r[0] for r in rows] == [1, 2] and rows[0][1:7] == rows[1][1:7]
    assert rows[0][7] == agent_request["version"]["spec"]              # 처음 등록한 버전은 그대로
    old, new = rows[0][7].get("runtime", {}), rows[1][7]["runtime"]
    assert new == {**DEFAULT_RUNTIME, **old, "answer_tool": True}

    ready = next(s for s in made["slots"] if s["comparable"] and s["service"])
    after = fit_of(client, ready["slot_id"], pack)
    assert after["read_tools"] == after["matched"] > 40 and after["unlabeled"] == 0
    snapshot, _ = build_config_snapshot(conn, ready["baseline_candidate_id"])   # 실행 구성까지 만들어지고 시작 전 대조를 통과
    assert _mismatch(snapshot, _practice_tools(CODE, VERSION)) == (set(), set(), set())

    for source in (slot, ready["slot_id"]):   # 다시 눌러도, 바꾼 버전에서 눌러도 늘지 않음
        assert client.post(f"/api/slots/{source}/practice-version", json={"pack_version_id": pack}).json() == made
    assert conn.execute("SELECT count(*) FROM sa_agent_versions WHERE agent_id=%s", (first["agent_id"],)).fetchone() == (2,)


def test_refusals(api, agent_request, monkeypatch):
    client, conn = api
    pack, no_list = lock(conn, VERSION), lock(conn, "없는 버전", "other")
    slot = client.post("/api/agents", json=agent_request).json()["slots"][0]["slot_id"]
    url = f"/api/slots/{slot}/practice-version"
    refused(client.post(url, json={"pack_version_id": 999999999}), 404, "not_found")
    refused(client.post(url, json={"pack_version_id": no_list}), 422, "invalid_spec")
    runner = copy.deepcopy(agent_request)
    runner["version"]["connection_type"] = "runner"
    made = client.post("/api/agents", json={**runner, "name": "러너"})
    if made.status_code == 200:   # 요금제로 막히면 이 경로 자체가 없음
        refused(client.post(f"/api/slots/{made.json()['slots'][0]['slot_id']}/practice-version", json={"pack_version_id": pack}), 422, "invalid_spec")
    monkeypatch.setenv("SLOTAGENT_USER_ID", "999999999")
    refused(client.post(url, json={"pack_version_id": pack}), 404, "not_found")
    assert conn.execute("SELECT max(version_no) FROM sa_agent_versions v JOIN sa_slots s USING (agent_version_id) WHERE s.slot_id=%s",
                        (slot,)).fetchone() == (1,)


def test_only_the_latest_version_of_each_pack_is_listed(api):
    client, conn = api
    old, new, other = lock(conn, "t-old", "t-pack", 100, 1), lock(conn, "t-new", "t-pack", 200, 1), lock(conn, "t-1", "t-other", 1, 1)
    dev_only = lock(conn, "0.0.1", "t-check", 300, dev=1)  # 최종 평가 문항이 없는 연결 확인용 팩
    listed = [p["pack_version_id"] for p in client.get("/api/packs").json()["packs"]]
    assert new in listed and other in listed and old not in listed and dev_only not in listed


def test_packs_without_held_tasks_are_not_listed(api):
    """최종 평가 0문항 버전은 빼고, 그게 가장 최근이면 그 앞의 쓸 수 있는 버전을 보여 줌."""
    client, conn = api
    empty_only = lock(conn, "e-1", "e-pack", 300)
    usable, empty_newer = lock(conn, "f-old", "f-pack", 300, 2), lock(conn, "f-new", "f-pack", 400)
    listed = [p["pack_version_id"] for p in client.get("/api/packs").json()["packs"]]
    assert empty_only not in listed and empty_newer not in listed and usable in listed


def test_own_tasks_is_off_unless_turned_on(api, agent_request, monkeypatch):
    client, _ = api
    monkeypatch.delenv("SLOTAGENT_OWN_TASKS", raising=False)
    slot = client.post("/api/agents", json=agent_request).json()["slots"][0]["slot_id"]
    refused(client.get(f"/api/slots/{slot}/own-tasks"), 404, "not_found")
    assert client.get(f"/api/slots/{slot}/pack-fit").json()["own_tasks"] is False
    monkeypatch.setenv("SLOTAGENT_OWN_TASKS", "1")
    assert client.get(f"/api/slots/{slot}/pack-fit").json()["own_tasks"] is True


def tool(name, access="read"):
    return {"name": name, "access": access}


def test_roles_get_the_practice_tools():
    roles = [{"name": "a", "tools": ["keep", "mine"]}, {"name": "b", "tools": []}, {"name": "c", "tools": ["send"]}]
    spec = {"roles": roles, "tools": [tool("keep"), tool("mine"), tool("send", "write")]}
    out = _practice_roles(spec, [tool("keep"), tool("new"), tool("write_new", "write")])
    assert [r["tools"] for r in out] == [["keep", "new"], [], ["write_new"]]
    none = {"roles": [{"name": "a", "tools": []}, {"name": "b", "tools": []}], "tools": []}
    assert [r["tools"] for r in _practice_roles(none, [tool("r"), tool("w", "write")])] == [["r"], ["w"]]
    # 읽던 이름이 연습 서버에서는 쓰기면 그 역할이 갖지 않음
    flipped = {"roles": [{"name": "a", "tools": ["x"]}, {"name": "b", "tools": ["y"]}], "tools": [tool("x"), tool("y", "write")]}
    assert [r["tools"] for r in _practice_roles(flipped, [tool("x", "write")])] == [[], ["x"]]


def test_agent_without_runtime_gets_the_defaults(api, agent_request):
    """가장 짧은 등록 파일처럼 runtime 을 안 적은 에이전트 (12/28 실제로 돌려 보다 500 으로 발견)."""
    client, conn = api
    pack = lock(conn, VERSION)
    request = copy.deepcopy(agent_request)
    request["version"]["spec"].pop("runtime", None)
    slot = client.post("/api/agents", json=request).json()["slots"][0]["slot_id"]
    response = client.post(f"/api/slots/{slot}/practice-version", json={"pack_version_id": pack})
    assert response.status_code == 200, response.text
    runtime, = conn.execute("SELECT spec->'runtime' FROM sa_agent_versions WHERE agent_version_id=%s",
                            (response.json()["agent_version_id"],)).fetchone()
    assert runtime == {**DEFAULT_RUNTIME, "answer_tool": True}


@pytest.mark.parametrize("name", ["agent-spec.json", "agent-graph.json"])
def test_examples_stay_valid_after_the_change(name):
    version = json.loads((ROOT / "frontend/public/examples" / name).read_text(encoding="utf-8"))["version"]
    renamed = copy.deepcopy(version["spec"])
    for item in renamed["tools"]:
        item["name"] = "my_" + item["name"]
    for role in renamed.get("roles", []):
        role["tools"] = ["my_" + n for n in role["tools"]]
    for spec in (version["spec"], renamed):
        new = contracts.validate("agent_spec", practice_spec(spec, CODE, VERSION))
        checks.check_registration("spec_upload", new, version)
        fit = pack_fit("spec_upload", new, CODE, VERSION)
        assert fit["matched"] == fit["read_tools"] > 40
