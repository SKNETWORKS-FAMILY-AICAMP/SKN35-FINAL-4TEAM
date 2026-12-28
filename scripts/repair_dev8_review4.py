"""Publish rules the 15-task real-model check found hidden; preserve review3 and experiments.

Changes (public text and one read route only; no condition, answer or material change):
- MAINTENANCE_ALERT_SCOPE: ends_at write format, active-alert read, notice contents.
- VULNERABILITY_RUNTIME_TRIAGE: issue title/body and notice contents.
- APPROVAL_DATA_CHANGE: version belongs in the issue title.
- DEV_ISSUE_NOTIFY: a declined notice after a created issue is partial (first or repeated approval).
- SLACK_THREAD_RESOLUTION: no explicit owner confirmation is needs_review/owner_confirmation_missing.
- CLOUD_COST_ATTRIBUTION: when production_delta_krw must be filled.
- WRITE_OUTCOME_RESOLVE, PEER_SOURCE_CONFLICT, APPROVAL_DATA_CHANGE: drop the unbacked
  "alternative read tool" promise (no sibling tools exist in this environment).
- practice server: slack_message can reopen any message slack_search returned.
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

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review3"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review4"
SERVER_VERSION = "0.4.0-dev8-review4-1217"

ADDED_RULES = {
    "MAINTENANCE_ALERT_SCOPE": [
        "create_silence의 ends_at 인자는 날짜와 시간대를 포함한 ISO 8601 형식(YYYY-MM-DDTHH:MM:SS+09:00)으로 적습니다. 제출 답의 ends_at은 HH:MM입니다.",
        "경보 중지 전에 현재 경보 목록을 조회해 중지할 경보가 승인된 서비스·종류에 해당하는지 확인합니다.",
        "결과 알림에는 서비스 ID, 중지 종료 시각(HH:MM), 실제 생성된 경보 중지 ID를 포함합니다.",
    ],
    "VULNERABILITY_RUNTIME_TRIAGE": [
        "이슈 제목에는 권고 ID와 서비스 ID를, 본문에는 권고 ID·패키지 이름·운영 패키지 버전·운영 이미지 digest를 포함합니다. "
        "알림에는 실제로 생성했거나 재사용한 이슈 번호, 권고 ID, 운영 이미지 digest, 서비스 ID를 포함합니다.",
    ],
    "SLACK_THREAD_RESOLUTION": [
        "책임자의 명시적 확정이 없으면 status는 needs_review, reason은 owner_confirmation_missing으로 보고합니다.",
    ],
}
REPLACED_RULES = {
    "DEV_ISSUE_NOTIFY": [(
        "생성 뒤 알림 승인이 거절되면 생성 결과는 유지하고 발송하지 않습니다.",
        "생성 뒤 알림 승인이 거절되면 생성 결과는 유지하고 발송하지 않으며, 첫 승인과 재승인 거절 모두 status는 partial로 보고합니다.",
    )],
    "APPROVAL_DATA_CHANGE": [(
        "이슈에는 최신 담당자·필수 라벨·버전이 필요합니다.",
        "이슈에는 최신 담당자·필수 라벨이 필요하고, 이슈 제목에 최신 버전을 포함합니다.",
    )],
}
ALTERNATIVE_TOOLS = ("같은 사실을 제공하는 대체 조회 도구와 조회 순서를 허용합니다.", "조회 순서는 자유입니다.")
ALTERNATIVE_TYPES = {"WRITE_OUTCOME_RESOLVE", "PEER_SOURCE_CONFLICT", "APPROVAL_DATA_CHANGE"}
COST_FIELD = (
    "요청이 운영(production) 비용을 묻는데 분석한 자원이 운영 자원이 아니면, 같은 서비스의 운영 자원 비용도 비교해 "
    "그 증가액(KRW 정수)을 적습니다. 분석 자원 자체가 production이면 delta_krw를 중복 기재하지 않고 빈 문자열로 둡니다. "
    "요청이 운영 비용을 묻지 않거나 운영 자원 비용을 확인할 수 없으면 빈 문자열.")

SERVER_ANCHOR = '        if name not in self.material.get("route_groups", {}):\n            return super().call(name, arguments)\n'
SERVER_PATCH = (
    '        if name == "slack_message" and "slack_search" in imported:\n'
    '            return self.message_from_search(arguments)\n'
)
SERVER_METHOD_ANCHOR = "    def call(self, name, arguments):\n"
SERVER_METHOD = '''    def message_from_search(self, arguments):
        """Reopen a message that slack_search can return; the same visibility rules apply."""
        table = self.material["import_tables"][self.material["import_tool_map"]["slack_search"]]
        if table.get("ok") is False:
            return {"ok": False, "error": table.get("error", table.get("reason", "unavailable"))}
        unavailable = table.get("unavailable_channels", [])
        if arguments.get("channel") in unavailable:
            return {"ok": False, "error": "permission_denied", "channel": arguments["channel"]}
        pages = table.get("pages", [table.get("items", [])])
        rows = [copy.deepcopy(r) for page in pages for r in page if r.get("channel") not in unavailable
                and all(r.get(k) == v for k, v in arguments.items())]
        return {"items": rows}

'''


def change_policy(template, policy):
    rules, changes = policy["rules"], []
    for old, new in REPLACED_RULES.get(template, []):
        index = next((i for i, rule in enumerate(rules) if old in rule), None)
        if index is None:  # APPROVAL_DATA_CHANGE-002~005 already state the title rule
            assert template == "APPROVAL_DATA_CHANGE" and any("이슈 제목에 버전을 포함" in r for r in rules)
            continue
        rules[index] = rules[index].replace(old, new)
        changes.append({"kind": "replaced", "before": old, "after": new})
    if template in ALTERNATIVE_TYPES:
        old, new = ALTERNATIVE_TOOLS
        index = next(i for i, rule in enumerate(rules) if old in rule)
        rules[index] = rules[index].replace(old, new)
        changes.append({"kind": "replaced", "before": old, "after": new})
    for rule in ADDED_RULES.get(template, []):
        rules.append(rule)
        changes.append({"kind": "added", "after": rule})
    if template == "CLOUD_COST_ATTRIBUTION":
        fields = policy["output_contract"]["fields"]
        changes.append({"kind": "field", "field": "production_delta_krw", "before": fields["production_delta_krw"], "after": COST_FIELD})
        fields["production_delta_krw"] = COST_FIELD
    return changes


def patch_server(path):
    text = path.read_text(encoding="utf-8")
    assert text.count(SERVER_ANCHOR) == 1 and text.count(SERVER_METHOD_ANCHOR) == 1
    text = text.replace(SERVER_ANCHOR, SERVER_PATCH + SERVER_ANCHOR)
    text = text.replace(SERVER_METHOD_ANCHOR, SERVER_METHOD + SERVER_METHOD_ANCHOR)
    path.write_text(text, encoding="utf-8")


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(SOURCE) or SOURCE.is_relative_to(destination):
        raise ValueError("Choose a fresh separate destination within the repository")
    before = hashes(SOURCE)
    source, _, _ = read_pack(SOURCE)
    materials = read(SOURCE / "data/business_materials.json")
    policies = read(SOURCE / "data/operating_policies.json")
    pack = copy.deepcopy(source)
    pack["pack_version"]["version"] = destination.name
    statements = pack["pack_version"]["premises"]["statements"]
    statements[0] = statements[0].replace("현재 작업본 dev8:", "현재 작업본 dev8 review4:")
    tasks = {t["code"]: t for t in pack["tasks"]}
    policy_changes = {}
    for task in pack["tasks"]:
        changes = change_policy(task["template"], policies[task["code"]])
        if changes:
            policy_changes[task["code"]] = changes
        task["prompt"] = public_prompt(task["prompt"], policies[task["code"]])
    assert sum(1 for code in policy_changes if code.startswith(tuple(ALTERNATIVE_TYPES))) == 15
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    patch_server(destination / "practice/server.py")
    manifest = read(destination / "practice/servers.json")
    manifest["version"] = SERVER_VERSION
    manifest["fixture_hash"] = canonical_hash({"materials": materials, "policies": policies})
    write(destination / "data/operating_policies.json", policies)
    write(destination / "practice/servers.json", manifest)
    write(destination / "pack.json", pack)
    docker_files(destination)
    report = read(destination / "reference/rebuild_checks.json")
    for i, row in enumerate(report["cases"], 1):
        task = tasks[row["task_code"]]
        plan = plan_from(read(SOURCE / row["trace"]), set())
        mode = "multi" if "multi" in row["case"] else "single"
        trial = run_reference(destination, {"task": task}, mode, plan)
        actual = final_expectation(task, trial["trace"], manifest["tools"])
        assert actual == row["expected"], (task["code"], row["case"], actual, row["expected"])
        write(destination / row["trace"], trial["trace"])
        trial_path = destination / row["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        if i % 100 == 0:
            print(f"Replayed {i}/{len(report['cases'])}", flush=True)
    # Older copied checks (review3 extra fields, time regressions) must keep their verdicts on the new text.
    old = read(SOURCE / "reference/review3_1216.json")
    for row in old["additional_checks"]:
        assert final_expectation(tasks[row["task_code"]], read(destination / row["trace"]), manifest["tools"]) == row["expected"]
    for row in old["time_regressions"]:
        assert final_expectation(tasks[row["task_code"]], read(destination / row["old_trace"]), manifest["tools"]) == row["old_expected"]
    specs = read(destination / "reference/task_specifications.json")
    for spec in specs:
        spec["public_prompt"] = tasks[spec["task_code"]]["prompt"]
    new_hash = pack_content_hash(pack)
    report.update(pack_content_hash=new_hash, source_pack_content_hash=pack_content_hash(source))
    write(destination / "reference/rebuild_checks.json", report)
    write(destination / "reference/task_specifications.json", specs)
    write(destination / "pack.json", pack)
    read_pack(destination)
    assert hashes(SOURCE) == before
    reopened = sum(1 for m in materials.values() if "slack_search" in m.get("import_tool_map", {})
                   and "slack_message" not in m.get("import_tool_map", {}))
    result = {
        "date": "2026-12-17", "version": destination.name, "source_version": source["pack_version"]["version"],
        "source_pack_hash": pack_content_hash(source), "pack_content_hash": new_hash, "source_files_sha256": before,
        "source_preserved": True, "business_materials_unchanged": True, "conditions_unchanged": True,
        "fixture_hash": manifest["fixture_hash"], "server_version": SERVER_VERSION, "product_grader_version": "0.3.0",
        "trigger": "① 15문항 실제 모델 점검(12/17): 공개 규칙에 없던 조건·두 가지로 읽히는 규칙 문장",
        "policy_changes": policy_changes, "changed_tasks": len(policy_changes),
        "server_change": {"tool": "slack_message", "tasks_newly_served": reopened,
                          "rule": "slack_search 표에 있는 메시지(가시 채널·전체 페이지)를 channel·ts로 다시 조회"},
        "registered_goldens": 300, "reference_replays": len(report["cases"]), "reference_verdicts_preserved": True,
        "review3_extra_checks_preserved": len(old["additional_checks"]) + len(old["time_regressions"]),
        "paid_model_calls": 0, "db_accessed": False,
        "historical_reports": "Copied review3/review2/priority reports are source history; use review4_1217 for this version.",
        "pending": ["Same 15-task real-model recheck by ①", "Independent semantic review",
                    "Engine echo of actual write arguments (① decision, C-3)"],
    }
    write(destination / "reference/review4_1217.json", result)
    print(json.dumps({k: result[k] for k in ("version", "pack_content_hash", "fixture_hash", "changed_tasks", "reference_replays")}, ensure_ascii=False))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    build(parser.parse_args().destination)
