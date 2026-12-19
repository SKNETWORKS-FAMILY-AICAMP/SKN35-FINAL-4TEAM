"""① 항목별 점수 (로드맵 3단계). 저장 채점 결과를 조건 종류별로 묶어 세는지 확인합니다."""

import pytest
from test_eng_pipeline import answer, by_rules, info, prepare
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import ToolCall
from slotagent.grading.eng_explain import explain_trial
from slotagent.grading.eng_items import compare_pair, compare_task, item_scores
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


def trial(success, tools, **conditions):
    """conditions: 이름=(종류, 통과, 근거 호출 번호). 관문 조건만."""
    return {
        "trial_id": int(success), "task_code": "X", "grade": {"success": success},
        "tools": [{"seq": i, "name": n, "args": a, "result": r, "error": e, "builtin": False}
                  for i, (n, a, r, e) in enumerate(tools)],
        "conditions": [{"seq": i, "kind": kind, "gate": kind != "forbidden", "passed": ok, "expected": name, "span_seqs": seqs, "found": None}
                       for i, (name, (kind, ok, seqs)) in enumerate(conditions.items(), 1)],
    }


@pytest.mark.parametrize(("other", "expected"), [
    ([], "not_called"),
    ([("read", {"id": 2}, "b", None)], "other_args"),
    ([("read", {"id": 1}, "x", "tool_error")], "error"),
    ([("read", {"id": 1}, "old", None)], "other_result"),
    ([("read", {"id": 1}, "x", "tool_error"), ("read", {"id": 1}, "a", None)], "same_result"),
])
def test_pair_shows_what_the_failed_trial_did_with_the_needed_call(other, expected):
    good = trial(True, [("list", {}, "l", None), ("read", {"id": 1}, "a", None)], need=("link", True, [1]))
    bad = trial(False, [("list", {}, "l", None), *other], need=("link", False, []))
    (split,) = compare_pair(good, bad)["splits"]
    assert [(c["name"], c["in_failed"]) for c in split["passed_calls"]] == [("read", expected)]
    assert split["failed_calls"] == []


def test_pair_points_to_the_wrong_write_and_keeps_quiet_without_a_rule_split():
    good = trial(True, [], ban=("forbidden", True, []), ok=("link", True, []))
    bad = trial(False, [("post", {"to": "x"}, "", None)], ban=("forbidden", False, [0]), ok=("link", True, []))
    (split,) = compare_pair(good, bad)["splits"]
    assert (split["kind"], [c["name"] for c in split["failed_calls"]]) == ("forbidden", ["post"])
    held_back = trial(False, [], ban=("forbidden", True, []), ok=("link", None, []))   # 보류는 갈린 것으로 안 봄
    assert compare_pair(good, held_back)["splits"] == []


@pytest.mark.parametrize(("value", "good_result", "target", "bad_result", "expected"), [
    ("v6.2.0", "tag v6.2.0", 1, "v6.2.0 뒤에 v6.3.0", "same_call"),
    ("v6.2.0", "tag v6.2.0", 2, "tag v6.2.0", "elsewhere"),      # 다른 대상의 같은 값
    ("v6.2.0", "tag v6.2.0", 1, "v6.2.01", "not_found"),
    (123, '{"n": 123}', 1, '{"n": 123.45}', "not_found"),        # 소수점 앞만 겹침
    (1234, '{"n": 1234}', 1, "1,234", "not_found"),              # 표기가 다르면 못 찾음 (뜻은 같을 수 있음)
    (123, "[123, 456]", 1, "[123,456]", "same_call"),            # 배열의 쉼표는 천 단위가 아님
    ([123, 456], "[123, 456]", 1, '{"ids":[456,123]}', "same_call"),
    (123, "[123]", 1, "[-123]", "not_found"),
    (123, "n=123", 1, "n: -123", "not_found"),
    (123, "PR-123", 1, '{"title": "PR-123"}', "same_call"),
    ("v6.2.0", "summary", 1, "v6.2.0", None),                    # 성공 쪽 응답에도 없으면 모름
    ("ab", "ab", 1, "ab", None),
])
def test_pair_says_only_where_the_same_text_appeared(value, good_result, target, bad_result, expected):
    good = trial(True, [("read", {"id": 1}, good_result, None)], version=("info", True, []))
    good["conditions"][0]["found"] = value
    bad = trial(False, [("read", {"id": target}, bad_result, None)], version=("info", False, []))
    (split,) = compare_pair(good, bad)["splits"]
    assert split["answer_text"] == expected


@pytest.mark.parametrize(("reply", "expected"), [("not_found", "same_result"), ("forbidden", "error")])
def test_pair_compares_expected_business_errors(reply, expected):
    good = trial(True, [("read", {}, "not_found", "tool_error")], need=("link", True, [0]))
    bad = trial(False, [("read", {}, reply, "tool_error")], need=("link", False, []))
    (split,) = compare_pair(good, bad)["splits"]
    assert split["passed_calls"][0]["in_failed"] == expected


def test_pair_refuses_wrong_order_and_other_tasks():
    good, bad = (trial(ok, [], need=("link", ok, [])) for ok in (True, False))
    for pair in [(bad, good), (good, good), (good, {**bad, "task_code": "Y"}), (good, trial(False, [], other=("link", False, [])))]:
        with pytest.raises(ValueError):
            compare_pair(*pair)


def test_pair_from_stored_grades(experiment):
    conn, data, run_id = prepare(experiment, info("ok"), USES, deps=[answer('{"answer":"no"}'), answer('{"answer":"ok"}', LIST)])
    grade(conn, run_id, classify=by_rules)
    out = compare_task(conn, data["experiment"], "T2-0")["candidates"]
    good, bad = (explain_trial(conn, out[label][0]["trial_id"], run_id) for label in ("B", "A"))
    reply, split = compare_pair(good, bad)["splits"]
    assert (reply["kind"], reply["gate"], reply["passed_calls"], reply["failed_calls"]) == ("info", True, [], [])
    assert (split["kind"], split["gate"]) == ("uses", False)   # 진단 조건은 참고로 표시
    assert [(c["name"], c["in_failed"]) for c in split["passed_calls"]] == [("list_issues", "not_called")]
