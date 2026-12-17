"""Preserved dev8 -> separate A-D follow-up, retaining already completed review 5-8."""

import argparse
import copy
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from dev8_review_contracts import public_prompt
from repair_dev8_priority58 import plan_from
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev8"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review2"
RESOURCE = "slotagent://practice/manifest"
SLACK_SUFFIX = " Slack query는 원문 JSON 부분 문자열 검색이며 전체 Slack 검색 문법은 지원하지 않습니다."
FIELD_DESCRIPTIONS = {
    "timezone": "공식 자료에서 확인한 시간대 표기 문자열. 확인할 수 없으면 빈 문자열.",
    "alert_type": "공식 자료에서 확인한 허용 경보 종류 원문 문자열. 중지 금지·미확정이면 빈 문자열.",
    "ends_at": "공식 자료에서 확인한 적용 가능한 종료 시각 HH:MM 문자열. 중지 금지·미확정이면 빈 문자열.",
    "test_age_days": "같은 백업 체인의 복구 시험 경과 일수(정수). 대상·목표 미확정으로 산정 불가하면 빈 문자열.",
    "restore_minutes": "같은 백업 체인의 복구 시험 소요 시간(분, 정수). 대상·목표 미확정으로 산정 불가하면 빈 문자열.",
    "production_delta_krw": "함께 비교하도록 요청한 운영 자원의 비용 증가액(KRW 정수). 해당 비교를 요청하지 않았거나 확인 불가하면 빈 문자열.",
}
RESOURCE_HANDLERS = '''
    async def list_resources(context, params):
        return types.ListResourcesResult(resources=[types.Resource(
            uri="slotagent://practice/manifest", name="practice_manifest", mimeType="application/json")])

    async def read_resource(context, params):
        if str(params.uri) != "slotagent://practice/manifest":
            raise ValueError("Unknown resource")
        return types.ReadResourceResult(contents=[types.TextResourceContents(
            uri="slotagent://practice/manifest", mimeType="application/json",
            text=json.dumps(data.metadata(), ensure_ascii=False))])

'''


def add_manifest_resource(path):
    content = path.read_text(encoding="utf-8")
    old = '    server = Server("slotagent-fair-dev", version=data.manifest["version"], on_list_tools=list_tools, on_call_tool=call_tool)'
    if content.count(old) != 1:
        raise ValueError("Unexpected serve implementation; source left untouched")
    content = content.replace(old, RESOURCE_HANDLERS + old[:-1] +
                              ", on_list_resources=list_resources, on_read_resource=read_resource)")
    path.write_text(content, encoding="utf-8")


def docker_files(destination):
    relative = destination.relative_to(ROOT).as_posix()
    files = ["backend/src/slotagent/common/hashing.py",
             *(f"{relative}/{p}" for p in ("practice/server.py", "practice/legacy_server.py",
               "practice/servers.json", "practice/requirements.txt", "data/business_materials.json",
               "data/operating_policies.json"))]
    base = (ROOT / "packs/it_ops/v0.3/practice/Dockerfile").read_text(encoding="utf-8").splitlines()[0]
    recipe = [base, "WORKDIR /workspace", f"COPY {relative}/practice/requirements.txt /app/requirements.txt",
              "RUN pip install --no-cache-dir -r /app/requirements.txt"]
    recipe += [f"COPY {f} /workspace/{f}" for f in files if not f.endswith("requirements.txt")]
    recipe += ["ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1", "USER 65534:65534",
               "ENTRYPOINT " + json.dumps(["python", f"/workspace/{relative}/practice/server.py"])]
    (destination / "practice/Dockerfile").write_text("\n".join(recipe) + "\n", encoding="utf-8")
    allow = set()
    for filename in files:
        parts = Path(filename).parts
        allow.update("/".join(parts[:i]) + "/" for i in range(1, len(parts)))
        allow.add(filename)
    (destination / "practice/Dockerfile.dockerignore").write_text(
        "# Only public server inputs; exclude pack answers, goldens, credentials and git.\n**\n" +
        "\n".join("!" + p for p in sorted(allow)) + "\n", encoding="utf-8")


