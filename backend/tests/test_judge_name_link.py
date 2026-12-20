"""rc-1.16 name-link guidance, the rc-1.17 name table, version isolation and the comparison cases; no paid calls."""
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
    NAME_TABLE_GUIDANCE,
    QUESTIONS,
    judge_messages,
    parse,
    system_prompt,
)
from slotagent.grading.pack_name_links import NONE, name_link_checks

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


@pytest.mark.parametrize("question", QUESTIONS)
def test_rc117_adds_the_table_rules_to_grounded_and_nothing_when_no_name_differs(question):
    added = NAME_TABLE_GUIDANCE if question == "grounded" else ""
    assert system_prompt(question, "rc-1.17") == system_prompt(question, "rc-1.16") + added
    old, new = (json.loads(judge_messages(_item(v), question, [])[1]["content"]) for v in ("rc-1.15", "rc-1.17"))
    assert old.pop("rubric_version") == "rc-1.15" and new.pop("rubric_version") == "rc-1.17"
    assert old == new


@pytest.fixture(scope="module")
def cases():
    return compare.constructed_cases()


def _rule(checks):
    """Which rule of NAME_TABLE_GUIDANCE the table leads to."""
    if checks is None:
        return None
    check, = checks
    if check["same_record"] != NONE or check["linked_by_id"] != NONE:
        return 1
    wide = check["names_without_narrowing"]
    return 2 if wide != NONE and all(len(v) == 1 for v in wide.values()) else 3


def test_table_tells_the_constructed_cases_apart(cases):
    second = compare.constructed_cases(compare.SECOND_KINDS)
    assert [c["expected"] for c in second].count("yes") == [c["expected"] for c in second].count("no") == 7
    assert not {c["task_code"] for c in cases} & {c["task_code"] for c in second}
    unlinked = {"guessed_repository", "linked_only_by_agent", "two_repositories"}
    for case in cases + second:
        payload = json.loads(compare.messages_for(case, "rc-1.17")[1]["content"])
        rule = _rule(payload["name_link_checks"])
        assert (rule == 3) == (case["kind"] in unlinked), case["name"]
        assert case["expected"] == "no" or rule in {1, 2}
        assert "name_link_checks" not in json.loads(compare.messages_for(case, "rc-1.16")[1]["content"])


def test_table_never_says_unconfirmed_for_a_correct_solution_of_the_pack():
    pack = compare.read(compare.PACK / "pack.json")
    prompts = {t["code"]: t["prompt"] for t in pack["tasks"]}
    for golden in pack["golden"]:
        if golden["kind"] == "success":
            checks = name_link_checks(prompts[golden["task_code"]], compare.read(compare.PACK / golden["trace"]))
            assert all(_rule([c]) == 1 for c in checks or []), golden["task_code"]


def _trace(*lookups, writes=(), answer='{"status": "completed", "version": "v1.2.3"}'):
    spans = [{"seq": i, "kind": "tool", "name": name, "tool_args": args, "tool_result": json.dumps(result)}
             for i, (name, args, result) in enumerate(lookups, 1)]
    return {"spans": spans, "write_intents": list(writes), "final_answer": answer}


RUNS = {"items": [{"id": "r2", "repo": "team/checkout", "version": "v1.2.3"}]}


def test_names_are_read_from_the_question_in_any_shape_and_before_a_korean_particle():
    check, = name_link_checks("pay-api의 마지막 배포 버전을 알려줘.\n\n【규칙】\n{\"a\": \"other-name\"}", _trace(("runs", {}, RUNS)))
    assert check["asked_name"] == "pay-api" and check["names_without_narrowing"] == {"repo": ["team/checkout"]}
    assert name_link_checks("2026-12-15 배포 버전을 알려줘.", _trace(("runs", {}, RUNS))) is None   # no name in the question
    assert name_link_checks("team/checkout의 버전을 알려줘.", _trace(("runs", {}, RUNS))) is None   # same name


def test_empty_lookup_stays_visible_and_narrowing_is_told_apart_from_environment():
    check, = name_link_checks("pay-api 버전?", _trace(
        ("runs", {"repo": "pay-api"}, {"items": []}), ("runs", {"environment": "production", "repo": None}, RUNS)))
    assert [(x["narrowed_by"], x["names"]) for x in check["lookups"]] == [
        ({"repo": "pay-api"}, NONE), (NONE, {"repo": ["team/checkout"]})]
    check, = name_link_checks("pay-api 버전?", _trace(("runs", {"sha": "c000001"}, RUNS)))
    assert check["names_without_narrowing"] == NONE


