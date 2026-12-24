"""① SlotAgent MCP 서버: 도구 5개, 저장된 결과 그대로 조회, 잘못된 인자·확인 없는 실행 거절."""

import asyncio
import json
import os
import pathlib
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb
from test_eng_advance_idempotency import analysis
from test_eng_api import draft as draft
from test_eng_completion import grading, ready, report
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import contracts
from slotagent.common.checks import CheckError
from slotagent.common.llm import Price, ProviderModel
from slotagent.engine import advance
from slotagent.mcp_server import server

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
NAMES = {"get_results", "create_experiment", "calc_sample_size", "start_run", "write_report"}


def finished(experiment):
    """분석·비교·리포트가 저장된 실험."""
    conn, ids, an = ready(experiment)
    report(conn, ids, an)
    base, cand = conn.execute(
        """SELECT experiment_candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s
           ORDER BY role='baseline' DESC, experiment_candidate_id""",
        (ids["experiment"],),
    ).fetchall()
    conn.execute(
        """INSERT INTO sa_comparisons(analysis_id,exp_candidate_id,baseline_id,metric,diff,ci_low,ci_high,ci_level,
                                      p_value,n_tasks,n_templates,verdict,reason,exclusions)
           VALUES (%s,%s,%s,'success_rate',0.125,-0.05,0.3,0.95,0.21,8,4,'reject','검사',%s)""",
        (an, cand[0], base[0], Jsonb({"by_reason": {}, "by_candidate": {}, "templates_left": 4, "coverage": {}})),
    )
    return conn, ids["experiment"], an


def test_tools_match_chat_contract():
    tools = {t.name: t for t in server.tools()}
    assert set(tools) == NAMES
    assert NAMES <= set(contracts._registry().contents(contracts.BASE + "chat.schema.json")["$defs"])
    assert set(tools["write_report"].input_schema["properties"]) == {"report_id"}
    assert "$ref" not in json.dumps([t.input_schema for t in tools.values()])
    assert {n for n, t in tools.items() if not t.annotations.read_only_hint} == {"start_run", "create_experiment"}


def test_get_results_returns_stored_values(experiment):
    conn, exp, an = finished(experiment)
    out = server.call(conn, "get_results", {"experiment_id": exp})
    assert out["cited_experiment_ids"] == [exp] and out["analysis"]["analysis_id"] == an
    assert out["status"]["latest_analysis_id"] == an
    (c,) = out["analysis"]["comparisons"]
    assert (c["metric"], float(c["diff"]), float(c["p_value"]), c["verdict"]) == ("success_rate", 0.125, 0.21, "reject")
    assert len(out["reports"]) == 1 and "kind" not in out["reports"][0]
    assert out["primary_report_id"] == out["reports"][0]["report_id"]
    rep = server.call(conn, "write_report", {"report_id": out["reports"][0]["report_id"]})
    assert (rep["experiment_id"], rep["content"]) == (exp, {})
    assert "audience" not in rep and "kind" not in rep
    assert rep["cited_experiment_ids"] == [exp]


def test_write_report_unified_preserves_stored_content(monkeypatch):
    row = {"report_id": 1, "experiment_id": 2, "kind": "unified", "content": {"kind": "unified", "success_rate": 0.935, "evidence": [{"kind": "trial"}]}}
    monkeypatch.setattr(server, "_one", lambda conn, sql, params: row.copy())
    result = server.call(None, "write_report", {"report_id": 1})
    assert result == {"report_id": 1, "experiment_id": 2,
                      "content": {"success_rate": 0.935, "evidence": [{"kind": "trial"}]},
                      "cited_experiment_ids": [2], "note": server.NUMBERS}
    assert row["kind"] == row["content"]["kind"] == "unified"


def _stored_report_for_summary(experiment):
    conn, exp, analysis_id = finished(experiment)
    content = {"success_rate_percent": 93.5, "verdict": "hold"}
    report_id, = conn.execute(
        "UPDATE sa_reports SET content=%s WHERE analysis_id=%s RETURNING report_id",
        (Jsonb({**content, "kind": "unified"}), analysis_id),
    ).fetchone()
    return conn, exp, report_id, content


