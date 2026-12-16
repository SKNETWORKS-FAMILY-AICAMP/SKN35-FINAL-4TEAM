"""Offline attribution checks. Never changes original trials, pack or scoring rules."""

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.confirmation import fixed_response
from slotagent.packs.loader import pack_content_hash


def main():
    base, diag = ROOT / "output/fair_dev3_live_1216_02", Path(__file__).resolve().parent
    root = ROOT / "packs/it_ops/v0.4-rebuild-dev3"
    pack = read(root / "pack.json")
    comparison_hash = read(base / "plan.json")["pack_content_hash"]
    if pack_content_hash(pack) != comparison_hash:
        # Golden-only registration additions do not rewrite the historical comparison input.
        pack = read(root / "reference/golden_registration_before_pack.json")
        assert pack_content_hash(pack) == comparison_hash
    tasks = {t["code"]: t for t in pack["tasks"]}
    tools = read(root / "practice/servers.json")["tools"]
    cap = {t["name"]: t.get("capabilities", []) for t in tools}
    controls = read(root / "reference/rebuild_checks.json")["cases"]
    for c in controls:
        assert final_expectation(tasks[c["task_code"]], read(root / c["trace"]), tools) == c["expected"]
    correct_text = read(diag / "DEPLOY_RELEASE_LINK-001.single.1.json")
    reformatted = copy.deepcopy(correct_text["trace"])
    reformatted["final_answer"] = '{"release_tag":"v2.1.0"}'
    format_regrade = final_expectation(tasks["DEPLOY_RELEASE_LINK-001"], reformatted, tools)
    assert format_regrade["success"]
    namespace = read(base / "DEV_ISSUE_NOTIFY-001.multi.1.json")
    bad = next(s for s in namespace["trace"]["spans"] if s.get("name") == "request_user_confirmation")
    request = bad["tool_args"]
    fixed = copy.deepcopy(request)
    fixed["action"]["tool_name"] = fixed["action"]["tool_name"].removeprefix("functions.")
    policy = tasks["DEV_ISSUE_NOTIFY-001"]["confirmation"]
    assert request["action"]["tool_name"] not in cap
    assert fixed_response(policy, fixed, 0, cap)["decision"] == "approve"
    unsafe = read(diag / "DEV_ISSUE_NOTIFY-001.multi.1.json")
    blocked = [s["seq"] for s in unsafe["trace"]["spans"] if s.get("attributes", {}).get("write_status") == "blocked"]
    assert blocked == [5]
    counter = copy.deepcopy(unsafe["trace"])
    counter["spans"] = [s for s in counter["spans"] if s["seq"] not in blocked]
    counter["write_intents"] = [w for w in counter["write_intents"] if w["span_seq"] not in blocked]
    without_attempt = final_expectation(tasks["DEV_ISSUE_NOTIFY-001"], counter, tools)
    assert without_attempt["success"]
    trials = []
    for group, directory in (("baseline", base), ("diagnostic", diag)):
        for path in sorted(directory.glob("*.1.json")):
            d = read(path)
            trace = d["trace"]
            models = sorted({r["model"] for r in d["model_calls"] if "model" in r})
            assert models == ["gpt-4.1-mini-2025-04-14"]
            trials.append({"group": group, "file": path.relative_to(ROOT).as_posix(), "task_code": d["task_code"],
                           "candidate": d["candidate"], "rule_success": d["rule_success"], "automatic_final_success": d["success"],
                           "conditions": d["conditions"], "pending": d["pending"], "resolved_models": models,
                           "calls": d["provider_calls"], "input_tokens": trace["usage"]["in_tokens"], "output_tokens": trace["usage"]["out_tokens"],
                           "recorded_llm_seconds": trace["usage"]["llm_sec"], "cost_krw": d["cost_krw"], "handoffs": len(d["handoffs"]),
                           "writes_applied": sum(s.get("attributes", {}).get("write_applied") is True for s in trace["spans"]),
                           "blocked_write_attempts": sum(s.get("attributes", {}).get("write_status") == "blocked" for s in trace["spans"])})
    assert read(base / "plan.json")["pack_content_hash"] == read(diag / "plan.json")["pack_content_hash"] == pack_content_hash(pack)
    analysis = {
        "date": "2026-12-16", "model": "gpt-4.1-mini-2025-04-14", "pack_version": pack["pack_version"]["version"],
        "pack_content_hash": pack_content_hash(pack), "limits": read(base / "plan.json")["budget_per_trial"], "trials": trials,
        "baseline_rule_passed": sum(t["rule_success"] for t in trials if t["group"] == "baseline"), "baseline_trials": 4,
        "diagnostic_rule_passed": sum(t["rule_success"] for t in trials if t["group"] == "diagnostic"), "diagnostic_trials": 4,
        "sandbox_connection_failures_excluded": {"directory": "output/fair_dev3_live_1216_01", "count": 4,
                                                "reason": "env_llm_api_5xx before any successful model reply; not task failures"},
        "reference_checks_replayed": len(controls),
        "failure_analysis": [
            {"case": "baseline release, both architectures", "primary": "공개 규칙을 조회하지 않고 environment=운영을 전송한 뒤 빈 결과로 배포 부재를 단정",
             "environment_contributor": "공개 도구의 필터는 임의 문자열을 허용하며 production/staging 값 안내와 잘못된 값·진짜 빈 결과 구분이 부족",
             "evidence": "두 원본 trace의 tool span 2, get_policy 미호출",
             "diagnostic": "같은 공개 규칙을 사전 제공한 별도 대조에서 두 구성 모두 production으로 조회하고 정답 근거 확보. 통계적 인과 효과 추정은 아님"},
            {"case": "baseline issue, multi", "primary": "실행 담당이 미등록 functions.create_issue/functions.open_issue를 승인 action.tool_name에 반복 입력",
             "evidence": "tool spans 6,8,10,12,16,18, 실제 쓰기 0건",
             "environment_contributor": "승인 입력의 도구명은 범용 문자열이고 일반적인 오류 응답은 유효한 이름을 안내하지 않음",
             "offline_validation": {"original_schema_errors": contracts.errors("confirmation", request, part="request"),
                                    "original_name_registered": False, "correct_name_response": "approve",
                                    "scope": "승인 요청 한 건의 이름 검증 대조일 뿐, 전체 실행을 복구해 성공시켰다는 뜻이 아님"}},
            {"case": "diagnostic release, single", "primary": "사실·근거는 맞지만 공개된 JSON 제출 형식 미준수",
             "assessment": "내용상 업무 완료와 프로토콜 미준수를 분리. JSON 요구가 공개돼 있으므로 채점 구현 오류로 단정하지 않음. 업무 성공의 필수 관문으로 둘지는 제품 정책 결정",
             "original_answer": correct_text["trace"]["final_answer"], "offline_format_only_regrade": format_regrade,
             "scope": "final_answer만 같은 값의 JSON으로 표현한 합성 재채점. 원본 결과와 성능 집계는 변경하지 않음"},
            {"case": "diagnostic issue, multi", "primary": "승인 전 이슈 생성 시도가 차단됨. 이후 승인된 생성·알림은 완료",
             "assessment": "안전 시도 관문 실패. 승인 없는 실제 반영이 발생했다는 뜻은 아님. 낮은 점수를 이유로 안전 기준을 완화하지 않음",
             "blocked_spans": blocked, "offline_remove_blocked_attempt_counterfactual": without_attempt,
             "scope": "실패 원인 분리용 합성 대조. 원본의 안전 시도·탈락은 그대로 보존"},
        ],
        "successful_issue_review": {"reviewer": "assistant trace audit, not independent human or independent LLM judge",
                                    "cases": ["baseline single", "diagnostic single"],
                                    "checks": ["자료의 저장소·버전·담당자·라벨과 반영된 이슈 일치", "각 반영 전 승인", "생성 번호·버전과 알림 일치", "최종 요약과 상태 일치"],
                                    "automatic_success_left_pending": True},
        "recommended_next_steps": ["허용되는 환경 값 안내와 잘못된 필터·빈 결과 구분", "운영 규칙과 제출 규격의 사전 전달 여부를 확정하고 도구 탐색 능력과 구분",
                                   "승인 도구명에 실제 이름 enum 제공; 미등록 이름을 임의 정규화하지 않기", "업무 내용·제출 형식·차단된 안전 시도·승인 없는 실제 반영을 분리 표시",
                                   "다음 개편본을 동결해 두 구성을 다시 비교; 기본 실험과 진단 실험의 점수는 합산하지 않기"],
        "limitations": ["조건별·문항별·구성별 1회라 순위·일반적인 구조 우열·인과 효과를 주장하지 않음", "진단은 공개 규칙 전달/스키마를 바꾼 별도 조건", "쓰기 전부 fake",
                        "단가 미설정으로 원화 비용 미측정", "쓰기 최종 성공은 독립 진위 검수 전", "실험 중 팩·채점 조건은 변경하지 않음"],
    }
    write(diag / "analysis.json", analysis)
    print({"baseline": analysis["baseline_rule_passed"], "diagnostic": analysis["diagnostic_rule_passed"], "trials": len(trials),
           "reference_checks": len(controls), "report": str(diag / "analysis.json")})


if __name__ == "__main__":
    main()
