"""v0.5-350-1223-draft: ten harder dev tasks and two cost guidance lines; everything else equals 1222."""

# ruff: noqa: E402
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350_harder import COST, DEST, SOURCE, build, full_answer
from check_split_overlap import overlaps
from pack350_harder_tasks import COST_RULES, DIFFICULTY, tasks
from revise_pack_v03 import final_expectation, read

from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

pytestmark = pytest.mark.skipif(not DEST.exists(), reason="draft not built")
SPECS = tasks()


@pytest.fixture(scope="module")
def packs():
    new, _, goldens = read_pack(DEST)
    return read(SOURCE / "pack.json"), new, goldens


def by_code(rows):
    return {r["code"]: r for r in rows}


def test_same_types_tasks_and_split_only_dev_tasks_changed(packs):
    old, new, _ = packs
    assert len(new["templates"]) == 70 and len(new["tasks"]) == 350 and len(new["golden"]) == 740
    assert [(t["code"], t["split"]) for t in new["templates"]] == [(t["code"], t["split"]) for t in old["templates"]]
    assert [t["code"] for t in new["tasks"]] == [t["code"] for t in old["tasks"]]
    before, split = by_code(old["tasks"]), {t["code"]: t["split"] for t in new["templates"]}
    changed = {t["code"] for t in new["tasks"] if t != before[t["code"]]}
    cost = {t["code"] for t in new["tasks"] if t["template"] == COST}
    assert changed == set(SPECS) | cost and len(changed) == 15
    assert {split[c.rsplit("-", 1)[0]] for c in changed} == {"dev"}
    for name in ("business_materials.json", "operating_policies.json"):
        a, b = read(SOURCE / "data" / name), read(DEST / "data" / name)
        assert {c for c in b if a[c] != b[c]} == (set(SPECS) if name.startswith("business") else changed)


def test_cost_tasks_only_gain_the_two_guidance_lines(packs):
    old, new, _ = packs
    before = by_code(old["tasks"])
    for task in (t for t in new["tasks"] if t["template"] == COST):
        previous = before[task["code"]]
        assert {k for k in task if task[k] != previous[k]} == {"prompt"}
        rules = json.loads(task["prompt"].split("】\n", 1)[1])["rules"]
        assert rules[1:3] == COST_RULES
        assert [r for r in rules if r not in COST_RULES] == json.loads(previous["prompt"].split("】\n", 1)[1])["rules"]


def test_prompts_publish_the_policy_and_hashes_match(packs):
    _, new, _ = packs
    materials, policies = read(DEST / "data/business_materials.json"), read(DEST / "data/operating_policies.json")
    manifest, report = read(DEST / "practice/servers.json"), read(DEST / "reference/harder_tasks.json")
    assert manifest["fixture_hash"] == canonical_hash({"materials": materials, "policies": policies}) == report["fixture_hash"]
    assert pack_content_hash(new) == report["pack_content_hash"] == read(DEST / "reference/rebuild_checks.json")["pack_content_hash"]
    for task in new["tasks"]:
        if task["code"] in SPECS:
            request, _, text = task["prompt"].partition("\n\n【업무 규칙·제출 규격】\n")
            assert request == SPECS[task["code"]]["request"] and json.loads(text) == policies[task["code"]]


def test_expected_values_are_the_answers_recomputed_from_records(packs):
    # tasks() recomputes every answer from the records and rejects a trap that equals the answer.
    for code, spec in SPECS.items():
        task = by_code(packs[1]["tasks"])[code]
        graded = {c["spec"]["key"]: c["spec"]["expected"] for c in task["conditions"] if c["kind"] == "info"}
        assert graded == full_answer(spec) and len(spec["wrong_answers"]) >= 2
    assert {s["template"] for s in SPECS.values()} == set(DIFFICULTY) and len(SPECS) == 10


