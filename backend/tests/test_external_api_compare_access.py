"""Final A/B diagnostic access check with real product sessions and loopback agents."""

from fastapi.testclient import TestClient
from test_eng_api import draft as draft
from test_eng_limits import PUBLIC, subscribe
from test_eng_limits import member as member
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_external_api_compare import configure_b
from test_external_diagnostics import configure
from test_external_probe import endpoint as endpoint

ROUTE = "/api/diagnostics/external/compare"
BODY = {"questions": ["release status", "open issues"], "read_only_confirmed": True}


def test_reference_comparison_logged_in_plans_and_no_experiment_charge(member, endpoint, monkeypatch):
    conn, _, user, client = member
    configure(monkeypatch, endpoint)
    configure_b(monkeypatch, endpoint + "/variant")
    anonymous = TestClient(client.app, base_url=PUBLIC, headers={"Origin": PUBLIC})
    assert anonymous.post(ROUTE, json=BODY).status_code == 401
    tables = ("sa_experiments", "sa_experiment_candidates", "sa_trials", "sa_jobs", "sa_analyses", "sa_reports")
    def counts():
        return tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in tables)
    before = counts()
    free = client.get("/api/auth/me").json()
    assert free["plan"] == "free"
    assert free["comparisons_left"] == 1

    def check(expected_plan):
        me = client.get("/api/auth/me").json()
        assert me["plan"] == expected_plan
        response = client.post(ROUTE, json=BODY)
        assert response.status_code == 200, response.text
        report = response.json()
        assert report["kind"] == "external_api_reference_comparison"
        assert report["unavailable_metrics"] == ["answer_correctness", "token_cost", "tool_diagnostics", "internal_trace"]
        assert [row["A"]["output"] for row in report["results"]] == BODY["questions"]
        assert [row["B"]["output"] for row in report["results"]] == [f"B: {q}" for q in BODY["questions"]]
        assert all(row[side]["http_status"] == 200 and row[side]["elapsed_ms"] >= 0
                   for row in report["results"] for side in ("A", "B"))
        assert not {"score", "winner", "ranking", "verdict"}.intersection(report)
        assert client.get("/api/auth/me").json()["comparisons_left"] == me["comparisons_left"]
        assert counts() == before
        print(f"PASS {expected_plan}: A/B reference only, no experiment or quota consumption")

    check("free")
    subscribe(conn, user)
    check("subscription")
    subscribe(conn, user, "-1 day")
    check("free")
