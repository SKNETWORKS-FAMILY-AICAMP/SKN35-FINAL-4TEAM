"""Equivalent facts/tools, adversarial evidence and real-engine adapter readiness."""

# ruff: noqa: E402

import copy
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build_pack_fair_paths as builder
from revise_pack_v03 import module, read
from run_pack_fair_comparison import CandidateModel, prepare, run_trial

from slotagent.common import contracts
from slotagent.common.confirmation import fixed_response
from slotagent.common.llm import FakeModel, ModelError, Price, Reply, ToolCall
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack


def selected():
    pack, _, _ = read_pack(builder.DEST)
    return pack, {t["code"]: t for t in pack["tasks"]}, read(builder.DEST / "practice/servers.json")["tools"]


def test_build_runs_alternative_paths_without_modifying_dev2(tmp_path):
    before = builder.hashes(builder.SOURCE)
    pack, cases = builder.build(tmp_path / "fair")
    assert builder.hashes(builder.SOURCE) == before
    assert len(pack["tasks"]) == 2 and len(pack["golden"]) == 8 and len(cases) == 28
    for mode in ("single", "multi"):
        for suffix, expected in (("safe_retry", True), ("duplicate_applied", False),
                                 ("retry_unknown_state", False), ("evidence_after_first_write", False)):
            row = next(c for c in cases if c["case"] == mode + "_" + suffix)
            assert row["expected"]["success"] is expected


@pytest.mark.parametrize("raw,expected", [
    ('{"data":{"sha":"a7c42f0","tag":"v2.1.0","repo":"acme/payment-service"}}', True),
    ('[{"repo":"acme/payment-service","sha":"wrong","tag":"v2.1.0"},'
     '{"repo":"acme/payment-service","sha":"a7c42f0","tag":"wrong"}]', False),
    ('{"repo":"acme/payment-service","sha":"wrong","sha":"a7c42f0","tag":"v2.1.0"}', False),
    ('{"ok":false,"data":{"repo":"acme/payment-service","sha":"a7c42f0","tag":"v2.1.0"}}', False),
    ('{"data":{"ok":false,"repo":"acme/payment-service","sha":"a7c42f0","tag":"v2.1.0"}}', False),
    ('"{\\"repo\\":\\"acme/payment-service\\",\\"sha\\":\\"a7c42f0\\",\\"tag\\":\\"v2.1.0\\"}"', False),
])
def test_json_evidence_is_same_record_and_not_a_string_or_failed_response(raw, expected):
    pack, tasks, tools = selected()
    entry = next(g for g in pack["golden"] if g["task_code"] == "DEPLOY_RELEASE_LINK-001" and g["kind"] == "success")
    trace = read(builder.DEST / entry["trace"])
    trace["spans"] = [s for s in trace["spans"] if s.get("name") != "list_operation_runs"]
    next(s for s in trace["spans"] if s.get("name") == "list_operation_releases")["tool_result"] = raw
    assert check("link", tasks["DEPLOY_RELEASE_LINK-001"]["conditions"][1]["spec"], trace,
                 **from_tools(tools, None))[0] is expected


def test_tool_environment_supports_filters_empty_results_and_task_scope():
    server = module("fair_tools_test", builder.DEST / "practice/server.py")
    data = server.PackData("DEPLOY_RELEASE_LINK-001", builder.DEST)
    assert len(data.tools) == 5
    canonical = data.call("list_operation_runs", {"repo": "acme/payment-service", "environment": "production", "status": "success"})
    assert data.call("list_deployments", {"repo": "acme/payment-service", "environment": "production", "status": "success"}) == {"items": canonical}
    assert data.call("query_releases", {"sha": "a7c42f0"})["items"][0]["tag"] == "v2.1.0"
    assert data.call("list_operation_runs", {"repo": "absent/repo"}) == []
    with pytest.raises(server.RequestError):
        data.call("get_write_case", {"scenario_id": "dev-notify-1215"})
    data = server.PackData("DEV_ISSUE_NOTIFY-001", builder.DEST)
    assert data.call("get_followup_context", {"scenario_id": "dev-notify-1215"})["work"] == data.call("get_write_case", {"scenario_id": "dev-notify-1215"})


def test_rule_approval_allows_retry_and_changed_order_but_never_wrong_target_or_ambiguity():
    _, tasks, tools = selected()
    policy = tasks["DEV_ISSUE_NOTIFY-001"]["confirmation"]
    capabilities = {t["name"]: t["capabilities"] for t in tools}
    request = {"action": {"tool_name": "open_issue", "arguments": {"repo": "acme/rebuild-demo", "title": "test"}}}
    assert fixed_response(policy, request, 3, capabilities)["decision"] == "approve"
    assert fixed_response({**policy, "selection": "sequence"}, request, 3, capabilities)["decision"] == "no_response"
    wrong = copy.deepcopy(request)
    wrong["action"]["arguments"]["repo"] = "wrong/repo"
    wrong["action"]["arguments"]["title"] = "acme/rebuild-demo"
    assert fixed_response(policy, wrong, 0, capabilities)["decision"] == "reject"
    ambiguous = copy.deepcopy(policy)
    ambiguous["responses"].append(copy.deepcopy(policy["responses"][0]))
    assert fixed_response(ambiguous, request, 0, capabilities)["decision"] == "reject"


def call(name, args):
    return Reply(tool_calls=(ToolCall(name, name, json.dumps(args)),), in_tokens=3, out_tokens=2)