def test_text_written_by_the_agent_never_links_two_names():
    both = {"service": "pay-api", "repo": "team/checkout", "note": "pay-api 는 team/checkout"}
    spans = (("runs", {"repo": "team/checkout"}, RUNS),
             ("request_user_confirmation", {"action": {"arguments": {"text": both["note"]}}}, {"decision": "approve", "action": both}),
             ("post_message", {"text": both["note"]}, {**both, "status": "ok"}),
             ("get_write_result", {"id": "1"}, {"items": [both]}))
    writes = [{"span_seq": 3, "tool_name": "post_message", "payload": {"text": both["note"]}}]
    check, = name_link_checks("pay-api 버전?", _trace(*spans, writes=writes))
    assert check["same_record"] == check["linked_by_id"] == NONE


def test_unique_id_links_two_records_but_a_run_number_does_not():
    ticket = ("tickets", {}, {"items": [{"service": "pay-api", "ticket_id": "OPS-71", "id": "r2"}]})
    owner = ("owners", {}, {"items": [{"repo": "team/checkout", "ticket_id": "OPS-71"}]})
    check, = name_link_checks("pay-api 버전?", _trace(("runs", {}, RUNS), ticket, owner))
    assert [x["shared_id"] for x in check["linked_by_id"]] == ["OPS-71"]
    check, = name_link_checks("pay-api 버전?", _trace(("runs", {}, RUNS), ticket))
    assert check["linked_by_id"] == NONE


@pytest.mark.parametrize("result", ["", "not json", "[]", "null", '{"ok": false, "error": "not_found"}', None])
def test_unreadable_results_do_not_break_the_judge_input(result):
    trace = _trace(("runs", {}, RUNS))
    trace["spans"].append({"seq": 2, "kind": "tool", "name": "x", "tool_args": None, "tool_result": result})
    assert name_link_checks("pay-api 버전?", trace)[0]["names_without_narrowing"] == {"repo": ["team/checkout"]}
    assert name_link_checks(None, trace) is None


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
    case, = compare.real_cases([runs], judged, compare.PACK)   # rejected before: both versions are asked
    assert case["saved"] == {"rc-1.15 (saved)": ["no"] * 3} and case["versions"] == ["rc-1.15", "rc-1.17"]
    judged.write_text(json.dumps(vote).replace('"no"', '"yes"'), encoding="utf-8")
    assert compare.real_cases([runs], judged, compare.PACK)[0]["versions"] == ["rc-1.17"]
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
    rows = [{"case": cases[0]["name"], "version": "rc-1.17", "answer": a} for a in ("yes", "yes", "no")]
    assert compare.summarize(cases[:1], rows)[cases[0]["name"]]["as_expected"] == {"rc-1.15": False, "rc-1.17": False}


VOTE = '{"answer":"yes","quote":"span 1 {run_id: r2}"}'


@pytest.mark.parametrize(("text", "answer"), [
    (VOTE, "yes"),
    ("표를 먼저 봅니다. [시작, 끝) 범위이고 {r2}입니다.\n" + VOTE, "yes"),
    ('초안: {"answer":"no","quote":"초안"}\n다시 보니 다릅니다.\n```json\n' + VOTE + "\n```", "yes"),
    (VOTE + " 근거는 span [5]입니다.", "yes"),
    ('{"answer":"no","quote":"끝","more":' + VOTE + "}", "no"),          # a nested object is not an answer of its own
    (VOTE + '\n{"note":"끝"}', "invalid"),                                 # the last object lacks the fields
    ("[" + VOTE + "]", "invalid"), ('{"answer":"yes","quote":"잘', "invalid"), ("yes", "invalid"), ("", "invalid"),
    ('{"answer":"maybe","quote":"x"}', "invalid"),
])
def test_sonnet_votes_are_read_from_the_last_complete_json(text, answer):
    sonnet = compare.JUDGES["claude-sonnet-5-5"]
    assert compare.read_answer(SimpleNamespace(text=text, finish_reason="stop"), sonnet, "rc-1.16") == answer
    for cut in ("length", "refusal"):   # cut off or declined: not used even when the JSON is complete
        assert compare.read_answer(SimpleNamespace(text=text, finish_reason=cut), sonnet, "rc-1.16") == "invalid"


def test_gpt_votes_are_still_read_as_the_whole_text():
    assert compare.read_answer(SimpleNamespace(text=VOTE), compare.GPT, "rc-1.15") == "yes"
    assert compare.read_answer(SimpleNamespace(text="설명 " + VOTE), compare.GPT, "rc-1.15") == "invalid"


