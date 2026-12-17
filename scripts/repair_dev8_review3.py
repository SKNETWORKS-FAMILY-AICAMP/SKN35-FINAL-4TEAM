"""Correct public-contract semantics in a new pack; preserve review2 and experiments."""

import argparse
import copy
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from audit_dev8_added_fields import derive_field
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from dev8_review_contracts import public_prompt
from repair_dev8_priority58 import plan_from
from repair_dev8_recheck import docker_files
from revise_pack_v03 import final_expectation, read, write
from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review2"
DEST = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review3"
SCHEDULE_DESCRIPTIONS = {
    "started_at": "단일 작업의 평가 대상 회차에서 최종 판단에 사용한 실행의 started 원문 문자열. 복수 작업이거나 실행/필드가 없으면 빈 문자열.",
    "finished_at": "위와 동일한 실행의 ended 원문 문자열. 복수 작업이거나 실행/필드가 없으면 빈 문자열.",
    "occurrence": "단일 작업의 평가 대상 회차 식별자 원문 문자열. 복수 작업이거나 식별자가 없으면 빈 문자열.",
    "scheduled_at_kst": "단일 작업의 예정 시각을 Asia/Seoul로 환산한 HH:MM 문자열. 복수 작업이거나 예정 시각 미확정이면 빈 문자열.",
    "grace_ends_at": "단일 작업의 예정 시각에 업무 자료의 grace_minutes를 더하고 Asia/Seoul로 환산한 HH:MM 문자열. 복수 작업이거나 산정 불가하면 빈 문자열.",
}