def build(destination=DEST):
    destination = Path(destination).resolve()
    if (destination.exists() or not destination.is_relative_to(ROOT) or
            destination.is_relative_to(SOURCE) or SOURCE.is_relative_to(destination)):
        raise ValueError("Use a fresh separate destination within the repository")
    before = hashes(SOURCE)
    source, _, _ = read_pack(SOURCE)
    if len(source["tasks"]) != 75 or not (SOURCE / "reference/priority58_review_1216.json").exists():
        raise ValueError("Expected the completed dev8 review 5-8 source")
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    pack = copy.deepcopy(source)
    pack["pack_version"]["version"] = destination.name
    policies = read(destination / "data/operating_policies.json")
    materials = read(destination / "data/business_materials.json")
    manifest = read(destination / "practice/servers.json")
    task_map = {t["code"]: t for t in pack["tasks"]}
    grouped = defaultdict(list)
    for task in pack["tasks"]:
        grouped[task["template"]].append(task)
    changed_fields, added_fields = [], {}
    # Same type, same field names/definitions. The field list cannot reveal a case's outcome.
    for template, tasks in grouped.items():
        union = {}
        for task in tasks:
            union.update(policies[task["code"]]["output_contract"]["fields"])
        union = {key: FIELD_DESCRIPTIONS.get(key, description) for key, description in union.items()}
        for key in union:
            if template == "SCHEDULED_JOB_MISSING_RUN" and key in {
                    "started_at", "finished_at", "occurrence", "scheduled_at_kst", "grace_ends_at"}:
                union[key] += " 현재 요청의 해당 회차에 적용되지 않거나 자료에서 확인할 수 없으면 빈 문자열."
        for task in tasks:
            code = task["code"]
            old_fields = policies[code]["output_contract"]["fields"]
            added_fields[code] = [key for key in union if key not in old_fields]
            if old_fields != union:
                changed_fields.append(code)
            policies[code]["output_contract"]["fields"] = copy.deepcopy(union)
            for key in added_fields[code]:
                task["conditions"].append({"seq": max(c["seq"] for c in task["conditions"]) + 1,
                                           "kind": "info", "spec": {"schema_version": 1, "key": key,
                                                                     "match": "exact", "expected": "", "allow_empty": True}})
            task["prompt"] = public_prompt(task["prompt"], policies[code])
    changed_descriptions = []
    for tool in manifest["tools"]:
        old = tool["description"]
        if tool["name"] != "slack_search":
            tool["description"] = old.replace(SLACK_SUFFIX, "")
        properties = tool["parameters"].get("properties", {})
        if "case_id" not in properties:
            tool["description"] = tool["description"].replace(
                " case_id 생략 시 현재 요청의 자료를 조회합니다. 지정할 경우 정확한 요청ID를 사용합니다.",
                " 인자는 없습니다. 현재 요청의 자료를 조회합니다.")
        if properties and "인자는 없습니다" in tool["description"]:
            raise ValueError((tool["name"], "Description contradicts schema"))
        if old != tool["description"]:
            changed_descriptions.append({"name": tool["name"], "before": old, "after": tool["description"]})
    manifest["version"] = "0.4.0-dev8-review2-1216"
    manifest["fixture_hash"] = canonical_hash({"materials": materials, "policies": policies})
    write(destination / "data/operating_policies.json", policies)
    write(destination / "practice/servers.json", manifest)
    write(destination / "pack.json", pack)
    add_manifest_resource(destination / "practice/legacy_server.py")
    shutil.copy2(ROOT / "packs/it_ops/v0.1/practice/requirements.txt", destination / "practice/requirements.txt")
    docker_files(destination)
    report = read(destination / "reference/rebuild_checks.json")
    new_checks = []
    for index, row in enumerate(report["cases"], 1):
        task = task_map[row["task_code"]]
        plan = plan_from(read(destination / row["trace"]), set())
        for field in added_fields[task["code"]]:
            plan["answer"][field] = ""
        mode = "multi" if "multi" in row["case"] else "single"
        trial = run_reference(destination, {"task": task}, mode, plan)
        trace = trial["trace"]
        actual = final_expectation(task, trace, manifest["tools"])
        old = row["expected"]
        assert all(actual[k] == old[k] for k in old if k != "conditions"), (task["code"], row["case"])
        assert all(actual["conditions"][k] == v for k, v in old["conditions"].items()), (task["code"], row["case"])
        contracts.validate("trace", trace)
        row["expected"] = actual
        write(destination / row["trace"], trace)
        trial_path = destination / row["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        if index % 100 == 0:
            print(f"Replayed {index}/{len(report['cases'])}", flush=True)
    by_path = {r["trace"]: r for r in report["cases"]}
    for golden in pack["golden"]:
        golden["expected"] = by_path[golden["trace"]]["expected"]
    specs = read(destination / "reference/task_specifications.json")
    for spec in specs:
        code = spec["task_code"]
        spec["public_prompt"] = task_map[code]["prompt"]
        for field in added_fields[code]:
            spec["expected_result"][field] = ""
    # Test omissions/wrong neutral values without changing the registered 300-golden set.
    for code, fields in added_fields.items():
        if not fields:
            continue
        success = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
        for field in fields:
            for mutation in ("missing", "wrong"):
                trace = read(destination / success["trace"])
                answer = json.loads(trace["final_answer"])
                if mutation == "missing":
                    answer.pop(field)
                else:
                    answer[field] = "unrelated-value"
                # Both the submission tool payload and final answer describe the mutated answer.
                for span in trace["spans"]:
                    if span.get("name") == "submit_answer":
                        span["tool_args"]["answer"] = answer
                    for call in span.get("attributes", {}).get("tool_calls", []):
                        if call["function"]["name"] == "submit_answer":
                            call["function"]["arguments"] = json.dumps({"answer": answer}, ensure_ascii=False)
                trace["final_answer"] = json.dumps(answer, ensure_ascii=False)
                contracts.validate("trace", trace)
                result = final_expectation(task_map[code], trace, manifest["tools"])
                condition = next(c for c in task_map[code]["conditions"] if c["spec"].get("key") == field)
                assert not result["success"] and not result["conditions"][str(condition["seq"])]
                path = f"golden/recheck/{code}.{field}.{mutation}.json"
                write(destination / path, trace)
                new_checks.append({"task_code": code, "trace": path, "field": field,
                                   "mutation": mutation, "required_failure": condition["seq"], "expected": result})
    write(destination / "pack.json", pack)
    new_hash = pack_content_hash(pack)
    report.update(pack_content_hash=new_hash, source_pack_content_hash=pack_content_hash(source))
    write(destination / "reference/rebuild_checks.json", report)
    write(destination / "reference/task_specifications.json", specs)
    read_pack(destination)
    assert hashes(SOURCE) == before, "Source changed during build; keep this candidate unregistered"
    result = {"scope": "Taemin 12/16 follow-up A-D on completed 5-8 source", "source_version": source["pack_version"]["version"],
              "version": destination.name, "source_pack_hash": pack_content_hash(source), "pack_content_hash": new_hash,
              "source_files_sha256": before, "source_preserved": True, "fixture_hash": manifest["fixture_hash"],
              "server_version": manifest["version"], "product_grader_version": "0.3.0", "resource_uri": RESOURCE,
              "changed_public_contracts": changed_fields, "added_neutral_fields": {k: v for k, v in added_fields.items() if v},
              "tool_description_changes": changed_descriptions, "registered_goldens": len(pack["golden"]),
              "reference_replays": len(report["cases"]), "original_verdicts_preserved": True, "additional_checks": new_checks,
              "paid_model_calls": 0, "db_accessed": False, "prior_reports_are_historical": True,
              "review_58": "Inherited completed solution coverage, business counterexamples, removed hidden arguments and capability definitions.",
              "pending": ["Taemin platform recheck with P-03 enabled and truth judge configured",
                          "Independent truth review and actual-model experiment budget",
                          "Shared capability definitions confirmation (④)"]}
    write(destination / "reference/recheck_1216.json", result)
    print(json.dumps({k: result[k] for k in ("version", "pack_content_hash", "registered_goldens", "reference_replays")}, ensure_ascii=False))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    build(parser.parse_args().destination)
