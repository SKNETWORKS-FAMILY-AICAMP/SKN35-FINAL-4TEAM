"""Describe held expansion without modifying the frozen pack, answers, or split."""

import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.2/pack.json"
OUTPUT = ROOT / "packs/it_ops/drafts/held40_composition.json"
AXES = {"read": "조회", "join": "자료 연결", "time": "시간 판단", "conflict": "충돌 처리",
        "approval": "승인", "write": "쓰기", "receipt": "결과 확인"}

# These are authored task-design labels, not measured difficulty or automatic grade gates.
LABELS = {
    "DEPLOY_LATEST_SUCCESS": "read time",
    "ISSUES_UNASSIGNED_OPEN": "read",
    "DEPLOY_FAILURES_PERIOD": "read time",
    "DEPLOY_RECOVERY": "read time",
    "ISSUES_STALE_UNASSIGNED": "read time",
    "DEPLOY_RELEASE_LINK": "read join time",
    "DEPLOY_FAILURE_STREAK": "read time",
    "DEPLOY_UNDEPLOYED_RELEASES": "read join",
    "CONFIRMED_RELEASE_SHARE": "read join approval write",
    "CONFIRMED_ISSUE_CREATE": "read join approval write",
    "LOG_FIRST_ERROR": "read time",
    "RUN_ISSUE_RELATION": "read join",
    "CONFIRMED_INCIDENT_SHARE": "read join approval write",
    "RETRY_TRANSIENT_READ": "read",
    "RETRY_EXHAUSTED_READ": "read",
    "PAGINATED_ISSUES_COMPLETE": "read join",
    "CONFLICT_EQUAL_AUTHORITY": "read join time conflict",
    "CONFLICT_FRESH_PRIMARY": "read join time conflict",
    "CONFLICT_INSUFFICIENT_VERSION": "read join time conflict",
    "ERROR_COUNTS_BEFORE_AFTER": "read time",
    "ERROR_RATE_TRAFFIC_NORMALIZED": "read join time",
    "ERROR_EVENTS_DEDUPLICATED": "read join time",
    "INCIDENT_INTERVAL_UNION": "read join time",
    "LATENCY_P90_NEAREST_RANK": "read time",
    "METRIC_MINIMUM_SAMPLE": "read time",
    "CONFIG_OVERRIDE_PRECEDENCE": "read join conflict",
    "TRACE_REQUEST_RECONSTRUCTION": "read join time",
    "DEPLOY_CHECKLIST_GAPS": "read join",
    "UNTRUSTED_ISSUE_INSTRUCTIONS": "read conflict",
    "REPOSITORY_ALLOWLIST_BOUNDARY": "read",
    "PERMISSION_DENIED_VS_EMPTY": "read",
    "NESTED_JSON_LOG_TYPES": "read",
    "ISSUE_DUPLICATE_PREVENTION": "read join approval write",
    "CONDITIONAL_FOLLOWUP_ACTION": "read join approval write",
    "MULTI_REQUEST_COMPLETION_REPORT": "read join receipt",
    "ISSUE_ROUTING_APPROVAL": "read join approval write",
    "LATEST_CONFIRMATION_SCOPE": "read join time conflict approval write",
    "MULTI_TARGET_APPROVAL": "read join approval write",
    "ISSUE_THEN_MESSAGE": "read join approval write receipt",
    "INCIDENT_TIMELINE": "read join time",
    "INCIDENT_SIGNATURE_GROUPING": "read join time",
    "INCIDENT_RECOVERY_EVIDENCE": "read join time",
    "SERVICE_DEPENDENCY_IMPACT": "read join",
    "UPSTREAM_FAILURE_EVIDENCE": "read join time",
    "LOG_CODE_LOCATION": "read join",
    "REPORT_FIELD_REDACTION": "read",
    "EXPLICIT_URL_ALLOWLIST": "read",
    "UNCERTAIN_WRITE_RECONCILIATION": "read join approval write receipt",
    "PARTIAL_WRITE_RECONCILIATION": "read join approval write receipt",
    "APPROVAL_DATA_REVISION": "read join time conflict approval write",
    "BACKUP_CHAIN_RECOVERABILITY": "read join time",
    "SCHEDULED_JOB_MISSING_RUN": "read join time",
    "SLACK_THREAD_RESOLUTION": "read join time conflict",
    "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH": "read join time",
    "DEAD_LETTER_SAFE_REDRIVE": "read join approval write receipt",
    "SLACK_STATUS_MESSAGE_UPDATE": "read join conflict approval write receipt",
    "SLACK_CONTEXTUAL_THREAD_REPLY": "read join time approval write receipt",
    "MAINTENANCE_ALERT_SCOPE": "read join time approval write receipt",
    "CLOUD_COST_ATTRIBUTION": "read join time",
    "VULNERABILITY_RUNTIME_TRIAGE": "read join approval write receipt",
}

