"""Synthetic-only Runner privacy audit. No paid calls or real credentials."""
import json
from datetime import UTC, datetime

import psycopg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from intake_demo_support import create_draft, drain_grading, post, prepare_database
from intake_demo_support import demo_db as demo_db
from test_eng_runner_queue import runner_experiment
from test_eng_trial_explain import set_split

from slotagent.api.eng_app import create_app
from slotagent.common import session
from slotagent.common.llm import FakeModel, ProviderModel, Reply, ToolCall
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine.loop import Dependencies
from slotagent.intake.runner_credentials import issue, token_hash
from slotagent.runner_execute import execute
from slotagent.runner_signing import sign_submission

# Clearly synthetic, not live credentials or personal information.
MARKERS = ("AUDIT_FAKE_PERSON_74", "AUDIT_FAKE_MESSAGE_74", "AUDIT_FAKE_BEARER_74")
BODY = json.dumps(dict(zip(("displayName", "message", "echoed_token"), MARKERS, strict=True)))


def checked_surface(label, value, expected):
    serialized = json.dumps(value, ensure_ascii=False, default=str)
    found = sum(marker in serialized for marker in MARKERS)
    print(f"PRIVACY {label}: marker_count={found}/{len(MARKERS)}")
    assert found == expected, f"Unexpected marker count at {label}; actual={found}"


def test_runner_privacy_surfaces(demo_db, monkeypatch, capsys):
    """Document current exposure, including expected raw internal data; not a privacy certification."""
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                "SLOTAGENT_PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    def prohibited(*args, **kwargs):
        raise AssertionError("Paid provider calls prohibited")
    monkeypatch.setattr(ProviderModel, "chat", prohibited)

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack = prepare_database(conn, monkeypatch)
    client = TestClient(create_app(connect))
    source = create_draft(client, pack)
    key = Ed25519PrivateKey.generate()
    with connect() as conn:
        agent, exp = runner_experiment(conn, source)
        token = issue(conn, agent, key.public_key().public_bytes_raw())
        owner = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
        stored = conn.execute("SELECT runner_token_hash FROM sa_agents WHERE agent_id=%s", (agent,)).fetchone()[0]
        assert stored == token_hash(token) and stored != token
    auth = {"Authorization": f"Bearer {token}"}
    post(client, f"/api/experiments/{exp}/run", None)
    ids = []
    for _ in range(20):
        response = client.post("/runner/v1/lease", headers=auth, json={"harness_version": HARNESS_VERSION})
        if response.status_code == 204:
            break
        assert response.status_code == 200
        work = response.json()
        snap = work["trial"]["config_snapshot"]
        name = next(t["name"] for t in snap["tools"] if t["access"] == "read")
        deps = Dependencies(FakeModel([
            Reply(tool_calls=(ToolCall("audit-call", name, "{}"),)),
            Reply(text=json.dumps({"label": "release", "audit": BODY})),
        ]), lambda *_: BODY)
        trace = execute(work, deps)
        assert trace["run_outcome"] == "completed"
        assert any(s.get("tool_result") == BODY for s in trace["spans"])
        submission = sign_submission(work, trace, key, started_at=datetime.now(UTC).isoformat(),
                                    finished_at=datetime.now(UTC).isoformat())
        checked_surface("signed_submission", submission, 3)
        assert token not in json.dumps(submission)
        receipt = post(client, "/runner/v1/submit", submission, headers=auth)
        assert token not in json.dumps(receipt)
        ids.append(work["job"]["trial_id"])
    assert len(ids) > 0
    trial = ids[0]
    captured = capsys.readouterr()
    assert token not in captured.out + captured.err
    assert all(marker not in captured.out + captured.err for marker in MARKERS)
    print("PRIVACY runner_console: marker_count=0/3")
    with connect() as conn:
        spans = conn.execute("SELECT tool_result,output,tool_args FROM sa_spans WHERE trial_id=%s", (trial,)).fetchall()
        answer = conn.execute("SELECT final_answer FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone()
        receipts = conn.execute("SELECT submission FROM sa_runner_receipts").fetchall()
    checked_surface("db_spans", spans, 3)
    checked_surface("db_final_answer", answer, 3)
    checked_surface("db_signed_receipts", receipts, 3)
    assert token not in json.dumps([spans, answer, receipts], default=str)
    print("PRIVACY runner_auth_token: hash_only_and_not_in_submission")
    drain_grading(connect)
    results = client.get(f"/api/experiments/{exp}/results?final=true")
    assert results.status_code == 200
    report_id = results.json()["reports"][0]["report_id"]
    report = client.get(f"/api/reports/{report_id}")
    assert report.status_code == 200
    checked_surface("results_api", results.json(), 0)
    checked_surface("report_api", report.json(), 0)
    with connect() as conn:
        checked_surface("db_report", conn.execute("SELECT content FROM sa_reports WHERE report_id=%s", (report_id,)).fetchone(), 0)
    for question in ("실험 결과 요약", "왜 실패했어?"):
        chat = client.post(f"/api/chat/experiments/{exp}/questions", json={"text": question})
        assert chat.status_code == 200
        checked_surface("result_chat", chat.json(), 0)
    # Check the rendered PDF text input as well as successful export.
    from slotagent.reports import pdf
    original_paragraph = pdf.Paragraph
    pdf_text = []
    def capture_paragraph(text, *args, **kwargs):
        pdf_text.append(text)
        return original_paragraph(text, *args, **kwargs)
    monkeypatch.setattr(pdf, "Paragraph", capture_paragraph)
    download = client.get(f"/api/reports/{report_id}/pdf")
    assert download.status_code == 200 and download.content.startswith(b"%PDF")
    assert pdf_text
    checked_surface("pdf_render_text", pdf_text, 0)
    path = f"/api/experiments/{exp}/trials/{trial}/explain"
    held = client.get(path)
    assert held.status_code == 200 and held.json()["view"] == "public"
    checked_surface("held_explain", held.json(), 0)
    with connect() as conn:
        set_split(conn, "dev")
    full = client.get(path)
    assert full.status_code == 200 and full.json()["view"] == "full"
    checked_surface("internal_dev_explain", full.json(), 3)
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", "http://localhost:3000")
    assert client.get(path).status_code == 401
    login_token = "synthetic-privacy-session-74"
    with connect() as conn:
        conn.execute("INSERT INTO sa_user_sessions(user_id,token_hash,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                     (owner, session.token_hash(login_token)))
    public = client.get(path, headers={"Cookie": f"{session.cookie_name()}={login_token}"})
    assert public.status_code == 200 and public.json()["view"] == "public"
    checked_surface("logged_in_dev_explain", public.json(), 0)

def test_explain_view_synthetic_markers():
    """Unit check independent of PostgreSQL and external systems."""
    from slotagent.api.eng_trial_explain import respond
    raw = {"trial_id": 1, "grading_run_id": 1, "grader_version": "audit",
           "grade": None, "recheck": None, "task_code": "AUDIT",
           "ending": {"run_outcome": "completed", "model_calls": 1, "in_tokens": 0,
                      "out_tokens": 0, "cost_krw": 0},
           "final_answer": BODY, "conditions": [], "policy": [], "judge": {},
           "tools": [{"seq": 1, "name": "synthetic_read", "builtin": False, "error": None,
                       "args": {}, "result": BODY}]}
    checked_surface("unit_internal_dev_explain", respond(raw, "AUDIT", held=False, full=True), 3)
    checked_surface("unit_logged_in_dev_explain", respond(raw, "AUDIT", held=False, full=False), 0)
    checked_surface("unit_held_explain", respond(raw, "AUDIT", held=True, full=True), 0)
