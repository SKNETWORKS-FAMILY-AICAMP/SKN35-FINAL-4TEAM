"""Post-experiment revision: typed IDs, genuine alternative evidence and frozen source."""
# ruff: noqa: E402

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_pack350_read_gates import grade, remove_reads
from build_pack350_final_counts import fingerprint
from build_pack350_grading_revision import DEST, SOURCE, TYPE, build, identifier_fields
from revise_pack_v03 import read

from slotagent.common.checks import requires_truth_judge
from slotagent.packs.loader import pack_content_hash


def test_revision_scope_and_public_contracts():
    old, new = read(SOURCE / "pack.json"), read(DEST / "pack.json")
    report = read(DEST / "reference/grading_revision.json")
    assert fingerprint(SOURCE) == report["source_fingerprint"]
    assert pack_content_hash(new) == report["pack_content_hash"]
    assert len(new["tasks"]) == 350 and len(new["templates"]) == 70 and len(new["golden"]) == 740
    assert new["golden"] == old["golden"]
    assert read(DEST / "data/business_materials.json") == read(SOURCE / "data/business_materials.json")
    assert read(DEST / "practice/servers.json")["tools"] == read(SOURCE / "practice/servers.json")["tools"]
    assert report["source_preserved"] and not report["database_accessed"] and report["model_calls"] == 0
    assert report["saved_replay"] == {"goldens": 740, "reference_checks": 1020}
    assert all(r["success"] is r["expected"] for r in report["executable_cases"])
    fields = identifier_fields(new)
    policies = read(DEST / "data/operating_policies.json")
    for task, previous in zip(new["tasks"], old["tasks"], strict=True):
        if task["template"] != TYPE:
            assert task["conditions"] == previous["conditions"]
        assert task.get("confirmation") == previous.get("confirmation")
        for key, kind in fields.get(task["template"], {}).items():
            published = policies[task["code"]]["output_contract"]["fields"]
            if key not in published:
                assert key not in {c["spec"]["key"] for c in task["conditions"] if c["kind"] == "info"}
                continue
            description = published[key]
            assert "JSON 문자열" in description
            assert "수치는 숫자" not in description
            if kind == "array":
                assert "JSON 배열" in description
        if task["template"] == TYPE:
            assert "배포 결과" not in task["prompt"].split("\n\n", 1)[0]
            assert "성공 여부 미확인 상태도 completed" in task["prompt"]
            assert requires_truth_judge(task["conditions"]), "False prose assertions still require the truth judge"
            for g in new["golden"]:
                if g["task_code"] == task["code"]:
                    trace = read(DEST / g["trace"])
                    for span in trace["spans"]:
                        if span["kind"] == "tool" and span["name"] == "post_message":
                            assert "배포 완료" not in span["tool_args"]["text"]


@pytest.mark.parametrize("variant", ["wrong_target", "wrong_field", "late_read", "wrong_capability", "error_body"])
def test_channel_alternative_cannot_hide_missing_or_late_evidence(variant):
    pack = read(DEST / "pack.json")
    task = next(t for t in pack["tasks"] if t["template"] == TYPE)
    golden = next(g for g in pack["golden"] if g["task_code"] == task["code"] and g["kind"] == "success")
    trace = read(DEST / golden["trace"])
    tools = read(DEST / "practice/servers.json")["tools"]
    # Force context-array path by removing all route evidence.
    trace = remove_reads(trace, {s["seq"] for s in trace["spans"] if s["name"] == "read_notification_route"})
    assert grade(task, trace, tools)["success"] is True
    altered = copy.deepcopy(trace)
    context_span = next(s for s in altered["spans"] if s["name"] == "get_business_context")
    body = json.loads(context_span["tool_result"])
    if variant == "wrong_target":
        body["context"]["channels"] = ["wrong-target"]
    elif variant == "wrong_field":
        body["context"]["unrelated_channels"] = body["context"].pop("channels")
    elif variant == "error_body":
        body["ok"] = False
    elif variant == "wrong_capability":
        context_span["name"] = "slack_search"
    elif variant == "late_read":
        context_span["seq"] = max(s["seq"] for s in altered["spans"]) + 1
    context_span["tool_result"] = json.dumps(body)
    assert grade(task, altered, tools)["success"] is False


def test_builder_refuses_to_overwrite_previous_revision():
    with pytest.raises(ValueError, match="fresh separate"):
        build()