def test_service_and_repository_are_both_named_when_deployments_are_needed(packs):
    for spec in SPECS.values():
        if "list_deployments" in spec["tables"]:
            for target in spec["context"].get("targets", [spec["context"]]):
                assert target["service"] in spec["request"] and target["repo"] in spec["request"]


def test_no_more_utc_times_than_in_the_first_round():
    # The judge misreads mixed time zones, so difficulty must come from more targets and steps (①② 12/20).
    first = {"INCIDENT_TIMELINE-X001": 3, "INCIDENT_TIMELINE-X004": 4, "INCIDENT_RECOVERY_EVIDENCE-X001": 2, "INCIDENT_RECOVERY_EVIDENCE-X003": 2,
             "CONFIG_OVERRIDE_PRECEDENCE-X001": 1, "CONFIG_OVERRIDE_PRECEDENCE-X004": 1, "CONFIRMED_RELEASE_SHARE-X001": 1, "CONFIRMED_RELEASE_SHARE-X002": 1,
             "ERROR_COUNTS_BEFORE_AFTER-X001": 5, "ERROR_COUNTS_BEFORE_AFTER-X004": 4}
    for code, spec in SPECS.items():
        tables = {k: v for k, v in spec["tables"].items() if k != "slack_message"}   # the same messages again
        assert len(re.findall(r'\d\dZ"', json.dumps(tables))) <= first[code], code


def test_each_shared_service_gets_its_own_message_and_approval(packs):
    found = by_code(packs[1]["tasks"])
    for code, count in (("CONFIRMED_RELEASE_SHARE-X001", 2), ("CONFIRMED_RELEASE_SHARE-X002", 1)):
        task, spec = found[code], SPECS[code]
        shared = [k for k, v in spec["answer"].items() if v == "shared"]
        writes = next(c["spec"]["writes"] for c in task["conditions"] if c["kind"] == "exact_writes")
        assert len(shared) == count == len(writes) == len(task["confirmation"]["responses"])
        assert {w["args_include"]["channel"] for w in writes} == {f"{spec['context']['targets'][0]['channel'].rsplit('-', 1)[0]}-{k.removeprefix('result_')}" for k in shared}


def test_goldens_keep_their_expectation(packs):
    _, new, goldens = packs
    tools, found = read(DEST / "practice/servers.json")["tools"], by_code(new["tasks"])
    for golden, trace in goldens:
        if golden["template"] in {*DIFFICULTY, COST}:
            assert final_expectation(found[golden["task_code"]], trace, tools) == golden["expected"], golden["trace"]


def test_right_solutions_pass_and_every_misreading_fails():
    results = read(DEST / "reference/harder_tasks.json")["cases"]
    assert all(r["success"] is r["expected"] for r in results)
    for code, spec in SPECS.items():
        labels = {r["case"]: r["expected"] for r in results if r["task_code"] == code}
        assert sum(labels.values()) >= 1 and set(spec["traps"]) <= {k for k, right in labels.items() if not right}


def test_no_tool_response_is_shared_with_held():
    assert overlaps(DEST) == []


def test_server_pages_and_reopens_slack_messages():
    spec = importlib.util.spec_from_file_location("harder_server", DEST / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    data = server.PackData("INCIDENT_TIMELINE-X004", DEST)
    first = data.call("slack_search", {"query": "INC-X1177"})
    second = data.call("slack_search", {"query": "INC-X1177", "cursor": first["next_cursor"]})
    third = data.call("slack_search", {"query": "INC-X1177", "cursor": second["next_cursor"]})
    assert [r["id"] for r in first["items"]] == ["s-73", "s-76"] and third["next_cursor"] is None
    assert {r["id"] for r in second["items"]} == {"s-69", "s-66", "s-81"} and {r["id"] for r in third["items"]} == {"s-78", "s-84"}
    assert data.call("slack_message", {"ts": "1767.66"})["items"][0]["id"] == "s-66"


def test_existing_folder_is_never_overwritten():
    with pytest.raises(ValueError, match="fresh separate destination"):
        build(DEST)