def test_write_report_reads_nonempty_postgres_content(experiment):
    conn, exp, report_id, content = _stored_report_for_summary(experiment)
    result = server.call(conn, "write_report", {"report_id": report_id})
    assert result["content"] == content and "kind" not in result
    stored, = conn.execute("SELECT content FROM sa_reports WHERE report_id=%s", (report_id,)).fetchone()
    assert stored == {**content, "kind": "unified"}
    results = server.call(conn, "get_results", {"experiment_id": exp})
    assert results["primary_report_id"] == report_id and results["reports"][0]["content"] == content
    assert "kind" not in results["reports"][0]
    assert result["cited_experiment_ids"] == [exp]
    assert "audience" not in result


@pytest.mark.skipif(not os.getenv("SLOTAGENT_LIVE_WRITE_REPORT_MODEL"), reason="explicit live model required")
def test_write_report_live_model_and_postgres(experiment):
    """Two real model requests, synthetic DB results only, no fallback or retries."""
    conn, exp, report_id, content = _stored_report_for_summary(experiment)
    model = ProviderModel()
    tool = next(t for t in server.tools() if t.name == "write_report")
    messages = [{"role": "user", "content": (
        f"write_report 도구로 리포트 {report_id}를 조회해 주세요. "
        "도구에서 반환한 데이터로만 결과를 설명하고 "
        "최종 응답은 success_rate_percent, verdict, summary 키를 가진 JSON 객체로만 반환하세요. "
        "success_rate_percent와 verdict는 도구의 content에서 원본 JSON 값 그대로 복사하세요. "
        "verdict는 기계용 판정 코드이므로 번역하거나 수정하지 마세요(hold이면 그대로 hold). "
        "오직 summary만 쉬운 한국어로 작성하고 성공률과 판정 의미를 모두 포함하세요. "
        "summary에서 hold의 표준 한글 판정명 '보류'를 사용하고 그 의미를 설명하세요."
    )}]
    options = dict(provider="openai", model=os.environ["SLOTAGENT_LIVE_WRITE_REPORT_MODEL"],
                   temperature=0, seed=0, max_tokens=800, max_api_retries=0, timeout_sec=30, price=Price())
    first = model.chat(**options, messages=messages, tools=[{
        "name": tool.name, "description": tool.description, "parameters": tool.input_schema,
    }], require_tool=True)
    assert first.source == "openai"
    (call,) = first.tool_calls
    assert call.name == "write_report"
    args = json.loads(call.arguments)
    assert args == {"report_id": report_id}
    result = server.call(conn, call.name, args)
    assert result["content"] == content and result["cited_experiment_ids"] == [exp]
    assert "audience" not in result
    messages.extend([first.message(), {"role": "tool", "tool_call_id": call.id,
                                      "content": json.dumps(result, ensure_ascii=False)}])
    second = model.chat(**options, messages=messages, tools=[])
    assert second.source == "openai" and not second.tool_calls
    answer = json.loads(second.text)
    assert answer["success_rate_percent"] == content["success_rate_percent"]
    assert answer["verdict"] == content["verdict"]
    assert "93.5" in answer["summary"] and "보류" in answer["summary"]


def test_done_experiment_reads_final_analysis_not_latest(experiment):
    """끝난 실험에 리포트 없는 재채점 분석이 더 최신이어도 통합 리포트이 있는 최종 분석을 보여 줌."""
    conn, exp, an = finished(experiment)
    ids = experiment[1]
    assert advance.on_reports_done(conn, exp) == []
    newer = analysis(conn, ids, grading(conn, ids, regrade=True))
    out = server.call(conn, "get_results", {"experiment_id": exp})
    assert out["status"]["status"] == "done" and out["status"]["latest_analysis_id"] == newer > an
    assert out["analysis"]["analysis_id"] == an and len(out["reports"]) == 1
    assert out["primary_report_id"] == out["reports"][0]["report_id"] and "kind" not in out["reports"][0]


