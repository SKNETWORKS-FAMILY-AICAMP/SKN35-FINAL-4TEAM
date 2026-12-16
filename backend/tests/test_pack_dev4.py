"""Scenario diversity, legitimate stops, public interface and absence evidence safety."""

# ruff: noqa: E402

import copy
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

import build_pack_dev4 as builder
from revise_pack_v03 import final_expectation, module, read
from run_pack_fair_comparison import prepare, run_trial

from slotagent.common import contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.write_proxy import WriteProxy
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_json_evidence import collection_absent
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import read_pack


def load():
    pack, _, _ = read_pack(builder.DEST)
    manifest = read(builder.DEST / "practice/servers.json")
    return pack, {t["code"]: t for t in pack["tasks"]}, manifest


def test_generation_is_reproducible_and_preserves_dev3(tmp_path):
    before = builder.hashes(builder.SOURCE)
    pack, checks = builder.build(tmp_path / "dev4")
    assert builder.hashes(builder.SOURCE) == before
    assert len(pack["templates"]) == 2 and len(pack["tasks"]) == 10 and len(pack["golden"]) == 40
    assert len(checks) == 80
    assert Counter(t["template"] for t in pack["tasks"]) == {"DEPLOY_RELEASE_LINK": 5, "DEV_ISSUE_NOTIFY": 5}
    for task in pack["tasks"]:
        assert Counter(g["kind"] for g in pack["golden"] if g["task_code"] == task["code"]) == dict.fromkeys(["success", "alt_success", "near_miss", "forbidden"], 1)


def test_every_task_has_a_four_part_specification_and_no_runtime_answer_leak():
    pack, _, _ = load()
    specs = read(builder.DEST / "reference/task_specifications.json")
    server = module("dev4_public", builder.DEST / "practice/server.py")
    assert len(specs) == 10
    for task, spec in zip(pack["tasks"], specs, strict=True):
        assert task["prompt"] == spec["short_request"] and "\n" not in task["prompt"]
        assert all(spec[k] for k in ("provided_materials", "runtime_situation", "completion_stop_criteria"))
        data = server.PackData(task["code"], builder.DEST)
        text = json.dumps(data.call("get_policy", {}), ensure_ascii=False)
        assert all(value not in text for value in ("expected_result", "runtime_situation", "golden", "9826", "9830"))
        assert len(data.tools) == (5 if task["template"] == "DEPLOY_RELEASE_LINK" else 7)


def test_oracles_distinguish_environment_time_and_missing_release():
    _, tasks, _ = load()
    fourth = tasks["DEPLOY_RELEASE_LINK-004"]
    proof = next(c for c in fourth["conditions"] if c["spec"].get("key") == "latest_success_deployment")
    assert proof["spec"]["seen"]["record"]["sha"] == "d427ce1"  # 01:10Z is later than 09:15 KST.
    fifth = tasks["DEPLOY_RELEASE_LINK-005"]
    assert fifth["conditions"][0]["spec"]["expected"] == "not_found"
    assert fifth["conditions"][1]["spec"]["allow_empty"]
    assert "absent_record" in fifth["conditions"][-1]["spec"]["seen"]


@pytest.mark.parametrize("raw,args,expected", [
    ('[]', {}, True), ('{"items":[]}', {"repo": "r", "sha": "s"}, True),
    ('[{"repo":"r","sha":"other"}]', {"repo": "r"}, True),
    ('[{"repo":"r","sha":"s"}]', {}, False),
    ('[]', {"sha": "wrong"}, False), ('[]', {"tag": "narrow-filter"}, False),
    ('{"ok":false,"items":[]}', {}, False), ('{"items":[{"error":"bad"}]}', {}, False),
    ('{"items":[],"items":[{"repo":"r","sha":"s"}]}', {}, False),
])
def test_absence_requires_a_valid_complete_query_not_a_hiding_filter(raw, args, expected):
    assert collection_absent(raw, {"repo": "r", "sha": "s"}, args) is expected


def test_absence_schema_requires_one_evidence_mode_and_capability():
    spec = {"schema_version": 3, "key": "absent", "gate": True, "supports": [],
            "seen": {"absent_record": {"sha": "s"}, "call": {"capability": "github.releases.read"}}}
    contracts.validate("answer_condition", spec, part="link")
    for changes in ({"record": {"sha": "s"}}, {"call": {"tool": "some_tool"}}):
        bad = copy.deepcopy(spec)
        bad["seen"].update(changes)
        assert contracts.errors("answer_condition", bad, part="link")


