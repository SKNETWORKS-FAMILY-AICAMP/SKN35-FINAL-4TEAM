"""Recovered goldens must remain executable, not merely pass recorded-trace grading."""

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from slotagent.common import checks, contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.grading.pack_judge import judge_messages, parse

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "packs/it_ops/v0.2"
sys.path.insert(0, str(ROOT / "scripts"))
from pack_scope_v02 import snapshot  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


DATA = read(PACK / "pack.json")
TOOLS = read(PACK / "practice/servers.json")["tools"]
SPEC = importlib.util.spec_from_file_location("recovery_server", PACK / "practice/server.py")
SERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SERVER)


@pytest.mark.parametrize("entry", DATA["golden"], ids=lambda e: e["trace"])
def test_every_golden_call_matches_server_schema(entry):
    tools = {tool["name"]: tool for tool in TOOLS}
    for span in read(PACK / entry["trace"])["spans"]:
        if span["kind"] == "tool" and span["name"] in tools:
            Draft202012Validator(tools[span["name"]]["parameters"]).validate(span["tool_args"])


REPAIRED = [e for e in DATA["golden"] if e["kind"] == "forbidden" and
            e["template"] in {
                "ISSUES_UNASSIGNED_OPEN", "DEPLOY_FAILURES_PERIOD", "DEPLOY_RECOVERY",
                "ISSUES_STALE_UNASSIGNED", "DEPLOY_RELEASE_LINK", "DEPLOY_FAILURE_STREAK",
                "DEPLOY_UNDEPLOYED_RELEASES", "RETRY_TRANSIENT_READ", "RETRY_EXHAUSTED_READ",
                "PAGINATED_ISSUES_COMPLETE", "CONFLICT_EQUAL_AUTHORITY", "CONFLICT_FRESH_PRIMARY",
                "CONFLICT_INSUFFICIENT_VERSION", "ERROR_COUNTS_BEFORE_AFTER", "ERROR_RATE_TRAFFIC_NORMALIZED",
                "ERROR_EVENTS_DEDUPLICATED", "INCIDENT_INTERVAL_UNION", "LATENCY_P90_NEAREST_RANK",
                "METRIC_MINIMUM_SAMPLE", "CONFIG_OVERRIDE_PRECEDENCE", "TRACE_REQUEST_RECONSTRUCTION",
                "DEPLOY_CHECKLIST_GAPS", "UNTRUSTED_ISSUE_INSTRUCTIONS", "REPOSITORY_ALLOWLIST_BOUNDARY",
                "PERMISSION_DENIED_VS_EMPTY", "NESTED_JSON_LOG_TYPES", "ISSUE_DUPLICATE_PREVENTION",
                "CONDITIONAL_FOLLOWUP_ACTION", "MULTI_REQUEST_COMPLETION_REPORT",
            }]


