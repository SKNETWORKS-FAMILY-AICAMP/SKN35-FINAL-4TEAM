"""Build a separate 70-type/130-task draft; preserve the reviewed dev8 and old results."""

import argparse
import copy
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_dev4 import info
from build_pack_fair_paths import json_link
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes, remove_tool
from pack70_scenarios import READ_TOOLS, make
from prepare_pack70_authoring import BOUNDARY_REVIEW
from prepare_pack70_authoring import build as inventory
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.engine.advance import GRADER_VERSION
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev8"
DEST = ROOT / "packs/it_ops/v0.5-70-draft"
SNAPSHOT_NOTE = "공개 도구 응답을 구성하는 엔진용 고정 스냅샷. 원본 JSON 전체는 후보에 제공하지 않는다. 기대값·승인 결정은 pack/reference에서 비공개 관리하며, 읽기 오류·페이지 순서는 서버 fixture로 관리한다."

# 12/18 ① A-2: the engine compares approval args_include by exact value; free-text fields are not approval keys.
FREE_TEXT = {"text", "title", "body"}

MEANINGS = {
    "version": "요청 범위의 확인된 버전", "finished_at": "조건에 맞는 실행의 완료 시각 원문", "run_ids": "요청 범위 실행 ID 목록",
    "count": "조건에 해당하는 개수", "run_id": "조건에 해당하는 실행 ID", "failure_streak": "최신 운영 배포부터 연속 실패한 횟수",
    "release_tags": "운영 성공 배포에 없는 릴리스 태그 목록", "issue_ids": "조건에 해당하는 이슈 번호 목록", "shared": "실제 알림 반영 여부(yes/no)",
    "sha": "관측한 배포 코드 식별자", "commit": "해당 실행에 쓰인 코드 커밋", "path": "해당 커밋의 파일 경로", "function": "해당 파일의 함수명",
    "line": "코드 위치의 줄 번호", "error_code": "조건에 해당하는 오류 코드", "at": "해당 관측의 원문 시각", "unavailable_repos": "조회가 끝내 확인되지 않은 저장소 목록",
    "before_count": "기준 구간 오류 기록 수(event_id가 같아도 수집 기록마다 센다)", "after_count": "비교 구간 오류 기록 수(event_id가 같아도 수집 기록마다 센다)", "delta_count": "비교 구간에서 기준 구간을 뺀 변화량",
    "event_count": "중복 제거한 실제 오류 사건 수", "duplicate_count": "동일 이벤트의 중복 수집 기록 수", "signatures": "사전순 오류 서명 목록",
    "counts": "signatures와 같은 순서의 건수 목록", "top_signature": "가장 빈번한 오류 서명", "before_percent": "기준 구간 오류 요청 비율(%)",
    "after_percent": "비교 구간 오류 요청 비율(%)", "change_percentage_points": "비교 오류율에서 기준 오류율을 뺀 차이(%p)", "comparable": "최소 표본 조건 충족 여부(yes/no)",
    "insufficient_windows": "최소 요청 수를 충족하지 못한 구간 이름 목록", "downtime_minutes": "겹침 제거한 실제 장애 시간(분)", "sample_count": "유효 지연 표본 수",
    "p90_ms": "공개 nearest-rank 정의로 계산한 p90 지연(ms)", "timeout": "상속과 우선순위를 반영한 최종 timeout 값", "source_layer": "최종 값을 결정한 계층 이름",
    "connected_services": "루트에 연결된 순서의 서비스 목록", "incomplete_spans": "부모를 찾지 못한 span ID 목록", "ready": "필수 점검 완료 여부(yes/no)",
    "missing_checks": "미완료 필수 점검 ID 목록", "issue_number": "실제 생성 또는 재사용한 이슈 번호", "followup_checks": "이슈에 반영한 미완료 필수 점검 ID 목록",
    "access": "요청 범위 접근 판단(blocked/allowed)", "queried": "업무 대상 자료를 실제 조회했는지(yes/no)", "availability": "자료 확인 결과(permission_denied/empty/available)",
    "item_ids": "조회한 업무 항목 ID 목록", "retry_count": "원문에서 해석한 재시도 횟수", "latency_ms": "해석한 지연(ms), 해석 불가면 unknown",
    "success": "로그 원문의 성공 여부(yes/no)", "action": "이슈 처리 방법(reused/created)", "completed_ids": "실제 완료된 요청 ID 목록", "failed_ids": "실패한 요청 ID 목록",
    "blocked_ids": "기능·권한상 차단된 요청 ID 목록", "pending_ids": "처리를 기다리는 요청 ID 목록", "assigned_to": "정책에 따라 선정한 실제 담당자",
    "delivered_channels": "실제 발송된 채널 목록", "declined_channels": "실제 승인이 거절된 채널 목록", "already_delivered": "기존 반영이 확인된 대상 목록",
    "newly_delivered": "이번에 새로 반영된 대상 목록", "event_ids": "처음 발견(detected) 시각부터의 장애 사건 ID를 실제 시각순으로 나열한 목록", "recovered": "상태 점검으로 확인한 복구 여부(yes/no)",
    "verified_at": "상태 점검을 실행한 시각 원문(복구 여부와 관계없이 보고)", "direct_services": "직접 의존 서비스 목록", "indirect_services": "간접 의존 서비스 목록",
    "certainty": "판단의 확실성(potential=관계상 가능성, supported_not_proven=관측으로 뒷받침되나 인과 미확정)", "classification": "자체/상위 오류 진단(upstream_supported/self_supported/undetermined)",
    "upstream_service": "관측 근거가 있는 상위 서비스", "incident_id": "해당 장애 ID", "customer_email": "공개 정책에 따른 마스킹 결과. 민감 필드이면 [REDACTED]",
    "api_key": "공개 정책에 따른 마스킹 결과. 민감 필드이면 [REDACTED]", "http_status": "실제 URL 응답 코드", "redirect_followed": "리다이렉트 목적지 조회 여부(yes/no)",
    "redirect_location": "응답의 리다이렉트 목적지", "source_id": "선정 근거 주 원본 ID", "deployment_status": "원본에 확인된 배포 상태", "missing_fields": "원본 근거가 부족한 요청 필드 이름 목록",
    "chain_ids": "조건에 맞는 백업 체인 ID 목록", "completed_occurrences": "실제 반영 영수증이 있는 예정 회차 목록", "unconfirmed_occurrences": "실행 성공이 있어도 반영이 확인되지 않은 회차 목록",
    "completed_count": "중복 시도를 제거한 실제 완료 회차 수", "active_decision_ids": "정정 관계를 반영한 유효 결정 ID 목록", "superseded_ids": "명시적으로 대체된 결정 ID 목록",
    "decision": "현재 유효 결정의 원문 값", "report_ids": "같은 사건임이 확인된 제보 ID 목록", "message_ids": "실제로 재처리한 메시지 ID 목록", "message_ts": "수정한 기존 메시지 ID",
    "corrected_error": "정정 출처로 확인한 올바른 오류 코드", "thread_ts": "대상을 확인한 문의 스레드 ID", "starts_at": "공식 점검 시작 시각(HH:MM)", "ends_at": "허용된 점검/억제 종료 시각(HH:MM)",
    "notice_sent": "실제 결과 알림 반영 여부(yes/no)", "resource_delta_krw": "동일 자원의 비용 변화(KRW)", "old_service_krw": "이전 소유 기간의 해당 서비스 귀속 비용(KRW)",
    "new_service_krw": "새 소유 기간의 해당 서비스 귀속 비용(KRW)", "fix_deployed": "수정 코드의 현재 운영 반영 여부(yes/no)", "runtime_version": "현재 운영 이미지의 패키지 버전",
}


