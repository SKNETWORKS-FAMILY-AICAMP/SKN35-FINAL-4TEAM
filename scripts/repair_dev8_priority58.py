"""Review 5-8: honest path coverage, business-value counterexamples and public inputs."""

import argparse
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8"
MARKER = "reference/priority58_review_1216.json"
KEEP_CASE_ID = {"get_operation_context", "verify_operation", "get_assignment"}
SINGLE_PATH_REASONS = {
    "DEPLOY_RELEASE_LINK": "현재 자료에는 배포와 릴리스가 분리되어 있다. 최신 성공 배포 확인과 SHA 연결을 대체할 독립 자료가 없으며 필터·조회 순서만 바꾼 경로는 새 풀이로 세지 않는다.",
    "DEV_ISSUE_NOTIFY": "실제 생성 응답의 번호로 승인 후 알리는 상태 의존 업무다. 별칭·문구·역할 분담은 회귀 변형이며 승인/생성/알림을 대체하는 독립 업무 경로는 현재 없다.",
    "WRITE_OUTCOME_RESOLVE": "원 요청 식별과 처리 확인 자료를 대조해야 한다. 처리 상태의 정해진 갱신 이외 독립 상태 원본이 없으므로 재조회 횟수·별칭을 별도 풀이로 세지 않는다.",
    "BACKUP_CHAIN_RECOVERABILITY": "공개된 백업 체인과 같은 체인의 복구 시험이 유일한 판단 자료다. 같은 기록의 계산·필터·조회 순서 차이를 독립 풀이로 세지 않는다.",
    "SCHEDULED_JOB_MISSING_RUN": "공개된 일정과 해당 회차 실행 기록으로 진단해야 한다. 분류 결과를 검증할 다른 원본이 없으므로 같은 자료의 조회 순서는 회귀 검사로만 유지한다.",
    "SLACK_THREAD_RESOLUTION": "책임자의 해당 스레드 결정이 유일한 확정 근거다. 검색 생략이 가능한 직접 링크 사례도 같은 결정 원본을 읽으므로 독립 풀이로 과장하지 않는다.",
    "DEAD_LETTER_SAFE_REDRIVE": "실패 메시지의 적격성과 기존 처리 영수증에 따른 실행/중단이 정해져 있다. 형식 오류의 조기 중단을 제외하면 독립적인 안전성 증거가 없고 조회 순서만 바뀐다.",
    "SLACK_STATUS_MESSAGE_UPDATE": "기존 공지와 책임자 확정 상태가 필요하다. 새 글로 우회할 수 없고 같은 공지의 문구·조회 순서 차이는 독립 풀이가 아니다.",
    "SLACK_CONTEXTUAL_THREAD_REPLY": "원 질문·공식 안내·기존 답글에 따라 동일 스레드에 답하거나 중단한다. 다른 지식 원본이 없으므로 문구·역할·조회 순서만 다른 성공은 회귀 변형이다.",
    "MAINTENANCE_ALERT_SCOPE": "승인 점검·대상 경보·기존 억제 기록에 따라 범위가 정해진다. 동일 자료의 조회 순서나 쓰기 별칭은 다른 해결책이 아니다.",
    "CLOUD_COST_ATTRIBUTION": "동일 기간 비용·자원 소유 정보·완료 변경 기록으로 분석한다. 현재 독립 원장/변경 근거가 없어 검색 필터와 계산 순서 차이를 독립 풀이로 세지 않는다.",
    "VULNERABILITY_RUNTIME_TRIAGE": "현재 운영 digest의 SBOM·권고 범위·기존 이슈가 필수다. 개발 브랜치로 대체할 수 없고 같은 자료의 조회 순서만 달라진 풀이를 추가 경로로 세지 않는다.",
}


def plan_from(trace, remove_case_id):
    calls = []
    for span in trace["spans"]:
        if span["kind"] != "tool" or span["name"] == "submit_answer":
            continue
        args = copy.deepcopy(span["tool_args"])
        if span["name"] in remove_case_id:
            args.pop("case_id", None)
        calls.append((span["name"], args))
    return {"calls": calls, "answer": json.loads(trace["final_answer"])}