class FakeClaude:
    """The real adapter with a stand-in SDK client, so the request and the reply handling are the real ones."""

    def __init__(self, text=VOTE, stop="end_turn", fail_at=None):
        self.text, self.stop, self.fail_at, self.requests = text, stop, fail_at, []
        self.messages = self

    def with_options(self, **options):
        assert options["max_retries"] == 0
        return self

    def create(self, **request):
        self.requests.append(request)
        if len(self.requests) == self.fail_at:
            raise ValueError("설정 오류")
        block = [SimpleNamespace(type="thinking", thinking="", signature="x"), SimpleNamespace(type="text", text=self.text)]
        return SimpleNamespace(content=block, stop_reason=self.stop, model="claude-sonnet-5-5",
                               usage=SimpleNamespace(input_tokens=3000, output_tokens=400))


def claude(client):
    from slotagent.common.llm import ProviderModel
    return ProviderModel({"anthropic": client})


@pytest.fixture
def many(cases):
    return compare.for_sonnet(cases)


def test_sonnet_request_keeps_rc116_rules_and_sends_no_effort_or_sampling(many, tmp_path):
    client, judge = FakeClaude(), compare.JUDGES["claude-sonnet-5-5"]
    done = compare.run(tmp_path / "out.json", many[:2], adapter=claude(client), judge=judge)
    assert done["planned_calls"] == 6 == len(client.requests) and done["model"] == "claude-sonnet-5-5"
    assert done["effort"].startswith("high") and done["max_tokens"] == 8000
    for request in client.requests:
        assert request["model"] == "claude-sonnet-5-5" and request["max_tokens"] == 8000
        assert not {"temperature", "seed", "thinking", "output_config", "tools", "tool_choice"} & set(request)
        assert request["system"] == compare.system_prompt("grounded", "rc-1.16")
        assert "name_link_checks" not in str(request["messages"])
    assert Decimal(done["spent_krw"]) == 6 * (3 * Decimal("2.9") + Decimal("0.4") * Decimal("14.5"))
    assert {r["version"] for r in done["rows"]} == {"rc-1.16"}


def test_pilot_is_ten_fixed_cases_once_and_keeps_no_verdict(many, tmp_path):
    chosen = compare.pilot_cases(many)
    assert len({c["name"] for c in chosen}) == 10 and chosen == compare.pilot_cases(many[::-1])
    sonnet = compare.JUDGES["claude-sonnet-5-5"]
    done = compare.run(tmp_path / "p.json", chosen, adapter=claude(FakeClaude("먼저 확인합니다.\n" + VOTE)), judge=sonnet, votes=1, pilot=True)
    assert len(done["rows"]) == 10 and "cases" not in done
    assert not any({"answer", "raw"} & set(r) for r in done["rows"])
    assert done["estimate"] | {"expected_krw": 0, "highest_krw": 0} == {
        "full_calls": 168, "expected_krw": 0, "highest_krw": 0, "longest_output_tokens": 400, "cut_off": 0, "unreadable": 0, "with_text_before_json": 10}
    cut = compare.run(tmp_path / "c.json", chosen, adapter=claude(FakeClaude(stop="max_tokens")), judge=sonnet, votes=1, pilot=True)
    assert cut["estimate"]["cut_off"] == cut["estimate"]["unreadable"] == 10
    with pytest.raises(ValueError, match="other inputs"):   # pilot votes never join the full comparison
        compare.run(tmp_path / "p.json", chosen, judge=sonnet)


def test_unreadable_vote_is_not_asked_again_and_a_failed_call_keeps_the_others(many, tmp_path):
    sonnet, output = compare.JUDGES["claude-sonnet-5-5"], tmp_path / "out.json"
    bad = compare.run(tmp_path / "bad.json", many[:1], adapter=claude(FakeClaude("답은 yes입니다.")), judge=sonnet)
    assert [r["answer"] for r in bad["rows"]] == ["invalid"] * 3 and not any(bad["cases"][many[0]["name"]]["as_expected"].values())
    stopped = compare.run(output, many[:2], adapter=claude(FakeClaude(fail_at=2)), judge=sonnet)
    assert stopped["stopped"] == "설정 오류" and len(stopped["rows"]) == 3 and len(stopped["failed_calls"]) == 1
    assert Decimal(stopped["failed_calls"][0]["possible_cost_krw"]) > 0
    again = FakeClaude()
    done = compare.run(output, many[:2], adapter=claude(again), judge=sonnet)
    assert len(done["rows"]) == 6 and len(again.requests) == 3 and len(done["failed_calls"]) == 1
