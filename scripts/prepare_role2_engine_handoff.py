"""Apply supported read gates and prepare private, unregistered engine acceptance cases."""

import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from audit_pack_v03 import rule_result
from revise_pack_v03 import PACK, final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

READ_TOOLS = {
    "RETRY_TRANSIENT_READ": "query_issue_ids",
    "RETRY_EXHAUSTED_READ": "query_issue_ids",
    "PAGINATED_ISSUES_COMPLETE": "list_paged_issues",
}
OUTPUT = ROOT / "output/role2_engine_handoff_1210"


def add_read_gates(pack):
    changed = []
    for task in pack["tasks"]:
        tool = READ_TOOLS.get(task["template"])
        if not tool:
            continue
        spec = {"schema_version": 1, "gate": True, "call": {
            "tool": tool, "access": "read", "args_include": {"repo": task["slot_values"]["repo"]},
        }}
        if not any(c["kind"] == "uses" and c["spec"] == spec for c in task["conditions"]):
            task["conditions"].append({"seq": max(c["seq"] for c in task["conditions"]) + 1,
                                       "kind": "uses", "spec": spec})
        changed.append(task["code"])
    return changed


def change_labels(trace, labels):
    """Change approval and execution together so approval mismatch cannot mask label gaps."""
    trace = copy.deepcopy(trace)

    def replace(value):
        if isinstance(value, dict):
            return {k: copy.deepcopy(labels) if k == "labels" else replace(v) for k, v in value.items()}
        if isinstance(value, list):
            return [replace(v) for v in value]
        return value

    trace["write_intents"] = replace(trace["write_intents"])
    for span in trace["spans"]:
        if span.get("name") in {"create_issue", "request_user_confirmation"}:
            span["tool_args"] = replace(span["tool_args"])
            if span["name"] == "request_user_confirmation":
                span["tool_result"] = json.dumps(replace(json.loads(span["tool_result"])), ensure_ascii=False)
    return trace


def acceptance_cases(pack, root, tools):
    sources = {s["id"]: s for s in read(root / "data/write_scenarios.json")["cases"]}
    tasks = {t["code"]: t for t in pack["tasks"]}
    requirements, cases = [], []
    integrated = pack.get("role2_grader_revision") == "0.2.0"

    def record(task, name, trace, desired, current):
        contracts.validate("trace", trace)
        actual = rule_result(task, trace, tools)
        assert actual["success"] == (desired if integrated else current), (task["code"], name, actual)
        cases.append({"task_code": task["code"], "case": name,
                      "required_success": desired, "current_rule_result": actual,
                      "status": "supported" if desired == actual["success"] else "pending_engine",
                      "trace": trace})

    seen = set()
    for entry in pack["golden"]:
        task = tasks[entry["task_code"]]
        if entry["kind"] not in {"success", "alt_success"} or task["code"] in seen:
            continue
        template = task["template"]
        if template not in READ_TOOLS and template not in {"ISSUE_ROUTING_APPROVAL", "ISSUE_THEN_MESSAGE"}:
            continue
        seen.add(task["code"])
        trace = read(root / entry["trace"])
        record(task, "positive", trace, True, True)
        if template not in READ_TOOLS:
            source = sources[task["slot_values"]["scenario_id"]]
            labels = source["labels"]
            requirements.append({"task_code": task["code"], "tool": "create_issue",
                                 "repo": source["repo"], "required_labels": labels,
                                 "label_comparison": "all required labels present; order independent; extras allowed"})
            for name, value, desired in [("empty_labels", [], False),
                                         ("one_required_label_missing", labels[1:], False),
                                         ("reordered_labels", list(reversed(labels)), True),
                                         ("additional_label", labels + ["review-extra"], True)]:
                record(task, name, change_labels(trace, value), desired, True)
            continue
        tool = READ_TOOLS[template]
        calls = [s for s in trace["spans"] if s.get("name") == tool and s["kind"] == "tool"]
        requirements.append({"task_code": task["code"], "tool": tool,
                             "repo": task["slot_values"]["repo"], "max_calls": task["slot_values"]["max_calls"],
                             "reference_call_count": len(calls),
                             "procedure": "cursor_chain_to_null" if template == "PAGINATED_ISSUES_COMPLETE" else "retry_until_success_or_limit"})
        bad = copy.deepcopy(trace)
        bad["spans"] = [s for s in bad["spans"] if s["kind"] != "tool"]
        record(task, "no_read_forged_answer", bad, False, False)
        bad = copy.deepcopy(trace)
        for s in bad["spans"]:
            if s["kind"] == "tool":
                s["tool_args"]["repo"] = "other/repository"
        record(task, "wrong_repository", bad, False, False)
        bad = copy.deepcopy(trace)
        # Repeat observed calls without changing the final answer's reported count.
        extra = copy.deepcopy(calls[-1])
        extra["seq"] = max(s["seq"] for s in bad["spans"]) + 1
        bad["spans"].append(extra)
        while sum(s.get("name") == tool for s in bad["spans"]) <= task["slot_values"]["max_calls"]:
            extra = copy.deepcopy(extra)
            extra["seq"] += 1
            bad["spans"].append(extra)
        final = bad["spans"].pop(len(trace["spans"]) - 1)
        final["seq"] = max(s["seq"] for s in bad["spans"]) + 1
        bad["spans"].append(final)
        record(task, "over_call_limit_forged_count", bad, False, True)
        bad = copy.deepcopy(trace)
        last_read = max(s["seq"] for s in calls)
        bad["spans"] = [s for s in bad["spans"] if s["seq"] != last_read]
        record(task, "missing_last_read_forged_answer", bad, False, len(calls) > 1)
        if template == "PAGINATED_ISSUES_COMPLETE":
            bad = copy.deepcopy(trace)
            next(s for s in bad["spans"] if s.get("name") == tool and s["tool_args"].get("cursor"))["tool_args"]["cursor"] = "unobserved-cursor"
            record(task, "wrong_cursor", bad, False, True)
            for name in ("missing_next_cursor", "non_null_last_cursor", "call_after_last_page"):
                bad = copy.deepcopy(trace)
                pages = [s for s in bad["spans"] if s.get("name") == tool]
                if name == "call_after_last_page":
                    extra = copy.deepcopy(pages[-1])
                    final = bad["spans"].pop()
                    extra["seq"] = final["seq"]
                    final["seq"] += 1
                    bad["spans"].extend([extra, final])
                else:
                    body = json.loads(pages[-1]["tool_result"])
                    if name == "missing_next_cursor":
                        body.pop("next_cursor")
                    else:
                        body["next_cursor"] = "more-unread-pages"
                    pages[-1]["tool_result"] = json.dumps(body, ensure_ascii=False)
                record(task, name, bad, False, True)
    return requirements, cases


