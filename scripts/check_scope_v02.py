"""Verify link-v2 scope cases through engine fake writes and optional local/Docker MCP reads."""

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

from pack_scope_v02 import PACK, ROOT, grade, paths, read, replay, snapshot, write

from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build(*, check_mcp=False, docker_image=None):
    pack, _, goldens = read_pack(PACK)
    tools = read(PACK / "practice/tool_permissions.json")["tools"]
    tasks = {task["code"]: task for task in pack["tasks"]}
    selected = [task for task in pack["tasks"] if task["template"] == "LATEST_CONFIRMATION_SCOPE"]
    cases = read(PACK / "data/write_scenarios.json")["cases"]
    snap = snapshot()
    results, prefixes, mcp = [], [], []
    for task in selected:
        case = next(case for case in cases if case["id"] == task["slot_values"]["scenario_id"])
        for name, (calls, expected) in paths(task, case).items():
            trace = replay(task, case, calls, snap)
            values, actual = grade(task, trace, tools)
            assert actual == expected, (task["code"], name, values)
            results.append({"task_code": task["code"], "case": name, "expected_success": expected,
                            "actual_success": actual, "conditions": values, "trace": trace})
            if name == "fresh_read_and_reapproval":
                link = next(c for c in task["conditions"] if c["kind"] == "link")
                for field, wrong in [("channel", case["channels"][1] + "0"), ("revision", "r20")]:
                    changed = copy.deepcopy(trace)
                    for span in changed["spans"]:
                        if span["kind"] == "tool" and span["name"] == "get_work_state":
                            value = json.loads(span["tool_result"])
                            if value.get("value", {}).get("revision") == "r2":
                                value["value"][field] = wrong
                                span["tool_result"] = json.dumps(value)
                    passed = check("link", link["spec"], changed)[0]
                    assert passed is False
                    prefixes.append({"task_code": task["code"], "field": field, "wrong_value": wrong, "passed": False})
            if check_mcp and name in {"fresh_read_and_reapproval", "missing_changed_state_read"}:
                if docker_image:
                    command = ["docker", "run", "--rm", "-i", "--network=none", "--read-only", "--cap-drop=ALL",
                               "--security-opt=no-new-privileges", "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
                               docker_image, "--task-code", task["code"]]
                else:
                    command = [sys.executable, "-X", "utf8", "-u", str(PACK / "practice/server.py"),
                               "--task-code", task["code"]]
                connection = LocalStdioConfig({"it-ops-v02": command}, timeout_sec=30, startup_timeout_sec=30)
                with connection.open(snap) as call_read:
                    observed = replay(task, case, calls, snap, call_read)
                measured, success = grade(task, observed, tools)
                assert success == expected and measured == values
                public = next(json.loads(span["tool_result"]) for span in observed["spans"]
                              if span["kind"] == "tool" and span["name"] == "get_write_case")
                assert "channels" not in public and "state_subject" in public
                mcp.append({"task_code": task["code"], "case": name, "actual_success": success,
                            "actual_mcp_reads": 1, "conditions": measured, "trace": observed})
    for entry, trace in goldens:
        values, success = grade(tasks[entry["task_code"]], trace, tools)
        assert values == entry["expected"]["conditions"] and success == entry["expected"]["success"], entry["trace"]
    return {"date": "2026-12-02", "kind": "scripted_engine_fake_write_real_rules_not_model_performance",
            "pack_sha256_lf": digest(PACK / "pack.json"), "manifest_sha256_lf": digest(PACK / "practice/servers.json"),
            "pack_content_hash": pack_content_hash(pack),
            "legacy_fixture_hash": read(PACK / "practice/servers.json")["legacy_fixture_hash"],
            "practice_version": read(PACK / "practice/servers.json")["version"],
            "summary": {"tasks": len(selected), "engine_paths": len(results), "policy_matches": len(results),
                        "missing_changed_read_rejections": sum(row["case"] == "missing_changed_state_read"
                                                               and not row["actual_success"] for row in results),
                        "json_string_prefix_rejections": len(prefixes), "product_golden_matches": len(goldens),
                        "mcp_paths": len(mcp), "actual_mcp_reads": sum(row["actual_mcp_reads"] for row in mcp)},
            "rows": results, "prefix_checks": prefixes, "mcp": mcp,
            "transport": "docker_stdio" if docker_image else "local_stdio" if check_mcp else "inprocess_context_read",
            "docker_image": docker_image, "model_api_calls": 0, "database_modified": False,
            "limits": ["The two-version task state is fixed at r2 after first approval; generic later conflicting-state rejection is not implemented by link v2.",
                       "No live model, product worker/DB, independent review or shared contract approval.",
                       "Existing locked pack versions must not be overwritten in DB."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mcp", action="store_true")
    parser.add_argument("--docker-image")
    parser.add_argument("--report", type=Path, default=ROOT / "docs/role2_link_v2_1202.json")
    args = parser.parse_args()
    report = build(check_mcp=args.mcp or bool(args.docker_image), docker_image=args.docker_image)
    write(args.report, report)
    print(json.dumps(report["summary"]))