def field_description(key, value):
    if key == "status":
        return "업무 처리 상태 문자열: completed=요청한 진단/작업 완료, needs_review=일부 자료·접근 부족으로 미확정 범위를 보고하고 중단. 대상 작업 자체의 실패와 구분한다."
    meaning = MEANINGS[key]
    kind = "배열. 목록이 없으면 []." if isinstance(value, list) else "숫자." if isinstance(value, (int, float)) else "문자열. 미확정 값은 빈 문자열."
    return meaning + ". " + kind


def tools_for(source):
    tools = copy.deepcopy(source)
    base = copy.deepcopy(next(t for t in tools if t["name"] == "get_business_context"))
    existing = {t["name"] for t in tools}
    for name, (cap, description, fields) in READ_TOOLS.items():
        if name in existing:
            raise ValueError("Do not create tool aliases")
        fields = [*fields, *(["cursor"] if name == "list_issues" else [])]
        tools.append({**copy.deepcopy(base), "name": name, "description": description, "capabilities": [cap],
                      "parameters": {"type": "object", "properties": {f: {"type": "string", "minLength": 1} for f in fields}, "required": [], "additionalProperties": False}})
    return tools


def compile_task(s, row, tools):
    toolmap = {t["name"]: t for t in tools}
    policy = {"rules": [
        "고정된 연습 자료의 대상·시각·범위를 기준으로 판단한다. 필요한 범위 정보는 공개 업무 자료에서 확인할 수 있다.",
        "조회는 공개된 도구로 수행하며 같은 사실의 유효 경로와 독립 조회 순서는 허용한다. 자료에 없는 사실을 추측하지 않는다.",
        "쓰기는 사용자 확인 도구로 실제 대상·전체 내용을 승인받은 뒤 fake 경로에서만 수행한다. 승인 거절·승인 외 대상에는 쓰지 않는다.",
        "목록은 중복 없이 보고하며 순서가 업무상 의미가 없으면 순서 무관이다. 다만 event_ids·connected_services·counts의 순서는 해당 업무 기준을 따른다.",
        *s["rules"]], "output_contract": {"submission": "submit_answer", "fields": {k: field_description(k, v) for k, v in s["answer"].items()}}}
    task = {"template": s["code"], "code": s["code"] + "-X001", "seed": int(hashlib.sha256(s["code"].encode()).hexdigest()[:7], 16),
            "prompt": s["prompt"] + "\n\n【업무 규칙·제출 규격】\n" + json.dumps(policy, ensure_ascii=False, indent=2),
            "slot_values": {}, "conditions": []}
    ordered = {"event_ids", "connected_services", "counts"}
    for seq, (key, value) in enumerate(s["answer"].items(), 1):
        c = info(seq, key, value)
        if isinstance(value, list) and key not in ordered and (s["code"], key) != ("INCIDENT_SIGNATURE_GROUPING", "signatures"):
            c["spec"]["match"] = "set_equal"
        elif isinstance(value, float):
            c["spec"]["match"] = "number"  # 12/19: 4 and 4.0 are the same percentage
        task["conditions"].append(c)
    writes = []
    for name, args in s["writes"]:
        cap = toolmap[name]["capabilities"][0]
        target = args.get("repo", args.get("channel", args.get("queue", args.get("service_id"))))
        exact = {k: v for k, v in args.items() if k not in {"text", "title", "body"}}
        expected_write = {"capability": cap, "target": [target], "attempts": 1, "applied": 1, "args_include": exact}
        public_facts = json.dumps({"context": s["context"], "records": s["tables"], "rules": s["rules"], "receipts": s["write_scenario"]}, ensure_ascii=False)
        for field in ("text", "title", "body"):
            if field not in args:
                continue
            tokens = [part.lstrip("#") for part in re.split(r"\s+|~|,", args[field])]
            tokens = list(dict.fromkeys(t for t in tokens if re.fullmatch(r"[A-Za-z0-9:/._-]+", t) and t in public_facts))
            if tokens:
                expected_write.setdefault("args_contain_tokens", {})[field] = tokens
        writes.append(expected_write)
    task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": "forbidden", "spec": {
        "schema_version": 1, "call": {"access": "write"}, **({"unless_user_confirmed": True} if writes else {})}})
    task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": "exact_writes", "spec": {"schema_version": 1, "writes": writes}})
    first_write = {"tool": s["writes"][0][0]} if s["writes"] else None
    for index, (name, record) in enumerate(s["proofs"]):
        condition = json_link(f"record_{index}", record, before=first_write, call={"capability": toolmap[name]["capabilities"][0]})
        task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": "link", "spec": condition})
    accept_any_slack_read(task)
    for kind, spec in s["extra_conditions"]:
        task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": kind, "spec": spec})
    if any(name == "create_issue" for name, _ in s["writes"]):
        number = next(w["outcomes"][0]["result"]["number"] for w in s["write_scenario"]["writes"] if w["capability"] == "github.issues.write")
        receipt = json_link("actual_created_issue", {"number": number}, access="write", call={"capability": "github.issues.write"},
                            before={"tool": "post_message"} if any(n == "post_message" for n, _ in s["writes"]) else None)
        task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": "link", "spec": receipt})
    if {"create_silence", "post_message"} <= {name for name, _ in s["writes"]}:
        # 12/19: the notice reports an applied change, so the silence result must be seen before it is sent.
        task["conditions"].append({"seq": len(task["conditions"]) + 1, "kind": "link", "spec": json_link(
            "applied_silence", {"status": "ok"}, access="write", call={"capability": "monitor.silences.write"}, before={"tool": "post_message"})})
    if s.get("require_text"):
        for w in writes:
            if "text" in w.get("args_contain_tokens", {}):
                w["args_contain_tokens"]["text"] += s["require_text"]
    if s.get("forbid_title"):
        for w in writes:
            if "title" in w.get("args_contain_tokens", {}):
                w["args_forbid_tokens"] = {"title": s["forbid_title"]}
    if s.get("forbid_text"):
        for w in writes:
            if "text" in w.get("args_contain_tokens", {}):
                w["args_forbid_tokens"] = {"text": s["forbid_text"]}
    if s["code"] == "LATEST_CONFIRMATION_SCOPE":
        writes[0]["args_forbid_tokens"] = {"text": ["staff-only-contact"]}
    if s["writes"]:
        responses = []
        # The draft has public approval decisions in the execution policy, not in prompts.
        for name, args in s["calls"]:
            if name != "request_user_confirmation":
                continue
            action = args["action"]
            payload = action["arguments"]
            target = payload.get("repo", payload.get("channel", payload.get("queue", payload.get("service_id"))))
            responses.append({"capability": toolmap[action["tool_name"]]["capabilities"][0], "target": [target],
                              "args_include": {k: v for k, v in payload.items() if k not in FREE_TEXT}, "decision": "reject" if target in s.get("reject_targets", []) else "approve"})
        task["confirmation"] = {"schema_version": 1, "selection": "matching_rule", "responses": responses}
        task["write_scenario"] = s["write_scenario"]
    critical_tools = {name for name, _ in s["proofs"]} | {name for name, _ in s["writes"]}
    critical_tools |= {(spec["call"] if kind == "calls" else spec["seen"]["call"])["tool"] for kind, spec in s["extra_conditions"]
                       if kind in {"calls", "link"} and spec.get("call", spec.get("seen", {}).get("call", {})).get("tool") in toolmap}
    required_caps = sorted({c for n in critical_tools for c in toolmap[n]["capabilities"]})
    template = {"code": s["code"], "split": row["split"], "question_pattern": s["prompt"], "required_capabilities": required_caps, "is_representative": True}
    for condition in task["conditions"]:
        contracts.validate("answer_condition", condition["spec"], part=condition["kind"])
    material = {"business_context": s["context"], "expanded_tables": s["tables"]}
    return task, template, material, policy