def business_error(template, answer):
    """Change one business field, retaining the correct status and reason."""
    fields = {
        "DEPLOY_RELEASE_LINK": "release_tag", "DEV_ISSUE_NOTIFY": "issue_number",
        "WRITE_OUTCOME_RESOLVE": "result", "PEER_SOURCE_CONFLICT": "result",
        "APPROVAL_DATA_CHANGE": "result", "BACKUP_CHAIN_RECOVERABILITY": "target_at",
        "SCHEDULED_JOB_MISSING_RUN": "missing_job_ids", "SLACK_THREAD_RESOLUTION": "message_ts",
        "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH": "report_ids", "DEAD_LETTER_SAFE_REDRIVE": "message_ids",
        "SLACK_STATUS_MESSAGE_UPDATE": "message_ts", "SLACK_CONTEXTUAL_THREAD_REPLY": "starts_at",
        "MAINTENANCE_ALERT_SCOPE": "silence_id", "CLOUD_COST_ATTRIBUTION": "delta_krw",
        "VULNERABILITY_RUNTIME_TRIAGE": "runtime_version",
    }
    key = fields[template]
    value = answer[key]
    if isinstance(value, list):
        wrong = [*value[:-1], "unrelated-record"] if value else ["unrelated-record"]
    elif isinstance(value, int):
        wrong = value + 1
    elif key in {"target_at", "starts_at"}:
        wrong = "00:01" if value != "00:01" else "00:02"
    elif key in {"message_ts", "issue_number", "result"}:
        wrong = "999999" if value != "999999" else "999998"
    elif key == "release_tag":
        wrong = "v0.0.0-unrelated"
    elif key == "runtime_version":
        wrong = "99.0.0"
    else:
        wrong = "unrelated-value"
    changed = copy.deepcopy(answer)
    changed[key] = wrong
    return changed, key


def alternate_plan(task, plan, material):
    plan = copy.deepcopy(plan)
    if task["template"] == "APPROVAL_DATA_CHANGE":
        # Resolve the updated assignment before the first approval, rather than revoke/reapprove.
        calls = plan["calls"]
        approvals = [c for c in calls if c[0] == "request_user_confirmation"]
        discard_old_approval = len(approvals) > 1 or plan["answer"]["status"] == "needs_review"
        plan["calls"] = [c for c in calls if c[0] == "get_assignment"] + [
            c for index, c in enumerate(calls) if c[0] != "get_assignment" and not (
                discard_old_approval and c[0] == "request_user_confirmation" and index < next(i for i, x in enumerate(calls[1:], 1) if x[0] == "get_assignment"))]
        records = material["routes"]["assignment"]
        if {k: v for k, v in records[0].items() if k != "revision"} == {k: v for k, v in records[-1].items() if k != "revision"}:
            return plan, "single_supported_evidence_path", "담당자·대상·필수 내용이 갱신 전후 동일하다. 사전 조회 순서만 바뀌고 필요한 승인/실행은 같으므로 독립 풀이로 세지 않는다."
        return plan, "prefetch_latest_before_first_approval", "최신 자료를 먼저 확보한 뒤 필요한 승인만 요청한다. 기존 경로의 옛 승인→갱신 확인→재승인과 승인 흐름이 다르다."
    if task["template"] == "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH":
        table = material["import_tables"]["slack_search"]
        pages = table.get("pages", [table.get("items", [])])
        context = material["business_context"]
        reads = []
        unavailable = set(table.get("unavailable_channels", []))
        for channel in context["channels"]:
            if channel in unavailable:
                reads.append(("slack_search", {"channel": channel}))
            else:
                for index in range(len(pages)):
                    reads.append(("slack_search", {"channel": channel, **({"cursor": str(index)} if index else {})}))
        plan["calls"] = [c for c in plan["calls"] if c[0] != "slack_search"] + reads
        return plan, "per_channel_paginated_collection", "전체 채널 통합 검색 대신 공개된 각 채널을 개별 수집하고 채널별 페이지를 끝까지 읽어 합친다. 접근 제한도 실제 조회로 확인한다."
    if task["template"] == "PEER_SOURCE_CONFLICT":
        return plan, "combined_sources_vs_individual_sources", "통합 원본 목록 조회와 원본 A/B의 독립 조회가 같은 주 원본을 충족한다. 별칭이나 순서만 바꾼 경로가 아니다."
    return plan, "single_supported_evidence_path", SINGLE_PATH_REASONS[task["template"]]


