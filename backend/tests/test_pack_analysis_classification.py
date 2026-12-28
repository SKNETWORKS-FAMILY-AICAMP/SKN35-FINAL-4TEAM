"""필수 기능 보완과 실험 전 분류표의 명세 일치 검사. 모델·DB 실행 없음."""

import copy
import csv
import io
import json
import sys
from collections import Counter
from pathlib import Path

from slotagent.common.checks import template_scope

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from build_pack_v02 import CONTEXT_REQUIRED, complete_context_capabilities  # noqa: E402
from update_pack_catalog import classification_rows, render_classification  # noqa: E402


def test_context_correction_is_exact_and_idempotent():
    pack = json.loads((ROOT / "packs/it_ops/v0.2/pack.json").read_text(encoding="utf-8"))
    before = copy.deepcopy(pack)
    assert len(CONTEXT_REQUIRED) == 18
    assert Counter(t["split"] for t in pack["templates"] if t["code"] in CONTEXT_REQUIRED) == {"dev": 13, "held": 5}
    for template in pack["templates"]:
        if template["code"] in CONTEXT_REQUIRED:
            assert template["required_capabilities"].count("slotagent.context.read") == 1
            template["required_capabilities"].remove("slotagent.context.read")
    complete_context_capabilities(pack)
    assert pack == before
    complete_context_capabilities(pack)
    assert pack == before


def test_classification_covers_all_tasks_and_server_strata():
    rows = classification_rows()
    assert len(rows) == len({row["template_code"] for row in rows}) == 60
    assert Counter((r["split"], r["server_mode"]) for r in rows) == {
        ("dev", "fixed_call"): 20, ("dev", "dynamic"): 10, ("held", "fixed_call"): 30}
    assert {s: sum(r["task_count"] for r in rows if r["split"] == s) for s in ("dev", "held")} == {
        "dev": 122, "held": 90}
    by_code = {r["template_code"]: r for r in rows}
    assert by_code["CONFIRMED_ISSUE_CREATE"]["required_github_read_count"] == 1
    assert by_code["CONFIRMED_ISSUE_CREATE"]["required_github_read_capabilities"] == "slotagent.context.read"
    assert by_code["VULNERABILITY_RUNTIME_TRIAGE"]["required_github_read_count"] == 3
    assert all(r["required_github_read_bucket"] == (str(r["required_github_read_count"])
               if r["required_github_read_count"] < 2 else "2+") for r in rows)
    assert all(r["required_github_read_count"] >= 1 for r in rows if r["split"] == "dev")


def test_deliverable_matches_current_metadata():
    path = ROOT / "packs/it_ops/v0.2/analysis_classification.csv"
    assert path.read_text(encoding="utf-8-sig") == render_classification()
    assert len(list(csv.DictReader(io.StringIO(render_classification())))) == 60


def test_dev_candidate_tool_sets_have_full_scope():
    base = ROOT / "packs/it_ops/v0.2"
    pack = json.loads((base / "pack.json").read_text(encoding="utf-8"))
    tools = json.loads((base / "practice/servers.json").read_text(encoding="utf-8"))["tools"]
    dev = [t for t in pack["templates"] if t["split"] == "dev"]
    required = {cap for t in dev for cap in t["required_capabilities"]}
    fixed = [t for t in tools if (t["service"], t["access"]) != ("github", "read")]
    bundle = [t for t in tools if (t["service"], t["access"]) == ("github", "read")
              and required.intersection(t["capabilities"])]
    assert len(tools) == 50 and len(fixed) == 21
    # S는 미노출 도구도 후보 명세에 유지하므로 구조상 범위가 A와 같다.
    for candidate_tools in (tools, fixed + bundle):
        assert set(template_scope(candidate_tools, dev).values()) == {"in_scope"}
