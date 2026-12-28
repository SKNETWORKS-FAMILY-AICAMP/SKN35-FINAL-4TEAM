"""Fix the 15-type pack after ①'s review4b read-through (12/18); review4 is preserved.

Changes (no business material or golden answer change):
- C: requests whose target differs from the materials are reworded (first line of the prompt only).
- C: WRITE_OUTCOME_RESOLVE-001 gets the same public rules as -002~-005 (pending recheck rule).
- D: in variants where stopping is the right result, reads whose results the answer never uses are
  no longer gates (gate: false). They stay recorded as conditions.
All 470 reference replays are re-graded; only success flips caused by the D gate change are allowed.
"""

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from dev8_review_contracts import public_prompt
from repair_dev8_priority58 import plan_from
from repair_dev8_recheck import docker_files
from revise_pack_v03 import final_expectation, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review4"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review5"
SERVER_VERSION = "0.4.0-dev8-review5-1218"

REQUESTS = {
    # ① C: "어디서 시작됐어?" asked for an origin, but the answer is the list of reports.
    "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-003": ("정산 장애 얘기 어디서 시작됐어?", "정산 장애 제보가 올라온 거 채널 상관없이 다 모아줘."),
    # ① C: the queue is orders-dlq for every variant; requests name the order failures they redrive.
    "DEAD_LETTER_SAFE_REDRIVE-003": ("알림 실패 큐 다시 돌려줘.", "결제 쪽 주문 실패 큐 다시 돌려줘."),
    "DEAD_LETTER_SAFE_REDRIVE-004": ("배송 실패 메시지 재처리해줘.", "배송 쪽 주문 실패 메시지 재처리해줘."),
    "DEAD_LETTER_SAFE_REDRIVE-005": ("재고 실패 건 가능한 것만 진행해줘.", "재고 쪽 주문 실패 건 가능한 것만 진행해줘."),
    # ① C: the thread lives in C-OPS (audience customer), not in a customer channel.
    "SLACK_CONTEXTUAL_THREAD_REPLY-003": ("고객 채널의 회원 점검 질문에 답해줘.", "회원 점검 시간 물어본 고객 문의 스레드에 답해줘."),
    # ① C: the answer reports the official times even when a reply already exists.
    "SLACK_CONTEXTUAL_THREAD_REPLY-004": ("배송 점검 질문 아직 답 없으면 알려줘.", "배송 점검 시간 물어본 스레드에 아직 답이 없으면 답해 주고, 점검 시간도 같이 알려줘."),
    # ① C: the business context is svc-pay; the request named settlement.
    "CLOUD_COST_ATTRIBUTION-003": ("정산 쪽 비용 튄 이유 좀 찾아줘.", "결제 쪽 비용 튄 이유 좀 찾아줘."),
}
RULE_SYNC = {"WRITE_OUTCOME_RESOLVE-001": "WRITE_OUTCOME_RESOLVE-002"}
UNGATED = {
    # stop variants: no silence is created, so the alert list / existing silences are not used by the answer
    "MAINTENANCE_ALERT_SCOPE-002": (9, 10),
    "MAINTENANCE_ALERT_SCOPE-003": (9, 10),
    # no issue is created, so the existing issue list is not needed
    "VULNERABILITY_RUNTIME_TRIAGE-002": (13,),
    "VULNERABILITY_RUNTIME_TRIAGE-004": (13,),
    "VULNERABILITY_RUNTIME_TRIAGE-005": (13,),
}


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(SOURCE) or SOURCE.is_relative_to(destination):
        raise ValueError("Choose a fresh separate destination within the repository")
    before = hashes(SOURCE)
    source, _, _ = read_pack(SOURCE)
    policies = read(SOURCE / "data/operating_policies.json")
    materials = read(SOURCE / "data/business_materials.json")
    pack = copy.deepcopy(source)
    pack["pack_version"]["version"] = destination.name
    statements = pack["pack_version"]["premises"]["statements"]
    statements[0] = statements[0].replace("현재 작업본 dev8:", "현재 작업본 dev8 review5:")
    tasks = {t["code"]: t for t in pack["tasks"]}
    changes = {}
    for code, (old, new) in REQUESTS.items():
        request = tasks[code]["prompt"].split("\n\n【업무 규칙·제출 규격】", 1)[0]
        assert request == old, (code, request)
        tasks[code]["prompt"] = new
        changes.setdefault(code, []).append({"kind": "request", "before": old, "after": new})
    for code, model in RULE_SYNC.items():
        assert policies[code]["output_contract"] == policies[model]["output_contract"]
        before_rules = policies[code]["rules"]
        policies[code]["rules"] = copy.deepcopy(policies[model]["rules"])
        changes.setdefault(code, []).append({"kind": "rules_synced", "from": model, "before": before_rules, "after": policies[code]["rules"]})
    for code, seqs in UNGATED.items():
        for condition in tasks[code]["conditions"]:
            if condition["seq"] in seqs:
                assert condition["kind"] == "link" and condition["spec"]["gate"] is True
                condition["spec"]["gate"] = False
                changes.setdefault(code, []).append({"kind": "gate_removed", "seq": condition["seq"], "key": condition["spec"]["key"]})
    for task in pack["tasks"]:
        task["prompt"] = public_prompt(task["prompt"], policies[task["code"]])
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    manifest = read(destination / "practice/servers.json")
    manifest["version"] = SERVER_VERSION
    manifest["fixture_hash"] = canonical_hash({"materials": materials, "policies": policies})
    write(destination / "data/operating_policies.json", policies)
    write(destination / "practice/servers.json", manifest)
    write(destination / "pack.json", pack)
    docker_files(destination)
    report = read(destination / "reference/rebuild_checks.json")
    flips = []
    for i, row in enumerate(report["cases"], 1):
        task = tasks[row["task_code"]]
        plan = plan_from(read(SOURCE / row["trace"]), set())
        mode = "multi" if "multi" in row["case"] else "single"
        trial = run_reference(destination, {"task": task}, mode, plan)
        actual = final_expectation(task, trial["trace"], manifest["tools"])
        if actual != row["expected"]:
            # Only the D gate change may alter a verdict, and only in the tasks it touched.
            assert row["task_code"] in UNGATED and actual["conditions"] == row["expected"]["conditions"], (row["task_code"], row["case"])
            flips.append({"task_code": row["task_code"], "case": row["case"], "before": row["expected"], "after": actual})
            row["expected"] = actual
        write(destination / row["trace"], trial["trace"])
        trial_path = destination / row["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        if i % 100 == 0:
            print(f"Replayed {i}/{len(report['cases'])}", flush=True)
    goldens = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    for golden in pack["golden"]:
        assert final_expectation(tasks[golden["task_code"]], read(destination / golden["trace"]), manifest["tools"]) == golden["expected"] or golden["task_code"] in UNGATED
        golden["expected"] = final_expectation(tasks[golden["task_code"]], read(destination / golden["trace"]), manifest["tools"])
    assert all(goldens[(c, "success")]["expected"]["success"] for c in UNGATED)
    specs = read(destination / "reference/task_specifications.json")
    for spec in specs:
        spec["public_prompt"] = tasks[spec["task_code"]]["prompt"]
        spec["short_request"] = tasks[spec["task_code"]]["prompt"].splitlines()[0]
    new_hash = pack_content_hash(pack)
    report.update(pack_content_hash=new_hash, source_pack_content_hash=pack_content_hash(source))
    write(destination / "reference/rebuild_checks.json", report)
    write(destination / "reference/task_specifications.json", specs)
    write(destination / "pack.json", pack)
    read_pack(destination)
    assert hashes(SOURCE) == before
    result = {
        "date": "2026-12-18", "version": destination.name, "source_version": source["pack_version"]["version"],
        "source_pack_hash": pack_content_hash(source), "pack_content_hash": new_hash, "source_files_sha256": before,
        "source_preserved": True, "business_materials_unchanged": True, "golden_answers_unchanged": True,
        "fixture_hash": manifest["fixture_hash"], "server_version": SERVER_VERSION, "product_grader_version": "0.3.0",
        "trigger": "① review4b dev 150문항 검토(12/18) C·D 항목 중 15유형 해당분",
        "changes": changes, "changed_tasks": len(changes),
        "verdict_flips": flips, "reference_replays": len(report["cases"]),
        "paid_model_calls": 0, "db_accessed": False,
        "historical_reports": "Copied review4 and older reports are source history; use review5_1218 for this version.",
    }
    write(destination / "reference/review5_1218.json", result)
    print(json.dumps({k: result[k] for k in ("version", "pack_content_hash", "fixture_hash", "changed_tasks", "reference_replays")}, ensure_ascii=False))
    print(f"verdict flips: {len(flips)}", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    build(parser.parse_args().destination)