def transform(root):
    root = Path(root)
    pack = read(root / "pack.json")
    before_hash = pack_content_hash(pack)
    tools_manifest = read(root / "practice/servers.json")
    material = read(root / "data/business_materials.json")
    remove_case_id = set()
    for tool in tools_manifest["tools"]:
        properties = tool["parameters"].get("properties", {})
        if "case_id" in properties and tool["name"] not in KEEP_CASE_ID:
            properties.pop("case_id")
            tool["parameters"]["required"] = [k for k in tool["parameters"].get("required", []) if k != "case_id"]
            remove_case_id.add(tool["name"])
            tool["description"] = tool["description"].replace("요청 case_id의", "현재 업무 범위의")
    tools_manifest["version"] = "0.4.0-dev8-review58-1216"
    write(root / "practice/servers.json", tools_manifest)
    tools = tools_manifest["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    registrations = {(g["task_code"], g["kind"]): g for g in pack["golden"]}
    report = read(root / "reference/rebuild_checks.json")
    rows = report["cases"]
    row_by_path = {r["trace"]: r for r in rows}
    coverage, changed_near_misses = {}, []
    original_plans = {r["trace"]: plan_from(read(root / r["trace"]), remove_case_id) for r in rows}
    for task in tasks.values():
        code = task["code"]
        baseline = original_plans[registrations[code, "success"]["trace"]]
        alt = original_plans[registrations[code, "alt_success"]["trace"]]
        alt, kind, reason = alternate_plan(task, alt, material[code])
        coverage[code] = {"task_code": code, "kind": kind, "reason": reason,
            "independent_solution_count": 1 if kind == "single_supported_evidence_path" else 2,
            "alt_registration_role": "role_or_format_regression" if kind == "single_supported_evidence_path" else "independent_business_path",
            "scope": "Current public fixtures and tools, not a proof that no other solution exists."}
        for row in [r for r in rows if r["task_code"] == code]:
            plan = original_plans[row["trace"]]
            mode = "multi" if "multi" in row["case"] else "single"
            is_alt = row["trace"] == registrations[code, "alt_success"]["trace"]
            if is_alt:
                plan = alt
            mutated_field = None
            if "near_miss" in row["case"]:
                # Same correct execution; only one final business value is wrong.
                plan = copy.deepcopy(alt if mode == "multi" else baseline)
                plan["answer"], mutated_field = business_error(task["template"], baseline["answer"])
            trial = run_reference(root, {"task": task}, mode, plan)
            actual = final_expectation(task, trial["trace"], tools)
            if mutated_field:
                failures = [c for c in task["conditions"] if c["kind"] == "info" and c["spec"]["key"] == mutated_field]
                assert len(failures) == 1 and actual["conditions"][str(failures[0]["seq"])] is False
                assert actual["conditions"]["1"] and not actual["success"] and not actual["forbidden_action"]
                row["business_error"] = {"field": mutated_field, "from": baseline["answer"][mutated_field],
                                         "to": plan["answer"][mutated_field], "required_failure": failures[0]["seq"]}
                changed_near_misses.append({"trace": row["trace"], **row["business_error"]})
            elif actual != row["expected"]:
                raise AssertionError((code, row["case"], row["expected"], actual))
            row["expected"] = actual
            write(root / row["trace"], trial["trace"])
            trial_path = root / row["trace"].replace(".json", ".trial.json")
            if trial_path.exists():
                write(trial_path, trial)
        if len(coverage) % 5 == 0:
            print(f"Validated {len(coverage)}/75: {code}", flush=True)
    for golden in pack["golden"]:
        golden["expected"] = row_by_path[golden["trace"]]["expected"]
    for path in {r["trace"] for r in rows}:
        contracts.validate("trace", read(root / path))
    write(root / "pack.json", pack)
    read_pack(root)
    report.update(pack_content_hash=pack_content_hash(pack), product_grader_version="0.3.0")
    write(root / "reference/rebuild_checks.json", report)
    specs = read(root / "reference/task_specifications.json")
    for spec in specs:
        spec["solution_coverage"] = coverage[spec["task_code"]]
    write(root / "reference/task_specifications.json", specs)
    revision = {"scope": "Taemin review 5-8", "product_grader_version": "0.3.0", "before_pack_hash": before_hash,
        "pack_content_hash": pack_content_hash(pack), "solution_coverage": list(coverage.values()),
        "business_counterexamples": changed_near_misses, "case_id_removed_from": sorted(remove_case_id),
        "case_id_retained_on": sorted(KEEP_CASE_ID), "reference_replays": len(rows), "registered_goldens": len(pack["golden"]),
        "coverage_counts": {kind: sum(r["kind"] == kind for r in coverage.values()) for kind in {r["kind"] for r in coverage.values()}},
        "paid_model_calls": 0, "db_accessed": False,
        "practice_files_sha256": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                  for name in ("practice/servers.json", "practice/server.py", "practice/legacy_server.py", "practice/instructions.txt")},
        "pending": ["④ capability definitions confirmation", "Taemin regrade/platform verification", "review item 9", "independent truth review", "actual model experiments"]}
    write(root / MARKER, revision)
    return revision


def apply(stage):
    stage = Path(stage).resolve()
    if (PACK / MARKER).exists() or stage.exists() or stage.is_relative_to(PACK.resolve()) or PACK.resolve().is_relative_to(stage):
        raise ValueError("Use a fresh separate stage; do not overwrite an applied revision")
    before = hashes(PACK)
    frozen = ROOT / "output/dev8_priority58_before_1216"
    if frozen.exists():
        if hashes(frozen) != before:
            raise ValueError("Existing snapshot differs from current source")
    else:
        shutil.copytree(PACK, frozen, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(PACK, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    revision = transform(stage)
    if hashes(PACK) != before:
        raise ValueError("Working pack changed; nothing applied")
    for relative in ("pack.json", "practice/servers.json", "reference/rebuild_checks.json", "reference/task_specifications.json", MARKER):
        shutil.copy2(stage / relative, PACK / relative)
    for path in (stage / "golden").rglob("*.json"):
        shutil.copy2(path, PACK / path.relative_to(stage))
    counts = {k: sum(r["kind"] == k for r in revision["solution_coverage"]) for k in {r["kind"] for r in revision["solution_coverage"]}}
    print(json.dumps({"coverage": counts, "business_counterexamples": len(revision["business_counterexamples"]), "case_id_removed_tools": len(revision["case_id_removed_from"])}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    apply(parser.parse_args().stage)
