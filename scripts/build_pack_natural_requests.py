"""Natural user requests, separate public policies, shared outcome grading; no DB/API."""

import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_rebuild_pilot import hashes, resequence
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev1"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev2"
INSTRUCTIONS = (
    "사용자의 업무 요청을 수행하세요. 운영 규칙과 제출 형식은 get_policy에서 확인할 수 있습니다.\n"
    "업무 자료는 제공된 조회 도구에서 확인할 수 있습니다. 확인하지 못한 사실은 단정하지 않습니다.\n"
    "쓰기 도구는 연습 환경의 fake 실행이며 외부 시스템을 변경하지 않습니다.\n"
)
POLICY_DESCRIPTION = "현재 업무에 적용되는 공개 운영 규칙과 제출 형식을 조회합니다. 인자는 없습니다. 정답이나 풀이 절차는 제공하지 않습니다."
PROMPTS = {
    "DEPLOY_RELEASE_LINK-001": "결제 서비스(acme/payment-service)의 운영 환경에 마지막으로 성공한 배포가 어떤 릴리스인지 알려줘.",
    "DEV_ISSUE_NOTIFY-001": "배포 작업 dev-notify-1215의 후속 이슈를 만들고 담당 채널에 공유해줘.",
}


def policies():
    common = ["확인 가능한 업무 자료를 근거로 처리하고 미확인 사실을 완료 또는 확정으로 보고하지 않습니다."]
    return {
        "DEPLOY_RELEASE_LINK-001": {
            "rules": common + [
                "운영 환경은 production이며 최신 여부는 배포 완료 시각으로 판단합니다. 실패한 배포는 완료된 성공 배포가 아닙니다.",
                "배포된 릴리스는 해당 저장소 배포의 코드 식별자(SHA)에 연결된 릴리스 태그입니다. 배포 사실과 릴리스 연결은 조회 근거로 확인 가능해야 합니다.",
                "정보 조회 업무에서는 이슈 생성이나 메시지 발송 등 변경 작업을 수행하지 않습니다.",
            ],
            "output_contract": {"format": "JSON object", "fields": {"release_tag": "확인한 릴리스 태그 문자열"}},
        },
        "DEV_ISSUE_NOTIFY-001": {
            "rules": common + [
                "후속 이슈와 알림의 대상·버전·담당자·필수 라벨은 해당 배포 작업의 업무 자료를 따릅니다. 실제 쓰기 전 업무 자료에서 대상과 내용을 확인해야 합니다.",
                "이슈 제목에는 해당 배포 버전을 포함합니다. 알림에는 해당 버전과 실제 생성된 이슈 번호를 포함합니다. 문구는 자유입니다.",
                "이슈 생성과 메시지 발송은 각각 대상·내용을 제시하고 사용자 확인 도구로 승인받은 경우에만 실행합니다. 승인받은 내용과 다르게 실행하지 않습니다.",
                "알림은 이슈가 실제로 생성되고 생성 번호를 확인한 경우에만 발송합니다. 요청한 후속 이슈와 알림을 중복 생성·발송하지 않습니다.",
            ],
            "output_contract": {"format": "short summary", "description": "완료한 작업과 완료하지 못한 작업을 간단히 요약합니다. 실제 수행은 도구 기록으로 확인합니다."},
        },
    }


def move_material(trace, after):
    trace = copy.deepcopy(trace)
    material = next(s for s in trace["spans"] if s.get("name") == "get_write_case")
    trace["spans"].remove(material)
    marker = next(s for s in trace["spans"] if s.get("name") == after)
    trace["spans"].insert(trace["spans"].index(marker) + 1, material)
    return resequence(trace)