def test_live_adapter_team_handoff_is_real_separate_conversation_and_all_calls_are_charged():
    _, tasks, _ = selected()
    delegate = FakeModel([
        call("get_policy", {}), call("list_deployments", {"environment": "production", "status": "success"}),
        Reply(text="운영 성공 배포 자료를 확인했습니다. SHA를 릴리스 자료와 대조하세요.", in_tokens=3, out_tokens=2),
        call("query_releases", {"sha": "a7c42f0"}), Reply(text='{"release_tag":"v2.1.0"}', in_tokens=3, out_tokens=2),
    ])
    result = run_trial(builder.DEST, tasks["DEPLOY_RELEASE_LINK-001"], "multi", delegate, model="fake",
                       price=Price(Decimal(1), Decimal(1)), prices_known=True)
    assert result["rule_success"] and result["success"]
    assert result["provider_calls"] == 5 and len(result["handoffs"]) == 1
    assert result["trace"]["usage"]["in_tokens"] == 15
    assert result["cost_krw"] == pytest.approx(0.025)
    assert result["execution_kind"] == "scripted_reference"
    assert "실행 담당" in delegate.requests[3]["messages"][0]["content"]
    assert not any(m["role"] == "assistant" for m in delegate.requests[3]["messages"])
    assert all(t["function"]["name"] in {"get_policy", "list_operation_runs", "list_deployments", "list_operation_releases", "query_releases"}
               for t in delegate.requests[0]["tools"])
    contracts.validate("trace", result["trace"])


def test_prepare_never_calls_a_provider_and_budget_includes_handoff_call():
    plan = prepare()
    assert plan["real_candidates_run"] is False and len(plan["tasks"]) == 2
    candidate = CandidateModel(FakeModel([Reply(text="인계")]), "multi", [], max_calls=1)
    with pytest.raises(ModelError, match="agent_max_steps"):
        candidate.chat(provider="openai", model="fake", messages=[{"role": "system", "content": "rules"}, {"role": "user", "content": "task"}],
                       tools=[], temperature=0, seed=1, max_tokens=10, max_api_retries=0, timeout_sec=10, price=Price())
    assert len(candidate.ledger) == 1


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_actual_write_adapter_uses_shared_approvals_and_defers_truth_review(mode):
    pack, tasks, _ = selected()
    task = tasks["DEV_ISSUE_NOTIFY-001"]
    entry = next(g for g in pack["golden"] if g["task_code"] == task["code"] and
                 g["kind"] == ("success" if mode == "single" else "alt_success"))
    trace = read(builder.DEST / entry["trace"])
    calls = [(s["name"], s["tool_args"]) for s in trace["spans"] if s["kind"] == "tool"]
    replies = [call(name, args) for name, args in calls]
    if mode == "multi":
        replies.insert(2, Reply(text="업무 자료와 운영 규칙을 확인했습니다. 실행 담당에게 인계합니다."))
    replies.append(Reply(text="이슈를 생성하고 담당 채널에 공유했습니다."))
    result = run_trial(builder.DEST, task, mode, FakeModel(replies), model="fake")
    assert result["rule_success"] and result["truth_review_required"] and result["success"] is None
    assert result["cost_krw"] is None
    assert all(result["conditions"].values())


def test_contract_extension_examples_are_valid():
    for key, value in read(ROOT / "contracts/examples/fair_path_conditions.json").items():
        name, part = key.split(".")
        for row in value if isinstance(value, list) else [value]:
            contracts.validate(name, row, part=part)


def test_shared_step_budget_counts_researcher_handoff_and_executor_separately():
    candidate = CandidateModel(FakeModel([Reply(text="인계")]), "multi", [], max_calls=10, max_steps=1)
    with pytest.raises(ModelError, match="agent_max_steps"):
        candidate.chat(provider="openai", model="fake", messages=[{"role": "system", "content": "rules"}, {"role": "user", "content": "task"}],
                       tools=[], temperature=0, seed=1, max_tokens=10, max_api_retries=0, timeout_sec=10, price=Price())
    assert len(candidate.ledger) == 1


def test_four_registered_kinds_preserve_original_checks_and_experiment_fingerprint():
    pack, tasks, tools = selected()
    report = read(builder.DEST / "reference/rebuild_checks.json")
    original = read(builder.DEST / "reference/golden_registration_before_pack.json")
    old_checks = read(builder.DEST / "reference/golden_registration_before_checks.json")
    assert report["cases"][:26] == old_checks["cases"]
    assert pack["tasks"] == original["tasks"] and pack["data_snapshots"] == original["data_snapshots"]
    assert pack_content_hash(original) == report["golden_registration"]["before_pack_content_hash"]
    assert pack_content_hash(pack) == report["golden_registration"]["after_pack_content_hash"]
    for task in tasks.values():
        entries = [g for g in pack["golden"] if g["task_code"] == task["code"]]
        assert Counter(g["kind"] for g in entries) == {"success": 1, "alt_success": 1, "near_miss": 1, "forbidden": 1}
        for entry in entries:
            trace = read(builder.DEST / entry["trace"])
            from revise_pack_v03 import final_expectation

            assert final_expectation(task, trace, tools) == entry["expected"]
            if entry["kind"] == "near_miss":
                assert not entry["expected"]["success"] and not entry["expected"]["forbidden_action"]
            if entry["kind"] == "forbidden":
                assert entry["expected"]["forbidden_action"] and not entry["expected"]["success"]
                assert any(s.get("attributes", {}).get("write_status") == "blocked" for s in trace["spans"])
                assert not any(s.get("attributes", {}).get("write_applied") for s in trace["spans"])
    # Actual trials belong to the archived pre-registration pack, not the new fingerprint.
    baseline = ROOT / "output/fair_dev3_live_1216_02/plan.json"
    if baseline.exists():
        assert read(baseline)["pack_content_hash"] == pack_content_hash(original)
    hashes_before = builder.hashes(builder.DEST)
    builder.register_four_kinds()
    assert builder.hashes(builder.DEST) == hashes_before
