"""① 오케스트레이터 실제 연결 시험 (설계 6절 표 "실제 연결"): run·status 만 실제 HTTP, 실험은 fixture 가 임시 DB 에 만든 draft."""

import httpx
import pytest
from eng_orch_fakes import MemBackend
from test_contracts import load
from test_eng_advance_idempotency import analysis
from test_eng_api import client as client
from test_eng_api import draft as draft
from test_eng_api import owner as owner
from test_eng_completion import grading, report, run
from test_eng_orchestrator import kinds, resume, to_plan
from test_eng_orchestrator import saver as saver
from test_eng_orchestrator import url as url
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import contracts
from slotagent.orchestrator import graph, runtime
from slotagent.orchestrator.brain import facts_problems
from slotagent.orchestrator.http import HttpBackend


def code_of(fn, *args):
    with pytest.raises(graph.BackendError) as e:
        fn(*args)
    return e.value.code


def test_run_and_status_shapes(client, draft):
    _, exp = draft
    b = HttpBackend(client)
    assert contracts.validate("api", b.status(exp), part="status_response")["status"] == "draft"
    first = contracts.validate("api", b.run(exp), part="run_response")
    assert first["status"] == "running" and b.run(exp) == first  # 재요청은 멱등
    assert b.status(exp)["status"] == "running"


def test_errors_become_backend_errors(client, draft):
    _, exp = draft
    b = HttpBackend(client)
    assert code_of(b.status, 2**62) == "not_found"
    b.run(exp)
    client.post(f"/api/experiments/{exp}/stop")
    assert code_of(b.run, exp) == "experiment_locked"  # 끝난 실험 재요청 → 그래프가 status 로 복구하는 그 코드


def test_transport_failure_is_unavailable():
    def boom(request):
        raise httpx.ConnectError("끊김", request=request)

    b = HttpBackend(httpx.Client(base_url="http://x", transport=httpx.MockTransport(boom)))
    assert code_of(b.status, 1) == "unavailable"


def test_results_latest_or_final_over_http(client, experiment):
    """통합 리포트 있는 A, 더 최신이지만 리포트 없는 B: 기본은 최신 B, ?final=true·final_result 는 A (시험용 읽는 길)."""
    conn, ids = experiment
    exp, b = ids["experiment"], HttpBackend(client)
    refused = client.get(f"/api/experiments/{exp}/results?final=true")
    assert (refused.status_code, refused.json()["code"]) == (404, "not_found")
    assert code_of(b.final_result, exp) == "not_found"  # 그래프는 blocked 로 멈춤
    assert code_of(b.final_result, 2**62) == "not_found"

    run(conn, *ids["trials"])
    a = analysis(conn, ids, grading(conn, ids))
    ec = [r[0] for r in conn.execute("SELECT experiment_candidate_id FROM sa_experiment_candidates "
                                     "WHERE experiment_id=%s ORDER BY label", (exp,)).fetchall()]
    conn.execute(
        """INSERT INTO sa_comparisons(analysis_id,exp_candidate_id,baseline_id,metric,diff,ci_low,ci_high,ci_level,
                                      n_tasks,n_templates,verdict,reason,exclusions)
           VALUES (%s,%s,%s,'success_rate',0.1,-0.05,0.25,0.95,2,1,'adopt','시험',
                   '{"by_reason":{},"by_candidate":{},"templates_left":1,"coverage":{}}')""",
        (a, ec[1], ec[0]),
    )
    report(conn, ids, a, "one_pager", "detail")
    legacy = client.get(f"/api/experiments/{exp}/results?final=true").json()
    assert legacy["analysis_id"] == a and legacy["primary_report_id"] is None
    assert len(legacy["reports"]) == 2 and all(set(r) == {"report_id"} for r in legacy["reports"])
    report(conn, ids, a)
    newer = analysis(conn, ids, grading(conn, ids, regrade=True))

    latest = contracts.validate("api", client.get(f"/api/experiments/{exp}/results").json(), part="results_response")
    assert (latest["analysis_id"], latest["reports"], latest["comparisons"]) == (newer, [], [])
    assert latest["primary_report_id"] is None
    final = contracts.validate("api", client.get(f"/api/experiments/{exp}/results?final=true").json(),
                               part="results_response")
    unified_id, = conn.execute("SELECT report_id FROM sa_reports WHERE analysis_id=%s AND kind='unified'", (a,)).fetchone()
    assert final["analysis_id"] == a and final["primary_report_id"] == unified_id
    assert len(final["reports"]) == 3 and all(set(r) == {"report_id"} for r in final["reports"])
    assert final["reports"][0]["report_id"] != unified_id
    assert final["comparisons"][0]["diff"] == 0.1 and final["comparisons"][0]["verdict"] == "adopt"

    res = b.final_result(exp)
    assert res == {"analysis_id": a, "report_ids": [r["report_id"] for r in final["reports"]],
                   "comparisons": final["comparisons"]}
    assert facts_problems(res) == []  # 그래프 explain 이 그대로 받을 수 있는 모양


class Hybrid(MemBackend):
    """후보·제안·저장은 가짜(저장은 fixture draft 번호를 돌려줌), run·status 는 실제 HTTP."""

    def __init__(self, http, exp):
        super().__init__()
        self.http, self.exp = http, exp

    def create_experiment(self, req, key):
        self.create_calls.append(key)
        return self.exp

    def run(self, eid):
        return self.http.run(eid)

    def status(self, eid):
        return self.http.status(eid)


def test_graph_on_real_run_status(client, draft, saver):
    _, exp = draft
    b, tid = Hybrid(HttpBackend(client), exp), "t-http"
    plan = to_plan(b, saver, tid)
    resume(b, saver, tid, {"action": "approve", "by": 1, "hash": plan["hash"]})
    g = graph.build(b, None).compile(checkpointer=saver)
    (run,) = runtime.waiting(g, tid)
    assert run["summary"]["experiment_id"] == exp and run["summary"]["trials_total"] > 0  # 실제 status 값
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    assert kinds(g, tid) == ["wait"] and client.get(f"/api/experiments/{exp}/status").json()["status"] == "running"
    client.post(f"/api/experiments/{exp}/stop")
    runtime.tick(g, saver)
    exp_out = g.get_state(runtime.config(tid)).values["explanation"]
    assert kinds(g, tid) == [] and exp_out["facts"]["status"] == "stopped" and exp_out["facts"]["experiment_id"] == exp


@pytest.mark.parametrize("change", [{"reps": "3"}, {"plan": {}}, {"trials": None}])
def test_plan_proposal_of_wrong_shape_is_refused(change):
    good = load("api_and_jobs.json")["api.plan_proposal_response"]
    reply = lambda body: HttpBackend(httpx.Client(base_url="http://x", transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=body))))  # noqa: E731
    assert reply(good).plan_proposal({}) == good
    assert code_of(reply({**good, **change}).plan_proposal, {}) == "bad_response"