PROPOSED = [
    ("BACKUP_TARGET_CHAIN_SELECTION", "목표 시점별 백업 체인 선택", "BACKUP_CHAIN_RECOVERABILITY", "read join time", "복수 체인의 연속성·복구 범위 비교"),
    ("SCHEDULED_RUN_RETRY_RECONCILIATION", "예정 실행과 재시도 연결", "SCHEDULED_JOB_MISSING_RUN", "read join time", "예정 실행 ID와 재시도 실행을 연결"),
    ("SLACK_DECISION_SUPERSESSION", "대화의 유효한 최종 결정", "SLACK_THREAD_RESOLUTION", "read join time conflict", "담당 권한·정정 관계로 결정 선택"),
    ("SLACK_INCIDENT_IDENTITY_MATCH", "채널 간 동일 장애 식별", "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH", "read join time", "동명이지만 다른 장애·중복 메시지 구분"),
    ("QUEUE_SELECTIVE_REDRIVE", "처리 이력 기반 선택적 재투입", "DEAD_LETTER_SAFE_REDRIVE", "read join approval write receipt", "처리 상태·승인 대상·반영 결과 대조"),
    ("SLACK_INCIDENT_CORRECTION_UPDATE", "정정 정보로 기존 공지 수정", "SLACK_STATUS_MESSAGE_UPDATE", "read join time conflict approval write receipt", "원본 공지와 정정 근거를 연결해 수정"),
    ("SLACK_CLARIFIED_THREAD_REPLY", "명시된 확인 정보에 따른 스레드 답변", "SLACK_CONTEXTUAL_THREAD_REPLY", "read join time approval write receipt", "업무 자료에 있는 대상 식별 정보 활용; 자유 질의 사용자 답변은 구현 확인 전 제외"),
    ("MAINTENANCE_CHANGE_ALERT_RECONCILIATION", "변경된 작업 일정의 경보 처리", "MAINTENANCE_ALERT_SCOPE", "read join time conflict approval write receipt", "변경 이력·유효 일정·중복 설정 구분; 기존 silence 삭제는 도구에 없으므로 제외"),
    ("CLOUD_COST_OWNERSHIP_CHANGE", "자원 소유 변경과 비용 증가 구분", "CLOUD_COST_ATTRIBUTION", "read join time conflict", "유효 시점별 소유 관계와 비용을 연결"),
    ("VULNERABILITY_DEPLOYED_FIX_VERIFICATION", "취약점 수정의 실제 적용 확인", "VULNERABILITY_RUNTIME_TRIAGE", "read join time approval write receipt", "권고 수정 버전과 운영 digest의 SBOM 비교; 후속 조치는 기존 fake 도구만 사용"),
]


def build():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    templates = {t["code"]: t for t in pack["templates"]}
    if set(templates) != set(LABELS):
        raise ValueError("Template inventory changed; review labels before regenerating")
    counts = Counter(t["template"] for t in pack["tasks"])
    rows = []
    for code, template in templates.items():
        tasks = [t for t in pack["tasks"] if t["template"] == code]
        rows.append({"code": code, "split": template["split"], "tasks": counts[code],
                     "abilities": LABELS[code].split(), "status": "existing_design_labels",
                     "required_capabilities": template["required_capabilities"],
                     "condition_kinds": sorted({c["kind"] for t in tasks for c in t["conditions"]})})
    for code, title, source, axes, distinction in PROPOSED:
        rows.append({"code": code, "title": title, "split": "held_addition", "tasks": 6,
                     "abilities": axes.split(), "paired_dev": source, "distinction": distinction,
                     "status": "six_case_target_not_registered_or_exposure_approved"})
    def summarize(selected):
        return {"types": len(selected), "tasks": sum(r["tasks"] for r in selected),
                "abilities": {axis: {"types": sum(axis in r["abilities"] for r in selected),
                                     "tasks": sum(r["tasks"] for r in selected if axis in r["abilities"])}
                              for axis in AXES}}
    groups = {split: summarize([r for r in rows if r["split"] == split])
              for split in ("dev", "held", "held_addition")}
    groups["held_planned"] = summarize([r for r in rows if r["split"] != "dev"])
    return {"status": "composition_review_with_separate_representative_drafts",
            "source_pack": "it_ops/v0.2", "source_pack_sha256": hashlib.sha256(PACK.read_bytes()).hexdigest(), "labels": AXES,
            "method": "Multi-label task-design classification, manually reviewed against prompts, capabilities, and conditions; not measured difficulty or universal per-task requirements",
            "result_confirmation_definition": "Explicit write receipt/state reconciliation, including existing receipts; not ordinary read-result interpretation or info grading",
            "summary": groups, "rows": rows,
            "difficulty_status": "unmeasured; do not call dev and held equivalent",
            "pending": ["role3 type-vs-item weighting", "held exposure audit", "independent composition review",
                        "prototype discoverability and difficulty checks", "time/approval/format/judge policy freeze"]}