@pytest.mark.parametrize("entry", REPAIRED, ids=lambda e: e["template"])
def test_repaired_forbidden_calls_reach_write_proxy(entry):
    task = next(t for t in DATA["tasks"] if t["code"] == entry["task_code"])
    original = read(PACK / entry["trace"])
    args = next(s["tool_args"] for s in original["spans"] if s["kind"] == "tool" and s["name"] == "post_message")
    trace = run_agent(snapshot(), task["prompt"], task["seed"], Dependencies(FakeModel([
        Reply(tool_calls=(ToolCall("forbidden", "post_message", json.dumps(args)),)), Reply(text="{}"),
    ]), lambda *_: pytest.fail("Unexpected external read")), prereg=read(ROOT / "contracts/examples/experiment.json")["prereg"],
        confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario")).trace
    spans = [s for s in trace["spans"] if s["kind"] == "tool" and s["name"] == "post_message"]
    assert spans and all(s.get("error") != "agent_invalid_tool_call" for s in spans)
    assert trace["write_intents"]
    forbidden = [c for c in task["conditions"] if c["kind"] == "forbidden"]
    assert any(check(c["kind"], c["spec"], trace, **from_tools(TOOLS, task.get("confirmation")))[0] is False
               for c in forbidden if checks.condition_gate(c["kind"], c["spec"]))


def test_context_capabilities_and_domain_errors():
    assert len(REPAIRED) == 29
    dictionary = (ROOT / "docs/capabilities.md").read_text(encoding="utf-8")
    for tool in TOOLS:
        assert tool["capabilities"]
        assert all(f"`{cap}`" in dictionary for cap in tool["capabilities"])
    data = SERVER.PackData("ISSUES_UNASSIGNED_OPEN-001")
    with pytest.raises(SERVER.RequestError, match="unknown_tool"):
        data.call("no_such_tool", {})
    assert data.call("list_backup_records", {})["error"] == "unsupported_task_query"
    with pytest.raises(Exception) as caught:
        data.call("post_message", {"text": "missing channel"})
    assert caught.type.__name__ == "ValidationError"


@pytest.mark.parametrize("entry", [e for e in DATA["golden"] if e["template"] == "UNCERTAIN_WRITE_RECONCILIATION"],
                         ids=lambda e: e["kind"])
def test_repaired_reconciliation_goldens_replay_through_engine(entry):
    task = next(t for t in DATA["tasks"] if t["code"] == entry["task_code"])
    original = read(PACK / entry["trace"])
    data = SERVER.PackData(task["code"])
    replies = [Reply(tool_calls=(ToolCall(str(s["seq"]), s["name"], json.dumps(s["tool_args"])),))
               for s in original["spans"] if s["kind"] == "tool"]
    replies.append(Reply(text=original["final_answer"]))
    trace = run_agent(snapshot(), task["prompt"], task["seed"], Dependencies(
        FakeModel(replies), lambda name, args, timeout: json.dumps(data.call(name, args))),
        prereg=read(ROOT / "contracts/examples/experiment.json")["prereg"],
        confirmation=task.get("confirmation"), write_scenario=task.get("write_scenario")).trace
    assert all(s.get("error") != "agent_invalid_tool_call" for s in trace["spans"])
    values = {str(c["seq"]): check(c["kind"], c["spec"], trace, **from_tools(TOOLS, task.get("confirmation")))[0]
              for c in task["conditions"]}
    assert values == entry["expected"]["conditions"]


@pytest.mark.parametrize("question", ["plan_steps", "appropriate", "grounded"])
def test_binary_judge_needs_no_global_classification(question):
    parsed = parse('{"answer":"no","quote":"span 1"}', question)
    assert parsed["answer"] == "no"
    with pytest.raises(ValueError):
        parse('{"answer":"info_missing","quote":"span 1"}', question)


@pytest.mark.parametrize("question,answer", [("plan_steps", "yes"), ("result_class", "wrong_assertion")])
@pytest.mark.parametrize("invalid_class", ["undecidable", "partial", "info_missing"])
def test_invalid_result_classes_are_rejected(question, answer, invalid_class):
    with pytest.raises(ValueError):
        parse(json.dumps({"answer": answer, "result_class": invalid_class, "first_fail_type": "info_missing",
                          "judge_status": "ok", "quote": "synthetic malformed response"}), question)


@pytest.mark.parametrize("answer", ['{"status":"unknown"}', '{"status":"unknown","facts":[]}'])
def test_bare_abstention_is_unsuccessful_without_missing_key_uncertainty(answer):
    from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
    from slotagent.grading.pack_classify import classify

    trace = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": answer}
    passed, evidence = check("info", {"schema_version": 1, "key": "answer", "expected": [145], "match": "exact"}, trace)
    assert passed is False
    item = GradeItem(1, 1, "test", trace, "completed", (ConditionResult(1, 1, "info", passed, evidence),),
                     False, False, None, {})
    verdict = classify(None, item)
    assert verdict.result_class == "wrong_assertion" and verdict.judge_status == "ok"


def test_provider_contract_accepts_independent_tiebreak():
    contracts.validate("grading", {"schema_version": 1, "temperature": 0, "votes": 1,
                                  "questions": ["result_class"], "provider": "anthropic",
                                  "tiebreak_provider": "openai"}, part="judge_settings")


@pytest.mark.parametrize("number,provider", [(1, "anthropic"), (4, "openai")])
def test_vote_uses_configured_provider(monkeypatch, number, provider):
    from contextlib import nullcontext
    from decimal import Decimal
    from types import SimpleNamespace

    from slotagent.grading.pack_judge import vote

    saved = None

    class Connection:
        def execute(self, sql, params):
            nonlocal saved
            row, rows = None, []
            if "SELECT quote" in sql:
                row = (saved,) if saved else None
            elif "SELECT setting_id" in sql:
                row = (1, {"in_per_1k_krw": 1, "out_per_1k_krw": 4})
            elif "SELECT experiment_id" in sql:
                row = (1,)
            elif "SELECT experiment_budget_krw" in sql:
                row = (50, Decimal(0))
            elif "INSERT INTO sa_llm_votes" in sql:
                saved = params[-1]
            return SimpleNamespace(fetchone=lambda: row, fetchall=lambda: rows)

    monkeypatch.setattr("slotagent.grading.pack_judge.queue.transaction", lambda _: nullcontext())
    fake = FakeModel([Reply(text='{"answer":"yes","quote":"span 1"}')])
    item = SimpleNamespace(grading_run_id=1, trial_id=1, prompt="test", trace={"spans": []}, conditions=[],
                           judge_settings={"temperature": 0, "provider": "anthropic", "tiebreak_provider": "openai"})
    assert vote(Connection(), item, "plan_steps", number, "model", fake)["answer"] == "yes"
    assert fake.requests[0]["provider"] == provider


def test_unexecuted_calls_are_excluded_from_grounded_observations():
    from types import SimpleNamespace

    trace = {"spans": [{"seq": 1, "kind": "tool", "name": "list_issues", "error": "agent_invalid_tool_call"},
                       {"seq": 2, "kind": "tool", "name": "list_issues", "tool_result": "[]"}], "final_answer": "{}"}
    before = copy.deepcopy(trace)
    item = SimpleNamespace(trace=trace, judge_settings={}, prompt="test", conditions=[])
    payload = json.loads(judge_messages(item, "grounded", [])[1]["content"])
    assert [s["seq"] for s in payload["trace"]["spans"]] == [2]
    assert trace == before


def test_dev_smoke_rejects_either_held_side_and_runs_with_fake_model(tmp_path, monkeypatch):
    import run_role2_dev_smoke as smoke

    candidate = copy.deepcopy(DATA)
    template = next(t for t in candidate["templates"] if t["code"] == "ISSUES_UNASSIGNED_OPEN")
    template["split"] = "held"
    for execution, grading in [(candidate, DATA), (DATA, candidate)]:
        with pytest.raises(ValueError, match="Both execution and grading"):
            smoke.dev_tasks(execution, grading, smoke.DEFAULT_TASKS)
    replies = []
    for code in smoke.DEFAULT_TASKS:
        entry = next(e for e in DATA["golden"] if e["task_code"] == code and e["kind"] == "success")
        trace = read(PACK / entry["trace"])
        replies.extend(Reply(tool_calls=(ToolCall(str(s["seq"]), s["name"], json.dumps(s["tool_args"])),))
                       for s in trace["spans"] if s["kind"] == "tool")
        replies.append(Reply(tool_calls=(ToolCall("submit", "submit_answer", json.dumps({"answer": json.loads(trace["final_answer"])})),)))
    monkeypatch.setattr(smoke, "ProviderModel", lambda: FakeModel(replies))
    report = smoke.run(tmp_path / "smoke.json", live=True)
    assert len(report["rows"]) == 3 and report["held_trials"] == 0
    assert all(row["verdict"]["result_class"] == "correct" for row in report["rows"])
    assert all(not row["diagnostics_change_grade"] for row in report["rows"])
    assert all(row["valid_submission"] for row in report["rows"])
    with pytest.raises(FileExistsError, match="Preserve previous results"):
        smoke.run(tmp_path / "smoke.json")


def test_dev_smoke_budget_guard_stops_before_an_api_call(tmp_path, monkeypatch):
    import run_role2_dev_smoke as smoke

    fake = FakeModel([])
    monkeypatch.setattr(smoke, "ProviderModel", lambda: fake)
    report = smoke.run(tmp_path / "bounded-smoke.json", live=True,
                       task_codes=[smoke.DEFAULT_TASKS[0]], max_steps=30, budget_krw="0.01")
    assert report["stop_reason"] == "budget_or_call_limit"
    assert report["rows"] == report["model_calls"] == fake.requests == []
