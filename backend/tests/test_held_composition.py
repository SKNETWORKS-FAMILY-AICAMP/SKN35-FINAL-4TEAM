"""Composition counts must not silently mutate or misrepresent the held pack."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("held_composition", ROOT / "scripts/review_held_composition.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def test_inventory_counts_and_proposed_dev_pairs():
    before = review.PACK.read_bytes()
    data = review.build()
    assert review.PACK.read_bytes() == before
    assert {g: (s["types"], s["tasks"]) for g, s in data["summary"].items()} == {
        "dev": (30, 122), "held": (30, 90), "held_addition": (10, 60), "held_planned": (40, 150)}
    codes = [r["code"] for r in data["rows"]]
    assert len(codes) == len(set(codes)) == 70
    dev = {r["code"] for r in data["rows"] if r["split"] == "dev"}
    for row in data["rows"]:
        assert set(row["abilities"]) <= review.AXES.keys()
        if row["split"] == "held_addition":
            assert row["paired_dev"] in dev
            assert row["tasks"] == 6
            assert row["status"] == "six_case_target_not_registered_or_exposure_approved"


def test_summary_matches_rows_and_renderer_marks_drafts():
    data = review.build()
    for group in ("dev", "held", "held_addition", "held_planned"):
        rows = [r for r in data["rows"] if r["split"] == group or
                (group == "held_planned" and r["split"] != "dev")]
        for axis in review.AXES:
            assert data["summary"][group]["abilities"][axis] == {
                "types": sum(axis in r["abilities"] for r in rows),
                "tasks": sum(r["tasks"] for r in rows if axis in r["abilities"])}
    text = review.markdown(data)
    assert all(f"`{r['code']}`" in text for r in data["rows"])
    assert "25%" in text and "40%" in text
    assert "난이도·분포 동등성은 아직 실측하지 않았다" in text
