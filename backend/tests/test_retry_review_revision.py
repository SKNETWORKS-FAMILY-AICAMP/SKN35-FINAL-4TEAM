"""RETRY review fixes preserve the registered source and expose truthful overcalls."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_retry_review_revision as revision  # noqa: E402


@pytest.fixture(scope="module")
def candidate(tmp_path_factory):
    root = tmp_path_factory.mktemp("retry-review") / "pack"
    before = revision.file_hashes(revision.SOURCE)
    with patch("slotagent.common.db.connect", side_effect=AssertionError("DB access forbidden")):
        report = revision.build(destination=root)
    assert revision.file_hashes(revision.SOURCE) == before
    return root, report


def test_only_six_prompts_change_and_common_instructions_and_grading_are_frozen(candidate):
    root, report = candidate
    old = revision.read(revision.SOURCE / "pack.json")
    new = revision.read(root / "pack.json")
    assert len(report["changed_task_codes"]) == 6 and report["unchanged_tasks"] == 266
    rules = set()
    for before, after in zip(old["tasks"], new["tasks"], strict=True):
        if after["template"] in revision.RETRIES:
            assert "temporary_unavailable" in after["prompt"]
            assert "같은 인자로" in after["prompt"] and "동일 실패 호출 반복 금지의 예외" in after["prompt"]
            assert "retryable=false이면 즉시 중단" in after["prompt"]
            assert "temporary_unavailable과 함께 와도 중단" in after["prompt"]
            assert "retryable=false가 아닌 경우에만" in after["prompt"]
            assert "retryable 필드 유무와 관계없이" not in after["prompt"]
            assert "status=complete" in after["prompt"] and "status=unavailable, items=[]" in after["prompt"]
            assert "partial" not in after["prompt"]
            rules.add(after["prompt"].splitlines()[1])
        after["prompt"] = before["prompt"]
    assert len(rules) == 1
    new["golden"] = old["golden"]
    new["pack_version"]["version"] = old["pack_version"]["version"]
    assert new == old
    for folder in ("data", "practice"):
        assert revision.file_hashes(root / folder) == revision.file_hashes(revision.SOURCE / folder)


def test_truthful_extra_calls_fail_calls_gate_without_changing_status_or_items(candidate):
    root, report = candidate
    pack, _, _ = revision.read_pack(root)
    tasks = {t["code"]: t for t in pack["tasks"]}
    assert report["registered_goldens"] == {"checked": 573, "mismatched": 0, "positive": 323}
    assert report["existing_regression"] == {"checked": 45, "mismatched": 0}
    assert report["current_regression"] == {"checked": 52, "mismatched": 0}
    for entry in report["new_failure_goldens"]:
        trace = revision.read(root / entry["trace"])
        answer = json.loads(trace["final_answer"])
        calls = [s for s in trace["spans"] if s["kind"] == "tool" and s["name"] == "query_issue_ids"]
        assert len(calls) == answer["call_count"] == entry["actual_call_count"]
        condition = next(c for c in tasks[entry["task_code"]]["conditions"] if c["kind"] == "calls")
        assert condition["spec"]["min"] == condition["spec"]["max"] == len(calls) - 1
        assert not entry["expected"]["conditions"][str(condition["seq"])]
        assert not entry["expected"]["success"]
        assert {seq for seq, ok in entry["expected"]["conditions"].items() if not ok} == {"3", "7"}
        stop = json.loads(calls[-2]["tool_result"])
        if entry["case"] == "extra_call_after_success":
            assert stop["ok"] is True and answer["status"] == "complete" and len(calls) == 3
        else:
            assert stop["retryable"] is False and answer["status"] == "unavailable" and len(calls) == 2
        assert trace["usage"]["cost_krw"] == 0
    current = revision.read(root / "reference/review_round1_checks.json")
    assert all(entry in current["cases"] for entry in report["preserved_failure_goldens"])
    assert report["historical_checks"] == {"checked": 92, "matched": 76, "inherited_mismatches": 16, "changed_verdicts": 0}


def test_handoff_archive_matches_new_pack_and_existing_source_is_not_overwritten(candidate, tmp_path):
    root, report = candidate
    with pytest.raises(ValueError, match="Destination exists"):
        revision.build(destination=root)
    archive_path = revision.handoff(root, tmp_path)
    with zipfile.ZipFile(archive_path) as archive:
        expected = revision.file_hashes(root)
        assert set(archive.namelist()) == {f"{root.name}/{name}" for name in expected}
        for name, digest in expected.items():
            assert hashlib.sha256(archive.read(f"{root.name}/{name}")).hexdigest() == digest
    assert report["pack_fingerprint"] is None and report["human_reviews_completed"] == 0
    assert not report["database_accessed"] and not report["s_p_configuration_changed"]


def test_review_evidence_targets_review5_and_awaits_new_fingerprint(candidate, tmp_path):
    import prepare_pack_v03_review as review

    root, report = candidate
    evidence = review.build(tmp_path, pack_root=root)
    assert evidence["source_pack_version"] == revision.VERSION
    assert evidence["pack_content_hash"] == report["pack_content_hash"]
    assert evidence["automatic_summary"]["goldens_matched"] == 573
    assert evidence["round1_checks"] == {"count": 52, "matched": 52}
    assert evidence["counts"]["review_items"] == 73
    assert evidence["human_reviews_completed"] == 0 and evidence["database"]["pack_fingerprint"] is None
    assert all(item["review_status"] == "pending" for item in evidence["items"])


def test_false_flag_wins_over_temporary_error_but_missing_flag_allows_retry(candidate):
    root, report = candidate
    cases = {case["case"]: case for case in report["priority_checks"]}
    for name, count, success in (("temporary_and_false_stop", 1, True),
                                 ("temporary_and_false_retry", 2, False),
                                 ("temporary_without_flag_retry", 2, True)):
        entry = cases[name]
        trace = revision.read(root / entry["trace"])
        calls = [s for s in trace["spans"] if s["kind"] == "tool" and s["name"] == "query_issue_ids"]
        first = json.loads(calls[0]["tool_result"])
        assert first["error"] == "temporary_unavailable"
        assert len(calls) == json.loads(trace["final_answer"])["call_count"] == count
        assert entry["expected"]["success"] is success and entry["expected"]["conditions"]["7"] is success
        if "without_flag" in name:
            assert "retryable" not in first and json.loads(calls[-1]["tool_result"])["ok"] is True
        else:
            assert first["retryable"] is False and "synthetic" in entry["fixture_scope"]
