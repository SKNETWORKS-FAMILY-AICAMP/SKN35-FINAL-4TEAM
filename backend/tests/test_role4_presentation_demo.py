"""Reproducible Runner-to-report demo with only synthetic data and a fake model."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, demo_deps, drain_grading, post, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_runner_queue import runner_experiment

from slotagent.api.eng_app import create_app
from slotagent.common.llm import ProviderModel
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.intake.runner_credentials import issue
from slotagent.reports.pdf import render_report_pdf
from slotagent.runner_execute import execute
from slotagent.runner_signing import sign_submission

DEMO_NOTICE = "발표용 합성 연습 데이터 · 모의 모델 · 실제 후보 성능 비교 결과가 아닙니다."


def test_runner_presentation_demo(demo_db, monkeypatch):
    def prohibited(*args, **kwargs):
        raise AssertionError("Paid provider calls prohibited")

    monkeypatch.setattr(ProviderModel, "chat", prohibited)

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack = prepare_database(conn, monkeypatch)
    with TestClient(create_app(connect)) as client:
        source = create_draft(client, pack)
        key = Ed25519PrivateKey.generate()
        with connect() as conn:
            agent, experiment = runner_experiment(conn, source)
            token = issue(conn, agent, key.public_key().public_bytes_raw())
        auth = {"Authorization": f"Bearer {token}"}
        total = post(client, f"/api/experiments/{experiment}/run", None)["trials_total"]
        receipts = 0
        for _ in range(total):
            work = post(client, "/runner/v1/lease", {"harness_version": HARNESS_VERSION}, headers=auth)
            start = datetime.now(UTC).isoformat()
            trace = execute(work, demo_deps())
            assert trace["run_outcome"] == "completed"
            submission = sign_submission(work, trace, key, started_at=start, finished_at=datetime.now(UTC).isoformat())
            post(client, "/runner/v1/submit", submission, headers=auth)
            receipts += 1
        assert receipts == total > 0
        assert client.post("/runner/v1/lease", json={"harness_version": HARNESS_VERSION}, headers=auth).status_code == 204
        drain_grading(connect)
        status = client.get(f"/api/experiments/{experiment}/status").json()
        assert status["status"] == "done" and status["trials"]["finished"] == total
        result = client.get(f"/api/experiments/{experiment}/results?final=true").json()
        report_id = result["reports"][0]["report_id"]
        response = client.get(f"/api/reports/{report_id}")
        assert response.status_code == 200
        report = response.json()
        assert any("러너 기록" in note for note in report["content"]["premises"])
        assert any(row["metric"] == "success_rate" for row in result["comparisons"])
        pdf = client.get(f"/api/reports/{report_id}/pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        chat_response = client.post(f"/api/chat/experiments/{experiment}/questions", json={"text": "실험 결과 요약"})
        assert chat_response.status_code == 200
        chat = chat_response.json()
        assert chat["report_ids"] == [report_id]
        assert token not in json.dumps([status, result, report, chat], ensure_ascii=False)

    # Explicit opt-in: export a presentation copy with a synthetic-data notice, not a real customer report.
    if output := os.environ.get("SLOTAGENT_ROLE4_DEMO_OUT"):
        folder = Path(output)
        folder.mkdir(parents=True, exist_ok=True)
        report["content"]["premises"].insert(0, DEMO_NOTICE)
        chat["notes"].insert(0, DEMO_NOTICE)
        (folder / "runner-demo-report.pdf").write_bytes(render_report_pdf(report))
        payload = {"notice": DEMO_NOTICE, "signed_receipts": receipts, "status": status, "report": report, "chat": chat}
        (folder / "runner-demo-report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
