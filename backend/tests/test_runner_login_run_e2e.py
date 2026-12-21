"""Opt-in Login -> Doctor -> Run over real HTTP and an isolated PostgreSQL DB."""

import base64
import getpass
import os

import httpx
import psycopg
import pytest
from intake_demo_support import create_draft, post, prepare_database
from intake_demo_support import demo_db as demo_db
from psycopg.conninfo import conninfo_to_dict
from test_eng_http_mcp import KEY, serve
from test_eng_http_mcp_run import SERVER, AskThenAnswer, HttpSpec, listening, servers_file
from test_eng_runner_queue import runner_experiment

from slotagent import runner, runner_execute, runner_profiles, runner_signing
from slotagent.api.eng_app import create_app
from slotagent.intake.runner_credentials import token_hash


@pytest.fixture
def dedicated_db(request):
    dsn = os.environ.get("SLOTAGENT_TEST_PG_DSN")
    if os.environ.get("SLOTAGENT_RUNNER_E2E") != "1" or not dsn:
        pytest.skip("Requires opt-in dedicated migration container")
    params = conninfo_to_dict(dsn)
    if (params.get("host"), params.get("port"), params.get("dbname"), params.get("user")) != (
        "127.0.0.1", "57724", "slotagent_mig0023", "postgres"
    ):
        pytest.fail("Refusing non-dedicated PostgreSQL target", pytrace=False)
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        assert conn.execute(
            "SELECT count(*) FROM sa_users WHERE email='migration-check@example.test'"
        ).fetchone() == (1,)
    return request.getfixturevalue("demo_db")


def test_login_doctor_run_http(dedicated_db, monkeypatch, tmp_path, capsys):
    def connect():
        return psycopg.connect(dedicated_db, autocommit=True)

    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.delenv("SLOTAGENT_RUNNER_TOKEN", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-not-real")
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    monkeypatch.setattr(runner_profiles, "profile_root", lambda: tmp_path / "profiles")
    monkeypatch.setattr(runner_execute, "ProviderModel", AskThenAnswer)
    with connect() as conn:
        pack = prepare_database(conn, monkeypatch)
    with listening(create_app(connect)) as base, serve(**SERVER) as (url, _seen, calls):
        with httpx.Client(base_url=base, trust_env=False, timeout=20) as client:
            source = create_draft(HttpSpec(client), pack)
            with connect() as conn:
                agent, exp = runner_experiment(conn, source)
            response = client.post(f"/api/agents/{agent}/runner/link-code")
            assert response.status_code == 200
            code = response.json()["connection_code"]
            monkeypatch.setattr(getpass, "getpass", lambda _: code)
            common = ["--base-url", base, "--profile", "e2e"]
            assert runner.main(["login", *common]) == 0
            login_text = capsys.readouterr().out
            assert "Runner login complete" in login_text
            profile = runner_profiles.load_profile("e2e", base)
            assert profile.agent_id == agent
            raw_key = profile.key.public_key().public_bytes_raw()
            with connect() as conn:
                stored = conn.execute(
                    """SELECT runner_token_hash,runner_public_key,
                              runner_link_code_hash,runner_link_expires_at
                       FROM sa_agents WHERE agent_id=%s""", (agent,)
                ).fetchone()
            assert stored == (token_hash(profile.token), raw_key, None, None)
            assert client.post("/runner/v1/login", json={
                "connection_code": code, "public_key_base64": base64.b64encode(raw_key).decode()
            }).status_code == 401
            with capsys.disabled():
                print("PASS LOGIN: one-time code consumed, profile saved, public key registered")

            servers = servers_file(tmp_path, url)
            config = ["--mcp-config", str(servers)]
            assert runner.main(["doctor", *common, *config, "--provider", "openai"]) == 0
            doctor_text = capsys.readouterr().out
            for check in ("SERVER_REACH", "RUNNER_AUTH", "RUNNER_AGENT", "RUNNER_KEY", "HARNESS_VERSION"):
                assert f"[PASS] {check}:" in doctor_text, check
            with capsys.disabled():
                print("PASS DOCTOR: server, authentication, agent, public key and Harness version")

            post(client, f"/api/experiments/{exp}/run", None)
            total = client.get(f"/api/experiments/{exp}/status").json()["trials_total"]
            assert total > 0
            outbox = tmp_path / "outbox"
            run_args = ["run", *common, *config, "--outbox-dir", str(outbox)]
            assert runner.main(run_args) == 0
            run_text = capsys.readouterr().out
            assert f"Run complete: recovered 0, submitted {total}." in run_text
            assert len(list(outbox.rglob("*.submitted.json"))) == total
            assert not list(outbox.rglob("*.pending.json"))
            assert len(calls) == total
            assert runner.main(run_args) == 0
            second_text = capsys.readouterr().out
            assert "Run complete: recovered 0, submitted 0." in second_text
            assert len(calls) == total
            with connect() as conn:
                outcomes = conn.execute(
                    "SELECT DISTINCT status,run_outcome FROM sa_trials WHERE experiment_id=%s", (exp,)
                ).fetchall()
                receipts = conn.execute(
                    """SELECT r.submission FROM sa_runner_receipts r
                       JOIN sa_runner_assignments a USING (runner_assignment_id)
                       JOIN sa_trials t USING (trial_id) WHERE t.experiment_id=%s""", (exp,)
                ).fetchall()
            assert outcomes == [("finished", "completed")]
            assert len(receipts) == total
            for (submission,) in receipts:
                runner_signing.verify_submission(submission, profile.key.public_key())
            if any(secret in output for secret in (code, profile.token, KEY)
                   for output in (login_text, doctor_text, run_text, second_text)):
                pytest.fail("Credential leaked in CLI output", pytrace=False)
            with capsys.disabled():
                print(f"PASS RUN: {total} signed receipts, no pending outbox, repeat run submitted 0")
                print("ALL LOGIN -> DOCTOR -> RUN CHECKS PASSED")
