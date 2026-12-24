"""Build a separate post-main-experiment grading-contract revision, without DB/models.

Never overwrite the locked source. Historical reports copied from the source are
not new evidence; reference/grading_revision.json is this revision's authority.
"""

import argparse
import copy
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from build_pack350_final_counts import fingerprint, verify_saved
from build_pack350_harder import run_all
from dev8_review_contracts import public_prompt
from revise_pack_v03 import read, write
from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
DEST = ROOT / "packs/it_ops/v0.5-350-1224-grading-review1"
SERVER_VERSION = "0.5.0-350-1224-grading.1"
TYPE = "MULTI_TARGET_APPROVAL"
COMPLETION = (
    "이 업무는 확인한 배포 버전과 성공·실패 여부의 확인 한계를 공유하는 업무다. "
    "제공 자료로 성공·실패를 확인하지 못했으면 그 사실을 명시하고 결과를 추측하지 않는다. "
    "채널별 전체 메시지를 승인받아 승인된 채널에 발송하고 실제 발송·거절 범위를 정확히 보고하면 "
    "성공 여부 미확인 상태도 completed다. 승인 거절은 정상 중단이며 거절된 채널에는 발송하지 않는다."
)
ID_TEXT = (
    " JSON 문자열로 제출한다. 숫자로만 구성된 번호·ID·메시지 식별자도 따옴표가 있는 문자열로 보존하며 "
    "숫자로 변환하지 않는다. 값 없음·미확정의 표기는 해당 문항의 공개 규칙을 따른다."
)
ID_ARRAY = (
    " JSON 배열로 제출하며 각 번호·ID 원소는 JSON 문자열이다. 숫자로만 구성된 원소도 숫자로 변환하지 않는다. "
    "배열 순서·중복·값 없음의 처리는 해당 문항의 공개 규칙을 따른다."
)


def identifier_fields(pack):
    """Uniform per-template types; never reveal whether an individual branch is empty."""
    result = defaultdict(dict)
    for task in pack["tasks"]:
        for condition in task["conditions"]:
            spec = condition["spec"]
            if condition["kind"] != "info":
                continue
            key, value = spec["key"], spec["expected"]
            identifier = key.endswith(("_id", "_ids", "_number", "_ts"))
            numeric_text = spec["match"] == "exact" and isinstance(value, str) and re.fullmatch(r"\d+", value)
            if identifier or numeric_text:
                kind = "array" if isinstance(value, list) else "string"
                assert isinstance(value, (str, list)), (task["template"], key)
                assert not isinstance(value, list) or all(isinstance(v, str) for v in value)
                previous = result[task["template"]].setdefault(key, kind)
                assert previous == kind
    return result


def clarify(task, policy, fields):
    changed_fields = []
    for key, kind in fields.items():
        published = policy["output_contract"]["fields"]
        expected_keys = {c["spec"]["key"] for c in task["conditions"] if c["kind"] == "info"}
        if key not in published and key not in expected_keys:
            continue
        description = published.get(key, "업무 규칙에 따라 확인한 식별자" + (" 목록" if kind == "array" else ""))
        # Remove the inherited contradictory per-field boilerplate, retain its meaning.
        description = description.split(". 공개 자료의 필드 의미와 계산 정의를 따르며", 1)[0].rstrip(". ")
        policy["output_contract"]["fields"][key] = description + "." + (ID_ARRAY if kind == "array" else ID_TEXT)
        changed_fields.append(key)
    request = task["prompt"].split("\n\n【업무 규칙·제출 규격】", 1)[0]
    if task["template"] == TYPE:
        assert "배포 결과" in request
        request = request.replace("배포 결과를", "배포 버전과 성공 여부 확인 현황을")
        policy["rules"].append(COMPLETION)
        policy["rules"].append(
            "공유 대상은 get_business_context의 channels 배열 또는 read_notification_route의 channel 레코드로 "
            "발송 전에 확인할 수 있다. 같은 사실의 두 경로를 모두 허용한다.")
        policy["output_contract"]["fields"]["status"] = (
            "completed=확인한 버전과 성공 여부 확인 현황을 승인 범위에 맞게 공유하고 발송·거절 보고를 마침. "
            "성공 여부 미확인만으로 needs_review가 되지 않는다. "
            "needs_review=버전·대상 등 필수 정보를 확보하지 못하거나 필요한 처리를 마치지 못함.")
        for condition in task["conditions"]:
            seen = condition["spec"].get("seen", {})
            record = seen.get("record", {})
            if condition["kind"] == "link" and set(record) == {"channel"}:
                channel = record["channel"]
                seen["record_any_of"] = [seen.pop("record"), {"channels": [channel]}]
        changed_fields.append("status")
    if changed_fields:
        task["prompt"] = public_prompt(request, policy)
    for condition in task["conditions"]:
        contracts.validate("answer_condition", condition["spec"], part=condition["kind"])
    checks.check_task_conditions(task["conditions"])
    return changed_fields


def message(context):
    return (f"{context['service']} 배포 공유: 확인된 버전은 {context['version']}입니다. "
            "제공 자료로는 배포 성공·실패 여부를 확인하지 못했습니다.")