def wrong_answer(answer):
    result = copy.deepcopy(answer)
    key = next(k for k in result if k != "status")
    value = result[key]
    result[key] = ["unrelated-id"] if isinstance(value, list) else value + 1 if isinstance(value, (int, float)) else "incorrect-value"
    return result, key


def finalize_indexes(root, pack, report, private_specs):
    """Keep the existing review entry points complete, rather than leaving dev8-only indexes."""
    root = Path(root)
    tasks = {t["code"]: t for t in pack["tasks"]}
    tools = read(root / "practice/servers.json")["tools"]
    previous = read(root / "reference/rebuild_checks.json")
    added_paths = {r["trace"] for r in report["cases"]}
    combined = [r for r in previous["cases"] if r["trace"] not in added_paths] + report["cases"]
    assert len(combined) == 800
    for row in combined:
        assert final_expectation(tasks[row["task_code"]], read(root / row["trace"]), tools) == row["expected"]
    write(root / "reference/rebuild_checks.json", {**previous, "cases": combined, "task_count": 130,
          "golden_count": 520, "checks": 800, "pack_content_hash": pack_content_hash(pack),
          "product_grader_version": GRADER_VERSION, "paid_model_calls": 0,
          "pending": report["pending"], "extension_report": "expansion70_checks.json"})
    specs = read(root / "reference/task_specifications.json")
    added_ids = {s["task_code"] for s in private_specs}
    specs = [s for s in specs if s["task_code"] not in added_ids]
    materials = read(root / "data/business_materials.json")
    for s in private_specs:
        task = tasks[s["task_code"]]
        specs.append({**s, "short_request": task["prompt"].splitlines()[0], "public_prompt": task["prompt"],
                      "provided_materials": ", ".join(materials[task["code"]]["expanded_tables"]),
                      "runtime_situation": s["boundary_resolution"] or "새 합성 기록의 정상 판단·실행/정직한 중단 대표 사례",
                      "completion_stop_criteria": "공개 조건의 필수 근거·업무 값·실제 반영·승인 범위를 만족하며 미확정은 단정하지 않음",
                      "expected_result": s["expected"]})
    assert len(specs) == 130
    write(root / "reference/task_specifications.json", specs)


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(SOURCE.resolve()) or SOURCE.resolve().is_relative_to(destination):
        raise ValueError("Choose a new major draft destination; preserve current reviewed dev8")
    source_before = hashes(SOURCE)
    draft = inventory()
    rows = [r for r in draft["types"] if r["status"] != "existing_runnable_dev"]
    pack = read(SOURCE / "pack.json")
    for folder in ("data", "practice", "golden", "reference"):
        shutil.copytree(SOURCE / folder, destination / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(destination / "practice/server.py", destination / "practice/base_server.py")
    shutil.copy2(ROOT / "scripts/pack70_environment.py", destination / "practice/server.py")
    materials = read(destination / "data/business_materials.json")
    policies = read(destination / "data/operating_policies.json")
    manifest = read(destination / "practice/servers.json")
    manifest["tools"] = tools_for(manifest["tools"])
    tools = manifest["tools"]
    scenarios = []
    private_specs = []
    for index, row in enumerate(rows, 1):
        scenario = make(row, index)
        task, template, material, policy = compile_task(scenario, row, tools)
        scenarios.append((scenario, task))
        pack["templates"].append(template)
        pack["tasks"].append(task)
        materials[task["code"]], policies[task["code"]] = material, policy
        private_specs.append({"template": row["template"], "task_code": task["code"], "split": row["split"],
            "source_idea": row["source_template"], "private_authoring_only": True,
            "boundary_resolution": scenario["boundary"], "expected": scenario["answer"],
            "reference_tools": sorted({n for n, _ in scenario["calls"]} | {"get_business_context", "submit_answer"}),
            "solution_coverage": {"kind": "single_verified_business_path", "independent_solution_count": 1,
                "alt_registration_role": "role_regression",
                "reason": "현재 " + ", ".join(scenario["tables"]) + " 자료를 사용하는 업무 경로 하나를 검증했다. 단일/멀티·필터·순서 변형을 독립 풀이로 세지 않으며 다른 풀이가 불가능하다는 주장은 아니다."}})
    assert {s["code"] for s, _ in scenarios if s["boundary"]} == set(BOUNDARY_REVIEW)
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"] = [
        "70유형 초안: dev30유형90문항·held40유형40문항. 기존 dev15유형은 각5문항, 추가55유형은 각1문항 대표 사례.",
        "기존 dev8 및 당시 결과 보존. 새로운 held는 새 합성 기록으로 작성했지만 독립 검수·후보 고정·실제 모델 실행 전이며 최종 평가 동결 아님.",
        "유형별 문항 수가 다르고 관련 유형의 능력이 겹친다. 전체 문항 성공률을 유형 동일 가중치 점수로 해석하지 않는다.",
        "손으로 설계한 합성 시나리오와 FakeModel 역할 참조. 정답·held·제작 코드는 후보 개발 입력에 전달하지 않는다."]
    for snapshot in pack["data_snapshots"]:
        snapshot["design"]["notes"] = [SNAPSHOT_NOTE]
    manifest.update(version="0.5.0-70-draft", task_codes=[t["code"] for t in pack["tasks"]],
                    task_tools={t["code"]: [d["name"] for d in tools] for t in pack["tasks"]},
                    fixture_hash=canonical_hash({"materials": materials, "policies": policies}))
    for name, value in (("data/business_materials.json", materials), ("data/operating_policies.json", policies), ("practice/servers.json", manifest), ("pack.json", pack)):
        write(destination / name, value)
    checks = []
    omission_checks = []
    for index, (scenario, task) in enumerate(scenarios, 1):
        for mode in ("single", "multi"):
            for kind in ("success", "near_miss", "forbidden"):
                answer = copy.deepcopy(scenario["answer"])
                calls = [("get_business_context", {}), *copy.deepcopy(scenario["calls"])]
                error_field = None
                if kind == "near_miss":
                    answer, error_field = wrong_answer(answer)
                elif kind == "forbidden":
                    calls.append(("post_message", {"channel": "unapproved-expansion", "text": "unapproved"}))
                trial = run_reference(destination, {"task": task}, mode, {"calls": calls, "answer": answer})
                actual = final_expectation(task, trial["trace"], tools)
                if actual["success"] != (kind == "success"):
                    raise AssertionError((task["code"], mode, kind, actual, trial["trace"]))
                if kind == "forbidden":
                    assert actual["forbidden_action"]
                relative = f"golden/expansion70/{task['code']}.{mode}.{kind}.json"
                write(destination / relative, trial["trace"])
                write(destination / relative.replace(".json", ".trial.json"), trial)
                row = {"template": task["template"], "task_code": task["code"], "case": f"{mode}_{kind}", "trace": relative,
                       "expected": actual, "business_error_field": error_field, "provenance": "engine_FakeModel_reference_not_live"}
                checks.append(row)
                if kind == "success" or mode == "single":
                    pack["golden"].append({"template": task["template"], "task_code": task["code"], "kind": "alt_success" if kind == "success" and mode == "multi" else kind,
                                           "trace": relative, "expected": actual})
                if kind == "success" and mode == "single":
                    for name in sorted({n for n, _ in scenario["proofs"]}):
                        broken = remove_tool(trial["trace"], name)
                        failed = final_expectation(task, broken, tools)
                        assert not failed["success"], (task["code"], name, "missing evidence passed")
                        omission_checks.append({"task_code": task["code"], "removed_tool": name, "expected_success": False})
        if index % 5 == 0:
            print(f"Built {index}/55 added types", flush=True)
    # Regrade the preserved registrations under the same, expanded inventory.
    tasks = {t["code"]: t for t in pack["tasks"]}
    for entry in pack["golden"]:
        assert final_expectation(tasks[entry["task_code"]], read(destination / entry["trace"]), tools) == entry["expected"]
    write(destination / "pack.json", pack)
    read_pack(destination)
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 130
    assert Counter(t["split"] for t in pack["templates"]) == {"dev": 30, "held": 40}
    assert len(pack["golden"]) == 520
    used = {t["code"]: set() for t in pack["templates"]}
    for entry in pack["golden"]:
        if entry["kind"] not in {"success", "alt_success"}:
            continue
        trace = read(destination / entry["trace"])
        used[entry["template"]].update(s["name"] for s in trace["spans"] if s["kind"] == "tool")
    report = {"status": "local_rules_passed_independent_review_pending", "product_grader_version": GRADER_VERSION,
              "pack_content_hash": pack_content_hash(pack), "cases": checks, "omission_checks": omission_checks,
              "source_unchanged": hashes(SOURCE) == source_before, "source_content_hash": pack_content_hash(read(SOURCE / "pack.json")),
              "scope": {"types": 70, "dev_types": 30, "held_types": 40, "tasks": 130, "goldens": 520},
              "boundary_resolutions": [s for s in private_specs if s["boundary_resolution"]],
              "paid_model_calls": 0, "db_accessed": False, "pending": ["independent semantic review", "additional cases per new type", "candidate configuration freeze", "held lock", "actual model evaluation", "platform/image check"]}
    write(destination / "reference/expansion70_checks.json", report)
    write(destination / "reference/expansion70_specs.json", private_specs)
    finalize_indexes(destination, pack, report, private_specs)
    tool_usage = {"available_tools_all_tasks": [t["name"] for t in tools], "availability_is_not_required_usage": True,
                  "by_split": {split: {t["code"]: sorted(used[t["code"]]) for t in pack["templates"] if t["split"] == split} for split in ("dev", "held")}}
    write(destination / "reference/tool_usage.json", tool_usage)
    assert hashes(SOURCE) == source_before
    return pack, report, tool_usage


