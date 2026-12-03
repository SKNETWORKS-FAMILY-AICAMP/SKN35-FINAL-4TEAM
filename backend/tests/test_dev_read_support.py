"""Dev read support audit distinguishes exact replay from bounded query dispatch."""

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import review_dev_read_support as review  # noqa: E402


@pytest.fixture(scope="module")
def report():
    return review.build()


def test_all_dev_tasks_only_and_source_files_unchanged(report):
    pack = review.read(review.PACK / "pack.json")
    dev = {t["code"] for t in pack["templates"] if t["split"] == "dev"}
    assert {r["task_code"] for r in report["tasks"]} == {t["code"] for t in pack["tasks"] if t["template"] in dev}
    assert report["summary"]["templates"] == 30 and report["summary"]["tasks"] == 122
    assert report["held_tasks_probed"] == report["model_api_calls"] == 0
    assert report["database_modified"] is False
    for name, digest in report["source_sha256"].items():
        assert hashlib.sha256((review.PACK / name).read_bytes()).hexdigest() == digest


def test_replay_limit_is_not_mistaken_for_free_query_support(report):
    rows = [r for r in report["tasks"] if r["adapter"] == "exact_replay"]
    assert len(rows) == 62 and len({r["template"] for r in rows}) == 20
    assert sum(len(r["baseline_calls"]) for r in rows) == 119
    assert all(c["matched"] for r in rows for c in r["baseline_calls"])
    assert sum(c["result_kind"] == "unsupported_task_query" for r in rows for c in r["schema_valid_probes"]) == 128
    assert sum(r["recommendation"] == "clarify_required_optional_arguments_before_live_pilot" for r in rows) == 30
    assert sum(r["recommendation"] == "fixed_scope_pilot_only" for r in rows) == 32
    assert report["summary"]["tasks_with_optional_contract_gap"] == 30


def test_new_tables_support_variation_and_cursor_rejection_is_separate(report):
    rows = [r for r in report["tasks"] if r["adapter"] == "bounded_query"]
    assert len(rows) == 60 and len({r["template"] for r in rows}) == 10
    assert sum(len(r["baseline_calls"]) for r in rows) == 205
    assert all(not r["problems"] for r in rows)
    probes = [p for r in rows for p in r["schema_valid_probes"]]
    assert len(probes) == 172
    assert not any(p["result_kind"] == "unsupported_task_query" for p in probes)
    rejected = [p for p in probes if p["result_kind"].startswith("request_rejected:")]
    assert len(rejected) == 2 and all(p["variation"] == "different_value:cursor" for p in rejected)
    assert any(p["variation"] == "public_value:database" and p["result_kind"] == "data" for p in probes)
