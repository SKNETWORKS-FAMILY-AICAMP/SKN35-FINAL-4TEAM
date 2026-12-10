"""PYTEST_DONT_REWRITE: private review values must not appear in assertion diagnostics."""

import copy
import importlib.util
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("v03_review_preparation", ROOT / "scripts/prepare_pack_v03_review.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def test_review_covers_all_goldens_but_never_creates_approval(tmp_path):
    report = review.build(tmp_path)
    assert report["counts"]["review_items"] == 73
    assert report["automatic_summary"]["goldens_matched"] == report["counts"]["goldens"] == 573
    assert report["human_reviews_completed"] == 0 and not report["env_checks_written"]
    assert report["database"]["pack_fingerprint"] is None
    assert report["review_readiness"]["status"] == "draft_blocked"
    assert "final_database_binding" in report["review_readiness"]["blocking_reasons"]
    assert all(i["review_status"] == "pending" and i["checked_by"] is None for i in report["items"])
    html = (tmp_path / "review.html").read_text(encoding="utf-8")
    assert "__REVIEW_DATA__" not in html and 'id="data"' in html
    for item in report["items"]:
        for golden in item["evidence"].get("goldens", []):
            assert set(golden["compared_fields"]) == set(golden["actual"])
            assert golden["excluded_expected_fields"] == ["out_of_scope"]


def test_db_match_does_not_clear_missing_engine_requirements():
    readiness = review.review_readiness({"status": "matched", "pack_fingerprint": "sha256:test", "pack_version_id": 3})
    assert readiness["independent_review_eligible"] is False
    assert "final_database_binding" not in readiness["blocking_reasons"]
    assert len(readiness["blocking_reasons"]) == 3


def test_verified_conditions_and_binding_allow_review_but_not_missing_fingerprint():
    db = {"status": "matched", "pack_fingerprint": "sha256:test", "pack_version_id": 3}
    assert review.review_readiness(db, {"verified": True})["independent_review_eligible"]
    db["pack_fingerprint"] = None
    assert review.review_readiness(db, {"verified": True})["blocking_reasons"] == ["final_database_binding"]


def test_wrong_golden_expectation_is_flagged_for_review(tmp_path, monkeypatch):
    pack, snapshots, goldens = review.read_pack(review.PACK)
    goldens = copy.deepcopy(goldens)
    goldens[0][0]["expected"]["success"] = not goldens[0][0]["expected"]["success"]
    monkeypatch.setattr(review, "read_pack", lambda _: (pack, snapshots, goldens))
    report = review.build(tmp_path)
    assert report["automatic_summary"]["goldens_mismatched"] == 1
    assert sum(not i["automatic_passed"] for i in report["items"] if i["kind"] == "golden_test") == 1
    assert report["human_reviews_completed"] == 0


def test_db_binding_requires_matching_content_and_read_only_transaction(monkeypatch):
    from slotagent.common import db

    pack, snapshots, goldens = review.read_pack(review.PACK)
    templates = [{"value_rule": {}, **t, "template_id": n} for n, t in enumerate(pack["templates"], 1)]
    ids = {t["code"]: t["template_id"] for t in templates}
    tasks = [{**t, "task_id": n, "template_id": ids[t["template"]]} for n, t in enumerate(pack["tasks"], 1)]
    conditions = [{**c, "task_id": t["task_id"]} for t in tasks for c in t["conditions"]]
    db_goldens = []
    for entry, original in goldens:
        trace = copy.deepcopy(original)
        trace["spans"][0].setdefault("attributes", {})["golden.task_code"] = entry["task_code"]
        db_goldens.append((entry["template"], entry["kind"], trace, entry["expected"]))
    queries = []

    class Connection:
        info = SimpleNamespace(dbname="test_only")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params=None):
            queries.append(sql)
            assert sql.startswith(("SELECT ", "SET TRANSACTION "))
            if sql.startswith("SET "):
                rows = []
            elif sql.startswith("SELECT pack_version_id"):
                rows = [(3, "it_ops", "it_ops", pack["pack_version"]["version"], "draft")]
            elif sql.startswith("SELECT to_jsonb(t)"):
                rows = [(t,) for t in templates]
            elif sql.startswith("SELECT to_jsonb(k)"):
                rows = [(t,) for t in tasks]
            elif sql.startswith("SELECT to_jsonb(c)"):
                rows = [(c,) for c in conditions]
            elif sql.startswith("SELECT location"):
                rows = [(s["location"], h, s["design"], s["source_kind"]) for s, h in snapshots]
            elif sql.startswith("SELECT t.code"):
                rows = db_goldens
            elif sql.startswith("SELECT premises"):
                rows = [(pack["pack_version"]["premises"],)]
            else:
                raise AssertionError("Unexpected SQL")
            return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0])

    monkeypatch.setattr(db, "connect", Connection)
    monkeypatch.setattr(review, "pack_readiness", lambda *_: {"pack_fingerprint": "sha256:test", "ready": False})
    result = review.database_evidence(pack, snapshots, goldens)
    assert result["status"] == "matched"
    assert queries[0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    tasks[0]["prompt"] = "changed DB content"
    result = review.database_evidence(pack, snapshots, goldens)
    assert result["status"] == "content_mismatch"
    assert not result["local_content_matches"]["tasks_and_conditions"]