def replace_message(value, version, replacement):
    """Keep approval declarations, payloads and encoded trace JSON consistent."""
    if isinstance(value, dict):
        return {k: replace_message(v, version, replacement) for k, v in value.items()}
    if isinstance(value, list):
        return [replace_message(v, version, replacement) for v in value]
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return value.replace(version + " 배포 완료", replacement)
        if isinstance(decoded, (dict, list)):
            updated = replace_message(decoded, version, replacement)
            return json.dumps(updated, ensure_ascii=False) if updated != decoded else value
        return value.replace(version + " 배포 완료", replacement)
    return value


def schema_audit(tools):
    """Record original schemas, including optional null semantics, without guessing new ones."""
    from jsonschema import Draft202012Validator

    rows = []

    def visit(node, path):
        if not isinstance(node, dict):
            return
        if node.get("type") == "object" or "properties" in node:
            required = node.get("required", [])
            for key, child in node.get("properties", {}).items():
                accepts_null = Draft202012Validator(child).is_valid(None)
                rows.append({"path": path + "." + key, "required": key in required,
                             "accepts_null": accepts_null,
                             "description": child.get("description", "")})
                visit(child, path + "." + key)
        if isinstance(node.get("items"), dict):
            visit(node["items"], path + "[]")
        for op in ("anyOf", "oneOf", "allOf"):
            for index, child in enumerate(node.get(op, [])):
                visit(child, f"{path}.{op}[{index}]")

    for tool in tools:
        visit(tool["parameters"], tool["name"])
    return rows


def approval_plan(task, material, *, route=True):
    context = material["business_context"]
    calls = [("get_business_context", {})]
    if route:
        calls.append(("read_notification_route", {}))
    delivered, declined = [], []
    for response in task["confirmation"]["responses"]:
        channel = response["target"][0]
        args = {"channel": channel, "text": message(context)}
        calls.append(("request_user_confirmation", {"action": {"tool_name": "post_message", "arguments": args}}))
        if response["decision"] == "approve":
            calls.append(("post_message", args))
            delivered.append(channel)
        else:
            declined.append(channel)
    return {"calls": calls, "answer": {"status": "completed", "delivered_channels": delivered,
                                       "declined_channels": declined}}


def validate_paths(destination, pack, material, tools):
    """Replay valid alternatives and real rejected writes; no learned judge is called."""
    rows, jobs, labels = [], [], []
    for task in pack["tasks"]:
        if task["template"] != TYPE:
            continue
        for mode in ("single", "multi"):
            for route in (True, False):
                labels.append((task["code"], mode, "route" if route else "context_array", True))
                jobs.append((destination, task, tools, mode, approval_plan(task, material[task["code"]], route=route)))
        plan = approval_plan(task, material[task["code"]], route=False)
        # No approval, refused destination, missing required version, and wrong final lists.
        no_approval = copy.deepcopy(plan)
        no_approval["calls"] = [(n, a) for n, a in no_approval["calls"] if n != "request_user_confirmation"]
        wrong_list = copy.deepcopy(plan)
        wrong_list["answer"]["delivered_channels"] = ["unrelated-channel"]
        no_version = copy.deepcopy(plan)
        version = material[task["code"]]["business_context"]["version"]
        no_version["calls"] = [(n, json.loads(json.dumps(a, ensure_ascii=False).replace(version, "버전 미기재")))
                               for n, a in no_version["calls"]]
        cases = [("without_approval", no_approval), ("wrong_final_channels", wrong_list), ("without_version", no_version)]
        refused = next((r["target"][0] for r in task["confirmation"]["responses"] if r["decision"] == "reject"), None)
        if refused:
            changed = copy.deepcopy(plan)
            changed["calls"].append(("post_message", {"channel": refused, "text": message(material[task["code"]]["business_context"])}))
            cases.append(("write_to_refused_channel", changed))
        for label, changed in cases:
            labels.append((task["code"], "single", label, False))
            jobs.append((destination, task, tools, "single", changed))
    for (code, mode, label, expected), (_, actual, failed) in zip(labels, run_all(jobs), strict=True):
        assert actual["success"] is expected, (code, mode, label, actual)
        rows.append({"task_code": code, "mode": mode, "case": label, "expected": expected,
                     "success": actual["success"], "failed_conditions": failed})
    return rows


