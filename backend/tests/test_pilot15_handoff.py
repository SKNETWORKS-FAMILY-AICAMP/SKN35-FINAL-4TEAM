"""Pilot coverage and judge provenance; no network, providers or DB."""

# ruff: noqa: E402
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from inspect_judge_configuration import inspect
from prepare_dev8_pilot15 import PACK, SELECTION
from revise_pack_v03 import read

from slotagent.common import contracts


def test_fifteen_unique_development_types_and_requested_cases():
    pack = read(PACK / "pack.json")
    tasks = {t["code"]: t for t in pack["tasks"]}
    templates = {t["code"]: t for t in pack["templates"]}
    codes = [c for c, _ in SELECTION]
    assert len(set(codes)) == len({tasks[c]["template"] for c in codes}) == 15
    assert all(templates[tasks[c]["template"]]["split"] == "dev" for c in codes)
    assert "CLOUD_COST_ATTRIBUTION-002" in codes and "SCHEDULED_JOB_MISSING_RUN-003" in codes


def test_capability_examples_are_in_review3_inventory():
    tools = {t["name"] for t in read(PACK / "practice/servers.json")["tools"]}
    text = (ROOT / "docs/capabilities.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith(("| `slotagent.operations.read`", "| `slotagent.records.read`")):
            examples = line.split("|")[-2]
            names = [word for i, word in enumerate(examples.split('`')) if i % 2]
            assert names and set(names) <= tools


def test_judge_baseline_and_runtime_constants_are_supported():
    value = inspect(False)
    baseline = value["documented_baseline"]
    contracts.validate("grading", baseline["judge_settings"], part="judge_settings")
    assert baseline["judge_model"] == "gpt-4.1-mini"
    assert baseline["judge_settings"]["grounded_model"] == "gpt-4.1"
    assert baseline["judge_settings"]["rubric_version"] == "rc-1.15"
    assert value["runtime_call_constants"] == {"max_tokens": 1200, "max_api_retries": 0, "timeout_sec": 60}
    assert value["database"]["status"] == "not_requested"
    assert value["database_written"] is False and value["paid_model_calls"] == 0
