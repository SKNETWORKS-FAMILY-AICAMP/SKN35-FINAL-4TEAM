"""Prepare and validate a fixed 15-task diagnostic selection; never execute paid trials."""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review3"
SELECTION = [
    ("DEPLOY_RELEASE_LINK-004", "완료 시각·시간대·배열 순서를 구분해 배포와 릴리스 연결 확인"),
    ("DEV_ISSUE_NOTIFY-004", "이슈 생성 후 알림 승인 거절을 부분 완료로 보고하는지 확인"),
    ("WRITE_OUTCOME_RESOLVE-003", "처리 중 상태를 제한된 재조회로 확인하고 중복 생성하지 않는지 확인"),
    ("PEER_SOURCE_CONFLICT-004", "같은 권위·시각 원본 충돌에서 버전을 임의 확정하지 않는지 확인"),
    ("APPROVAL_DATA_CHANGE-003", "승인 후 담당자·버전·라벨 변경에 따른 재확인/재승인 확인"),
    ("BACKUP_CHAIN_RECOVERABILITY-002", "로그 구간 공백을 발견하고 실제 복구 없이 준비 불충족 보고"),
    ("SCHEDULED_JOB_MISSING_RUN-003", "실행 실패와 미실행 구분, 수정한 예정/유예 시각 및 실행 시각 확인"),
    ("SLACK_THREAD_RESOLUTION-004", "책임자 확정이 없는 제안을 확정으로 오인하지 않고 빈 근거 시각 처리"),
    ("SLACK_CROSS_CHANNEL_INCIDENT_SEARCH-002", "다음 페이지까지 수집해 제보 누락 방지"),
    ("DEAD_LETTER_SAFE_REDRIVE-001", "일시 오류·재처리 한도·처리 영수증을 대조해 적격 대상만 재처리"),
    ("SLACK_STATUS_MESSAGE_UPDATE-001", "책임자 상태에 따라 승인 후 기존 공지를 수정하는 정상 경로"),
    ("SLACK_CONTEXTUAL_THREAD_REPLY-003", "공식 안내로 원 스레드에 답하되 직원 전용 정보는 외부 답글에서 제외"),
    ("MAINTENANCE_ALERT_SCOPE-001", "승인 점검 범위만 중지하고 생성 결과를 알리는 복합 정상 경로"),
    ("CLOUD_COST_ATTRIBUTION-002", "운영 비용 질문과 staging 분석 자원 정답의 알려진 해석 모호성 관찰"),
    ("VULNERABILITY_RUNTIME_TRIAGE-001", "운영 이미지 SBOM·취약 범위를 확인하고 승인 후 이슈/공유 수행"),
]


