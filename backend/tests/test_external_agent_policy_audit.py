"""Observed external CLI access and isolation reporting; no workers or paid calls."""

import pytest
from conftest import ROOT
from fastapi.testclient import TestClient
from test_eng_api import draft as draft
from test_eng_limits import PUBLIC, subscribe
from test_eng_limits import member as member
from test_eng_whole_agent import CLI
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_stats_analyze import bigger as bigger

from slotagent.api.eng_experiments import comparisons_for_analysis
from slotagent.reports import build as build_report
from slotagent.stats.analyze import analyze


@pytest.mark.parametrize("experiment", ["whole_agent"], indirect=True)
@pytest.mark.parametrize("plan", ["free", "subscription", "expired"])
def test_whole_agent_requires_effective_subscription(member, plan):
    conn, exp, user, client = member
    if plan != "free":
        subscribe(conn, user, "1 day" if plan == "subscription" else "-1 day")
    me = client.get("/api/auth/me").json()
    assert me["plan"] == ("subscription" if plan == "subscription" else "free")
    slot = conn.execute("SELECT slot_id FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
    body = {"label": "C", "name": "external CLI audit", "component_spec": CLI}
    anonymous = TestClient(client.app, base_url=PUBLIC, headers={"Origin": PUBLIC})
    assert anonymous.post(f"/api/slots/{slot}/candidates", json=body).status_code == 401
    paid = plan == "subscription"
    expected = 200 if paid else 403
    added = client.post(f"/api/slots/{slot}/candidates", json=body)
    assert added.status_code == expected, added.text
    if not paid:
        assert added.json()["code"] == "subscription_required"
    # A different company's shared agent must be explicitly consented to.
    other = conn.execute("INSERT INTO sa_users(name) VALUES ('audit opponent') RETURNING user_id").fetchone()[0]
    agent = conn.execute("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'audit opponent') RETURNING agent_id", (other,)).fetchone()[0]
    version = conn.execute("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,
                  model,temperature,instructions,spec,spec_hash)
                  SELECT %s,1,v.connection_type,v.control_level,v.model_provider,v.model,v.temperature,v.instructions,v.spec,v.spec_hash
                  FROM sa_agent_versions v JOIN sa_slots s USING (agent_version_id) WHERE s.slot_id=%s
                  RETURNING agent_version_id""", (agent, slot)).fetchone()[0]
    opponent_body = {"label": "D", "name": "shared opponent", "component_spec": {
        "schema_version": 1, "kind": "whole_agent", "run_by": "engine", "agent_version_id": version}}
    assert all(x["agent_version_id"] != version for x in client.get(f"/api/slots/{slot}/opponents").json()["opponents"])
    refused = client.post(f"/api/slots/{slot}/candidates", json=opponent_body)
    assert refused.status_code == 404, refused.text
    conn.execute("INSERT INTO sa_agent_version_shares(agent_version_id,document_version) VALUES (%s,'v1')", (version,))
    listed = client.get(f"/api/slots/{slot}/opponents")
    assert listed.status_code == 200, listed.text
    assert any(x["agent_version_id"] == version and not x["own"] for x in listed.json()["opponents"]) == paid
    # Comparing two agents needs Plus even when the user owns both (12/27).
    own_agent = conn.execute("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'own opponent') RETURNING agent_id", (user,)).fetchone()[0]
    own_version = conn.execute("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,
                model,temperature,instructions,spec,spec_hash)
                SELECT %s,1,connection_type,control_level,model_provider,model,temperature,instructions,spec,spec_hash
                FROM sa_agent_versions WHERE agent_version_id=%s RETURNING agent_version_id""", (own_agent, version)).fetchone()[0]
    own_body = {**opponent_body, "label": "E", "name": "owned opponent", "component_spec": {**opponent_body["component_spec"], "agent_version_id": own_version}}
    opponents = client.get(f"/api/slots/{slot}/opponents").json()["opponents"]
    assert any(x["agent_version_id"] == own_version and x["own"] for x in opponents) == paid
    owned = client.post(f"/api/slots/{slot}/candidates", json=own_body)
    assert owned.status_code == expected, owned.text
    shared = client.post(f"/api/slots/{slot}/candidates", json=opponent_body)
    assert shared.status_code == expected, shared.text
    # Previously created external candidate is unavailable after expiry, including direct plan/draft API calls.
    saved = client.get(f"/api/slots/{slot}/candidates").json()["candidates"]
    assert any(c.get("requires_subscription") for c in saved if not c["is_baseline"])
    assert not any(c.get("requires_subscription") for c in saved if c["is_baseline"])
    av, pack = conn.execute("SELECT agent_version_id, pack_version_id FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()
    ids = [x[0] for x in conn.execute("SELECT candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY candidate_id", (exp,))]
    req = {"agent_version_id": av, "slot_id": slot, "pack_version_id": pack, "candidate_ids": ids}
    # The worker fixture bypasses the plan proposal and does not seed its settings.
    if not conn.execute("SELECT 1 FROM sa_settings WHERE key='ni_margin_pp'").fetchone():
        for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
            conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
    # Produce a valid plan under Plus, then test proposal/draft under the original plan.
    subscribe(conn, user)
    proposal = client.post("/api/experiments/plan-proposal", json=req)
    assert proposal.status_code == 200, proposal.text
    result = proposal.json()
    draft_body = {**{k: req[k] for k in ("agent_version_id", "slot_id", "pack_version_id")},
                  "candidates": ids, "reps": result["reps"], "prereg": result["prereg"], "plan": result["plan"],
                  "proposal": {"request": req, "as_of": result["as_of"]}}
    if not paid:
        if plan == "free":
            conn.execute("UPDATE sa_users SET plan='free', plan_expires_at=NULL WHERE user_id=%s", (user,))
        else:
            subscribe(conn, user, "-1 day")
    assert client.post("/api/experiments/plan-proposal", json=req).status_code == expected
    created = client.post("/api/experiments", json=draft_body)
    assert created.status_code == expected, created.text
    if not paid:
        assert client.post(f"/api/experiments/{exp}/jobs/999999/resume").status_code == 403
    # Real HTTP run route on a draft already containing an external CLI candidate.
    # No worker is started.
    started = client.post(f"/api/experiments/{exp}/run")
    assert started.status_code == expected, started.text
    if paid:
        assert started.json()["status"] == "running"
    else:
        assert started.json()["code"] == "subscription_required"
        assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0] == "draft"


