"""① 외부 에이전트 결과 요약. 실제 실행 없음."""

import pytest
from test_eng_gateway import connect  # noqa: F401  (scripts 경로를 넣음)

import eng_agent_summary as summary  # isort: skip

LEAK = {"image_id": "sha256:a", "clean": True}
BOX = {"kind": "container", "image_id": "sha256:a", "files": ["a.yaml"], "leak_check": LEAK}


def row(task, reason=None, candidate="a", **over):
    return {"candidate": candidate, "task_code": task, "rep": 1, "run_outcome": "completed", "failure_reason": reason,
            "rule_success": reason is None, "rule_undecidable": reason == "rule_undecidable", "grading_mode": "dev_rules_only",
            "practice_environment": "local_pack_source", "pack_sha256": "p" * 64, "cost_krw": 10.0, "elapsed_sec": 4.0,
            "observation_scope": "gateway_tools_and_relay_models", "isolation": BOX, "model_calls": [{"model": "m"}],
            "model_rejections": [], "trial_id": f"{candidate}-{task}", "trace": {"t": task}, **over}


def test_pending_trials_widen_the_rate_and_environment_errors_leave_it():
    rows = [row("1"), row("2"), row("3", "rule_failed"), row("4", "truth_judge_required"), row("5", "rule_undecidable"),
            row("6", "submission_missing", run_outcome="env_error"), row("7", "outside_tool_used"), row("8", "out_of_scope")]
    group = summary.summarize(rows)["candidates"]["a"]
    assert group["counts"] == {"통과": 2, "실패": 3, "판정기 대기": 1, "보류": 1, "환경 오류": 1}
    assert group["rate"] == {"trials": 7, "low": 2 / 7, "high": 4 / 7}
    assert "29% ~ 57%" in summary.render(summary.summarize(rows))


@pytest.mark.parametrize(("over", "why"), [
    ({"isolation": {"kind": "none"}}, "격리 안 함"),
    ({"observation_scope": "gateway_tools_only"}, "모델 중계 안 씀"),
    ({"isolation": {**BOX, "leak_check": None}}, "이미지 검사 기록 없음"),
    ({"isolation": {**BOX, "leak_check": {**LEAK, "clean": False}}}, "이미지에 팩 흔적이 있거나 다 못 봄"),
    ({"isolation": {**BOX, "leak_check": {**LEAK, "image_id": "sha256:b"}}}, "검사한 이미지와 다름"),
])
def test_only_sealed_and_clean_trials_make_the_rate(over, why):
    group = summary.summarize([row("1", "rule_failed"), row("2", **over)])["candidates"]["a"]
    assert group["excluded"] == {why: 1} and group["excluded_counts"] == {"통과": 1}
    assert group["rate"] == {"trials": 1, "low": 0.0, "high": 0.0}


def test_customer_url_server_has_no_rate():
    rows = [row(str(n), reason, practice_environment="customer_http") for n, reason in enumerate(
        ("rule_failed", "data_not_frozen", None))]
    result = summary.summarize(rows)
    group = result["candidates"]["a"]
    assert group["rate"] is None and group["excluded_counts"] == {"실패": 1, "보류": 1, "통과": 1}
    assert "내지 않음" in summary.render(result)


def test_earlier_trials_accept_a_check_of_the_same_image_and_files():
    old = row("1", isolation={k: v for k, v in BOX.items() if k != "leak_check"})
    for check, used in (({**LEAK, "agent_files": ["a.yaml"]}, 1), ({**LEAK, "agent_files": []}, 0),
                        ({**LEAK, "image_id": "sha256:b", "agent_files": ["a.yaml"]}, 0)):
        assert summary.summarize([old], [check])["candidates"]["a"]["scored"] == used


@pytest.mark.parametrize(("second", "message"), [
    (row("2", strict_tools=True), "strict"), (row("2", pack_sha256="q" * 64), "평가팩"),
    (row("2", practice_environment="customer_stdio"), "자료 서버"), (row("1"), "두 번"), (row("2", grading_mode="x"), "규칙 채점"),
])
def test_trials_that_cannot_be_compared_are_refused(second, message):
    with pytest.raises(ValueError, match=message):
        summary.summarize([row("1"), second])


def test_pairs_use_common_trials_and_warn_when_the_tasks_differ():
    rows = [row("1"), row("2"), row("3", "rule_failed"), row("1", candidate="b"), row("2", "rule_failed", "b"),
            row("3", "truth_judge_required", "b"), row("4", candidate="b")]
    result = summary.summarize(rows)
    assert result["pairs"] == [{"a": "a", "b": "b", "common": 3, "same_trials": False, "both_pass": 1, "only_a": 1, "only_b": 0,
                                "both_fail": 0, "undecided": 1}]
    assert "바로 비교하면 안 됩니다" in summary.render(result)


def test_unknown_cost_is_not_shown_as_a_number():
    result = summary.summarize([row("1"), row("2", cost_krw=None)])
    assert result["candidates"]["a"]["cost_krw_mean"] is None and "모름" in summary.render(result)


def verdict(row, result="correct", status="ok", judge="j"):
    return {"trial_id": row["trial_id"], "trace_hash": summary.canonical_hash(row["trace"]), "judge": {"model": judge},
            "verdict": {"result_class": result, "judge_status": status}}


