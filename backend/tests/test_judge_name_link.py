"""rc-1.16 name-link guidance, version isolation and the rc-1.15 comparison cases; no paid calls."""
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from slotagent.common import contracts
from slotagent.grading.pack_judge import (
    CONSISTENCY_GUIDANCE,
    NAME_LINK_GUIDANCE,
    QUESTIONS,
    judge_messages,
    parse,
    system_prompt,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_judge_name_link as compare  # noqa: E402

TIMED = "종료 시각이 2030-05-02T00:00:00+09:00 이상, 2030-05-03T00:00:00+09:00 미만인 실행 ID를 답해 줘."


def _item(version):
    trace = {"spans": [{"seq": 1, "kind": "tool", "name": "list_runs", "tool_args": {},
                        "tool_result": '[{"finished_at": "2030-05-02T12:00:00+09:00"}]'}], "final_answer": '{"run_ids":["a"]}'}
    return SimpleNamespace(judge_settings={"rubric_version": version}, conditions=[], prompt=TIMED, trace=trace)


@pytest.mark.parametrize("question, digest", [
    ("plan_steps", "d02338b8dca2310b"), ("grounded", "575f6f6117a73ccb"),
    ("appropriate", "7400319c45648ecc"), ("result_class", "3d349810f3346fcf")])
def test_rc115_prompts_stay_as_they_were(question, digest):
    assert hashlib.sha256(system_prompt(question, "rc-1.15").encode()).hexdigest()[:16] == digest


@pytest.mark.parametrize("question", QUESTIONS)
def test_rc116_adds_only_the_name_link_guidance_to_grounded(question):
    added = NAME_LINK_GUIDANCE if question == "grounded" else ""
    assert system_prompt(question, "rc-1.16") == system_prompt(question, "rc-1.15") + added
    old, new = (json.loads(judge_messages(_item(v), question, [])[1]["content"]) for v in ("rc-1.15", "rc-1.16"))
    assert old.pop("rubric_version") == "rc-1.15" and new.pop("rubric_version") == "rc-1.16"
    assert old == new   # includes the time table, which is input and not guidance
    assert ("observation_time_checks" in new) == (question in {"grounded", "result_class"})
    assert (CONSISTENCY_GUIDANCE in system_prompt(question, "rc-1.16")) == (question in {"grounded", "result_class"})


def test_rc116_keeps_the_strict_output_contract_and_is_a_valid_setting():
    bad = {"answer": "wrong_assertion", "result_class": "wrong_assertion", "first_fail_type": "wrong_assertion",
           "judge_status": "ok", "quote": "test"}
    with pytest.raises(ValueError):
        parse(json.dumps(bad), "result_class", "rc-1.16")
    with pytest.raises(ValueError):
        parse(json.dumps({**bad, "first_fail_type": "final_answer", "extra": 1}), "result_class", "rc-1.16")
    contracts.validate("grading", {"schema_version": 1, "temperature": 0, "votes": 3, "grounded_model": "gpt-4.1",
                                   "tiebreak_model": "gpt-4.1", "questions": ["plan_steps", "grounded", "result_class"],
                                   "rubric_version": "rc-1.16"}, part="judge_settings")


@pytest.fixture(scope="module")
def cases():
    return compare.constructed_cases()


def test_constructed_cases_use_dev_tasks_and_show_what_their_name_says(cases):
    _, dev = compare.dev_tasks(compare.PACK)
    assert len(cases) == 14 and len({c["name"] for c in cases}) == 14
    assert {c["expected"] for c in cases} == {"yes", "no"}
    for case in cases:
        assert case["task_code"] in dev and case["origin"] == "constructed"
        spans = case["trace"]["spans"]
        assert [s["seq"] for s in spans] == list(range(1, len(spans) + 1))
        names = [s["name"] for s in spans]
        service = next(w for w in case["prompt"].split() if w.startswith("svc-exp-")).removesuffix("의")
        repo = service.replace("svc-exp-", "acme/expansion-")
        lists = [s for s in spans if s["name"] == compare.DEPLOYS]
        repos = {r["repo"] for s in lists for r in json.loads(s["tool_result"])["items"]}
        linked = compare.CONTEXT in names
        assert linked == (case["kind"] in {"empty_then_linked_last", "other_run_value"})
        assert (len(repos) == 2) == (case["kind"] == "two_repositories")
        assert (lists[-1]["tool_args"].get("repo") == repo) == (case["kind"] in {"guessed_repository", "linked_only_by_agent"})
        if case["kind"] == "empty_then_linked_last":
            assert names[-1] == compare.CONTEXT and json.loads(spans[0]["tool_result"])["items"] == []
        if case["kind"] == "two_repositories":   # same run ids, so neither the id nor the question tells which one is meant
            rows = json.loads(lists[0]["tool_result"])["items"]
            by_repo = [{r["id"]: r for r in rows if r["repo"] == name} for name in sorted(repos)]
            assert by_repo[0].keys() == by_repo[1].keys()
            assert all(by_repo[0][i][f] != by_repo[1][i][f] for i in by_repo[0] for f in ("finished_at", "version", "sha"))
        for intent in case["trace"]["write_intents"]:
            assert spans[intent["span_seq"] - 1]["name"] == intent["tool_name"]
        payload = compare.messages_for(case, compare.NEW)[1]["content"]
        assert "expected" not in payload and case["kind"] not in payload   # the judge is not told what the case tests


def test_real_runs_need_dev_tasks_and_saved_old_votes(tmp_path):
    runs, judged = tmp_path / "runs.jsonl", tmp_path / "judged.jsonl"
    run = {"trial_id": "a" * 32, "task_code": "DEPLOY_RECOVERY-X001", "trace": {"spans": [], "final_answer": "{}"}}
    vote = {"trial_id": "a" * 32, "judge": {"settings": {"rubric_version": "rc-1.15"}},
            "votes": [{"question": "grounded", "answer": "no"}] * 3 + [{"question": "plan_steps", "answer": "yes"}]}
    judged.write_text(json.dumps(vote), encoding="utf-8")
    runs.write_text(json.dumps(run) + "\n" + json.dumps({**run, "trial_id": "b" * 32}), encoding="utf-8")
    case, = compare.real_cases([runs], judged, compare.PACK)
    assert case["saved"] == {"rc-1.15": ["no"] * 3} and case["versions"] == ["rc-1.16"]
    runs.write_text(json.dumps({**run, "task_code": "RUN_ISSUE_RELATION-X001"}), encoding="utf-8")
    with pytest.raises(ValueError, match="dev"):
        compare.real_cases([runs], judged, compare.PACK)


class FakeJudge:
    def __init__(self, answer="yes"):
        self.answer, self.calls = answer, 0

    def chat(self, **request):
        self.calls += 1
        return SimpleNamespace(text=json.dumps({"answer": self.answer, "quote": "span 1"}), cost_krw=Decimal(10))


def test_comparison_stops_at_the_budget_and_resumes_without_repeating_votes(cases, tmp_path):
    output, two = tmp_path / "out.json", cases[:2]
    dry = compare.run(output, two)
    assert dry["rows"] == [] and dry["planned_calls"] == 12
    first = FakeJudge()
    stopped = compare.run(output, two, budget_krw=60, adapter=first)
    assert stopped["stopped"] == "budget_guard" and 0 < first.calls < 12 and Decimal(stopped["spent_krw"]) <= 60
    second = FakeJudge()
    done = compare.run(output, two, adapter=second)
    assert first.calls + second.calls == 12 == len(done["rows"])
    assert all(all(c["as_expected"].values()) for c in done["cases"].values())
    with pytest.raises(ValueError, match="other inputs"):
        compare.run(output, cases[:3])


def test_one_different_vote_is_not_as_expected(cases):
    rows = [{"case": cases[0]["name"], "version": "rc-1.16", "answer": a} for a in ("yes", "yes", "no")]
    assert compare.summarize(cases[:1], rows)[cases[0]["name"]]["as_expected"] == {"rc-1.15": False, "rc-1.16": False}