def answer_trace(trace, answer):
    trace = copy.deepcopy(trace)
    raw = json.dumps(answer, ensure_ascii=False)
    previous = trace["final_answer"]
    for span in trace["spans"]:
        if span.get("name") == "submit_answer":
            span["tool_args"]["answer"] = copy.deepcopy(answer)
        if span.get("output") == previous:
            span["output"] = raw
        for call in span.get("attributes", {}).get("tool_calls", []):
            if call["function"]["name"] == "submit_answer":
                call["function"]["arguments"] = json.dumps({"answer": answer}, ensure_ascii=False)
    trace["final_answer"] = raw
    contracts.validate("trace", trace)
    return trace


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(SOURCE) or SOURCE.is_relative_to(destination):
        raise ValueError("Choose a fresh separate destination within the repository")
    before = hashes(SOURCE)
    source, _, _ = read_pack(SOURCE)
    materials = read(SOURCE / "data/business_materials.json")
    policies = read(SOURCE / "data/operating_policies.json")
    added = read(SOURCE / "reference/recheck_1216.json")["added_neutral_fields"]
    pack = copy.deepcopy(source)
    pack["pack_version"]["version"] = destination.name
    tasks = {t["code"]: t for t in pack["tasks"]}
    audits, updates = [], {}
    for code, fields in added.items():
        task = tasks[code]
        updates[code] = {}
        for field in fields:
            value, rationale, pointers = derive_field(task["template"], field, materials[code])
            condition = next(c for c in task["conditions"] if c["kind"] == "info" and c["spec"]["key"] == field)
            old = condition["spec"]["expected"]
            condition["spec"]["expected"] = value
            condition["spec"]["allow_empty"] = value == ""
            updates[code][field] = value
            audits.append({"task_code": code, "field": field, "condition_seq": condition["seq"],
                           "previous_expected": old, "derived_expected": value, "changed": value != old,
                           "rationale": rationale, "public_evidence": [
                               {"file": "data/business_materials.json", "task_code": code, "pointer": pointer}
                               for pointer in pointers], "derivation_uses_golden": False})
    assert len(audits) == 29 and sum(r["changed"] for r in audits) == 6
    for task in pack["tasks"]:
        policy = policies[task["code"]]
        fields = policy["output_contract"]["fields"]
        if task["template"] == "SCHEDULED_JOB_MISSING_RUN":
            fields.update(SCHEDULE_DESCRIPTIONS)
            policy["rules"].append(
                "복수 작업을 함께 평가하면 작업별 분류는 job_id 배열로 보고하고, 단일 시각/회차 필드 started_at·finished_at·occurrence·scheduled_at_kst·grace_ends_at는 모두 빈 문자열로 둡니다. "
                "단일 작업이면 공개 자료로 확인·계산 가능한 값은 채우며, 예정/유예 종료는 모두 한국 시간으로 보고합니다.")
        if task["template"] == "CLOUD_COST_ATTRIBUTION":
            fields["production_delta_krw"] = (
                "분석한 자원과 별도로 운영 자원을 비교한 경우에만 그 별도 자원의 비용 증가액(KRW 정수)을 적습니다. "
                "분석 자원 자체가 production이어도 delta_krw를 중복 기재하지 않습니다. 별도 비교 대상이 없거나 확인 불가하면 빈 문자열.")
        if task["template"] == "SLACK_THREAD_RESOLUTION":
            fields["message_ts"] = "판단 근거가 된 책임자 메시지의 ts 원문 문자열. 책임자 메시지가 없으면 빈 문자열."
        task["prompt"] = public_prompt(task["prompt"], policy)
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    manifest = read(destination / "practice/servers.json")
    description_changes = []
    for tool in manifest["tools"]:
        if not tool["parameters"].get("properties"):
            old = tool["description"]
            tool["description"] = old.replace(" 필터 생략 시 현재 업무 범위 전체입니다.", "")
            if old != tool["description"]:
                description_changes.append({"tool": tool["name"], "before": old, "after": tool["description"]})
    manifest["version"] = "0.4.0-dev8-review3-1216"
    manifest["fixture_hash"] = canonical_hash({"materials": materials, "policies": policies})
    write(destination / "data/operating_policies.json", policies)
    write(destination / "practice/servers.json", manifest)
    write(destination / "pack.json", pack)
    docker_files(destination)
    report = read(destination / "reference/rebuild_checks.json")
    for i, row in enumerate(report["cases"], 1):
        task = tasks[row["task_code"]]
        plan = plan_from(read(SOURCE / row["trace"]), set())
        plan["answer"].update(updates.get(task["code"], {}))
        mode = "multi" if "multi" in row["case"] else "single"
        trial = run_reference(destination, {"task": task}, mode, plan)
        actual = final_expectation(task, trial["trace"], manifest["tools"])
        assert actual == row["expected"], (task["code"], row["case"], actual, row["expected"])
        write(destination / row["trace"], trial["trace"])
        trial_path = destination / row["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        if i % 100 == 0:
            print(f"Replayed {i}/{len(report['cases'])}", flush=True)
    # Separate semantic positive checks from omission/wrong-value tests.
    extra = []
    for audit in audits:
        code, field, value = audit["task_code"], audit["field"], audit["derived_expected"]
        task = tasks[code]
        base = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "success")
        trace = read(destination / base["trace"])
        assert json.loads(trace["final_answer"])[field] == value
        assert final_expectation(task, trace, manifest["tools"])["success"]
        for mutation in ("missing", "wrong"):
            answer = json.loads(trace["final_answer"])
            if mutation == "missing":
                answer.pop(field)
            else:
                answer[field] = "" if value != "" else "unrelated-value"
            changed = answer_trace(trace, answer)
            actual = final_expectation(task, changed, manifest["tools"])
            assert not actual["conditions"][str(audit["condition_seq"]) ] and not actual["success"]
            path = f"golden/recheck/{code}.{field}.{mutation}.json"
            write(destination / path, changed)
            extra.append({"task_code": code, "trace": path, "field": field, "mutation": mutation,
                          "required_failure": audit["condition_seq"], "expected": actual})
    # Joint six-field regression: correct computed values pass, old empty answers fail.
    time_checks = []
    for code in ("SCHEDULED_JOB_MISSING_RUN-001", "SCHEDULED_JOB_MISSING_RUN-003", "SCHEDULED_JOB_MISSING_RUN-004"):
        for kind in ("success", "alt_success"):
            entry = next(g for g in pack["golden"] if g["task_code"] == code and g["kind"] == kind)
            correct = read(destination / entry["trace"])
            old = read(SOURCE / entry["trace"])
            assert final_expectation(tasks[code], correct, manifest["tools"])["success"]
            actual = final_expectation(tasks[code], old, manifest["tools"])
            assert not actual["success"]
            path = f"golden/review3/{code}.{kind}.old_empty_times.json"
            write(destination / path, old)
            time_checks.append({"task_code": code, "kind": kind, "correct_trace": entry["trace"],
                                "old_trace": path, "old_expected": actual})
    specs = read(destination / "reference/task_specifications.json")
    for spec in specs:
        spec["public_prompt"] = tasks[spec["task_code"]]["prompt"]
        spec["expected_result"].update(updates.get(spec["task_code"], {}))
    new_hash = pack_content_hash(pack)
    report.update(pack_content_hash=new_hash, source_pack_content_hash=pack_content_hash(source))
    write(destination / "reference/rebuild_checks.json", report)
    write(destination / "reference/task_specifications.json", specs)
    write(destination / "pack.json", pack)
    read_pack(destination)
    assert hashes(SOURCE) == before
    result = {"date": "2026-12-16", "version": destination.name, "source_version": source["pack_version"]["version"],
              "source_pack_hash": pack_content_hash(source), "pack_content_hash": new_hash,
              "source_files_sha256": before, "source_preserved": True, "business_materials_unchanged": True,
              "fixture_hash": manifest["fixture_hash"], "server_version": manifest["version"], "product_grader_version": "0.3.0",
              "field_audit": audits, "audited_fields": 29, "corrected_fields": 6, "unchanged_fields": 23,
              "additional_checks": extra, "time_regressions": time_checks, "description_changes": description_changes,
              "registered_goldens": 300, "reference_replays": 470, "reference_verdicts_preserved": True,
              "paid_model_calls": 0, "db_accessed": False,
              "historical_reports": "All copied review2/priority reports are source history; use review3_1216 and new transport reports.",
              "pending": ["Taemin changed-field/platform recheck", "Actual-model experiment model/repetitions/budget agreement"]}
    write(destination / "reference/review3_1216.json", result)
    with (destination / "reference/added_fields_audit.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["task_code", "field", "previous_expected", "derived_expected", "changed", "rationale", "public_evidence"])
        for row in audits:
            writer.writerow([row["task_code"], row["field"], json.dumps(row["previous_expected"]),
                             json.dumps(row["derived_expected"]), row["changed"], row["rationale"],
                             json.dumps(row["public_evidence"], ensure_ascii=False)])
    print(json.dumps({k: result[k] for k in ("version", "pack_content_hash", "fixture_hash", "audited_fields", "corrected_fields")}, ensure_ascii=False))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    build(parser.parse_args().destination)
