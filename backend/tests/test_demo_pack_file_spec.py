"""Published file examples must work with the real practice pack, not only tiny synthetic packs."""

import base64
import json
from contextlib import nullcontext

import httpx
import psycopg
import yaml
from conftest import ROOT
from fastapi.testclient import TestClient
from intake_demo_support import demo_db as demo_db
from intake_demo_support import post

from slotagent.api.eng_app import create_app
from slotagent.common import checks, contracts
from slotagent.intake import github_spec
from slotagent.packs.loader import load_pack

PACK = ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
EXAMPLES = ROOT / "frontend/public/examples"


def test_published_manifest_matches_real_practice_tools_and_scope():
    request = json.loads((EXAMPLES / "agent-spec.json").read_text(encoding="utf-8"))
    assert yaml.safe_load((EXAMPLES / "agent-spec.yaml").read_text(encoding="utf-8")) == request
    contracts.validate("api", request, part="register_agent_request")
    spec = request["version"]["spec"]
    manifest = json.loads((PACK / "practice/servers.json").read_text(encoding="utf-8"))
    assert spec["tools"] == manifest["tools"]
    assert spec["mcp_servers"][0]["version"] == manifest["version"]
    assert all(t.get("capabilities") for t in spec["tools"])
    assert all(t.get("write_mode") == "fake" for t in spec["tools"] if t["access"] == "write")
    checks.check_registration("spec_upload", spec)
    templates = json.loads((PACK / "pack.json").read_text(encoding="utf-8"))["templates"]
    assert set(checks.template_scope(spec["tools"], templates).values()) == {"in_scope"}


def test_published_files_direct_and_github_to_draft(demo_db, monkeypatch):
    """Real local DB and actual locked-pack definitions; GitHub transport is mocked, no model calls."""
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    with psycopg.connect(demo_db, autocommit=True) as conn:
        for name in ("0010_domain_it_ops.sql", "0001_settings_defaults.sql", "0003_settings_proposal.sql",
                     "0004_openai_price.sql", "0006_openai_price_gpt41.sql"):
            conn.execute((ROOT / "backend/db/seeds" / name).read_text(encoding="utf-8"))
        user_id = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES ('demo-pack@example.test','demo') RETURNING user_id"
        ).fetchone()[0]
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user_id))
        pack_id = load_pack(conn, PACK)
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack_id,))
        client = TestClient(create_app(lambda: nullcontext(conn)))
        for suffix in ("json", "yaml"):
            file = EXAMPLES / f"agent-spec.{suffix}"
            raw = file.read_bytes()
            for via_github in (False, True):
                data = raw.decode("utf-8")
                if via_github:
                    def response(req, content=raw, filename=file.name):
                        assert req.url.host == "api.github.com"
                        path = f"frontend/public/examples/{filename}"
                        return httpx.Response(200, json={"type": "file", "name": filename, "path": path,
                                                        "encoding": "base64", "size": len(content),
                                                        "content": base64.b64encode(content).decode()})

                    monkeypatch.setattr(github_spec, "_http", lambda: httpx.Client(
                        transport=httpx.MockTransport(response), trust_env=False, follow_redirects=False))
                    before = conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0]
                    imported = post(client, "/api/agent-spec/github", {
                        "repository": "example/slotagent", "ref": "dev", "path": f"frontend/public/examples/{file.name}"})
                    assert imported["filename"] == file.name and imported["content"] == data
                    assert conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0] == before
                    data = imported["content"]
                spec = json.loads(data) if suffix == "json" else yaml.safe_load(data)
                agent = post(client, "/api/agents", spec)
                slot = next(s for s in agent["slots"] if s["service"] == "github" and s["access"] == "read")
                assert slot["comparable"]
                auto = post(client, f"/api/slots/{slot['slot_id']}/candidates/auto", {"pack_version_id": pack_id})
                search = next(c for c in auto["candidates"] if c["label"] == "S")
                assert len(auto["candidates"]) == 1  # All read tools are needed, so no reduced candidate.
                req = {"agent_version_id": agent["agent_version_id"], "slot_id": slot["slot_id"],
                       "pack_version_id": pack_id, "candidate_ids": [slot["baseline_candidate_id"], search["candidate_id"]],
                       "split": "dev"}
                plan = post(client, "/api/experiments/plan-proposal", req)
                draft = post(client, "/api/experiments", {
                    **{k: req[k] for k in ("agent_version_id", "slot_id", "pack_version_id")},
                    "candidates": req["candidate_ids"], "reps": plan["reps"], "prereg": plan["prereg"],
                    "plan": plan["plan"], "proposal": {"request": req, "as_of": plan["as_of"]}})
                scopes = conn.execute("SELECT template_scope FROM sa_experiment_candidates WHERE experiment_id=%s",
                                      (draft["experiment_id"],)).fetchall()
                assert len(scopes) == 2 and all(len(s[0]) == 70 and set(s[0].values()) == {"in_scope"} for s in scopes)
                assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s",
                                    (draft["experiment_id"],)).fetchone() == ("draft",)
                assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status <> 'pending'",
                                    (draft["experiment_id"],)).fetchone()[0] == 0
                print(f"PASS: {suffix} {'GitHub' if via_github else 'direct'} -> auto candidate -> draft")
