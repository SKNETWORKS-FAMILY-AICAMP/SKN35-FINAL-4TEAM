"""PYTEST_DONT_REWRITE: keep private acceptance traces out of failure diagnostics."""

import copy
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import apply_pack_grader020 as integration  # noqa: E402


def test_condition_application_is_idempotent_and_registers_exact_retry_counts():
    pack = integration.read(integration.PACK / "pack.json")
    sources = {s["id"]: s for s in integration.read(integration.PACK / "data/write_scenarios.json")["cases"]}
    before = copy.deepcopy(pack)
    assert len(integration.apply_conditions(pack, sources)) == 15
    assert pack == before
    for template, expected in integration.COUNTS.items():
        tasks = sorted((t for t in pack["tasks"] if t["template"] == template), key=lambda t: t["code"])
        specs = [next(c["spec"] for c in t["conditions"] if c["kind"] == "calls") for t in tasks]
        assert tuple(s["min"] for s in specs) == tuple(s["max"] for s in specs) == expected
    pages = [t for t in pack["tasks"] if t["template"] == "PAGINATED_ISSUES_COMPLETE"]
    assert all(next(c["spec"] for c in t["conditions"] if c["kind"] == "calls")["cursor"] == {"arg": "cursor", "next": "next_cursor"} for t in pages)


def test_representative_negatives_are_registered_and_older_cases_preserved():
    pack = integration.read(integration.PACK / "pack.json")
    manifest = integration.read(integration.PACK / "reference/grader020_checks.json")
    assert len(manifest["cases"]) == 87 and len(manifest["preserved_registrations"]) == 5
    registered = {g["trace"] for g in pack["golden"]}
    assert sum(c["trace"] in registered for c in manifest["cases"]) == 15
    cases = Counter(c["case"] for c in manifest["cases"])
    assert cases["one_required_label_missing"] == 6
    assert cases["over_call_limit_forged_count"] == 9
    assert all(cases[k] == 3 for k in ("wrong_cursor", "missing_next_cursor", "call_after_last_page"))
    assert all(not c["expected"]["success"] for c in manifest["cases"] if c["case"] in {"one_required_label_missing", "wrong_cursor", "missing_next_cursor", "call_after_last_page"})


def test_registration_uses_a_distinct_version_and_keeps_local_version():
    source = {"pack_version": {"version": "v0.3"}}
    assert integration.registration_pack(source)["pack_version"]["version"] == "v0.3-grader020"
    assert source["pack_version"]["version"] == "v0.3"


def test_public_aggregate_has_only_type_and_counts():
    rows = [{"template": "type", "matched": True, "expected_success": False},
            {"template": "type", "matched": False, "expected_success": True}]
    assert integration.aggregate(rows) == [{"template": "type", "checked": 2, "matched": 1, "mismatched": 1}]
