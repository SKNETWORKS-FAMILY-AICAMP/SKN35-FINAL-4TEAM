"""① 개선 흐름을 실제 HTTP·임시 DB 로: dev 실험 → 초안 등록 → select 실험 실행·채점 → held 계획. 모델·초안 글만 가짜.

dev 실험은 test_eng_improve 의 것(모두 실패)을 쓰고, select 실험은 정답 대본으로 돌려 고친 후보가 나아진 상황을 만듭니다."""

import psycopg
from conftest import ROOT
from eng_orch_fakes import FINAL, FakeBrain
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_eng_improve import failed_run as failed_run
from test_eng_pilot import GOLDEN, run_experiment
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.api.eng_app import create_app
from slotagent.orchestrator import graph, improve, runtime
from slotagent.orchestrator.http import HttpBackend


class FromDev(HttpBackend):
    """첫 저장만 이미 끝난 dev 실험을 돌려주고 그 결과 글은 생략. 나머지는 모두 실제 API."""

    dev = None

    def create_experiment(self, req, create_key):
        return self.dev if req["proposal"]["request"]["split"] == "dev" and len(req["plan"]["tasks"]) > 1 \
            else super().create_experiment(req, create_key)

    def run(self, experiment_id):
        return {} if experiment_id == self.dev else super().run(experiment_id)

    def status(self, experiment_id):
        return {"status": "done"} if experiment_id == self.dev else super().status(experiment_id)

    def final_result(self, experiment_id):
        return FINAL


def test_dev_to_select_to_held_plan(engine_db, pack_id, failed_run, monkeypatch):
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
            conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
        dev, version, slot, user = conn.execute(
            """SELECT e.experiment_id, e.agent_version_id, e.slot_id, e.created_by FROM sa_experiments e
                 JOIN sa_grading_runs r USING (experiment_id) WHERE r.grading_run_id=%s""", (run_id,)).fetchone()
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
        base, source = (r[0] for r in conn.execute(
            "SELECT candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label", (dev,)).fetchall())
        templates = {t["template"] for t in improve.diagnose.load_trials(conn, run_id, split="dev")}

        def drafts(_):
            spec = improve._component(conn, run_id, "B")
            tool = spec["tools"][0]["name"]
            return [{"source_id": source, "label": "B", "method": "describe", "status": "draft", "focus": [tool], "reason": "시험", "grading_run_id": run_id,
                     "fold": improve.fold_meta(templates, "fit", 0),
                     "component_spec": improve.apply_proposal(spec, {tool: "고친 설명입니다."})}]

        client = TestClient(create_app(lambda: psycopg.connect(engine_db, autocommit=True)), raise_server_exceptions=False)
        backend = FromDev(client, drafts, lambda **k: improve.select_plan(conn, **k), lambda **k: improve.select_result(conn, **k))
        backend.dev = dev
        g = graph.build(backend, FakeBrain()).compile(checkpointer=InMemorySaver())

        def approve(kind, **extra):
            (w,) = runtime.waiting(g, "e2e")
            assert w["kind"] == kind, w
            runtime.resume(g, "e2e", {"action": "approve", "by": 1, "hash": w.get("hash"), **extra})
            return w

        runtime.step(g, {"user_id": user, "text": "x", "agent_version_id": version, "slot_id": slot, "pack_version_id": pack_id,
                         "split": "dev"}, "e2e")
        approve("goal")
        (plan,) = runtime.waiting(g, "e2e")
        assert plan["kind"] == "plan", plan
        runtime.resume(g, "e2e", {"action": "edit", "edits": {"reps": 1}})
        approve("plan")
        approve("run")
        approve("draft", pick=[0])
        plan = approve("plan")
        new = plan["summary"]["candidates"][1]
        assert plan["summary"]["candidates"][0] == base and new not in (base, source)
        run = approve("run")
        exp = run["summary"]["experiment_id"]
        tasks = conn.execute("""SELECT DISTINCT tp.code, k.code FROM sa_trials t JOIN sa_tasks k USING (task_id)
                                  JOIN sa_templates tp USING (template_id) WHERE t.experiment_id=%s""", (exp,)).fetchall()
        (chosen,) = [c for c, i in improve.folds(templates).items() if i == 0]
        assert [t[0] for t in tasks] == [chosen]
        assert "plan.tasks" in conn.execute("SELECT plan->'proposal'->'edited_fields' FROM sa_experiments WHERE experiment_id=%s",
                                            (exp,)).fetchone()[0]   # 문항을 줄인 것이 기록에 남음

        right = [x for x in GOLDEN if x["task_code"] == tasks[0][1] and x["kind"] == "success"][:1]
        run_experiment(engine_db, exp, right)
        conn.execute("SET session_replication_role = replica")   # ③ 분석·리포트는 이 시험 밖 → 끝난 것으로만 둠
        conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (exp,))
        conn.execute("SET session_replication_role = DEFAULT")
        runtime.resume(g, "e2e", {"action": "tick"})

    values = g.get_state(runtime.config("e2e")).values
    (d,) = values["selection"]["drafts"]
    assert (d["candidate_id"], d["source_id"], d["pairs"], d["before"], d["after"], d["passed"]) == (new, source, 1, 0, 1, True)
    assert (values["split"], values["candidate_ids"], values.get("select")) == ("held", [base, new], None)
    (held,) = runtime.waiting(g, "e2e")   # 실제 held 문항으로 만든 계획에서 사람 승인을 기다림
    assert held["kind"] == "plan" and held["summary"]["candidates"] == [base, new] and held["summary"]["n_tasks"] > 0
