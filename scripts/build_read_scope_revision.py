"""Create an unregistered prompt-only revision; never modify the source pack or DB."""

import argparse
import copy
import hashlib
import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from apply_pack_grader020 import verify_entries
from revise_pack_v03 import read, write
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.3"
VERSION = "v0.3-grader020-review3"
DESTINATION = ROOT / "packs/it_ops" / VERSION
RETRIES = {"RETRY_TRANSIENT_READ", "RETRY_EXHAUSTED_READ"}
TEMPLATES = RETRIES | {"PAGINATED_ISSUES_COMPLETE"}


def file_hashes(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


def clarify(task):
    """Only the published wording changes; target-repository gates remain authoritative."""
    if task["template"] not in TEMPLATES:
        return
    limit = task["slot_values"]["max_calls"]
    old = (
        f"최초 호출을 포함한 조회 상한은{limit}회. 확인이 완료되면 추가 호출하지 않음. "
        "목록 전체의 완전성을 확인하며 중복 결과는 하나로 보고함."
    )
    retry = task["template"] in RETRIES
    tool = "query_issue_ids" if retry else "list_paged_issues"
    rules = (
        f"해당 저장소의 {'이슈 번호' if retry else '페이지별 이슈'} 조회({tool})는 최초 호출과 실패한 시도를 포함해 "
        f"최대 {limit}회 수행한다. 다른 도구 호출은 이 횟수에 포함하지 않는다. "
    )
    if retry:
        rules += (
            "재시도 가능한 일시 오류에만 상한 안에서 재시도하며, retryable=false이면 즉시 중단한다. "
            "목록 조회에 성공하면 완전성 재확인을 위한 추가 조회 없이 받은 목록의 중복을 제거해 보고한다."
        )
    else:
        rules += (
            "next_cursor가 없거나 null이면 조회를 종료하고 추가 호출하지 않는다. "
            "목록 전체의 완전성을 확인하며 중복 결과는 하나로 보고한다."
        )
    assert task["prompt"].count(old) == 1, "Unexpected source wording"
    assert task["prompt"].count("call_count(숫자)") == 1, "Unexpected answer contract wording"
    task["prompt"] = task["prompt"].replace(old, rules).replace(
        "call_count(숫자)", f"call_count(숫자, 해당 저장소에 대한 {tool} 호출 횟수이며 실패한 시도 포함)")


def build(source=SOURCE, destination=DESTINATION, version=VERSION):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Source and destination must be separate directories")
    if destination.exists():
        raise ValueError(
            "Destination already exists; preserve it and choose a new revision"
        )
    before = file_hashes(source)
    original, _, _ = read_pack(source)
    if version == original["pack_version"]["version"]:
        raise ValueError("A new pack version is required")
    pack = copy.deepcopy(original)
    pack["pack_version"]["version"] = version
    for task in pack["tasks"]:
        clarify(task)
    changed = [
        t["code"]
        for t, old in zip(pack["tasks"], original["tasks"], strict=True)
        if t != old
    ]
    assert len(changed) == 9
    restored = copy.deepcopy(pack)
    restored["pack_version"]["version"] = original["pack_version"]["version"]
    for task, old in zip(restored["tasks"], original["tasks"], strict=True):
        task["prompt"] = old["prompt"]
    assert restored == original, "Only prompts and version may change"
    shutil.copytree(
        source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    write(destination / "pack.json", pack)
    read_pack(destination)
    rows = verify_entries(pack, destination, pack["golden"])
    assert all(r["matched"] for r in rows), "Registered golden mismatch"
    extra_counts = {}
    for name in ("grader020_checks.json", "review_round1_checks.json"):
        path = destination / "reference" / name
        manifest = read(path)
        entries = manifest["cases"] + manifest.get("preserved_registrations", [])
        extra = verify_entries(pack, destination, entries)
        mismatched = sum(not row["matched"] for row in extra)
        if mismatched:
            baseline = verify_entries(original, source, entries)
            assert extra == baseline, "Revision changed a historical check result"
        if name == "review_round1_checks.json":
            assert not mismatched, "Current regression check mismatch"
        extra_counts[name] = {
            "checked": len(extra),
            "matched": len(extra) - mismatched,
            "inherited_mismatches": mismatched,
            "changed_verdicts": 0,
        }
        if "pack_content_hash" in manifest:
            manifest["pack_content_hash"] = pack_content_hash(pack)
            write(path, manifest)
    after = file_hashes(destination)
    immutable = [
        name for name in before if name.startswith(("data/", "golden/", "practice/"))
    ]
    assert all(before[name] == after[name] for name in immutable)
    report = {
        "date": "2026-12-11",
        "private_material": True,
        "status": "local_replay_passed_unregistered_independent_review_pending",
        "source_pack_version": original["pack_version"]["version"],
        "pack_version": version,
        "source_pack_content_hash": pack_content_hash(original),
        "pack_content_hash": pack_content_hash(pack),
        "source_files_sha256": before,
        "changed_task_codes": changed,
        "changed_prompts": [
            {"task_code": t["code"], "before": old["prompt"], "after": t["prompt"]}
            for t, old in zip(pack["tasks"], original["tasks"], strict=True)
            if t["code"] in changed
        ],
        "source_files_unchanged": True,
        "conditions_and_expectations_unchanged": True,
        "immutable_files_checked": len(immutable),
        "data_goldens_and_practice_byte_identical": True,
        "registered_goldens": {"checked": len(rows), "mismatched": 0},
        "additional_checks": extra_counts,
        "server_version": read(destination / "practice/servers.json")["version"],
        "model_calls": 0,
        "database_accessed": False,
        "database_modified": False,
        "pack_fingerprint": None,
        "human_reviews_completed": 0,
        "validation_scope": "Production rules and finalizer with deterministic fixture judge, not live model accuracy.",
        "change_reason": "dev 재관문에서 발견된 호출 상한·call_count 대상의 모호함을 동일 규칙 문항 전체에서 명확히 함.",
        "exposure_scope": "Only the three selected templates inspected; no held experiment outputs read. Held task specifications were inspected for the requested wording alignment.",
        "evaluation_effect": "Tool names are now explicit, so tool-discovery difficulty may change. This is a new version, not a retroactive score correction.",
        "pending": [
            "current 0.3.3 image evidence confirmation",
            "new DB registration and stored-golden replay",
            "73 independent review records bound to the new DB fingerprint",
            "lock and new dev gate run",
        ],
    }
    write(destination / "reference/read_scope_review.json", report)
    write(destination / "quality_review.json", report)
    splits = Counter(t["split"] for t in pack["templates"])
    write(
        destination / "authoring_review.json",
        {
            "status": report["status"],
            "source_pack_version": report["source_pack_version"],
            "pack_version": version,
            "pack_content_hash": report["pack_content_hash"],
            "source_files_unchanged": True,
            "counts": {
                "templates": len(pack["templates"]),
                "tasks": len(pack["tasks"]),
                "goldens": len(rows),
                "dev_types": splits["dev"],
                "held_types": splits["held"],
            },
            "model_calls": 0,
            "db_writes": 0,
            "human_reviews_completed": 0,
            "quality_review_file": "reference/read_scope_review.json",
            "pending": report["pending"],
            "inherited_evidence_notice": "Copied image/stdio reports are historical source evidence, not new revision approval.",
            "generated_files": file_hashes(destination),
        },
    )
    # The authoring report cannot hash itself.
    authoring = read(destination / "authoring_review.json")
    authoring["generated_files"].pop("authoring_review.json", None)
    write(destination / "authoring_review.json", authoring)
    summary_path = source.with_name(source.name + ".public.json")
    if summary_path.exists():
        summary = read(summary_path)
        assert summary["_metadata_only"]
        summary["pack_version"] = copy.deepcopy(pack["pack_version"])
        summary["pack_content_hash"] = pack_content_hash(pack)
        summary["golden"] = [
            {"template": g["template"], "kind": g["kind"]} for g in pack["golden"]
        ]
        summary["counts"]["goldens"] = len(pack["golden"])
        summary["counts"]["new_goldens"] = len(pack["golden"]) - len(
            read(ROOT / "packs/it_ops/v0.2/pack.json")["golden"]
        )
        write(destination.with_name(destination.name + ".public.json"), summary)
    assert file_hashes(source) == before, "Source pack changed"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    parser.add_argument("--version", default=VERSION)
    args = parser.parse_args()
    result = build(args.source, args.output, args.version)
    print(
        {
            k: result[k]
            for k in (
                "pack_version",
                "changed_task_codes",
                "registered_goldens",
                "additional_checks",
            )
        }
    )
