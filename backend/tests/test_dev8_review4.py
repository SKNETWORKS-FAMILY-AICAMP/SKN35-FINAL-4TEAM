"""review4: hidden rules published, review3 preserved, verdicts and slack_message reopening."""

# ruff: noqa: E402
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack_rebuild_pilot import hashes
from repair_dev8_review4 import ADDED_RULES, ALTERNATIVE_TOOLS, DEST, SOURCE
from revise_pack_v03 import final_expectation, module, read

from slotagent.packs.loader import pack_content_hash, read_pack


@pytest.fixture(scope="module")
def state():
    pack, _, goldens = read_pack(DEST)
    return pack, goldens, read(DEST / "practice/servers.json"), read(DEST / "reference/review4_1217.json")


def test_review3_is_preserved_and_only_public_text_changed(state):
    pack, _, _, report = state
    current, recorded = hashes(SOURCE), report["source_files_sha256"]
    assert set(current) == set(recorded)
    for name, digest in current.items():  # a git checkout may only have switched CRLF to LF (same text)
        if digest != recorded[name]:
            data = (SOURCE / name).read_bytes()
            assert b"\r" not in data and hashlib.sha256(data.replace(b"\n", b"\r\n")).hexdigest() == recorded[name], name
    source = read(SOURCE / "pack.json")
    assert pack_content_hash(source) == report["source_pack_hash"]
    assert read(SOURCE / "data/business_materials.json") == read(DEST / "data/business_materials.json")
    old = {t["code"]: t for t in source["tasks"]}
    for task in pack["tasks"]:
        assert task["conditions"] == old[task["code"]]["conditions"]
        assert task["template"] == old[task["code"]]["template"]
    assert source["golden"] == pack["golden"]


def test_all_goldens_and_reference_verdicts(state):
    pack, goldens, manifest, report = state
    tasks = {t["code"]: t for t in pack["tasks"]}
    assert (len(pack["templates"]), len(tasks), len(goldens)) == (15, 75, 300)
    rows = read(DEST / "reference/rebuild_checks.json")["cases"]
    assert len(rows) == report["reference_replays"] == 470
    for row in rows:
        assert final_expectation(tasks[row["task_code"]], read(DEST / row["trace"]), manifest["tools"]) == row["expected"]
    for entry, trace in goldens:
        assert final_expectation(tasks[entry["task_code"]], trace, manifest["tools"]) == entry["expected"]


def test_hidden_conditions_are_now_public(state):
    pack, _, _, _ = state
    policies = read(DEST / "data/operating_policies.json")
    server = module("review4_policy_server", DEST / "practice/server.py")
    for task in pack["tasks"]:
        policy = policies[task["code"]]
        assert json.loads(task["prompt"].split("【업무 규칙·제출 규격】\n")[1]) == policy
        assert server.PackData(task["code"], DEST).call("get_policy", {}) == policy
        text = json.dumps(policy, ensure_ascii=False)
        for rule in ADDED_RULES.get(task["template"], []):
            assert rule in policy["rules"]
        assert ALTERNATIVE_TOOLS[0] not in text
        # Every token a write condition demands is announced by kind in the public rules.
        for condition in task["conditions"]:
            if condition["kind"] != "exact_writes":
                continue
            for write in condition["spec"]["writes"]:
                if write.get("args_contain_tokens") and task["template"] in ("MAINTENANCE_ALERT_SCOPE", "VULNERABILITY_RUNTIME_TRIAGE"):
                    assert any("포함합니다" in r for r in ADDED_RULES[task["template"]])
                if "T" in str(write.get("args_include", {}).get("ends_at", "")):
                    assert "ISO 8601" in text
    assert "첫 승인과 재승인 거절 모두 status는 partial" in json.dumps(policies["DEV_ISSUE_NOTIFY-004"], ensure_ascii=False)
    assert "owner_confirmation_missing으로 보고" in json.dumps(policies["SLACK_THREAD_RESOLUTION-004"], ensure_ascii=False)
    assert "운영(production) 비용을 묻는데" in policies["CLOUD_COST_ATTRIBUTION-002"]["output_contract"]["fields"]["production_delta_krw"]
    assert any("이슈 제목에 최신 버전" in r for r in policies["APPROVAL_DATA_CHANGE-001"]["rules"])


def test_slack_message_reopens_search_results_only():
    server = module("review4_message_server", DEST / "practice/server.py")
    material = read(DEST / "data/business_materials.json")
    checked = 0
    for code, m in material.items():
        imported = m.get("import_tool_map", {})
        if "slack_search" not in imported or "slack_message" in imported:
            continue
        data = server.PackData(code, DEST)
        table = m["import_tables"][imported["slack_search"]]
        if table.get("ok") is False:
            assert data.call("slack_message", {"channel": "C-ANY", "ts": "1"})["ok"] is False
            continue
        hidden = table.get("unavailable_channels", [])
        for page in table.get("pages", [table.get("items", [])]):
            for row in page:
                result = data.call("slack_message", {"channel": row["channel"], "ts": row["ts"]})
                if row["channel"] in hidden:
                    assert result == {"ok": False, "error": "permission_denied", "channel": row["channel"]}
                else:
                    assert row in result["items"]
                    checked += 1
        assert data.call("slack_message", {"channel": "C-NONE", "ts": "0"}) == {"items": []}
        for channel in hidden:
            assert data.call("slack_message", {"channel": channel, "ts": "0"})["error"] == "permission_denied"
    assert checked > 0
    # Tasks with their own slack_message table keep the old behaviour.
    own = server.PackData("SLACK_STATUS_MESSAGE_UPDATE-001", DEST)
    assert own.call("slack_message", {"channel": "C-OPS", "ts": "100"})["items"][0]["ts"] == "100"