def test_old_method_lets_the_judge_overturn_rule_passes_and_is_marked():
    rows = [row("1"), row("2"), row("3", "truth_judge_required"), row("4", "truth_judge_required"), row("5", "rule_failed")]
    lines = [verdict(rows[0]), verdict(rows[1], "wrong_assertion"), verdict(rows[2]), verdict(rows[3], "ask_or_giveup", "undecidable")]
    result = summary.summarize(rows, (), lines)
    group = result["candidates"]["a"]
    assert group["counts"] == {"통과": 2, "실패": 2, "판정 불가": 1} and group["fail_reasons"] == {"judge_failed": 1, "rule_failed": 1}
    assert group["overturned"] == ["2#1"]
    assert (group["rate"]["low"], group["rate"]["high"]) == (2 / 5, 3 / 5)
    assert "예전 채점 방법" in summary.render(result) and "규칙 채점만" in summary.render(summary.summarize(rows))


def by_rules_first(row, *args):
    return {**verdict(row, *args), "judge": {"model": "j", "method": summary.METHOD}}


def test_rule_passes_are_final_and_only_the_rest_needs_the_judge():
    rows = [row("1"), row("2", "truth_judge_required"), row("3", "truth_judge_required"), row("4", "rule_failed")]
    result = summary.summarize(rows, (), [by_rules_first(rows[1]), by_rules_first(rows[2], "wrong_assertion")])
    group, text = result["candidates"]["a"], summary.render(result)
    assert group["counts"] == {"통과": 2, "실패": 2} and group["overturned"] == ["3#1"]   # 판정기만 떨어뜨린 것은 사람이 봄
    assert "예전 채점 방법" not in text and "규칙 채점만" not in text
    with pytest.raises(ValueError, match="판정이 없거나"):
        summary.summarize(rows, (), [by_rules_first(rows[1])])
    with pytest.raises(ValueError, match="채점 방법이나"):
        summary.summarize(rows, (), [by_rules_first(rows[1]), verdict(rows[2])])


def test_both_groups_are_shown_next_to_the_whole_rate(monkeypatch):
    monkeypatch.setattr(summary, "pack_groups", lambda sha: {"1": "규칙", "2": "규칙", "3": "판정기", "4": "판정기"})
    rows = [row("1"), row("2", "rule_failed"), row("3", "truth_judge_required"), row("4", "rule_failed")]
    result = summary.summarize(rows, (), [by_rules_first(rows[2])])
    group = result["candidates"]["a"]
    assert {k: v["rate"] for k, v in group["by_group"].items()} == {
        "규칙": {"trials": 2, "low": 0.5, "high": 0.5}, "판정기": {"trials": 2, "low": 0.5, "high": 0.5}}
    assert "| 50% | 50% (2건) | 50% (2건) |" in summary.render(result)
    monkeypatch.setattr(summary, "pack_groups", lambda sha: {})
    unknown = summary.render(summary.summarize(rows))
    assert "| 모름 | 모름 |" in unknown and "어느 묶음인지 모르는 시행 4건" in unknown


def test_groups_come_from_the_task_conditions_of_the_same_pack():
    path = summary.ROOT / "packs/it_ops/v0.5-350-1223-draft/pack.json"
    pack = summary.json.loads(path.read_text(encoding="utf-8"))
    groups = summary.pack_groups(summary.hashlib.sha256(path.read_bytes()).hexdigest())
    split = {t["code"]: t["split"] for t in pack["templates"]}
    counts = summary.Counter((split[t["template"]], groups[t["code"]]) for t in pack["tasks"])
    assert counts == {("dev", "규칙"): 130, ("dev", "판정기"): 20, ("held", "규칙"): 152, ("held", "판정기"): 48}
    assert summary.pack_groups("0" * 64) == {}


def test_partial_stale_or_mixed_verdicts_are_refused():
    rows = [row("1"), row("2")]
    for lines, message in (([verdict(rows[0])], "판정이 없거나"), ([verdict(rows[0]), {**verdict(rows[1]), "trace_hash": "x"}], "판정이 없거나"),
                           ([verdict(rows[0]), verdict(rows[1], judge="k")], "설정이 다른")):
        with pytest.raises(ValueError, match=message):
            summary.summarize(rows, (), lines)


def test_confirmed_memo_calls_are_shown():
    text = summary.render(summary.summarize([row("1", memo_tools={"calls": 2}), row("2")]))
    assert "메모 도구 사용 2회" in text and "메모 도구" not in summary.render(summary.summarize([row("1")]))


def test_trials_that_answered_after_a_step_limit_refusal_are_shown():
    cut = {"rejected_calls": [{"name": "t", "reason": "agent_max_steps"}]}
    rows = [row("1", "rule_failed", **cut), row("2", **cut), row("3", "submission_missing", run_outcome="agent_error", **cut),
            row("4", rejected_calls=[{"name": "t", "reason": "tool_not_allowed"}])]
    result = summary.summarize(rows)
    assert result["candidates"]["a"]["cut_short"] == {"실패": 1, "통과": 1}   # 답을 못 낸 시행은 이미 한도 실패로 보임
    assert "거절된 뒤 답을 낸 시행 2건" in summary.render(result)
    assert "거절된 뒤" not in summary.render(summary.summarize([rows[3]]))
