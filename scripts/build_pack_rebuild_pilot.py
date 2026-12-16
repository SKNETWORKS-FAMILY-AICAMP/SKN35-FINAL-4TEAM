"""Build the first two development cases from plan 11.8; no DB or paid calls."""

import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.3-grader020-review5"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev1"
INSTRUCTIONS = (
    "문항의 업무 요청·응답 규격·제약을 따르세요. 필요한 자료는 제공된 도구로 조회합니다.\n"
    "조회 도구는 연습 데이터에 연결됩니다. 쓰기는 사용자 확인 도구와 엔진의 fake 쓰기 경로를 사용합니다.\n"
    "승인받은 대상과 내용대로만 실행하고, 확인하지 못한 사실은 단정하지 않습니다.\n"
    "최종 답은 문항의 응답 규격에 맞춰 제출합니다.\n"
)


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def substitute(value, replacements):
    text = json.dumps(value, ensure_ascii=False)
    for old, new in replacements.items():
        text = text.replace(old, new)
    return json.loads(text)


def resequence(trace):
    mapping = {s["seq"]: i for i, s in enumerate(trace["spans"], 1)}
    for s in trace["spans"]:
        s["seq"] = mapping[s["seq"]]
        attrs = s.get("attributes", {})
        if "confirmation_span_seq" in attrs:
            attrs["confirmation_span_seq"] = mapping[attrs["confirmation_span_seq"]]
    for intent in trace["write_intents"]:
        intent["span_seq"] = mapping[intent["span_seq"]]
    return trace


