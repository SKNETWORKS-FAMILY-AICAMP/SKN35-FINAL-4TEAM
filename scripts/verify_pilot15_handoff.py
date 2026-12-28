"""Offline validation only: no provider client, no DB connection, no trial execution."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from revise_pack_v03 import final_expectation, read
from slotagent.common import contracts
from slotagent.packs.loader import pack_content_hash, read_pack


def verify(pilot):
    pilot = Path(pilot)
    selection = read(pilot / "selection.json")
    root = ROOT / "packs/it_ops" / selection["pack_version"]
    pack, _, _ = read_pack(root)
    assert pack_content_hash(pack) == selection["pack_content_hash"]
    assert selection["execution"]["paid_execution_authorized"] is False
    tasks = {t["code"]: t for t in pack["tasks"]}
    templates = {t["code"]: t for t in pack["templates"]}
    codes = read(pilot / "task_codes.json")
    assert codes == selection["task_codes"] and len(set(codes)) == 15
    assert len({tasks[c]["template"] for c in codes}) == 15
    assert all(templates[tasks[c]["template"]]["split"] == "dev" for c in codes)
    public = read(pilot / "tasks_public.json")
    assert public == [{"code": c, "template": tasks[c]["template"], "prompt": tasks[c]["prompt"]} for c in codes]
    judge = read(pilot / "judge_configuration.json")
    contracts.validate("grading", judge["judge_settings"], part="judge_settings")
    assert judge["grader_version_for_this_pack"] == "0.3.0"
    assert selection["known_ambiguity"]["task_code"] == "CLOUD_COST_ATTRIBUTION-002"
    assert selection["known_ambiguity"]["manual_review_required"]
    preflight = read(pilot / "preflight.json")
    assert hashlib.sha256((ROOT / "docs/capabilities.md").read_bytes()).hexdigest() == preflight["capabilities_sha256"]
    tools = read(root / "practice/servers.json")["tools"]
    count = 0
    for entry in pack["golden"]:
        if entry["task_code"] in codes:
            assert final_expectation(tasks[entry["task_code"]], read(root / entry["trace"]), tools) == entry["expected"]
            count += 1
    assert count == 60
    return {"selected_tasks": 15, "registered_goldens_checked": 60, "paid_model_calls": 0,
            "database_accessed": False, "pack_content_hash": selection["pack_content_hash"], "status": "passed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, default=ROOT / "pilot15")
    args = parser.parse_args()
    print(json.dumps(verify(args.pilot), ensure_ascii=False))
