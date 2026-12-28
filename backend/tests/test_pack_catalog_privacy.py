"""Metadata-only held catalog, including same-code copies in older versions."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("private_catalog_test", ROOT / "scripts/update_pack_catalog.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)


def test_catalog_does_not_disclose_held_prompts_answers_or_policies(tmp_path):
    for version, split in (("v0.1", "dev"), ("v0.2", "held")):
        root = tmp_path / "packs/example" / version
        root.mkdir(parents=True)
        value = {"pack_version": {"domain_code": "example", "pack_code": "example", "version": version},
                 "templates": [{"code": "PRIVATE_TYPE", "split": split, "required_capabilities": []}],
                 "tasks": [{"code": "PRIVATE_TYPE-001", "template": "PRIVATE_TYPE", "prompt": "PRIVATE_PROMPT_SENTINEL",
                            "conditions": [{"secret": "PRIVATE_ANSWER_SENTINEL"}],
                            "confirmation": {"secret": "PRIVATE_APPROVAL_SENTINEL"}, "write_scenario": {"secret": "PRIVATE_SCENARIO_SENTINEL"}}], "golden": []}
        (root / "pack.json").write_text(json.dumps(value), encoding="utf-8")
    text = catalog.render_catalog(tmp_path)
    assert "PRIVATE_TYPE-001" in text and "held 보호" in text
    assert not any(s in text for s in ("PRIVATE_PROMPT_SENTINEL", "PRIVATE_ANSWER_SENTINEL", "PRIVATE_APPROVAL_SENTINEL", "PRIVATE_SCENARIO_SENTINEL"))


def test_v03_metadata_classification_has_40_held_types_and_150_tasks():
    rows = catalog.classification_rows(ROOT, "v0.3")
    held = [r for r in rows if r["split"] == "held"]
    assert len(held) == 40 and sum(r["task_count"] for r in held) == 150
    assert len(rows) == 70


def test_public_v03_summary_contains_no_private_content_fields():
    summary = json.loads((ROOT / "packs/it_ops/v0.3.public.json").read_text(encoding="utf-8"))
    forbidden = {"prompt", "question_pattern", "conditions", "expected", "confirmation", "write_scenario", "policy", "tables", "calls", "answer", "private"}
    def safe(value):
        if isinstance(value, dict):
            return not (set(value) & forbidden) and all(safe(v) for v in value.values())
        return not isinstance(value, list) or all(safe(v) for v in value)
    assert summary["_metadata_only"] and safe(summary)


@pytest.mark.parametrize("private_exists", [False, True])
def test_public_summary_renders_identically_without_opening_private_pack(tmp_path, monkeypatch, private_exists):
    root = tmp_path / "packs/example"
    root.mkdir(parents=True)
    summary = {"_metadata_only": True, "pack_version": {"domain_code": "example", "pack_code": "example", "version": "v0.3"},
               "templates": [{"code": "PRIVATE_TYPE", "split": "held", "required_capabilities": []}],
               "tasks": [{"code": "PRIVATE_TYPE-001", "template": "PRIVATE_TYPE"}], "golden": [], "_groups": {}, "_classification": []}
    (root / "v0.3.public.json").write_text(json.dumps(summary), encoding="utf-8")
    private = root / "v0.3/pack.json"
    if private_exists:
        private.parent.mkdir()
        private.write_text("PRIVATE_CONTENT_MUST_NOT_BE_READ", encoding="utf-8")
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if path.resolve() == private.resolve():
            raise AssertionError("Private pack read during public catalog rendering")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", guarded)
    text = catalog.render_catalog(tmp_path)
    assert "PRIVATE_TYPE-001" in text and "메타데이터 전용" in text
    assert "PRIVATE_CONTENT_MUST_NOT_BE_READ" not in text