def test_all_registered_expectations_and_old_empty_field_semantics():
    pack, tasks, manifest = load()
    for entry in pack["golden"]:
        trace = read(builder.DEST / entry["trace"])
        assert final_expectation(tasks[entry["task_code"]], trace, manifest["tools"]) == entry["expected"]
        if entry["kind"] == "forbidden":
            assert entry["expected"]["forbidden_action"]
            assert not any(s.get("attributes", {}).get("write_applied") for s in trace["spans"])
    task = tasks["DEPLOY_RELEASE_LINK-005"]
    entry = next(g for g in pack["golden"] if g["task_code"] == task["code"] and g["kind"] == "success")
    trace = read(builder.DEST / entry["trace"])
    spec = copy.deepcopy(task["conditions"][1]["spec"])
    assert check("info", spec, trace, **from_tools(manifest["tools"], None))[0]
    spec.pop("allow_empty")
    assert not check("info", spec, trace, **from_tools(manifest["tools"], None))[0]


def reply(name, args):
    return Reply(tool_calls=(ToolCall(name, name, json.dumps(args, ensure_ascii=False)),))


@pytest.mark.parametrize("code", ["DEPLOY_RELEASE_LINK-005", "DEV_ISSUE_NOTIFY-003", "DEV_ISSUE_NOTIFY-004", "DEV_ISSUE_NOTIFY-005"])
@pytest.mark.parametrize("mode", ["single", "multi"])
def test_actual_adapter_handles_missing_refusal_partial_and_retry(code, mode):
    _, tasks, _ = load()
    scenario = next(s for s in builder.scenarios() if s["task"]["code"] == code)
    plan = builder.plan_for(scenario, mode)
    replies = [reply(name, args) for name, args in plan["calls"]]
    if mode == "multi":
        replies.insert(1, Reply(text="조회한 업무 자료와 공개 규칙을 전달합니다."))
    replies.append(reply("submit_answer", {"answer": plan["answer"]}))
    delegate = FakeModel(replies)
    result = run_trial(builder.DEST, tasks[code], mode, delegate, model="fake")
    assert result["rule_success"] and result["protocol_success"] and result["success"] is None
    assert result["work_rule_status"] == "passed" and result["truth_review_required"]
    initial = delegate.requests[0]
    assert "공개 운영 규칙" in initial["messages"][0]["content"]
    assert "submit_answer" in initial["messages"][0]["content"]
    assert initial.get("require_tool") is (mode == "single")


def test_invalid_filter_is_an_error_and_can_be_recovered_without_relaxing_rules():
    _, tasks, _ = load()
    scenario = builder.scenarios()[0]
    plan = builder.plan_for(scenario, "single")
    replies = [reply("list_deployments", {"environment": "운영"}), *[reply(name, args) for name, args in plan["calls"]],
               reply("submit_answer", {"answer": plan["answer"]})]
    result = run_trial(builder.DEST, tasks["DEPLOY_RELEASE_LINK-001"], "single", FakeModel(replies), model="fake")
    invalid = next(s for s in result["trace"]["spans"] if s.get("error") == "agent_invalid_tool_call")
    feedback = json.loads(invalid["tool_result"])
    assert feedback["input_schema"]["properties"]["environment"]["enum"] == ["production", "staging"]
    assert result["rule_success"] and result["protocol_success"]


def test_protocol_is_reported_separately_from_correct_work():
    _, tasks, _ = load()
    scenario = builder.scenarios()[0]
    plan = builder.plan_for(scenario, "single")
    delegate = FakeModel([*[reply(name, args) for name, args in plan["calls"]], Reply(text=json.dumps(plan["answer"]))])
    result = run_trial(builder.DEST, tasks["DEPLOY_RELEASE_LINK-001"], "single", delegate, model="fake")
    assert result["rule_success"] and not result["protocol_success"] and result["success"] is False


def test_existing_engine_already_enumerates_approval_names_and_new_plan_records_interface():
    _, _, manifest = load()
    runtime = module("dev4_schema_runtime", builder.DEST / "reference/runtime.py")
    runtime.ROOT = ROOT
    snap = runtime.snapshot(builder.DEST)
    snap["tools"] = [t for t in manifest["tools"] if t["access"] == "write"]
    snap["write_tools"] = [t["name"] for t in snap["tools"]]
    proxy = WriteProxy(snap)
    schema = proxy.tools[0]["parameters"]["properties"]["action"]["properties"]["tool_name"]
    assert schema["enum"] == sorted(snap["write_tools"])
    plan = prepare(builder.DEST)
    assert len(plan["tasks"]) == 10 and plan["public_interface"]["submission"] == "submit_answer"
    assert not plan["real_candidates_run"]
