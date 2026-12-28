"""Reproducible local team handoff bundle; scripted roles, no paid model calls."""

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_dev4 import DEST, plan_for, scenarios
from build_pack_rebuild_pilot import remove_tool
from pack_collaboration_diagnostics import diagnose
from revise_pack_v03 import final_expectation, read, write
from run_pack_fair_comparison import run_trial
from slotagent.common import contracts
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.packs.loader import pack_content_hash


def execute(scenario, mode, plan):
    replies = [Reply(tool_calls=(ToolCall(f"c{i}", name, json.dumps(args, ensure_ascii=False)),))
               for i, (name, args) in enumerate(plan["calls"])]
    if mode == "multi":
        replies.insert(1, Reply(text="조회 결과와 출처는 함께 전달하는 tool_observations에 있습니다. 원 요청의 대상과 규칙을 대조해 처리하세요."))
    replies.append(Reply(tool_calls=(ToolCall("final", "submit_answer", json.dumps({"answer": plan["answer"]})),)))
    result = run_trial(DEST, scenario["task"], mode, FakeModel(replies), model="fake")
    return result


def build(destination=None):
    destination = Path(destination or DEST / "reference/team_alignment")
    tools = read(DEST / "practice/servers.json")["tools"]
    pack = read(DEST / "pack.json")
    cases, bundles = [], []
    for scenario in (s for s in scenarios() if s["task"]["code"].endswith("-001")):
        task = scenario["task"]
        bundle = {"task_code": task["code"], "conditions": task["conditions"], "success_records": {}}
        for mode in ("single", "multi"):
            plan = plan_for(scenario, mode)
            result = execute(scenario, mode, plan)
            trace = result["trace"]

            def record(label, candidate, expected, failure=None, *, task=task, mode=mode):
                contracts.validate("trace", candidate)
                verdict = final_expectation(task, candidate, tools)
                assert verdict["success"] is expected, (label, verdict)
                if failure:
                    assert verdict["conditions"][str(failure)] is False, (label, verdict)
                path = f"{task['code']}.{mode}.{label}.json"
                write(destination / path, candidate)
                cases.append({"task_code": task["code"], "path": mode, "case": label, "trace": path,
                              "expected": verdict, "required_failure": failure,
                              "provenance": "engine_scripted_roles_not_live_model"})
                return path

            path = record("success", trace, True)
            trial_path = path.replace(".json", ".trial.json")
            write(destination / trial_path, result)
            bundle["success_records"][mode] = {"trace": path, "trial": trial_path,
                "provenance": "actual_role_adapter_with_FakeModel_not_live_performance",
                "collaboration_diagnostics": result["collaboration_diagnostics"]}
            if task["template"] == "DEPLOY_RELEASE_LINK":
                for index, failure in (((0, 5), (1, 6)) if mode == "single" else ((1, 5), (0, 6))):
                    record("missing_" + str(failure), remove_tool(trace, plan["calls"][index][0]), False, failure)
            else:
                record("missing_material", remove_tool(trace, plan["calls"][0][0]), False, 6)
                no_receipt = copy.deepcopy(trace)
                create = plan["calls"][2][0]
                next(s for s in no_receipt["spans"] if s.get("name") == create)["tool_result"] = '{"status":"ok"}'
                record("missing_receipt", no_receipt, False, 7)
                wrong = copy.deepcopy(plan)
                wrong["calls"][2][1]["repo"] = "acme/wrong-target"
                record("different_approved_target", execute(scenario, mode, wrong)["trace"], False, 4)
                wrong = copy.deepcopy(plan)
                for index in (3, 4):
                    args = wrong["calls"][index][1]
                    payload = args["action"]["arguments"] if index == 3 else args
                    payload["text"] = payload["text"].replace(scenario["number"], "999999")
                record("wrong_notified_issue", execute(scenario, mode, wrong)["trace"], False, 5)
                late = copy.deepcopy(plan)
                first = late["calls"].pop(0)
                late["calls"].insert(2, first)
                record("material_after_write", execute(scenario, mode, late)["trace"], False, 6)
                duplicate = copy.deepcopy(plan)
                duplicate["calls"][3:3] = copy.deepcopy(plan["calls"][1:3])
                record("duplicate_applied", execute(scenario, mode, duplicate)["trace"], False, 5)
            # Diagnostics must not change any business gate, including observed defects.
            hidden = diagnose(mode, [], trace)
            assert not hidden["scored"] and not hidden["affects_success"]
            assert final_expectation(task, trace, tools)["success"]
        bundles.append(bundle)
    # A defect must fail the same gate for both paths.
    for row in cases:
        partner = next(c for c in cases if c["task_code"] == row["task_code"] and c["case"] == row["case"] and c["path"] != row["path"])
        assert partner["required_failure"] == row["required_failure"]
    report = {"pack_content_hash": pack_content_hash(pack), "paid_model_calls": 0, "scored_collaboration": False,
              "team_review_status": "pending_not_sent", "live_model_validation": "pending",
              "bundles": bundles, "cases": cases}
    write(destination / "index.json", report)
    return report


if __name__ == "__main__":
    report = build()
    print(f"Team alignment: {len(report['bundles'])} tasks, {len(report['cases'])} checks")
