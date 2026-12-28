"""Apply Taemin's four priority requests to the working dev8, without paid calls/DB."""

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from build_pack_rebuild_pilot import hashes
from dev8_review_contracts import canonicalize, clarify_policy, public_prompt, tool_name
from revise_pack_v03 import final_expectation, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8"
MARKER = "reference/priority14_review_1216.json"


def canonical_tools(tools):
    result = {}
    for old in tools:
        new = canonicalize(copy.deepcopy(old))
        name = new["name"]
        if name in result:
            for key in ("parameters", "capabilities", "access", "service"):
                if new.get(key) != result[name].get(key):
                    raise ValueError(f"Cannot merge different tool contracts: {name}/{key}")
        else:
            result[name] = new
    descriptions = {
        "get_write_case": "현재 요청의 쓰기 업무 자료를 조회합니다. scenario_id를 생략하면 업무 범위의 후보 목록을 돌려줍니다. 자료에서 요청 대상·담당자·버전·라벨·채널을 확인합니다.",
        "list_deployments": "배포 기록을 items 배열로 조회합니다. repo·environment·status·sha는 정확한 일치 필터이며 생략하면 현재 업무 범위 전체입니다. 최신성은 완료 시각으로 판단합니다.",
        "list_releases": "릴리스 기록을 items 배열로 조회합니다. repo·sha·tag는 정확한 일치 필터이며 생략하면 현재 업무 범위 전체입니다.",
        "get_operation_context": "요청에 적힌 작업의 원 요청ID·처리ID·저장소 등 처리 문맥을 조회합니다. case_id 생략 시 현재 업무입니다.",
        "verify_operation": "원 요청과 연결된 실제 처리 상태·결과 식별자를 조회합니다. 처리 중에는 갱신될 수 있습니다. case_id 생략 시 현재 업무입니다.",
        "get_assignment": "장애 후속 작업의 현재 담당자·버전·필수 라벨·개정 번호를 조회합니다. 작업 중 자료가 갱신될 수 있습니다. case_id 생략 시 현재 업무입니다.",
    }
    for name, tool in result.items():
        if name in descriptions:
            tool["description"] = descriptions[name]
    return list(result.values())


def transform(root):
    root = Path(root)
    original = read(root / "pack.json")
    pack = canonicalize(copy.deepcopy(original))
    materials = canonicalize(read(root / "data/business_materials.json"))
    policies = read(root / "data/operating_policies.json")
    manifest = read(root / "practice/servers.json")
    old_names = [t["name"] for t in manifest["tools"]]
    manifest["tools"] = canonical_tools(manifest["tools"])
    all_names = [t["name"] for t in manifest["tools"]]
    manifest["task_tools"] = {t["code"]: all_names[:] for t in pack["tasks"]}
    manifest["interface"]["policy_delivery"] = "task_prompt_and_tool"
    manifest["version"] = "0.4.0-dev8-review1216"
    for task in pack["tasks"]:
        policy = clarify_policy(task["template"], policies[task["code"]])
        task["prompt"] = public_prompt(task["prompt"], policy)
    manifest["fixture_hash"] = canonical_hash({"materials": materials, "policies": policies})
    for path, value in (("pack.json", pack), ("practice/servers.json", manifest),
                        ("data/business_materials.json", materials), ("data/operating_policies.json", policies)):
        write(root / path, value)
    # Historical snapshots stay byte-identical; only current working references are updated.
    report = read(root / "reference/rebuild_checks.json")
    tools, tasks = manifest["tools"], {t["code"]: t for t in pack["tasks"]}
    for index, row in enumerate(report["cases"], 1):
        task = tasks[row["task_code"]]
        old_trace = canonicalize(read(root / row["trace"]))
        mode = "multi" if "multi" in row["case"] else "single"
        plan = {"calls": [(s["name"], s["tool_args"]) for s in old_trace["spans"]
                          if s["kind"] == "tool" and s["name"] != "submit_answer"],
                "answer": json.loads(old_trace["final_answer"])}
        trial = run_reference(root, {"task": task}, mode, plan)
        actual = final_expectation(task, trial["trace"], tools)
        if actual != row["expected"]:
            raise AssertionError((row["task_code"], row["case"], row["expected"], actual))
        write(root / row["trace"], trial["trace"])
        trial_path = root / row["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        if index % 25 == 0:
            print(f"Replayed {index}/{len(report['cases'])}", flush=True)
    # Some registered paths may be duplicated references; assert all remain identical in verdict.
    for golden in pack["golden"]:
        actual = final_expectation(tasks[golden["task_code"]], read(root / golden["trace"]), tools)
        if actual != golden["expected"]:
            raise AssertionError((golden["trace"], actual))
    write(root / "pack.json", pack)
    report.update(pack_content_hash=pack_content_hash(pack), product_grader_version="0.3.0")
    write(root / "reference/rebuild_checks.json", report)
    specs = read(root / "reference/task_specifications.json")
    for spec in specs:
        spec["public_prompt"] = tasks[spec["task_code"]]["prompt"]
    write(root / "reference/task_specifications.json", specs)
    read_pack(root)
    revision = {
        "scope": "Taemin review priorities 1-4 only", "product_grader_version": "0.3.0",
        "before_pack_hash": pack_content_hash(original), "pack_content_hash": pack_content_hash(pack),
        "tool_renames": {n: tool_name(n) for n in old_names if n != tool_name(n)},
        "old_tool_count": len(old_names), "tool_count": len(all_names),
        "policies_embedded": len(pack["tasks"]), "field_contracts_clarified": 50,
        "registered_goldens_checked": len(pack["golden"]), "reference_replays": len(report["cases"]),
        "verdict_changes": 0, "paid_model_calls": 0, "db_accessed": False,
        "remaining": ["Taemin platform/image verification", "review items 5-9", "independent truth review", "actual model experiments"],
    }
    write(root / MARKER, revision)
    return revision


def apply(stage_root):
    stage_root = Path(stage_root).resolve()
    if (PACK / MARKER).exists():
        raise ValueError("Priority 1-4 revision already applied; do not rewrite current work")
    if stage_root.exists() or stage_root.is_relative_to(PACK.resolve()) or PACK.resolve().is_relative_to(stage_root):
        raise ValueError("Choose a fresh, separate stage directory")
    before = hashes(PACK)
    frozen = ROOT / "output/dev8_priority14_before_1216"
    if frozen.exists():
        raise ValueError("Original snapshot already exists; inspect before continuing")
    shutil.copytree(PACK, frozen, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(PACK, stage_root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    revision = transform(stage_root)
    if hashes(PACK) != before:
        raise ValueError("Working pack changed while validating; no changes applied")
    for relative in ("pack.json", "practice/servers.json", "data/business_materials.json", "data/operating_policies.json",
                     "reference/rebuild_checks.json", "reference/task_specifications.json", MARKER):
        shutil.copy2(stage_root / relative, PACK / relative)
    for path in (stage_root / "golden").rglob("*.json"):
        shutil.copy2(path, PACK / path.relative_to(stage_root))
    print(json.dumps(revision, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    apply(parser.parse_args().stage)
