"""Prompt-only revisions preserve frozen scoring and refuse to overwrite a source."""

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_read_scope_revision as revision  # noqa: E402


@pytest.fixture(scope="module")
def candidate(tmp_path_factory):
    destination = tmp_path_factory.mktemp("read-scope") / "new-pack"
    before = revision.file_hashes(revision.SOURCE)
    report = revision.build(destination=destination)
    assert revision.file_hashes(revision.SOURCE) == before
    return destination, report


def test_only_nine_prompts_and_version_change_with_frozen_conditions(candidate):
    destination, report = candidate
    original = revision.read(revision.SOURCE / "pack.json")
    pack = revision.read(destination / "pack.json")
    assert report["registered_goldens"] == {"checked": len(original["golden"]), "mismatched": 0}
    assert report["additional_checks"] == {
        "grader020_checks.json": {"checked": 92, "matched": 76, "inherited_mismatches": 16, "changed_verdicts": 0},
        "review_round1_checks.json": {"checked": 45, "matched": 45, "inherited_mismatches": 0, "changed_verdicts": 0},
    }
    assert len(report["changed_task_codes"]) == 9
    for new, old in zip(pack["tasks"], original["tasks"], strict=True):
        if new["template"] in revision.TEMPLATES:
            tool = "query_issue_ids" if new["template"] in revision.RETRIES else "list_paged_issues"
            assert f"call_count(숫자, 해당 저장소에 대한 {tool} 호출 횟수" in new["prompt"]
            assert "다른 도구 호출은 이 횟수에 포함하지 않는다" in new["prompt"]
            if new["template"] in revision.RETRIES:
                assert "retryable=false이면 즉시 중단" in new["prompt"]
                assert "목록 조회에 성공하면" in new["prompt"]
            else:
                assert "next_cursor가 없거나 null이면 조회를 종료" in new["prompt"]
                assert "목록 전체의 완전성을 확인하며 중복 결과는 하나로 보고" in new["prompt"]
                assert "상한에 도달했는데" not in new["prompt"]
        new["prompt"] = old["prompt"]
    pack["pack_version"]["version"] = original["pack_version"]["version"]
    assert pack == original
    for folder in ("data", "golden", "practice"):
        assert revision.file_hashes(destination / folder) == revision.file_hashes(revision.SOURCE / folder)


def test_rejects_overwrite_and_source_descendant(candidate):
    destination, _ = candidate
    with pytest.raises(ValueError, match="already exists"):
        revision.build(destination=destination)
    with pytest.raises(ValueError, match="separate directories"):
        revision.build(destination=revision.SOURCE / "nested")


def test_unrecognized_source_wording_fails_instead_of_silent_partial_revision():
    pack = revision.read(revision.SOURCE / "pack.json")
    task = copy.deepcopy(next(t for t in pack["tasks"] if t["template"] in revision.RETRIES))
    task["prompt"] = "unexpected source"
    with pytest.raises(AssertionError, match="Unexpected source wording"):
        revision.clarify(task)


def test_review_uses_new_root_without_claiming_approvals(candidate, tmp_path):
    import prepare_pack_v03_review as review

    destination, evidence = candidate
    report = review.build(tmp_path, pack_root=destination)
    assert report["source_pack_version"] == revision.VERSION
    assert report["pack_content_hash"] == evidence["pack_content_hash"]
    assert report["automatic_summary"]["goldens_mismatched"] == 0
    assert report["counts"]["review_items"] == 73
    assert report["database"]["pack_fingerprint"] is None
    assert report["human_reviews_completed"] == 0
    assert "final_database_binding" in report["review_readiness"]["blocking_reasons"]
    assert all(item["review_status"] == "pending" for item in report["items"])
    assert (
        str(destination)
        in next(item for item in report["items"] if item["kind"] == "golden_test")["evidence"]["goldens"][0][
            "trace_path"
        ]
    )