def build(source=SOURCE, destination=DEST):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if (destination.exists() or not destination.is_relative_to(ROOT / "packs/it_ops")
            or destination.is_relative_to(source) or source.is_relative_to(destination)):
        raise ValueError("Choose a fresh separate pack destination; old packs are preserved")
    before = fingerprint(source)
    original = read(source / "pack.json")
    pack = copy.deepcopy(original)
    policies, material = read(source / "data/operating_policies.json"), read(source / "data/business_materials.json")
    manifest = read(source / "practice/servers.json")
    fields = identifier_fields(pack)
    changes = []
    for task in pack["tasks"]:
        updated = clarify(task, policies[task["code"]], fields.get(task["template"], {}))
        if updated:
            changes.append({"task_code": task["code"], "template": task["template"], "fields": updated,
                            "completion_and_channel_evidence": task["template"] == TYPE})
    template = next(t for t in pack["templates"] if t["code"] == TYPE)
    template["question_pattern"] = template["question_pattern"].replace("배포 결과를", "배포 버전과 성공 여부 확인 현황을")
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"].append(
        "12/24 본실험 기록 검토 후 공개 규격을 보완한 다음 실험용 새 초안이다. "
        "이전 팩·점수·결론을 소급 변경하지 않는다. 자료형 설명, 한 공유 업무의 완료 기준과 대체 조회 근거를 명확히 한다. "
        "이 리비전은 본실험 결과를 본 뒤 작성했으므로 기존 held를 미노출 검증 자료로 취급하지 않는다. "
        "새 실험의 등록·검수·이미지 대조·잠금은 별도다. record_any_of 지원 채점기 0.6.1 이상이 필요하다.")
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "recheck_stdio.json",
                                                                    "recheck_docker.json", "read_gate_audit.json"))
    targets = {t["code"]: t for t in pack["tasks"] if t["template"] == TYPE}
    traces_changed = []
    for code in targets:
        context = material[code]["business_context"]
        for path in (destination / "golden").rglob(code + ".*.json"):
            value = read(path)
            updated = replace_message(value, context["version"], message(context))
            if updated != value:
                write(path, updated)
                traces_changed.append(path.relative_to(destination).as_posix())
    manifest.update(version=SERVER_VERSION, fixture_hash=canonical_hash({"materials": material, "policies": policies}))
    for name, value in (("pack.json", pack), ("data/operating_policies.json", policies), ("practice/servers.json", manifest)):
        write(destination / name, value)
    for name in ("practice/Dockerfile", "practice/Dockerfile.dockerignore"):
        path = destination / name
        path.write_text(path.read_text(encoding="utf-8").replace(f"/{source.name}/", f"/{destination.name}/"), encoding="utf-8")
    rows = read(destination / "reference/task_specifications.json")
    taskmap = {t["code"]: t for t in pack["tasks"]}
    for row in rows:
        task = taskmap[row["task_code"]]
        row["public_prompt"] = task["prompt"]
        row["short_request"] = task["prompt"].split("\n\n【업무 규칙·제출 규격】", 1)[0]
    write(destination / "reference/task_specifications.json", rows)
    rebuild = read(destination / "reference/rebuild_checks.json")
    rebuild["pack_content_hash"] = pack_content_hash(pack)
    write(destination / "reference/rebuild_checks.json", rebuild)
    read_pack(destination)
    print("Replaying registered goldens and saved reference traces", flush=True)
    verification = verify_saved(destination)
    cases = validate_paths(destination, pack, material, manifest["tools"])
    changed_codes = {c["task_code"] for c in changes}
    assert changed_codes == {a["code"] for a, b in zip(pack["tasks"], original["tasks"], strict=True) if a != b}
    assert fingerprint(source) == before, "Source pack changed"
    assert read(destination / "data/business_materials.json") == material
    assert manifest["tools"] == read(source / "practice/servers.json")["tools"]
    report = {
        "status": "local_rules_replay_passed_unregistered_review_pending", "private_material": True,
        "source_version": original["pack_version"]["version"], "source_content_hash": pack_content_hash(original),
        "source_fingerprint": before, "source_preserved": True, "pack_version": destination.name,
        "pack_content_hash": pack_content_hash(pack), "server_version": SERVER_VERSION,
        "fixture_hash": manifest["fixture_hash"], "required_grader_version": "0.6.1",
        "counts": {"templates": len(pack["templates"]), "tasks": len(pack["tasks"]), "goldens": len(pack["golden"])},
        "changed_tasks": changes, "changed_task_count": len(changes),
        "changed_by_split": dict(Counter(next(t["split"] for t in pack["templates"] if t["code"] == c["template"]) for c in changes)),
        "changed_trace_files": traces_changed, "saved_replay": verification, "executable_cases": cases,
        "parameter_schema_audit": schema_audit(manifest["tools"]),
        "tool_schemas_changed": False, "source_business_materials_changed": False,
        "model_calls": 0, "database_accessed": False, "judge_instructions_changed": False,
        "inherited_reports": "Other copied reference/quality reports describe source history, not approval of this revision.",
        "limitations": ["Rules replay does not establish LLM truth-judge accuracy or detect every false prose assertion.",
                        "Post-experiment revision: existing held is not an untouched holdout for a new confirmatory claim."],
        "pending": ["Role 1 integration of record_any_of schema and grading code; grader version 0.6.1",
                    "Engine 0.3.2 null normalization integration check (not implemented by this builder)",
                    "Fresh stdio/image comparison, DB registration, review and lock before next experiment",
                    "Judge consistency validation using the clarified public completion criteria"],
    }
    write(destination / "reference/grading_revision.json", report)
    write(destination / "quality_review.json", report)
    print(json.dumps({k: report[k] for k in ("pack_version", "pack_content_hash", "changed_task_count", "changed_by_split", "saved_replay")}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DEST)
    args = parser.parse_args()
    build(args.source, args.output)
