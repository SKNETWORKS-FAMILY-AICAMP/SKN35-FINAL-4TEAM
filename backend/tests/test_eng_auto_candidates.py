"""① 비교 후보 자동 만들기: 지금 도구만으로 S(도구 검색)·B(필요한 도구만)를 만들고, 다시 눌러도 늘지 않음."""

import copy
from contextlib import nullcontext

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from test_eng_api_intake import refused
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api.eng_app import create_app
from slotagent.api.eng_intake import auto_components
from slotagent.common import contracts
from slotagent.common.snapshot import build_config_snapshot


def tool(name, *capabilities):
    return {"name": name, "capabilities": list(capabilities)}


def test_auto_components_rules():
    many = {"kind": "tool_bundle", "tools": [tool(f"t{i}", "x") for i in range(5)] + [tool("need", "y"), tool("unknown")]}
    before = copy.deepcopy(many)
    made, skipped = auto_components(many, {"y"})
    assert [m[0] for m in made] == ["S", "B"] and not skipped and many == before
    assert made[0][2]["tools"] == many["tools"]
    assert [t["name"] for t in made[1][2]["tools"]] == ["need", "unknown"]   # 이름표 없는 도구는 남김

    few = {"kind": "tool_bundle", "tools": [tool("a", "x"), tool("b", "x")]}
    for needed in (set(), {"x"}, {"z"}):   # 정보 없음 · 뺄 것 없음 · 맞는 도구 없음
        made, skipped = auto_components(few, needed)
        assert made == [] and len(skipped) == 2


def test_auto_candidates_over_http(agent_db_context, agent_request, monkeypatch):
    conn, user = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    slot = next(s for s in client.post("/api/agents", json=agent_request).json()["slots"] if s["comparable"])
    spec = agent_request["version"]["spec"]
    base = next(t for t in spec["tools"] if (t["service"], t["access"]) == (slot["service"], slot["access"]))
    spec["tools"] += [{**base, "name": f"extra_{i}", "capabilities": ["test.held" if i == 0 else "test.other"]} for i in range(6)]
    agent = client.post("/api/agents", json={**agent_request, "name": "도구 많은 에이전트"}).json()
    slot = next(s for s in agent["slots"] if s["comparable"])

    pack = conn.execute("INSERT INTO sa_pack_versions (domain_code, pack_code, version) VALUES ('it_ops','auto','1') "
                        "RETURNING pack_version_id").fetchone()[0]
    # held 유형에 필요한 도구도 B 에 남아야 함
    for code, split, caps in (("T1", "dev", base["capabilities"]), ("T2", "held", ["test.held"])):
        conn.execute("INSERT INTO sa_templates (pack_version_id, code, question_pattern, split, required_capabilities) "
                     "VALUES (%s,%s,%s,%s,%s)", (pack, code, f"{split} 질문", split, Jsonb(caps)))
    url = f"/api/slots/{slot['slot_id']}/candidates/auto"
    refused(client.post(url, json={"pack_version_id": pack}), 404, "not_found")   # 안 잠긴 팩
    assert pack not in {p["pack_version_id"] for p in client.get("/api/packs").json()["packs"]}
    conn.execute("INSERT INTO sa_tasks (template_id, code, prompt, seed) SELECT template_id, code || '-' || n, '비밀 문항', 1 "
                 "FROM sa_templates, generate_series(1, 2) n WHERE pack_version_id=%s AND (split='held' OR n=1)", (pack,))
    conn.execute("INSERT INTO sa_data_snapshots (pack_version_id, source_kind, location, content_hash, frozen_at) "
                 "VALUES (%s,'fixed_response','auto','frozen',now())", (pack,))
    conn.execute("UPDATE sa_pack_versions SET status='locked', locked_at=now() WHERE pack_version_id=%s", (pack,))
    listed = client.get("/api/packs")
    assert listed.status_code == 200 and "비밀 문항" not in listed.text and "held 질문" not in listed.text
    services = sorted({c.split(".")[0] for c in base["capabilities"]} | {"test"})
    shown = next(p for p in listed.json()["packs"] if p["pack_version_id"] == pack)
    assert sorted(shown.pop("services")) == services
    assert shown == {"pack_version_id": pack, "name": "IT 운영", "version": "1", "dev_tasks": 1, "held_tasks": 2,
                     "task_types": 2, "examples": ["dev 질문"]}

    first = client.post(url, json={"pack_version_id": pack})
    assert first.status_code == 200, first.text
    made = first.json()["candidates"]
    assert [c["label"] for c in made] == ["S", "B"]
    names = {}
    for candidate in made:   # 실제 실행 구성까지 만들어져야 함
        snap, _ = build_config_snapshot(conn, candidate["candidate_id"])
        contracts.validate("config_snapshot", snap)
        names[candidate["label"]] = {t["name"] for t in snap["tools"]}
    assert "extra_1" in names["S"] and {base["name"], "extra_0"} <= names["B"] and "extra_1" not in names["B"]
    assert client.post(url, json={"pack_version_id": pack}).json() == first.json()

    monkeypatch.setenv("SLOTAGENT_USER_ID", str(conn.execute(
        "INSERT INTO sa_users(email, name) VALUES ('other@example.test','다른 사람') RETURNING user_id").fetchone()[0]))
    refused(client.post(url, json={"pack_version_id": pack}), 404, "not_found")
