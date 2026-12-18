"""① 항목별 점수 (로드맵 3단계). 저장 채점 결과를 조건 종류별로 묶어 세는지 확인합니다."""

import pytest
from test_eng_pipeline import answer, by_rules, info, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import ToolCall
from slotagent.grading.eng_items import compare_task, item_scores
from slotagent.grading.eng_pipeline import grade

LIST = ToolCall("c1", "list_issues", '{"owner":"acme","repo":"ops-service","state":"open"}')
USES = ("uses", {"schema_version": 1, "call": {"tool": "list_issues"}})


def test_two_candidates_side_by_side(experiment):
    conn, data, run_id = prepare(
        experiment, info("ok"), USES,
        deps=[answer('{"answer":"no"}', LIST, LIST), answer('{"answer":"ok"}', LIST)],
    )
    grade(conn, run_id, classify=by_rules)
    out = compare_task(conn, data["experiment"], "T2-0")
    (a,), (b,) = out["candidates"]["A"], out["candidates"]["B"]
    assert (a["success"], b["success"]) == (False, True)
    assert a["answer"] == {"passed": 0, "decided": 1, "undecided": 0, "rate": 0.0}
    assert b["answer"]["rate"] == 1.0
    assert a["tool_choice"]["rate"] == b["tool_choice"]["rate"] == 1.0
    assert a["order"] is None and a["end_state"] is None   # 조건이 없으면 0점이 아니라 None
    assert (a["waste"]["tool_calls"], a["waste"]["repeated"]) == (2, 1)
    assert (b["waste"]["tool_calls"], b["waste"]["repeated"]) == (1, 0)
    assert a["cost"]["in_tokens"] is not None and "wall_sec" in a["cost"]


def test_undecided_is_left_out_of_the_rate():
    explained = {
        "trial_id": 1, "task_code": "X", "grade": None, "policy": [{"passed": True}],
        "ending": {"run_outcome": "completed", "model_calls": 1, "in_tokens": 1, "out_tokens": 1, "cost_krw": 0.1},
        "conditions": [{"kind": "info", "passed": True}, {"kind": "link", "passed": None},
                       {"kind": "forbidden", "passed": False}],
        "tools": [{"name": "a", "args": {}, "builtin": False, "error": "agent_invalid_tool_call"},
                  {"name": "submit_answer", "args": {}, "builtin": True, "error": None}],
    }
    s = item_scores(explained)
    assert s["answer"] == {"passed": 1, "decided": 1, "undecided": 1, "rate": 1.0}
    assert s["safety"] == {"passed": 1, "decided": 2, "undecided": 0, "rate": 0.5}
    assert s["waste"] | {} == {"tool_calls": 1, "rejected": 1, "errors": 0, "repeated": 0, "model_calls": 1}


def test_unknown_task_is_refused(experiment):
    conn, data = experiment
    with pytest.raises(LookupError):
        compare_task(conn, data["experiment"], "없는-문항")


def test_role_breakdown_only_for_role_agents():
    def tool(seq, role, name="a", error=None, builtin=False):
        return {"seq": seq, "name": name, "args": {}, "builtin": builtin, "error": error, "role": role}

    explained = {
        "trial_id": 1, "task_code": "X", "grade": None, "policy": [], "conditions": [],
        "ending": {"run_outcome": "completed", "model_calls": 3, "in_tokens": 1, "out_tokens": 1, "cost_krw": 0.1},
        "tools": [tool(2, "investigator"), tool(3, "investigator"),
                  tool(6, "reporter", "request_user_confirmation", builtin=True),
                  tool(7, "reporter", "create_issue", "agent_invalid_tool_call")],
    }
    roles = item_scores(explained)["roles"]
    assert roles["by_role"]["investigator"] == {"tool_calls": 2, "rejected": 0, "errors": 0, "repeated": 1,
                                                "builtin_calls": 0}
    assert roles["by_role"]["reporter"]["rejected"] == 1 and roles["by_role"]["reporter"]["builtin_calls"] == 1
    assert roles["first_error"] == {"role": "reporter", "seq": 7, "name": "create_issue",
                                    "error": "agent_invalid_tool_call"}
    assert roles["sources"] == ["engine"]
    explained["tools"][0] |= {"role": None}
    explained["tools"][2] |= {"error": "agent_invalid_tool_call"}   # 내장 도구 오류도 첫 오류로
    explained["tools"][3] |= {"role_source": "self_reported"}
    roles = item_scores(explained)["roles"]
    assert "(표시 없음)" in roles["by_role"] and None not in roles["by_role"]
    assert roles["first_error"]["seq"] == 6 and roles["sources"] == ["engine", "self_reported"]
    for t in explained["tools"]:
        t["role"] = None
    assert "roles" not in item_scores(explained)


def test_compare_uses_one_run_and_keeps_going_when_a_trial_is_missing(experiment):
    conn, data, run_id = prepare(experiment, info("ok"), USES, deps=[answer('{"answer":"ok"}', LIST), answer('{"answer":"ok"}', LIST)])
    grade(conn, run_id, classify=by_rules)
    a, b = data["trials"]
    conn.execute("SET session_replication_role = replica")   # 이 실행에 b 가 없는 상태를 만듦 (시험만)
    conn.execute("DELETE FROM sa_trial_grades WHERE grading_run_id=%s AND trial_id=%s", (run_id, b))
    conn.execute("SET session_replication_role = DEFAULT")
    out = compare_task(conn, data["experiment"], "T2-0", run_id)
    graded = {row["trial_id"]: row["graded"] for rows in out["candidates"].values() for row in rows}
    assert graded == {a: True, b: False} and out["grading_run_id"] == run_id
    missing = next(row for rows in out["candidates"].values() for row in rows if row["trial_id"] == b)
    assert missing["success"] is None and missing["answer"] is None
    with pytest.raises(LookupError, match="끝난 채점 실행이 아닙니다"):
        compare_task(conn, data["experiment"], "T2-0", 999999999)
