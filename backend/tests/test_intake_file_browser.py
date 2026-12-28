import os
import shutil
import socket
import subprocess
from threading import Thread
from time import monotonic, sleep

import psycopg
import pytest
import uvicorn
from conftest import ROOT
from intake_demo_support import demo_db as demo_db
from intake_demo_support import drain_platform_trials, prepare_database

from slotagent.api.eng_app import create_app


def test_file_upload_to_final_report_in_browser(demo_db, monkeypatch, tmp_path):
    browser = os.getenv("SLOTAGENT_BROWSER")
    if not browser:
        pytest.skip("Set SLOTAGENT_BROWSER to the local Chromium executable for the browser demo")
    frontend = ROOT / "frontend"
    node = shutil.which("node")
    assert node and (frontend / "node_modules/next").is_dir(), "Install the frontend dependencies before the browser demo"

    def connect():
        return psycopg.connect(demo_db, autocommit=True)

    with connect() as conn:
        pack = prepare_database(conn, monkeypatch)
    app = create_app(connect)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
    with socket.socket() as listener, (tmp_path / "browser.log").open("wb") as log:
        listener.bind(("127.0.0.1", 0))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 150
            env = {
                **os.environ, "SLOTAGENT_API": f"http://127.0.0.1:{listener.getsockname()[1]}",
                "SLOTAGENT_DEMO_PACK": str(pack), "NEXT_TELEMETRY_DISABLED": "1",
            }
            with subprocess.Popen([node, "tests/live-file-demo.cjs"], cwd=frontend, env=env,
                                  stdout=log, stderr=subprocess.STDOUT) as process:
                try:
                    with connect() as conn:
                        while process.poll() is None and monotonic() < deadline:
                            if conn.execute("SELECT 1 FROM sa_jobs WHERE kind='run_trial' LIMIT 1").fetchone():
                                drain_platform_trials(connect)
                                break
                            sleep(0.2)
                    code = process.wait(timeout=max(1, deadline - monotonic()))
                finally:
                    if process.poll() is None:
                        process.terminate()
                        process.wait(timeout=10)
            evidence = (tmp_path / "browser.log").read_text(encoding="utf-8", errors="replace")
            assert code == 0, evidence
            assert "Browser demo passed." in evidence, evidence
            print(evidence.split("Browser demo passed.")[-1].strip())
        finally:
            server.should_exit = True
            thread.join(timeout=10)
