"""① 시작 전 도구 대조: 안 맞는 도구는 잠그기 전에 이름과 함께 거절하고, 맞거나 알 수 없으면 그대로 시작합니다."""
import copy
import json
from pathlib import Path

import pytest
import yaml
from psycopg.types.json import Jsonb
from test_eng_api import client as client
from test_eng_api import draft as draft
from test_eng_api import ok, refused, run_jobs, url
from test_eng_api import owner as owner
from test_eng_queue import clean_queue as clean_queue
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.engine import eng_tool_check


@pytest.fixture
def practice(draft, tmp_path, monkeypatch):
    """초안 후보들의 조회 도구를 그대로 가진 연습 서버 목록. change 로 바꿔 씁니다."""
    conn, exp = draft
    pack, version = conn.execute(
        "SELECT pack_code,version FROM sa_pack_versions JOIN sa_experiments USING (pack_version_id) WHERE experiment_id=%s",
        (exp,)).fetchone()
    tools = {}
    for (snapshot,) in conn.execute("SELECT config_snapshot FROM sa_experiment_candidates WHERE experiment_id=%s", (exp,)):
        tools.update({t["name"]: copy.deepcopy(t) for t in snapshot["tools"] if t["access"] == "read"})
    assert "list_issues" in tools
    path = tmp_path / pack / version / "practice" / "servers.json"
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(eng_tool_check, "PACKS", tmp_path)

    def write(change=lambda tools: None):
        change(tools)
        path.write_text(json.dumps({"tools": list(tools.values())}), encoding="utf-8")
        eng_tool_check._practice_tools.cache_clear()
    yield write
    eng_tool_check._practice_tools.cache_clear()


def _change_schema(tools):
    tools["list_issues"]["parameters"]["properties"]["extra"] = {"type": "string"}


def _other_server(tools):
    tools["list_issues"]["origin"] = "mcp:other"


@pytest.mark.parametrize("change,says", [
    (lambda tools: tools.pop("list_issues"), "없는 도구 1개(list_issues)"),
    (_other_server, "없는 도구 1개(list_issues)"),
    (_change_schema, "입력 형식이 다른 도구 1개(list_issues)"),
])
def test_mismatch_is_refused_before_anything_starts(client, draft, practice, change, says):
    conn, exp = draft
    practice(change)
    for response in (client.get(url(exp, "run-quote")), client.post(url(exp, "run"))):
        refused(response, 409, "not_lockable")
        assert says in response.json()["message"]
    assert run_jobs(conn, exp) == 0 and ok(client.get(url(exp, "status")))["status"] == "draft"


def test_tool_without_a_declared_server_is_refused(client, draft, practice):
    """워커는 mcp_servers 에 없는 서버의 도구를 거절하므로 먼저 막습니다."""
    conn, exp = draft
    practice()
    conn.execute("UPDATE sa_experiment_candidates SET config_snapshot=config_snapshot||'{\"mcp_servers\": []}' WHERE experiment_id=%s", (exp,))
    response = client.post(url(exp, "run"))
    refused(response, 409, "not_lockable")
    assert "mcp_servers 에 stdio 서버로 적지 않은 도구" in response.json()["message"] and run_jobs(conn, exp) == 0


def test_matching_tools_start(client, draft, practice):
    _, exp = draft
    practice(lambda tools: tools["list_issues"]["parameters"].update({"$schema": "https://json-schema.org/draft/2020-12/schema"}))
    assert client.get(url(exp, "run-quote")).status_code == 200
    ok(client.post(url(exp, "run")), "run_response")


def test_started_experiment_is_not_checked_again(client, draft, practice):
    _, exp = draft
    practice()
    first = ok(client.post(url(exp, "run")), "run_response")
    practice(_change_schema)
    assert ok(client.post(url(exp, "run")), "run_response") == first


def test_write_and_fixed_tools_do_not_need_the_practice_server(client, draft, practice):
    conn, exp = draft
    practice()
    for candidate, snapshot in conn.execute(
            "SELECT experiment_candidate_id,config_snapshot FROM sa_experiment_candidates WHERE experiment_id=%s", (exp,)).fetchall():
        tool = snapshot["tools"][0]
        snapshot["tools"] += [{**tool, "name": "my_write", "access": "write"}, {**tool, "name": "my_fixed", "access": "read", "origin": "custom"}]
        conn.execute("UPDATE sa_experiment_candidates SET config_snapshot=%s WHERE experiment_candidate_id=%s", (Jsonb(snapshot), candidate))
    eng_tool_check.check_practice_tools(conn, exp)


def test_runner_is_not_checked(client, draft, practice, monkeypatch):
    """러너는 고객 PC 의 서버를 씁니다. 등록 버전은 바꿀 수 없어 연결 종류만 바꿔 읽습니다."""
    conn, exp = draft
    practice(_change_schema)

    class Runner:
        def execute(self, sql, args):
            assert "connection_type" in sql
            row = conn.execute(sql, args).fetchone()
            return type("Rows", (), {"fetchone": lambda _: ("runner", *row[1:])})()
    eng_tool_check.check_practice_tools(Runner(), exp)


def test_many_names_are_cut():
    assert eng_tool_check._names({f"t{i}" for i in range(7)}) == "t0, t1, t2, t3, t4 외 2개"


@pytest.mark.parametrize("name", ["agent-spec.json", "agent-spec.yaml", "agent-minimal.yaml", "agent-graph.json", "agent-graph.yaml"])
def test_current_pack_matches_the_example_agent(name):
    """화면의 예시 파일로 등록한 에이전트는 지금 쓰는 팩으로 시작할 수 있어야 합니다."""
    root = Path(__file__).resolve().parents[2]
    spec = yaml.safe_load((root / "frontend/public/examples" / name).read_text(encoding="utf-8"))["version"]["spec"]
    servers = {"mcp:" + server["name"] for server in spec["mcp_servers"]}
    practice = eng_tool_check._practice_tools("it_ops", "v0.5-350-1223-held20-draft")
    for tool in spec["tools"]:
        if tool["access"] == "read" and tool["origin"] != "custom":
            assert tool["origin"] in servers and practice[tool["origin"], tool["name"]] == eng_tool_check.comparable(tool["parameters"])


def test_pack_fit_is_shown_before_choosing(client, draft, practice, monkeypatch):
    """평가팩을 고를 때 시작 전 대조와 같은 답을 미리 줍니다."""
    conn, exp = draft
    slot, pack = conn.execute("SELECT slot_id,pack_version_id FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()

    def fit():
        response = client.get(f"/api/slots/{slot}/pack-fit")
        assert response.status_code == 200, response.text
        return next(f["fit"] for f in response.json()["fits"] if f["pack_version_id"] == pack)
    practice()
    good = fit()
    assert good["read_tools"] == good["matched"] > 0 and good["mismatched"] == []
    practice(_change_schema)
    assert fit() == {"read_tools": good["read_tools"], "matched": good["matched"] - 1, "mismatched": ["list_issues"], "unlabeled": good["unlabeled"]}
    (eng_tool_check.PACKS / "moved").mkdir()
    monkeypatch.setattr(eng_tool_check, "PACKS", eng_tool_check.PACKS / "moved")
    eng_tool_check._practice_tools.cache_clear()
    assert fit() is None   # 목록 파일이 없는 팩은 맞다고 하지 않음
    monkeypatch.setenv("SLOTAGENT_USER_ID", "999999999")
    refused(client.get(f"/api/slots/{slot}/pack-fit"), 404, "not_found")