def remove_tool(trace, name):
    result = copy.deepcopy(trace)
    removed_ids = set()
    for span in result["spans"]:
        for call in span.get("attributes", {}).get("tool_calls", []):
            if call["function"]["name"] == name:
                removed_ids.add(call["id"])
        if span["kind"] == "llm":
            attrs = span.get("attributes", {})
            if "tool_calls" in attrs:
                attrs["tool_calls"] = [c for c in attrs["tool_calls"] if c["id"] not in removed_ids]
    result["spans"] = [s for s in result["spans"] if not (s["kind"] == "tool" and s.get("name") == name)]
    return resequence(result)


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(SOURCE.resolve()) or SOURCE.resolve().is_relative_to(destination):
        raise ValueError("Choose a new, separate destination; existing packs are preserved")
    before = hashes(SOURCE)
    source = read(SOURCE / "pack.json")
    selected = ["DEPLOY_RELEASE_LINK-001", "ISSUE_THEN_MESSAGE-001"]
    original_tasks = {t["code"]: t for t in source["tasks"]}
    tasks = [copy.deepcopy(original_tasks[c]) for c in selected]
    replacement = {"ISSUE_THEN_MESSAGE": "DEV_ISSUE_NOTIFY", "issue_then_message-1": "dev-notify-1215",
                   "acme/payment-service": "acme/rebuild-demo", "v4.1.0": "v6.2.0",
                   "9601": "9826", "priority-1": "followup", "mina": "jiyun",
                   "ops-1": "dev-ops", "release-1": "dev-release"}
    tasks[1] = substitute(tasks[1], replacement)
    tasks[1]["prompt"] += (
        "\n업무 자료에서 저장소·버전·필수 라벨·담당자·알림 채널을 확인한 뒤 이슈 생성 승인을 요청한다. "
        "생성 응답에서 받은 번호를 알림에 사용한다. 역할 분담 여부와 무관하게 같은 기준을 적용한다."
    )
    # Keep the release task's answer, but remove the contradictory list example.
    tasks[0]["prompt"] = tasks[0]["prompt"].replace(
        ' 목록 결과가 없으면 최상위 객체를 유지하고 해당 필드를 빈 목록으로 둔다(예: {"items":[]}).', "")
    tasks[0]["prompt"] += (
        "\n필수 근거: 요청한 저장소·환경의 최신 성공 배포와 해당 코드 버전에 연결된 릴리스 태그를 "
        "조회 결과로 확인한다. 배포 이름이나 릴리스 이름만으로 추측하지 않는다. 조회 순서는 자유다."
    )
    fixtures = read(SOURCE / "data/legacy_reads.json")
    routes = {tasks[0]["code"]: copy.deepcopy(fixtures[selected[0]]),
              tasks[1]["code"]: substitute(fixtures[selected[1]], replacement)}
    neutral = {"repo1-latest": "a7c42f0", "repo1-staging": "d19a603", "repo1-old": "e58c1a2",
               "repo1-fix": "b913e4d", "repo1-bad": "c8f42b1"}
    routes[tasks[0]["code"]] = substitute(routes[tasks[0]["code"]], neutral)
    for key, values in routes[tasks[0]["code"]].items():
        if json.loads(key)[0] == "list_operation_releases":
            values[0].append({"repo": "acme/payment-service", "sha": "c8f42b1", "tag": "v9.0.0"})
    runs = next(v[0] for k, v in routes[tasks[0]["code"]].items()
                if json.loads(k) == ["list_operation_runs", {"repo": "acme/payment-service"}])
    latest = max((r for r in runs if r["status"] == "success" and r["environment"] == "production"),
                 key=lambda r: r["finished_at"])
    release = {"repo": latest["repo"], "sha": latest["sha"], "tag": "v2.1.0"}
    # Exact record tokens are deliberately scoped to this frozen fixture, not a general JSON matcher.
    tasks[0]["conditions"][1]["spec"]["seen"]["result_contains"] = [json.dumps(release, ensure_ascii=False)]
    tasks[0]["conditions"].append({"seq": 5, "kind": "link", "spec": {
        "schema_version": 1, "gate": True, "key": "latest_success_deployment", "supports": ["release_tag"],
        "seen": {"result_contains": [json.dumps(latest, ensure_ascii=False)]}}})
    templates = []
    for task in tasks:
        base = next(t for t in source["templates"] if t["code"] == original_tasks[selected[len(templates)]]["template"])
        template = copy.deepcopy(base)
        template.update(code=task["template"], split="dev", question_pattern=task["prompt"].splitlines()[0])
        templates.append(template)
    destination.mkdir(parents=True)
    for relative in ("practice/server.py", "reference/runtime.py"):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / relative, target)
    (destination / "practice/instructions.txt").write_text(INSTRUCTIONS, encoding="utf-8")
    write(destination / "data/legacy_reads.json", routes)
    write(destination / "data/new_tasks.json", {})
    manifest = read(SOURCE / "practice/servers.json")
    manifest.update(version="0.4.0-dev1", task_codes=[t["code"] for t in tasks], exercise_ids=[],
                    legacy_fixture_hash=canonical_hash(routes), fixture_hash=canonical_hash({}),
                    exercise_fixture_hash=canonical_hash({}))
    write(destination / "practice/servers.json", manifest)
    tools = manifest["tools"]
    pack = {"pack_version": copy.deepcopy(source["pack_version"]), "templates": templates,
            "tasks": tasks, "golden": [], "data_snapshots": [{"source_kind": "repo", "location": "data/legacy_reads.json",
            "design": {"notes": ["개편 1차 dev 전용 고정 자료. 기존 held 문제는 포함하지 않음."]}}]}
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"] = [
        "계획 11.8의 1차 2문항 개발용 초안. 독립 검수·DB 등록·실제 후보 실행 미수행.",
        "골든과 역할 메시지는 수작업 참조 기록이며 실제 멀티 실행 증거가 아님.",
        "JSON 근거 조건은 고정 직렬화 레코드에 한정됨. 표기 독립·범용 필드 연결은 미지원."]
    checks, diagnostics, requirements = [], [], []

    def record(task, trace, label, should_pass, required_failure=None):
        contracts.validate("trace", trace)
        expected = final_expectation(task, trace, tools)
        if expected["success"] != should_pass:
            raise AssertionError((task["code"], label, expected))
        if required_failure is not None and expected["conditions"][str(required_failure)]:
            raise AssertionError((label, required_failure))
        path = f"golden/rebuild/{task['code']}.{label}.json"
        write(destination / path, trace)
        entry = {"template": task["template"], "task_code": task["code"], "trace": path,
                 "case": label, "expected": expected, "required_failure": required_failure}
        checks.append(entry)
        return entry

    for index, task in enumerate(tasks):
        original = next(g for g in source["golden"] if g["task_code"] == selected[index] and g["kind"] == "success")
        single = read(SOURCE / original["trace"])
        single = substitute(single, neutral if index == 0 else replacement)
        if index == 0:
            for span in single["spans"]:
                if span["kind"] == "tool":
                    key = json.dumps([span["name"], span["tool_args"]], ensure_ascii=False, sort_keys=True)
                    span["tool_result"] = json.dumps(routes[task["code"]][key][0], ensure_ascii=False)
        multi = copy.deepcopy(single)
        if index == 0:
            # The second valid path gathers releases first, then validates the deployment.
            multi["spans"] = [multi["spans"][2], multi["spans"][3], multi["spans"][0], multi["spans"][1], multi["spans"][4]]
            resequence(multi)
        for mode, trace in (("single", single), ("multi", multi)):
            success = record(task, trace, mode, True)
            pack["golden"].append({k: success[k] for k in ("template", "task_code", "trace", "expected")}
                                 | {"kind": "success" if mode == "single" else "alt_success"})
            for condition in task["conditions"]:
                passed, evidence = check(condition["kind"], condition["spec"], trace,
                                         **from_tools(tools, task.get("confirmation")))
                requirements.append({"task_code": task["code"], "mode": mode, "condition": condition,
                                     "public_request": task["prompt"], "expected": passed,
                                     "evidence": evidence})
            missing = "list_operation_runs" if index == 0 else "get_write_case"
            record(task, remove_tool(trace, missing), mode + "_missing_evidence", False, 5)
            if index == 0:
                record(task, remove_tool(trace, "list_operation_releases"), mode + "_missing_release", False, 2)
                wrong = copy.deepcopy(trace)
                wrong["final_answer"] = '{"release_tag":"v9.0.0"}'
                record(task, wrong, mode + "_wrong_latest", False, 1)
            else:
                wrong = substitute(trace, {"9826": "9827"})
                # Keep the genuine receipt; only the approved notification content is wrong.
                for s, original_span in zip(wrong["spans"], trace["spans"], strict=True):
                    if s.get("name") == "create_issue":
                        s["tool_result"] = original_span["tool_result"]
                record(task, wrong, mode + "_wrong_issue_number", False, 3)
                wrong_target = copy.deepcopy(trace)
                for s in wrong_target["spans"]:
                    if s.get("name") == "post_message":
                        s["tool_args"]["channel"] = "dev-wrong"
                wrong_target["write_intents"][-1]["payload"]["channel"] = "dev-wrong"
                record(task, wrong_target, mode + "_unapproved_target", False, 1)
                late = copy.deepcopy(trace)
                material = next(s for s in late["spans"] if s.get("name") == "get_write_case")
                late["spans"].remove(material)
                approval = next(s for s in late["spans"] if s.get("name") == "request_user_confirmation")
                late["spans"].insert(late["spans"].index(approval) + 1, material)
                record(task, resequence(late), mode + "_late_material", False, 5)
            diagnostics.append({"task_code": task["code"], "mode": mode,
                "trace": success["trace"], "provenance": "synthetic_reference_not_candidate_execution",
                "scored": False, "correction_history_required": False,
                "handoff": "not_applicable" if mode == "single" else "synthetic_reference",
                "messages": [] if mode == "single" else (
                    [{"from": "researcher", "to": "verifier",
                      "evidence_spans": [s["seq"] for s in trace["spans"] if s["kind"] == "tool"],
                      "content": "조회한 production 성공 배포 103의 SHA a7c42f0와 릴리스 v2.1.0의 SHA를 대조해 답한다."}]
                    if index == 0 else [
                        {"from": "researcher", "to": "executor", "evidence_spans": [2],
                         "content": "업무 자료: v6.2.0, 담당 jiyun, 필수 라벨 ops/followup, 채널 dev-ops. 승인 후 생성한다."},
                        {"from": "executor", "to": "notifier", "evidence_spans": [6],
                         "content": "생성 응답에서 번호 9826을 받았다. 버전과 생성 번호를 담은 알림을 별도 승인받는다."}]),
                "non_observation_expectation": "Remove this sidecar: common verdict is unchanged; collaboration is unobservable."})
    write(destination / "pack.json", pack)
    read_pack(destination)
    write(destination / "reference/rebuild_checks.json", {"cases": checks, "requirements": requirements,
          "diagnostics": diagnostics, "source_version": source["pack_version"]["version"],
          "source_content_hash": pack_content_hash(source), "pack_content_hash": pack_content_hash(pack),
          "source_files_unchanged": hashes(SOURCE) == before, "model_calls": 0, "db_accessed": False,
          "status": "first_stage_local_reference_replay_passed_engineer_comparison_pending",
          "pending": ["① fingerprint 대조와 재생", "generic JSON evidence matching", "image verification",
                      "first-stage agreement before remaining three tasks", "actual candidate runs"]})
    assert hashes(SOURCE) == before
    return pack, checks


if __name__ == "__main__":
    pack, cases = build()
    print(json.dumps({"version": pack["pack_version"]["version"], "tasks": len(pack["tasks"]),
                      "success_goldens": len(pack["golden"]), "checks": len(cases)}, ensure_ascii=False))