@pytest.mark.parametrize(
    "name,args",
    [
        ("get_results", {}),
        ("get_results", {"experiment_id": "1"}),
        ("get_results", {"experiment_id": 1, "sql": "SELECT 1"}),
        ("write_report", {"report_id": 1, "audience": "everyone"}),
        ("write_report", {"report_id": 1, "audience": "manager"}),
        ("write_report", {"report_id": 1, "audience": "developer"}),
        ("write_report", {}),
        ("get_results", {"experiment_id": 1, "confirm_token": "x"}),
    ],
)
def test_bad_args_refused(name, args):
    with pytest.raises(contracts.ContractError):
        server.call(None, name, args)


def test_unknown_tool_and_missing_rows(experiment):
    conn, _ = experiment
    with pytest.raises(CheckError) as e:
        server.call(conn, "run_sql", {})
    assert e.value.code == "not_found"
    for name, args in [("get_results", {"experiment_id": 2**62}), ("write_report", {"report_id": 2**62})]:
        with pytest.raises(CheckError) as e:
            server.call(conn, name, args)
        assert e.value.code == "not_found"


def test_start_run_needs_confirmation(draft):
    conn, exp = draft
    first = server.call(conn, "start_run", {"experiment_id": exp})
    assert first["needs_confirmation"] and first["preview"]["status"] == "draft"
    assert first["preview"]["trials_total"] == 2
    wrong = server.call(conn, "start_run", {"experiment_id": exp, "confirm_token": "0" * 64})
    assert wrong["needs_confirmation"] and wrong["stale_token"]
    assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0] == "draft"
    done = server.call(conn, "start_run", {"experiment_id": exp, "confirm_token": first["confirm_token"]})
    assert done == {"confirmed": True, "result": {"experiment_id": exp, "status": "running", "trials_total": 2}}
    # 상태가 바뀐 뒤 옛 확인값은 다시 쓸 수 없음
    again = server.call(conn, "start_run", {"experiment_id": exp, "confirm_token": first["confirm_token"]})
    assert again["needs_confirmation"]


def test_unbuilt_backends_say_not_ready(experiment, monkeypatch):
    conn, _ = experiment
    req = {"agent_version_id": 1, "slot_id": 1, "pack_version_id": 1, "candidate_ids": [1, 2]}
    assert not contracts.errors("api", req, part="plan_proposal_request")
    # propose 본체는 test_eng_proposal 이 봄. 여기서는 ③ sample_size 가 아직 없을 때 MCP 가 not_ready 로 바꾸는지만
    monkeypatch.setattr(server.eng_plan_proposal, "propose", lambda *_: (_ for _ in ()).throw(NotImplementedError()))
    with pytest.raises(NotImplementedError) as e:
        server.call(conn, "calc_sample_size", req)
    assert server.error_body(e.value)["code"] == "not_ready"
    monkeypatch.delenv("SLOTAGENT_USER_ID", raising=False)
    with pytest.raises(server.NotReady):
        server.create_experiment(conn, {})


def test_stdio_lists_tools_and_reads_results(experiment, engine_db):
    conn, exp, an = finished(experiment)
    o = conninfo_to_dict(engine_db)
    url = f"postgresql://{o['user']}@{o['host']}:{o['port']}/{o['dbname']}"
    env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": str(SRC)}

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "slotagent.mcp_server.server"], env=env)
        async with stdio_client(params) as streams, ClientSession(*streams, read_timeout_seconds=30) as session:
            await session.initialize()
            listed = await session.list_tools()
            ok = await session.call_tool("get_results", {"experiment_id": exp})
            bad = await session.call_tool("get_results", {"experiment_id": "x"})
            return {t.name for t in listed.tools}, ok, bad

    names, ok, bad = asyncio.run(run())
    assert names == NAMES
    assert not ok.is_error and json.loads(ok.content[0].text)["analysis"]["analysis_id"] == an
    assert bad.is_error and json.loads(bad.content[0].text)["code"] == "invalid_spec"
