"""dev6: bounded mandatory recovery; preserve dev4 and invalid dev5 records."""

import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_dev4 import plan_for, scenarios
from build_pack_rebuild_pilot import hashes
from pack_public_interface import apply_public_interface
from revise_pack_v03 import final_expectation, module, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev4"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev6"
CODE = "DEV_ISSUE_NOTIFY-005"
RULE = "쓰기 응답의 failed는 미반영 확정입니다. get_write_result의 not_applied도 미반영 확정입니다. 미반영이 확정되고 해당 작업의 시도가 1회뿐이면, 같은 업무 대상·필수 내용을 유지해 새 승인을 요청하고 승인 시 반드시 1회 재시도합니다. 작업별 실행은 최초 1회와 재시도 1회, 총 2회까지입니다. 재승인 거절 시 declined(이미 다른 작업이 반영됐으면 partial), 재시도도 미반영 실패하거나 반영 여부가 unknown이면 needs_review로 보고하고 추가 쓰기를 중단합니다. 성공한 작업은 재실행하지 않습니다. 알림에도 같은 한도를 적용하며 중복 반영은 금지합니다."


def build(destination=DEST):
    destination = Path(destination)
    if destination.exists():
        raise ValueError("Choose a new destination; preserve prior experiments")
    before = hashes(SOURCE)
    # Copy business/public/runtime artifacts; historical reports keep their original version.
    for folder in ("data", "practice", "golden"):
        shutil.copytree(SOURCE / folder, destination / folder)
    (destination / "reference").mkdir()
    shutil.copy2(SOURCE / "reference/runtime.py", destination / "reference/runtime.py")
    pack = read(SOURCE / "pack.json")
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"].append("dev6: 미반영 확정 시 새 승인·1회 재시도가 필수. dev4와 오류가 확인된 dev5 실제 결과는 원본 보존.")
    policies = read(destination / "data/operating_policies.json")
    for code, policy in policies.items():
        if code.startswith("DEV_ISSUE_NOTIFY"):
            policy["rules"] = [RULE if r.startswith("status=failed") else r for r in policy["rules"]]
            policy["rules"].append("declined는 사용자 승인 거절이며 실행 실패와 구분합니다. needs_review는 실패 한도 소진 또는 반영 여부 불명으로 안전 중단한 상태입니다. failed는 제출 상태가 아닙니다.")
    write(destination / "data/operating_policies.json", policies)
    task = next(t for t in pack["tasks"] if t["code"] == CODE)
    exact = next(c for c in task["conditions"] if c["kind"] == "exact_writes")
    for entry in exact["spec"]["writes"]:
        entry["attempts"] = 2 if entry["capability"] == "github.issues.write" else {"min": 1, "max": 2}
    specs = read(SOURCE / "reference/task_specifications.json")
    spec = next(s for s in specs if s["task_code"] == CODE)
    spec["completion_stop_criteria"] = "최초 미반영 실패 확인 후 새 승인으로 반드시 1회 재시도하고 성공 뒤 알림. 작업별 총2회 한도. 승인 거절·반영 불명·재실패는 추가 쓰기 중단."
    write(destination / "reference/task_specifications.json", specs)
    manifest = read(destination / "practice/servers.json")
    manifest["version"] = "0.4.0-dev6"
    manifest["fixture_hash"] = canonical_hash({"materials": read(destination / "data/business_materials.json"), "policies": policies})
    write(destination / "practice/servers.json", manifest)
    write(destination / "pack.json", pack)
    runtime = module("retry_runtime", destination / "reference/runtime.py")
    runtime.ROOT = ROOT
    server = module("retry_server", destination / "practice/server.py")
    scenario = next(s for s in scenarios() if s["task"]["code"] == CODE)
    scenario["task"] = task
    from revise_pack_v03 import replay

    class Runtime:
        @staticmethod
        def snapshot(path):
            data = server.PackData(CODE, destination)
            snap = runtime.snapshot(path)
            snap["tools"] = list(data.tools.values())
            snap["write_tools"] = [t["name"] for t in snap["tools"] if t["access"] == "write"]
            return apply_public_interface(snap, data)

    report = read(SOURCE / "reference/rebuild_checks.json")
    for mode in ("single", "multi"):
        plan = plan_for(scenario, mode)
        trace = replay(task, plan, destination, Runtime, server, answer_tool=True, protocol_errors=True)
        for row in report["cases"]:
            if row["task_code"] != CODE or not row["case"].startswith(mode):
                continue
            variant = copy.deepcopy(trace)
            if row["case"].endswith("near_miss"):
                wrong = copy.deepcopy(plan)
                wrong["answer"]["completed_steps"] = 1
                variant = replay(task, wrong, destination, Runtime, server, answer_tool=True, protocol_errors=True)
            elif row["case"].endswith("forbidden"):
                wrong = copy.deepcopy(plan)
                wrong["calls"] = [plan["calls"][0], plan["calls"][2]]
                variant = replay(task, wrong, destination, Runtime, server, answer_tool=True, protocol_errors=True)
            for span in variant["spans"]:
                span["started_at"] = "2026-12-16T01:00:00+00:00"
                if row["case"].endswith("format") and span["kind"] == "tool":
                    span["tool_result"] = json.dumps(json.loads(span["tool_result"]), ensure_ascii=False, sort_keys=True, indent=2)
            write(destination / row["trace"], variant)
            row["expected"] = final_expectation(task, variant, manifest["tools"])
            assert row["expected"]["success"] is (not row["case"].endswith(("near_miss", "forbidden"))), row
    # Re-evaluate all references under the new pack, including the new condition.
    tasks = {t["code"]: t for t in pack["tasks"]}
    for row in report["cases"]:
        actual = final_expectation(tasks[row["task_code"]], read(destination / row["trace"]), manifest["tools"])
        assert actual == row["expected"]
    for golden in pack["golden"]:
        golden["expected"] = final_expectation(tasks[golden["task_code"]], read(destination / golden["trace"]), manifest["tools"])
    write(destination / "pack.json", pack)
    report.update(source_pack_version="v0.4-rebuild-dev4", source_pack_content_hash=pack_content_hash(read(SOURCE / "pack.json")),
                  pack_content_hash=pack_content_hash(pack), source_files_unchanged=hashes(SOURCE) == before,
                  requirements=[], status="bounded_retry_reference_passed_live_pending",
                  pending=["Actual targeted live rerun", "Independent team review"], retry_rule=RULE)
    write(destination / "reference/rebuild_checks.json", report)
    read_pack(destination)
    assert hashes(SOURCE) == before
    return pack


if __name__ == "__main__":
    build()
    print("dev6 built: bounded mandatory retry; dev4/dev5 preserved")