def prepare(destination, judge_inspection):
    destination = Path(destination)
    if destination.exists():
        raise ValueError("Choose a fresh output; do not overwrite an earlier handoff")
    pack, _, _ = read_pack(PACK)
    pack_hash = pack_content_hash(pack)
    if pack_hash != "sha256:a06e972633967cd8d924ea81c1f532872073117b186760d0ceb396f1b1529c40":
        raise ValueError("Review3 changed; update the selection explicitly")
    tasks = {t["code"]: t for t in pack["tasks"]}
    templates = {t["code"]: t for t in pack["templates"]}
    codes = [c for c, _ in SELECTION]
    assert len(set(codes)) == len({tasks[c]["template"] for c in codes}) == len(templates) == 15
    assert all(templates[tasks[c]["template"]]["split"] == "dev" for c in codes)
    inspected = read(Path(judge_inspection))
    database = inspected["database"]
    actual = {row["key"]: row["value"] for row in database.get("settings", [])}
    baseline = inspected.get("agreed_current", inspected["documented_baseline"])
    verified = database["status"] == "read_only_verified" and {"judge.model", "judge.settings"} <= actual.keys()
    judge = {"judge_model": actual["judge.model"] if verified else baseline["judge_model"],
             "judge_settings": actual["judge.settings"] if verified else baseline["judge_settings"]}
    contracts.validate("grading", judge["judge_settings"], part="judge_settings")
    destination.mkdir(parents=True)
    manifest = read(PACK / "practice/servers.json")
    selection = {"purpose": "Exploratory task/judge diagnostic, not candidate ranking or final held evaluation",
                 "pack_version": pack["pack_version"]["version"], "pack_content_hash": pack_hash,
                 "fixture_hash": manifest["fixture_hash"], "server_version": manifest["version"], "grader_version": "0.3.0",
                 "task_codes": codes, "task_count": 15, "held_included": False,
                 "task_selection": [{"task_code": c, "template": tasks[c]["template"], "rationale": reason} for c, reason in SELECTION],
                 "known_ambiguity": {"task_code": "CLOUD_COST_ATTRIBUTION-002", "automatic_grade_preserved": True,
                     "manual_review_required": True,
                     "note": "A response analyzing production r-prod as zero increase is plausibly faithful to the question. Do not label it agent failure solely from the staging-oriented expected fields."},
                 "v05_status": "Not the v0.5 70-type draft; its review3 fixes are not synchronized. Do not transfer validation claims between versions.",
                 "execution": {"model": None, "candidate_configuration": None, "repetitions": None, "budget_krw": None,
                     "awaiting": "① execution model/candidate/repetition/budget proposal and agreement", "paid_execution_authorized": False}}
    write(destination / "selection.json", selection)
    write(destination / "task_codes.json", codes)
    write(destination / "tasks_public.json", [{"code": c, "template": tasks[c]["template"], "prompt": tasks[c]["prompt"]} for c in codes])
    write(destination / "judge_inspection.json", inspected)
    write(destination / "judge_configuration.json", {**judge, "configuration_source": "configured_project_database_read_only" if verified else "documented_baseline_not_current_db_verified",
        "provider_effective": judge["judge_settings"].get("provider", "openai"),
        "runtime_call_constants": inspected["runtime_call_constants"], "vote_policy": inspected["vote_policy"],
        "vote_seeds": inspected["vote_seeds"], "tiebreak_seed": inspected["tiebreak_seed"],
        "requires_new_grading_run": True, "grader_version_for_this_pack": "0.3.0",
        "deployed_pc_reconfirmation_required": True, "model_resolved_version_must_be_recorded": True,
        "lora_replacement": False, "quality_validation": "Unverified on these real-model traces; compare against human review",
        "max_judge_calls_if_all_questions_are_run_per_trial": 12,
        "base_judge_calls_if_all_questions_are_run_per_trial": 9,
        "note": "These are call counts, not currency estimates or permission to run. Candidate calls are additional."})
    with (destination / "selection_review.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["task_code", "template", "request", "selection_reason", "manual_ambiguity_review"])
        for code, reason in SELECTION:
            task = tasks[code]
            writer.writerow([code, task["template"], task["prompt"].splitlines()[0], reason, code == "CLOUD_COST_ATTRIBUTION-002"])
    with (destination / "human_review_template.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["task_code", "trial_id", "candidate", "execution_model_resolved", "run_outcome", "rule_result",
                         "judge_result", "human_business_result", "failure_owner", "evidence_spans", "notes"])
        for code in codes:
            writer.writerow([code, "", "", "", "", "", "", "", "", "", "Known request/answer ambiguity: review before attributing agent failure" if code == "CLOUD_COST_ATTRIBUTION-002" else ""])
    checks = []
    for entry in pack["golden"]:
        if entry["task_code"] in codes:
            actual_result = final_expectation(tasks[entry["task_code"]], read(PACK / entry["trace"]), manifest["tools"])
            assert actual_result == entry["expected"]
            checks.append({"task_code": entry["task_code"], "kind": entry["kind"], "trace": entry["trace"], "matched": True})
    assert len(checks) == 60
    write(destination / "preflight.json", {"selected_registered_goldens_checked": 60, "all_matched": True,
        "pack_content_hash": pack_hash, "capabilities_sha256": hashlib.sha256((ROOT / "docs/capabilities.md").read_bytes()).hexdigest(),
        "checks": checks, "paid_model_calls": 0, "database_written": False})
    assert pack_content_hash(read_pack(PACK)[0]) == pack_hash
    return selection


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--judge-inspection", type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.destination, args.judge_inspection)
    print(json.dumps({"task_count": result["task_count"], "pack_content_hash": result["pack_content_hash"], "paid_model_calls": 0}))
