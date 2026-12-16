"""Public task contracts and fixed MCP inventory, independent of the experiment launcher."""

# ruff: noqa: E402
import copy
import json
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from dev8_review_contracts import TYPE_REASONS, tool_name
from pack_public_interface import apply_public_interface
from revise_pack_v03 import module, read

from slotagent.engine.eng_stdio import StdioTools
from slotagent.packs.loader import read_pack

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8"


@pytest.fixture(scope="module")
def state():
    pack, _, _ = read_pack(PACK)
    server = module("priority14_server", PACK / "practice/server.py")
    return pack, read(PACK / "practice/servers.json"), read(PACK / "data/operating_policies.json"), server


def test_every_task_carries_its_public_rules_without_launcher_injection(state):
    pack, _, policies, server = state
    for task in pack["tasks"]:
        data = server.PackData(task["code"], PACK)
        published = json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n", 1)[1])
        assert published == policies[task["code"]] == data.call("get_policy", {})
        snap = apply_public_interface({"instructions": "환경 사용법", "runtime": {}}, data)
        assert "현재 업무의 공개 운영 규칙·제출 규격:" not in snap["instructions"]
        if task["template"] in TYPE_REASONS:
            fields = published["output_contract"]["fields"]
            assert len(set(fields.values())) == len(fields)
            meanings = published["output_contract"]["reason_meanings"]
            assert set(meanings) == set(TYPE_REASONS[task["template"]].split())
            expected = {c["spec"]["key"]: c["spec"]["expected"] for c in task["conditions"] if c["kind"] == "info"}
            assert expected["reason"] in meanings
        if task["template"] == "CLOUD_COST_ATTRIBUTION":
            assert "candidate" in published["output_contract"]["fields"]["cause"]
            assert "undetermined" in published["output_contract"]["fields"]["cause"]


def test_fixed_inventory_and_valid_unrelated_queries_do_not_crash(state):
    pack, manifest, _, server = state
    expected = {t["name"]: t for t in manifest["tools"]}
    for task in pack["tasks"]:
        data = server.PackData(task["code"], PACK)
        assert data.tools == expected
        assert set(manifest["task_tools"][task["code"]]) == set(expected)
        for name, definition in expected.items():
            if definition["access"] == "read" and not definition["parameters"].get("required"):
                # No per-task filtering, missing fixture KeyError or server shutdown.
                response = data.call(name, {})
                assert isinstance(response, (dict, list))
    data = server.PackData("DEPLOY_RELEASE_LINK-001", PACK)
    assert data.call("list_cost_records", {}) == {"ok": False, "error": "not_found"}
    with pytest.raises(ValueError, match="unknown_tool"):
        data.call("inspect_v03_list_cost_records", {})
    with pytest.raises(ValueError, match="writes_require_engine_proxy"):
        data.call("create_issue", {"repo": "acme/example", "title": "example"})


def test_aliases_removed_but_different_source_queries_remain(state):
    _, manifest, _, server = state
    tools = manifest["tools"]
    assert all(tool_name(t["name"]) == t["name"] for t in tools)
    contracts = [(t["description"], json.dumps(t["parameters"], sort_keys=True), tuple(t["capabilities"]), t["access"]) for t in tools]
    assert len(contracts) == len(set(contracts))
    data = server.PackData("PEER_SOURCE_CONFLICT-001", PACK)
    a, b, both = data.call("read_source_a", {}), data.call("read_source_b", {}), data.call("list_sources", {})
    assert a["source_id"] != b["source_id"]
    assert both["items"] == [a, b]


@pytest.mark.parametrize("code", ["DEPLOY_RELEASE_LINK-001", "CLOUD_COST_ATTRIBUTION-001"])
def test_platform_stdio_accepts_same_read_schemas_for_different_tasks(code, state):
    _, manifest, _, _ = state
    tools = [copy.deepcopy(t) for t in manifest["tools"] if t["access"] == "read"]
    for tool in tools:
        tool["origin"] = "mcp:dev8"
    with closing(StdioTools([sys.executable, "-u", str(PACK / "practice/server.py"),
                             "--task-code", code, "--pack-dir", str(PACK)], tools,
                            timeout_sec=60, startup_timeout_sec=60)) as client:
        client.start()
        policy = json.loads(client("get_policy", {}, 60))
        assert policy["output_contract"]["submission"] == "submit_answer"
