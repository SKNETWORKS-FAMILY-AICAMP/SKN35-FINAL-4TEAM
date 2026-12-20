"""Last difficulty revision: independently hand-counted windows, scope and negative paths."""

# ruff: noqa: E402
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pack350_final_counts import DEST, SOURCE, build
from pack350_final_counts import CODES, EXCLUSION_RULES, final_policy, specs
from pack350_held_status import RULE, STATUS, TEMPLATE
from revise_pack_v03 import read

from slotagent.common.checks import requires_truth_judge
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash


def independent_counts(spec):
    """Clip windows, subtract merged intervals, then count records in remaining segments."""
    runs = sorted((r for r in spec["tables"]["list_deployments"]["items"] if r["environment"] == "production"),
                  key=lambda r: datetime.fromisoformat(r["finished_at"]))
    quiet = sorted((datetime.fromisoformat(r["start_at"]), datetime.fromisoformat(r["end_at"]))
                   for r in spec["tables"]["list_change_events"]["items"] if r["approved"] is True
                   and r["service_id"] == spec["context"]["service"] and r["environment"] == "production")
    merged = []
    for left, right in quiet:
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], right))
        else:
            merged.append((left, right))

    def remaining(left, right):
        segments = [(left, right)]
        for start, end in merged:
            clipped = []
            for a, b in segments:
                if b <= start or end <= a:
                    clipped.append((a, b))
                else:
                    if a < start:
                        clipped.append((a, start))
                    if end < b:
                        clipped.append((end, b))
            segments = clipped
        return sum(r["service"] == spec["context"]["service"] and any(a <= datetime.fromisoformat(r["at"]) < b for a, b in segments)
                   for r in spec["tables"]["list_error_events"]["items"])

    rows = []
    for run in runs:
        if run["status"] != "success":
            continue
        at = datetime.fromisoformat(run["finished_at"])
        half = min([timedelta(minutes=30), *[abs(datetime.fromisoformat(r["finished_at"]) - at) for r in runs if r is not run]])
        rows.append((remaining(at - half, at), remaining(at, at + half)))
    return rows


@pytest.mark.parametrize(("code", "hand_counts"), [
    (CODES[0], [(0, 5), (3, 1), (1, 3), (2, 3)]),
    (CODES[1], [(0, 4), (4, 0), (1, 7), (7, 3)]),
])
def test_answers_agree_with_hand_count_and_independent_interval_subtraction(code, hand_counts):
    spec = specs()[code]
    assert independent_counts(spec) == hand_counts
    assert [after - before for before, after in hand_counts] == spec["answer"]["delta_counts"]
    assert len(spec["answer"]["deployment_ids"]) == 4
    assert all(rule in final_policy()["rules"] for rule in EXCLUSION_RULES)


def test_two_dev_tasks_and_uniform_held_status_only_changed_and_old_pack_is_preserved():
    old, new = read(SOURCE / "pack.json"), read(DEST / "pack.json")
    before = {t["code"]: t for t in old["tasks"]}
    held = {t["code"] for t in new["tasks"] if t["template"] == TEMPLATE}
    assert len(held) == 5
    assert {t["code"] for t in new["tasks"] if t != before[t["code"]]} == set(CODES) | held
    for task in new["tasks"]:
        if task["code"] in held:
            assert {k for k in task if task[k] != before[task["code"]][k]} == {"prompt"}
    assert [(t["code"], t["split"]) for t in old["templates"]] == [(t["code"], t["split"]) for t in new["templates"]]
    assert len(new["tasks"]) == 350 and len(new["golden"]) == 740
    for name in ("business_materials.json", "operating_policies.json"):
        a, b = read(SOURCE / "data" / name), read(DEST / "data" / name)
        assert {k for k in a if a[k] != b[k]} == (set(CODES) if name == "business_materials.json" else set(CODES) | held)
    assert pack_content_hash(old) == "sha256:1072d574eff6c60dc79f31aae6c8b75b0aa210100ae75ad6c6197180c9414138"


def test_current_hashes_truth_routing_and_all_counterexamples():
    pack, report = read(DEST / "pack.json"), read(DEST / "reference/final_counts.json")
    assert pack_content_hash(pack) == report["pack_content_hash"]
    assert report["fixture_hash"] == canonical_hash({"materials": read(DEST / "data/business_materials.json"),
                                                    "policies": read(DEST / "data/operating_policies.json")})
    assert report["goldens"] == 740 and report["reference_checks"] == 1020 and report["split_overlap"] == []
    assert len(report["changed_tasks"]) == 7
    assert report["difficulty_changed_tasks"] == report["model_rerun_tasks"] == list(CODES)
    for code in CODES:
        task = next(t for t in pack["tasks"] if t["code"] == code)
        assert not requires_truth_judge(task["conditions"])
        cases = [r for r in report["cases"] if r["task_code"] == code]
        assert all(c["success"] is c["expected"] for c in cases)
        assert any(c["case"] == "without_list_change_events" and not c["success"] for c in cases)
        assert any(c["case"] == "other_order_and_filters" and c["success"] for c in cases)


def test_existing_destination_is_not_overwritten():
    with pytest.raises(ValueError, match="fresh separate destination"):
        build(DEST)


def test_held_status_clarification_is_uniform_and_preserves_golden_answers_and_evidence():
    old, new = read(SOURCE / "pack.json"), read(DEST / "pack.json")
    before = {t["code"]: t for t in old["tasks"]}
    policies = read(DEST / "data/operating_policies.json")
    codes = [t["code"] for t in new["tasks"] if t["template"] == TEMPLATE]
    assert len(codes) == 5
    assert all(policies[c] == policies[codes[0]] for c in codes)
    assert policies[codes[0]]["rules"].count(RULE) == 1
    assert policies[codes[0]]["output_contract"]["fields"]["status"] == STATUS
    for task in new["tasks"]:
        if task["code"] in codes:
            assert task["conditions"] == before[task["code"]]["conditions"]
    assert [g for g in new["golden"] if g["task_code"] in codes] == [g for g in old["golden"] if g["task_code"] in codes]
    for g in new["golden"]:
        if g["task_code"] in codes:
            assert (DEST / g["trace"]).read_bytes() == (SOURCE / g["trace"]).read_bytes()