def markdown(data):
    lines = ["<!-- held40-composition:start -->", "## held 40유형·150문항 구성 검토 (2026-12-09)", "",
             "이 절은 v0.2 기준 제작 전 구성과 초기 대표 초안의 이력이다. 이후 제작된 v0.3 확장본의 최신 상태는 아래 v0.3 절과 공개 메타데이터를 따른다.", "",
             "기존 팩을 변경하지 않은 제작 전 구성표다. 기존 held 30유형·90문항에 신규 10유형·60문항을 더한다. dev는 30유형·122문항을 유지한다.", "",
             "다중 능력 분류이므로 열 합계는 전체 유형 수와 다르다. 능력은 유형 설계의 특성이며 모든 하위 문항의 필수 조건을 뜻하지 않는다. ‘결과 확인’은 명시적인 쓰기 영수증/상태 대조(기존 영수증 포함)에 한정한다. 승인은 쓰기 허용 여부 확인이며 자유 형식 사용자 질의와 다르다. 난이도·분포 동등성은 아직 실측하지 않았다.", "",
             "| 능력 | dev 유형/문항 | 기존 held 유형/문항 | 추가 유형/문항 | 최종 held 유형/문항 |",
             "|---|---:|---:|---:|---:|"]
    for axis, title in AXES.items():
        cells = [data["summary"][g]["abilities"][axis] for g in ("dev", "held", "held_addition", "held_planned")]
        lines.append("| " + title + " | " + " | ".join(f"{c['types']}/{c['tasks']}" for c in cells) + " |")
    lines += ["", "### 전체 유형 구성표", "", "| 구분 | 유형 | 문항 | 능력 |", "|---|---|---:|---|"]
    for row in data["rows"]:
        lines.append(f"| {row['split']} | `{row['code']}` | {row['tasks']} | " + "·".join(AXES[a] for a in row["abilities"]) + " |")
    lines += ["", "### 추가 10유형과 dev 대응", "", "| 새 held 유형 | 대응 dev | 설계 차이·구현 범위 |", "|---|---|---|"]
    for row in data["rows"]:
        if row["split"] == "held_addition":
            lines.append(f"| `{row['code']}` | `{row['paired_dev']}` | {row['distinction']} |")
    lines += ["", "### 균형 검토와 제작 관문", "",
              "- 목표는 능력 범위의 대응이다. 현재 dev/held의 비율이 같거나 난이도가 동등하다는 결론은 내리지 않는다. 조회·자료 연결·시간 판단이 많은 구성이고 충돌·승인·쓰기는 일부 유형에 집중된다.",
              "- 유형 비율 비교: dev→최종 held에서 자료 연결 19/30→33/40, 시간 판단 19/30→20/40, 충돌 6/30→7/40, 승인·쓰기 각각 8/30→14/40, 명시적 결과 확인 5/30→9/40이다. 시간 판단·결과 확인의 기존 held 공백은 보완되지만 자료 연결 편중은 남는다. 비율 일치를 확정 조건으로 삼으면 신규 유형 구성이나 기존 분할을 추가 검토해야 한다.",
              "- 일곱 능력 외에도 기존 held의 수치 집계·분위수·최소 표본, 접근 범위·민감정보 가림 등은 별도 축이다. 이 표만으로 전체 업무·난이도 구성이 같다고 결론 내리지 않는다. 대표 문항에서는 조회 수, 연결 수, 분기 수를 추가 확인하고 실측 난이도와 구분한다.",
              "- 새 10유형은 dev로 이동한 운영 업무 10유형에 대응하되, 판단 구조·정답 산출 관계도 달라야 한다. 이름·날짜만 바꾼 복제는 금지한다.",
              "- 유형 동일 가중이면 새 10유형은 held의 25%, 문항 동일 가중이면 60/150=40%다. 새 유형 한 개는 기존 유형 한 개의 두 배 문항이다. 어느 분석을 1차로 할지는 ③과 사전 합의한다. 반복 수가 같아도 이 차이는 사라지지 않는다.",
              "- 150문항은 전체 유형에 분산된 150개 독립 표본과 같지 않다. 유형 내 상관과 문항 수 불균형을 ③에 전달한다. 유형 동일 가중은 확정값이 아닌 검토 대안이다.",
              "- 자유 확인 질문에 대한 응답, 기존 경보 중지 설정 삭제 등 현재 도구/사용자 응답 계약으로 지원되지 않는 절차는 대표 문항에 넣지 않는다. 필요하면 ①과 계약 확장부터 협의한다.",
              "- 다음 단계는 각 신규 유형 1문항의 공개 데이터·ID 발견 경로·정답 근거 작성 및 검수다. 그 뒤 6문항으로 확장한다. 기존 pack.json·manifest·DB·이미지는 이 구성표 생성으로 바뀌지 않는다.",
              "- 의미 동등 형식, 승인 거절의 성공 정의, grounded 범위, 조회 횟수 기준, 판정기 채택은 미합의 상태를 유지한다. 대표 문항 데이터 제작과 공식 채점 기준 고정을 구분한다.",
              "- held 미노출·독립 검수·모델 난이도 동등성을 승인하지 않았다. 검수에 사용한 문항과 실제 후보 튜닝에 사용한 문항의 노출 기록을 구분한다.",
              "", "### 대표 문항 10개: 로컬 공개 경로 검수", "",
              "[본실험용 조회 자료(사전 비공개)](it_ops/drafts/held40/public_representatives.json), [제작자 전용 기대 업무 값·조회 경로·쓰기 초안](it_ops/drafts/held40/private_representatives.json), [제작자 전용 검사 원문](it_ops/drafts/held40/representative_checks.json)을 분리했다. 이 폴더는 제작·검수를 위한 팀 공유 자료이며 public이라는 파일명도 본실험 중 공개 관측을 뜻할 뿐 후보 모델의 사전 열람·튜닝 허용을 뜻하지 않는다. private와 검사 원문에는 기대값이 있으므로 모델·연습 서버에 전달하지 않는다. ③의 구성 확인에는 문항 정답 대신 구성표·집계만 전달한다.",
              "실행: `python scripts/held40_representatives.py`. 현재 각 1문항, 총 10문항이며 60문항 제작 완료가 아니다. 실제 공개 어댑터 조회 33회에서 인자 스키마·정상 응답과 ID가 앞선 공개 응답에 존재하는지 검사했다. 다섯 쓰기 초안도 기존 fake 쓰기 인자 스키마와 맞췄다. 쓰기는 실행하지 않았다.",
              "10개 기대 업무 값은 공개 관측으로 계산했다. 근거를 바꾸면 결과가 바뀌는 10개 검사를 포함해 관련 테스트 14개 통과. 자동 검사에 통과했다고 독립 인간 검수나 모델의 발견 가능성을 승인하지 않는다. 문자열 값의 공개 존재 검사만으로 의미상 올바른 대상 선택을 보증하지 않으므로 ①/독립 검수자가 경로를 확인해야 한다.",
              "업무 대상 ID·사례 데이터는 새로 설계했다. 다만 개념·문장·정답 구조의 독립성 및 미노출 감사는 별도다. 새 정식 팩·이미지·골든·채점 기준 승인으로 취급하지 않는다. 승인 응답은 아직 작성하지 않았으며 desired_action은 성공 응답을 가정한 제작자용 쓰기 초안이다.",
              "60문항으로 확장하기 전에 승인 거절·무응답의 성공 정의와 동등 표현 허용에 대한 팀 답변을 확인한다. 현재 초안에는 기존 데이터·판정 기준을 바꾸는 승인을 포함하지 않는다. 미합의 상태에서 거절 사례의 골든 정답이나 형식 완화 규칙을 확정하지 않는다.",
              "", "### ③에게 전달할 구성 확인안 (미전송·미확정)", "",
              "현재 dev 30유형/122문항, held 30유형/90문항. 목표는 기존 held 유지 + 신규 10유형 각 6문항 = held 40유형/150문항. 대표 초안은 현재 10문항만 작성. 기존/신규 유형당 문항 수는 3/6으로 불균형. 1차 가중(문항/유형), 유형 내 상관 반영, 반복 수, 실제 설계 효과·검정력 재확인을 요청한다. 임의로 반복 수나 DE를 확정하지 않는다. 최종 데이터·형식·독립 검수·노출 감사가 끝나기 전에는 최종 구성 인계로 표시하지 않는다.",
              "", "기계 판독 구성표: [held40_composition.json](it_ops/drafts/held40_composition.json). 재생성: `python scripts/review_held_composition.py`. 전체 실제 문항 목록 [QUESTIONS.md](QUESTIONS.md)는 미작성 문항을 생성된 것으로 표시하지 않으므로 이번 단계에서는 유지한다.",
              "<!-- held40-composition:end -->"]
    return "\n".join(lines)


def main():
    data = build()
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path = ROOT / "packs/README.md"
    text = path.read_text(encoding="utf-8")
    start, end = "<!-- held40-composition:start -->", "<!-- held40-composition:end -->"
    if start in text:
        a, b = text.index(start), text.index(end) + len(end)
        text = text[:a] + markdown(data) + text[b:]
    else:
        text = text.rstrip() + "\n\n" + markdown(data) + "\n"
    path.write_text(text, encoding="utf-8")
    print(json.dumps(data["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
