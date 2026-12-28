"""The handoff archive and evidence must identify the same final pack."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import prepare_read_scope_handoff as handoff  # noqa: E402


def test_archive_matches_review3_bytes_and_new_fingerprint_stays_pending(tmp_path):
    summary = handoff.build(tmp_path)
    pack = handoff.read(handoff.DESTINATION / "pack.json")
    assert summary["new_pack_version"] == pack["pack_version"]["version"] == "v0.3-grader020-review3"
    assert summary["new_pack_fingerprint"] is None and not summary["new_pack_registered"]
    assert summary["human_reviews_completed"] == 0
    assert len(summary["review_transfer_plan"]) == 73
    assert all(row["status"] == "pending" for row in summary["review_transfer_plan"])
    with zipfile.ZipFile(tmp_path / "it_ops_review3_registration.zip") as archive:
        expected = handoff.file_hashes(handoff.DESTINATION)
        assert set(archive.namelist()) == {f"{handoff.DESTINATION.name}/{name}" for name in expected}
        for name, digest in expected.items():
            assert hashlib.sha256(archive.read(f"{handoff.DESTINATION.name}/{name}")).hexdigest() == digest
        archived_pack = json.loads(archive.read(f"{handoff.DESTINATION.name}/pack.json"))
        assert archived_pack == pack
    hashes = handoff.read(tmp_path / "SHA256.json")
    assert all(hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest for name, digest in hashes.items())
    message = (tmp_path / "TAEMIN_MESSAGE.txt").read_text(encoding="utf-8")
    assert "it_ops_review3_registration.zip" in message and "review3 하나로 통일" in message
    assert "review4" not in message