def test_external_isolation_exclusion_visible_in_report_and_chat(bigger, member):
    conn, make = bigger
    _, _, user, client = member
    ok = {"container_used": True, "relay_used": True, "leak_check_clean": True, "wall_sec": 30}
    def outcome(label, t, k, rep):
        trial = {"wall_sec": 6} if label == "A" else ok.copy()
        if label == "B" and (k, rep) == (0, 0):
            if t == 0:
                trial["leak_check_clean"] = None
            elif t == 1:
                trial["relay_used"] = False
            elif t == 2:
                trial.update(relay_used=False, run_outcome="agent_error", outcome_reason="agent_crash")
            elif t == 3:
                trial.update(relay_used=None, run_outcome="agent_error", outcome_reason="agent_crash")
        return {"success": trial.get("run_outcome") != "agent_error", "trial": trial}
    cli = {"whole_agent": {"run_by": "cli"}}
    gr = make(outcome, snapshots={"A": {"whole_agent": {"run_by": "engine"}}, "B": cli, "C": cli})
    analysis_id = analyze(conn, gr)
    rates = {r["label"]: r for r in comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)
             if r["metric"] == "success_rate"}
    assert rates["B"]["exclusions"]["by_reason"]["isolation_unverified"] == 3
    assert rates["C"]["exclusions"]["by_reason"]["isolation_unverified"] == 0
    assert rates["B"]["diagnostics"]["only_baseline_success"] == 1
    content = build_report(conn, analysis_id, "unified")
    evidence = [row["text"] for row in content["evidence"] if row.get("comparison_id") == rates["B"]["comparison_id"]]
    assert any('\uaca9\ub9ac \uae30\ub85d \ubbf8\ud655\uc778' in row and '\ube44\uad50 \uc30d 3\uac74 \uc81c\uc678' in row for row in evidence), evidence
    exp, report_id = conn.execute("SELECT experiment_id,report_id FROM sa_reports WHERE analysis_id=%s AND kind='unified'", (analysis_id,)).fetchone()
    # bigger synthesizes completed trials rather than running the worker lifecycle.
    conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (exp,))
    subscribe(conn, user)
    paths = [f"/api/experiments/{exp}/results", f"/api/reports/{report_id}", f"/api/reports/{report_id}/pdf"]
    for path in paths:
        res = client.get(path)
        assert res.status_code == 200, res.text[:300]
        if path.endswith("/pdf"):
            assert res.content.startswith(b"%PDF-")
    q = client.post(f"/api/chat/experiments/{exp}/questions", json={"text": "\ud6c4\ubcf4 B \uaca9\ub9ac \ubbf8\ud655\uc778 \uc81c\uc678 \uac74\uc218"})
    assert q.status_code == 200, q.text
    assert any('\ud6c4\ubcf4 B' in line and '3\uac1c \uc2dc\ud589 \uc30d' in line for line in q.json()["metrics"]), q.text
    subscribe(conn, user, "-1 day")
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, response.text[:300]
    print("OBSERVED: saved isolation count=3, report/chat match; fresh report (JSON/PDF) still accessible after plan expiry")