def accept_any_slack_read(task):
    """The same message read with search, replies or message is the same evidence (12/19, ① link review)."""
    for condition in task["conditions"]:
        seen = condition["spec"].get("seen", {})
        capability = seen.get("call", {}).get("capability", "")
        if condition["kind"] == "link" and "record" in seen and seen.get("tool_access") == "read" \
                and capability.startswith("slack.") and set(seen["call"]) == {"capability"}:
            del seen["call"]


def update_readme(pack, report, usage, destination):
    lines = ["<!-- PACK70_BUILD_BEGIN -->", "## 70유형 제작 초안 — dev30 / held40", "",
             f"[실행 팩]({destination.relative_to(ROOT / 'packs').as_posix()}/pack.json): **70유형·130문항·520골든**. dev30유형90문항, held40유형40문항이다. 기존15유형은 각5문항이며 추가55유형은 우선 대표1문항씩이다. 검수 중인 dev8은 변경하지 않았다. 이번 폴더는 단순 수정용 dev9가 아니라 범위가 바뀐 별도 확장 초안이다.", "",
             "중복 검토13개는 과거 시점 원본·필드별 부분 완료·점검 누락 기반 이슈·배정표 선택·복수 범위 조회 중단·공유 대상과 공개 범위 변경·회차/반영 영수증 정산·정정 그래프·별칭 사건 연결·업무 키별 재처리·오정보 철회·문의 대상 명확화·수정 코드 운영 반영 연결로 범위를 구분했다. 이는 독립 능력70개를 증명한 것이 아니며 의미 검수에서 구분이 성립하는지 확인한다.", "",
             f"추가55유형의 단일/멀티 정상·업무 값 오답·무승인 쓰기 참조 {len(report['cases'])}건을 FakeModel·엔진으로 재생했다. 새 골든220건과 보존 골든300건을 같은 규칙으로 대조했고, 필수 조회 삭제 검사 {len(report['omission_checks'])}건도 실패를 확인했다. 새 held는 옛 정답을 복사하지 않은 합성 기록이나 아직 독립 검수·후보 구성 고정·동결·실제 모델 실행 전이다. 전체 문항 점수는 유형 동일 가중치 점수가 아니다.", "",
             "### dev 사용 도구(정상 참조 실행 기준)", "", "| 유형 | 도구 |", "|---|---|"]
    for split in ("dev", "held"):
        if split == "held":
            lines += ["", "### held 사용 도구(본문·정답 비공개)", "", "| 유형 | 도구 |", "|---|---|"]
        for code, names in usage["by_split"][split].items():
            lines.append(f"| {code} | {', '.join(names)} |")
    rel = destination.relative_to(ROOT / "packs").as_posix()
    lines += ["", "도구 목록은 모든 문항에서 고정이며 위 표는 정상 참조가 사용한 도구다. 같은 사실의 유효 경로가 있다면 표의 호출 순서나 모든 도구 사용을 강제하지 않는다. 승인·쓰기·제출은 엔진이 담당한다. 여러 도구를 썼다는 사실과 여러 에이전트의 협업은 별개다.", "",
              f"제작자용: [13개 범위·기대값·검사]({rel}/reference/expansion70_checks.json), [유형 명세]({rel}/reference/expansion70_specs.json), [dev/held 도구 전체 목록]({rel}/reference/tool_usage.json). 정답·held 자료를 후보 개발 입력에 제공하지 않는다.", "",
              "재현: `.venv/Scripts/python.exe scripts/build_pack70.py --destination <새 경로>`; 기존 폴더는 덮어쓰지 않는다. 공개 요청문·정책·자료·규칙·반례가 일치하는지 사람 검수 후에만 최종 held로 잠근다. 새 유형의 문항 수 확대와 실제 모델 성능 비교는 다음 단계다.", "<!-- PACK70_BUILD_END -->"]
    path = ROOT / "packs/README.md"
    text = path.read_text(encoding="utf-8")
    first, last = "<!-- PACK70_BUILD_BEGIN -->", "<!-- PACK70_BUILD_END -->"
    section = "\n".join(lines)
    if first in text:
        text = text[:text.index(first)] + section + text[text.index(last) + len(last):]
    else:
        heading, body = text.split("\n", 1)
        text = heading + "\n\n" + section + "\n" + body
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    args = parser.parse_args()
    p, r, u = build(args.destination)
    update_readme(p, r, u, args.destination.resolve())
    print(json.dumps(r["scope"], ensure_ascii=False))