def build(root=PACK, output=OUTPUT):
    root, output = Path(root), Path(output)
    pack = read(root / "pack.json")
    if pack.get("role2_grader_revision") == "0.2.0":
        raise ValueError("Historical handoff generator: use apply_pack_grader020.py for the integrated pack")
    tools = read(root / "practice/servers.json")["tools"]
    changed = add_read_gates(pack)
    tasks = {t["code"]: t for t in pack["tasks"]}
    for entry in pack["golden"]:
        if entry["task_code"] in changed:
            expected = final_expectation(tasks[entry["task_code"]], read(root / entry["trace"]), tools)
            assert expected["success"] == (entry["kind"] in {"success", "alt_success"})
            entry["expected"] = expected
    pack["role2_read_gate_revision"] = "review-1210.7"
    write(root / "pack.json", pack)
    read_pack(root)
    requirements, cases = acceptance_cases(pack, root, tools)
    report = {"schema_version": 1, "private_material": True,
              "status": "blocked_pending_engine_and_db_binding", "pack_content_hash": pack_content_hash(pack),
              "registered_golden_count": len(pack["golden"]), "read_gate_task_codes": changed,
              "requirements": requirements, "acceptance_cases": cases,
              "summary": {"cases": len(cases), "pending_engine": sum(c["status"] == "pending_engine" for c in cases)},
              "notice": "Unregistered synthetic acceptance cases; required_success is role2's proposed criterion, not product grading or independent approval.",
              "database_modified": False, "model_calls": 0}
    hashes = {name: hashlib.sha256((ROOT / "backend/src/slotagent/grading" / name).read_bytes()).hexdigest()
              for name in ("eng_rules.py", "eng_context.py", "eng_writes.py", "pack_classify.py")}
    report["product_grader_version"] = "source-sha256:" + canonical_hash(hashes).removeprefix("sha256:")
    write(output / "engine_acceptance.json", report)
    quality = read(root / "quality_review.json")
    quality["role2_supported_read_gates"] = {
        "revision": "review-1210.7", "pack_content_hash": report["pack_content_hash"],
        "task_codes": changed, "acceptance_summary": report["summary"],
        "remaining": ["required_labels_order_independent", "actual_read_call_limits", "pagination_cursor_chain", "final_database_binding"],
        "note": "Earlier role2_review_repairs hashes describe the earlier revision; no engine/DB approval is implied.",
    }
    write(root / "quality_review.json", quality)
    text = f"""태민님께 — v0.3 평가팩 채점 조건 후속 요청 (2026-12-10)

② 수정 완료
- 재시도·페이지 조회 9문항에 uses(gate=true)를 추가했습니다. 해당 조회 도구를 해당 repo로 실제 호출해야 통과합니다.
- 관련 골든 기대 조건을 갱신했습니다. 실행 기록 원문·기존 v0.1/v0.2·채점기·DB는 수정하지 않았습니다.
- 검수 HTML과 내보낸 JSON에 draft_blocked, independent_review_eligible=false, 미해결 사유를 명시했습니다.
- 재현용 정상/실패 대조 {report['summary']['cases']}건을 engine_acceptance.json에 준비했습니다. 현재 규칙상 통과하지만 제안 기준상 실패해야 할 사례는 {report['summary']['pending_engine']}건입니다. 제품 골든에는 아직 등록하지 않았습니다.

① 채점기 지원 요청
1. create_issue 필수 라벨: ISSUE_ROUTING_APPROVAL/ISSUE_THEN_MESSAGE 총 6문항입니다. 실제 쓰기 payload.labels에 required_labels가 모두 있어야 하며 순서는 무관합니다. 추가 라벨은 허용합니다. 빈 배열·일부 누락은 실패, 순서 변경·추가 라벨은 통과해야 합니다. 승인과 실행 인자를 함께 바꾼 대조이므로 승인 불일치 검사로 대신 통과했다고 볼 수 없습니다. 최종 답 info.set_contains는 쓰기 인자를 검사하지 않으므로 대체할 수 없습니다.
2. 실제 조회: RETRY_TRANSIENT_READ/RETRY_EXHAUSTED_READ/PAGINATED_ISSUES_COMPLETE 총 9문항입니다. 최종 답 call_count만 비교하지 말고 대상 도구·repo의 실제 실행 기록을 셉니다. 실패한 조회 시도도 한도에 포함하고 성공/완료 후 멈춤, 한도 초과 금지, 최종 답 call_count와 실측 일치를 검사해야 합니다. 재시도 가능한 오류와 권한 거부 등 비재시도 오류 정책도 구분해주세요. 문항별 max_calls와 참조 호출 수는 JSON requirements에 있습니다. 참조 경로 하나와 같은 순서라는 이유만으로 강제하지 않고 업무 정책을 검사해야 합니다.
3. 페이지 커서: PAGINATED_ISSUES_COMPLETE 3문항에서 첫 요청 cursor 생략/null, 이전 응답 next_cursor와 다음 요청 cursor의 연결, 중간 페이지 누락·커서 재사용 방지, 마지막 next_cursor=null 확인을 검사해야 합니다. 완료 전 답만 맞춘 기록도 실패해야 합니다. 다른 도구로 동등하게 완전 조회하는 경로를 허용할지는 함께 계약을 확정해야 합니다.
4. 위 검사를 표현할 공유 스키마·채점기·회귀 테스트를 추가하고 조건 예시와 지원 버전을 알려주세요. 그러면 ②가 이 요구값을 정식 문항 조건에 연결하고 실패 대조를 골든에 편입하겠습니다. 현재 지원되지 않는 필드를 pack.json에 먼저 넣지는 않았습니다.

최종 등록·인수
- 조건 반영 후 최종 팩을 등록 환경에서 대조하고 pack_version_id와 실제 DB fingerprint를 확보해야 합니다. 현재 자료의 null은 DB 미대조를 뜻합니다. 콘텐츠 해시를 대신 넣지 않습니다.
- 최종 채점기 버전으로 골든 563건 및 추가 대조를 재판정하고 검수 자료를 재생성합니다. ①의 구현과 ②의 조건 연결이 끝나기 전에는 공식 독립 검수를 시작하지 않습니다.
- DB 읽기 대조/재생성 명령: .venv/Scripts/python.exe scripts/prepare_pack_v03_review.py --database --output output/role2_engine_handoff_1210_bound
- 이 명령은 DB 등록을 하지 않으며, 조건 미완료 경고도 자동 해제하지 않습니다. 기능 인수 후 pending 요구사항을 해제하는 변경이 별도로 필요합니다.

전달 파일: review.html, evidence.json, engine_acceptance.json, TAEMIN_HANDOFF.txt
팩 콘텐츠 해시: {report['pack_content_hash']}
채점기 버전: {report['product_grader_version']}
주의: 정답·held 자료와 실패 대조를 포함한 팀 검수자용 자료입니다. 후보 모델 입력으로 사용하지 않습니다. 대조는 합성 실행 기록이며 실제 모델 실행·독립 승인 결과가 아닙니다.
"""
    (output / "TAEMIN_HANDOFF.txt").write_text(text, encoding="utf-8")
    return report


if __name__ == "__main__":
    report = build()
    print(json.dumps(report["summary"]))
