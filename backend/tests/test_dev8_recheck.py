"""A-D follow-up: preserve dev8, close answer hints and require P-03 before tools."""

# ruff: noqa: E402
import copy
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack_rebuild_pilot import hashes
from repair_dev8_recheck import DEST, SOURCE
from revise_pack_v03 import final_expectation, module, read

from slotagent.common.hashing import canonical_hash
from slotagent.engine.eng_stdio import StdioTools
from slotagent.engine.loop import ToolEnvironmentError
from slotagent.packs.loader import pack_content_hash, read_pack


@pytest.fixture(scope="module")
def state():
    pack, _, goldens = read_pack(DEST)
    return (pack, goldens, read(DEST / "practice/servers.json"),
            read(DEST / "reference/recheck_1216.json"))


def test_source_unchanged_and_completed_review58_is_inherited(state):
    pack, _, _, report = state
    current, recorded = hashes(SOURCE), report["source_files_sha256"]
    assert set(current) == set(recorded)
    for name, digest in current.items():  # a git checkout may only have switched CRLF to LF (same text)
        if digest != recorded[name]:
            data = (SOURCE / name).read_bytes()
            assert b"\r" not in data and hashlib.sha256(data.replace(b"\n", b"\r\n")).hexdigest() == recorded[name], name
    source = read(SOURCE / "pack.json")
    assert pack_content_hash(source) == report["source_pack_hash"]
    assert pack_content_hash(pack) == report["pack_content_hash"]
    assert (len(pack["templates"]), len(pack["tasks"]), len(pack["golden"])) == (15, 75, 300)
    assert read(SOURCE / "reference/priority58_review_1216.json") == read(DEST / "reference/priority58_review_1216.json")
    assert read(SOURCE / "data/business_materials.json") == read(DEST / "data/business_materials.json")


def test_same_type_fields_are_identical_and_policy_matches_prompt_and_server(state):
    pack, _, manifest, _ = state
    policies = read(DEST / "data/operating_policies.json")
    server = module("recheck_contract_server", DEST / "practice/server.py")
    by_type = defaultdict(list)
    for task in pack["tasks"]:
        policy = policies[task["code"]]
        fields = policy["output_contract"]["fields"]
        assert "예: KST" not in json.dumps(fields, ensure_ascii=False)
        assert "예: availability" not in json.dumps(fields, ensure_ascii=False)
        by_type[task["template"]].append(fields)
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n")[1]) == policy
        assert server.PackData(task["code"], DEST).call("get_policy", {}) == policy
    assert all(all(fields == group[0] for fields in group) for group in by_type.values())
    assert manifest["fixture_hash"] == canonical_hash({"materials": read(DEST / "data/business_materials.json"), "policies": policies})
    for tool in manifest["tools"]:
        if tool["name"] != "slack_search":
            assert "Slack query" not in tool["description"]
        props = tool["parameters"].get("properties", {})
        if "case_id" not in props:
            assert "case_id" not in tool["description"]
        if props:
            assert "인자는 없습니다" not in tool["description"]


def test_all_registered_and_reference_verdicts_preserved_and_new_field_errors_fail(state):
    pack, goldens, manifest, report = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    for entry, trace in goldens:
        assert final_expectation(tasks[entry["task_code"]], trace, manifest["tools"]) == entry["expected"]
    rows = read(DEST / "reference/rebuild_checks.json")["cases"]
    original = {r["trace"]: r for r in read(SOURCE / "reference/rebuild_checks.json")["cases"]}
    assert len(rows) == 470
    for row in rows:
        result = final_expectation(tasks[row["task_code"]], read(DEST / row["trace"]), manifest["tools"])
        assert result == row["expected"]
        old = original[row["trace"]]["expected"]
        assert all(result[k] == v for k, v in old.items() if k != "conditions")
        assert all(result["conditions"][k] == v for k, v in old["conditions"].items())
    assert report["additional_checks"]
    for row in report["additional_checks"]:
        result = final_expectation(tasks[row["task_code"]], read(DEST / row["trace"]), manifest["tools"])
        assert result == row["expected"] and not result["success"]
        assert not result["conditions"][str(row["required_failure"]) ]


@pytest.mark.parametrize("mismatch", [None, "version", "fixture_hash"])
def test_stdio_requires_matching_manifest_before_tool_execution(state, mismatch):
    _, _, manifest, _ = state
    expected = {key: manifest[key] for key in ("version", "fixture_hash")}
    if mismatch:
        expected[mismatch] = "wrong-manifest-value"
    tools = [copy.deepcopy(t) for t in manifest["tools"] if t["access"] == "read"]
    for tool in tools:
        tool["origin"] = "mcp:dev8-recheck"
    client = StdioTools([sys.executable, "-u", str(DEST / "practice/server.py"), "--task-code", "DEPLOY_RELEASE_LINK-001"],
                        tools, expect_manifest=expected, timeout_sec=30, startup_timeout_sec=60)
    try:
        if mismatch:
            with pytest.raises(ToolEnvironmentError):
                client.start()
        else:
            client.start()
            assert json.loads(client("get_policy", {}, 30))["output_contract"]["submission"] == "submit_answer"
    finally:
        client.close()
