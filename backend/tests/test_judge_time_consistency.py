"""Public arithmetic evidence, provenance and version isolation; no paid calls."""
import copy
import json
from types import SimpleNamespace

import pytest

from slotagent.grading.pack_judge import CONSISTENCY_GUIDANCE, judge_messages, parse, system_prompt
from slotagent.grading.pack_time import MAX_RESULT_CHARS, MAX_ROWS, observation_time_checks

PROMPT = "종료 시각이 2030-05-02T00:00:00+09:00 이상, 2030-05-03T00:00:00+09:00 미만인 실행 ID를 답해 줘."


def trace(rows):
    return {"spans": [{"seq": 2, "kind": "tool", "name": "list_runs", "tool_args": {},
                       "tool_result": json.dumps(rows)}], "final_answer": '{"run_ids":["a","b"]}'}


@pytest.mark.parametrize("lower,upper,expected", [
    ("이상", "미만", [True, True, False]),
    ("초과", "미만", [False, True, False]),
    ("이상", "이하", [True, True, True]),
    ("초과", "이하", [False, True, True]),
])
def test_boundary_comparisons_use_offsets_and_requested_inclusivity(lower, upper, expected):
    prompt = PROMPT.replace("이상", lower).replace("미만", upper)
    data = trace([{"finished_at": value} for value in [
        "2030-05-01T15:00:00Z", "2030-05-02T14:59:00Z", "2030-05-02T15:00:00Z"]])
    before = copy.deepcopy(data)
    result = observation_time_checks(prompt, data)
    assert [r["in_interval"] for r in result["rows"]] == expected
    assert [r["record_path"] for r in result["rows"]] == ["/0", "/1", "/2"]
    assert result["rows"][0]["normalized_to_lower_offset"] == "2030-05-02T00:00:00+09:00"
    assert result["rows"][2]["normalized_to_lower_offset"] == "2030-05-03T00:00:00+09:00"
    assert data == before and result["verdict_provided"] is False
    data["final_answer"] = '{"run_ids":["a","b","c"]}'
    assert observation_time_checks(prompt, data) == result


def test_root_and_escaped_nested_paths_and_naive_timestamps():
    result = observation_time_checks(PROMPT, trace({"a/b~": [{"finished_at": "2030-05-02T12:00:00+09:00"}]}))
    assert result["rows"][0]["record_path"] == "/a~1b~0/0"
    root = observation_time_checks(PROMPT, trace({"finished_at": "2030-05-02T12:00:00+09:00"}))
    assert root["rows"][0]["record_path"] == ""
    naive = observation_time_checks(PROMPT, trace([{"finished_at": "2030-05-02T12:00:00"}]))
    assert naive["rows"] == [] and naive["skipped_span_seqs"] == [2]


@pytest.mark.parametrize("prompt", ["명확한 시간 범위 없음", PROMPT + PROMPT,
    PROMPT.replace("2030-05-02", "2030-02-30"), PROMPT.replace("2030-05-02", "2030-05-04")])
def test_ambiguous_or_invalid_ranges_do_not_invent_an_annotation(prompt):
    assert observation_time_checks(prompt, trace([])) is None


def test_zero_length_closed_and_open_ranges():
    prompt = PROMPT.replace("2030-05-03", "2030-05-02")
    data = trace([{"finished_at": "2030-05-01T15:00:00Z"}])
    assert observation_time_checks(prompt, data)["rows"][0]["in_interval"] is False
    assert observation_time_checks(prompt.replace("미만", "이하"), data)["rows"][0]["in_interval"] is True


def test_truncation_and_unreadable_observations_are_explicit():
    data = trace([{"finished_at": "2030-05-02T12:00:00+09:00"}] * (MAX_ROWS + 1))
    result = observation_time_checks(PROMPT, data)
    assert len(result["rows"]) == MAX_ROWS and result["truncated"] is True
    data = trace([])
    data["spans"][0]["tool_result"] = "not json"
    result = observation_time_checks(PROMPT, data)
    assert result["skipped_span_seqs"] == [2] and result["rows"] == []
    data["spans"][0]["tool_result"] = "x" * (MAX_RESULT_CHARS + 1)
    assert observation_time_checks(PROMPT, data)["skipped_span_seqs"] == [2]
    overflow = trace([{"finished_at": "9999-12-31T23:59:59Z"}])
    assert observation_time_checks(PROMPT, overflow)["skipped_span_seqs"] == [2]


@pytest.mark.parametrize("question", ["grounded", "result_class", "plan_steps", "appropriate"])
def test_only_rc115_grounded_and_result_receive_observation_arithmetic(question):
    data = trace([{"finished_at": "2030-05-02T12:00:00+09:00"}])
    new = SimpleNamespace(judge_settings={"rubric_version": "rc-1.15"}, conditions=[], prompt=PROMPT, trace=data)
    old = SimpleNamespace(**{**new.__dict__, "judge_settings": {"rubric_version": "rc-1.14"}})
    new_payload = json.loads(judge_messages(new, question, [(1, {"expected": "PRIVATE_EXPECTED"})])[1]["content"])
    old_payload = json.loads(judge_messages(old, question, [])[1]["content"])
    assert "observation_time_checks" not in old_payload
    relevant = question in {"grounded", "result_class"}
    assert ("observation_time_checks" in new_payload) == relevant
    assert (CONSISTENCY_GUIDANCE in system_prompt(question, "rc-1.15")) == relevant
    if relevant:
        evidence = json.dumps(new_payload["observation_time_checks"])
        assert "PRIVATE_EXPECTED" not in evidence and "final_answer" not in evidence
    else:
        assert system_prompt(question, "rc-1.14") == system_prompt(question, "rc-1.15")
    if question == "grounded":
        assert "specs" not in new_payload


def test_rc115_keeps_strict_failure_output_contract():
    bad = {"answer": "wrong_assertion", "result_class": "wrong_assertion", "first_fail_type": "wrong_assertion", "judge_status": "ok", "quote": "test"}
    with pytest.raises(ValueError):
        parse(json.dumps(bad), "result_class", "rc-1.15")
    bad["first_fail_type"] = "final_answer"
    assert parse(json.dumps(bad), "result_class", "rc-1.15") == bad


def test_rc115_resume_rejects_changed_arithmetic_source(tmp_path):
    from test_judge_temporal import smoke

    source = tmp_path / "rc115.json"
    report = smoke.run(source, temporal_regression=True, rubric_version="rc-1.15")
    assert len(report["source_sha256"]) == 2 and report["rows"] == []
    report["source_sha256"]["backend/src/slotagent/grading/pack_time.py"] = "changed"
    source.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(ValueError, match="source_sha256"):
        smoke.run(tmp_path / "resumed.json", temporal_regression=True, rubric_version="rc-1.15", resume_from=source)