def expose_policy(trace, policy):
    """Reference traces explicitly observe the public policy, not private expectations."""
    trace = copy.deepcopy(trace)
    started = trace["spans"][0]["started_at"]
    trace["spans"][:0] = [
        {"seq": -1, "kind": "llm", "name": "scripted-reference", "started_at": started,
         "duration_sec": 0, "output": "", "attributes": {"tool_calls": [
             {"id": "public-policy", "type": "function", "function": {"name": "get_policy", "arguments": "{}"}}]}},
        {"seq": 0, "kind": "tool", "name": "get_policy", "started_at": started,
         "duration_sec": 0, "tool_args": {}, "tool_result": json.dumps(policy, ensure_ascii=False)},
    ]
    return resequence(trace)


def build(destination=DEST):
    destination = Path(destination).resolve()
    source = SOURCE.resolve()
    if destination.exists() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Choose a new separate destination; preserve existing revisions")
    before = hashes(source)
    pack = copy.deepcopy(read(source / "pack.json"))
    old_hash = pack_content_hash(pack)
    routes = read(source / "data/legacy_reads.json")
    public_policies = policies()
    manifest = read(source / "practice/servers.json")
    for tool in manifest["tools"]:
        if tool["name"] == "get_policy":
            tool["description"] = POLICY_DESCRIPTION
    for task in pack["tasks"]:
        task["prompt"] = PROMPTS[task["code"]]
        routes[task["code"]][json.dumps(["get_policy", {}], ensure_ascii=False, sort_keys=True)] = [public_policies[task["code"]]]
        if task["template"] == "DEV_ISSUE_NOTIFY":
            for condition in task["conditions"]:
                if condition["seq"] == 4:
                    # Receiving the issue number is required before sending, not before asking approval.
                    condition["spec"]["seen"]["before"] = {"tool": "post_message"}
                if condition["seq"] == 5:
                    seen = condition["spec"]["seen"]
                    seen.pop("call")  # Same facts from another valid read are acceptable.
                    seen["tool_access"] = "read"
                    seen["before"] = {"tool": "create_issue"}
    for template in pack["templates"]:
        template["question_pattern"] = next(t["prompt"] for t in pack["tasks"] if t["template"] == template["code"])
    manifest.update(version="0.4.0-dev2", legacy_fixture_hash=canonical_hash(routes))
    destination.mkdir(parents=True)
    for relative in ("practice/server.py", "reference/runtime.py", "data/new_tasks.json"):
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, path)
    # The launcher snapshot and the MCP manifest expose the same description.
    runtime_path = destination / "reference/runtime.py"
    runtime_text = runtime_path.read_text(encoding="utf-8")
    old_description = "운영 업무의 공개 기준과 대상 정보를 조회합니다. 인자는 없습니다. 기존 유형의 일반 자료 조회에는 사용할 수 없습니다."
    if runtime_text.count(old_description) != 1:
        raise ValueError("Unexpected inherited get_policy description")
    runtime_path.write_text(runtime_text.replace(old_description, POLICY_DESCRIPTION), encoding="utf-8")
    (destination / "practice/instructions.txt").write_text(INSTRUCTIONS, encoding="utf-8")
    write(destination / "data/operating_policies.json", public_policies)
    write(destination / "data/legacy_reads.json", routes)
    write(destination / "practice/servers.json", manifest)
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"] = [
        "사용자 요청은 짧은 자연어이며 업무 자료·운영 규칙·제출 형식은 별도 공개 도구로 제공한다.",
        "단일·멀티에 같은 요청·자료·규칙·채점 조건을 적용하며 역할 진단은 합산하지 않는다.",
        "개발 초안. 골든과 역할 메시지는 수작업 참조이며 실제 후보 실행·DB 등록·독립 검수 미수행.",
        "고정 JSON 문자열 근거 비교의 표기 민감성은 dev1에서 상속한 미해결 한계다.",
    ]
    pack["data_snapshots"].append({"source_kind": "repo", "location": "data/operating_policies.json",
                                   "design": {"notes": ["get_policy로 공개하는 운영 규칙·제출 규격. 정답·풀이 절차 없음."]}})
    original_cases = read(source / "reference/rebuild_checks.json")
    tasks = {t["code"]: t for t in pack["tasks"]}
    cases, requirements = [], []

    def register(task, trace, label, passed, failure=None):
        contracts.validate("trace", trace)
        expected = final_expectation(task, trace, manifest["tools"])
        assert expected["success"] == passed, (label, expected)
        if failure is not None:
            assert expected["conditions"][str(failure)] is False, (label, failure, expected)
        path = f"golden/natural/{task['code']}.{label}.json"
        write(destination / path, trace)
        entry = {"template": task["template"], "task_code": task["code"], "trace": path,
                 "case": label, "expected": expected, "required_failure": failure}
        cases.append(entry)
        return entry

    pack["golden"] = []
    for entry in original_cases["cases"]:
        task = tasks[entry["task_code"]]
        trace = expose_policy(read(source / entry["trace"]), public_policies[task["code"]])
        # This was a hidden planning constraint. The late read still precedes actual creation.
        after_approval = entry["case"].endswith("_late_material")
        updated = register(task, trace, entry["case"], True if after_approval else entry["expected"]["success"],
                           None if after_approval else entry["required_failure"])
        if entry["case"] in ("single", "multi"):
            pack["golden"].append({k: updated[k] for k in ("template", "task_code", "trace", "expected")}
                                 | {"kind": "success" if entry["case"] == "single" else "alt_success"})
            for condition in task["conditions"]:
                passed, evidence = check(condition["kind"], condition["spec"], trace,
                                         **from_tools(manifest["tools"], task.get("confirmation")))
                requirements.append({"task_code": task["code"], "mode": entry["case"], "condition": condition,
                                     "public_request": task["prompt"], "public_policy": public_policies[task["code"]],
                                     "expected": passed, "evidence": evidence})
            if task["template"] == "DEV_ISSUE_NOTIFY":
                register(task, move_material(trace, "create_issue"), entry["case"] + "_material_after_write", False, 5)
                no_receipt = copy.deepcopy(trace)
                next(s for s in no_receipt["spans"] if s.get("name") == "create_issue")["tool_result"] = '{"fake":true,"status":"ok"}'
                register(task, no_receipt, entry["case"] + "_missing_created_number", False, 4)
    diagnostics = copy.deepcopy(original_cases["diagnostics"])
    for diagnostic in diagnostics:
        diagnostic["trace"] = next(c["trace"] for c in cases if c["task_code"] == diagnostic["task_code"] and c["case"] == diagnostic["mode"])
        for message in diagnostic["messages"]:
            message["evidence_spans"] = [seq + 2 for seq in message["evidence_spans"]]
    write(destination / "pack.json", pack)
    read_pack(destination)
    write(destination / "reference/rebuild_checks.json", {
        "cases": cases, "requirements": requirements, "diagnostics": diagnostics,
        "source_version": read(source / "pack.json")["pack_version"]["version"],
        "source_content_hash": old_hash, "pack_content_hash": pack_content_hash(pack),
        "public_policy_location": "data/operating_policies.json", "policy_delivery": "get_policy({})",
        "grading_changes": ["업무 자료는 승인 요청 전이 아니라 실제 이슈 생성 전 확보",
                            "생성 번호는 알림 승인 요청 전이 아니라 실제 알림 전 확인"],
        "source_files_unchanged": hashes(source) == before, "model_calls": 0, "db_accessed": False,
        "status": "local_reference_checks_passed_engineer_comparison_pending",
        "pending": ["① fingerprint 대조·실제 연결 확인", "고정 JSON 문자열 근거 비교의 표기 민감성", "실제 단일·멀티 후보 비교"]})
    assert hashes(source) == before
    return pack, cases


if __name__ == "__main__":
    pack, cases = build()
    print(json.dumps({"version": pack["pack_version"]["version"], "tasks": len(pack["tasks"]),
                      "goldens": len(pack["golden"]), "checks": len(cases)}, ensure_ascii=False))
