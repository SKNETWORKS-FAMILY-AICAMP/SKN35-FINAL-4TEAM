"""① 예비 실험(12/05) 스크립트를 임시 DB 에서 끝까지 돌려 봅니다: 등록 → A·S·B → 관문·본 실행 생성 → 잠금,
모델별 기술 관문 생성, 기록 조회 SQL, BM25 오프라인 점검. 실제 모델·Docker 는 쓰지 않습니다."""

import importlib
import json
import sys
from uuid import uuid4

import psycopg
import pytest
from conftest import ROOT
from psycopg import sql
from psycopg.types.json import Jsonb
from test_eng_worker import engine_db as engine_db

from slotagent.engine.lock import lock_and_enqueue
from slotagent.packs.loader import load_pack

sys.path.insert(0, str(ROOT / "scripts"))
pilot = importlib.import_module("run_pilot_1205")
gates = importlib.import_module("run_model_gates")
bm25 = importlib.import_module("check_bm25_offline")


def prepare(uri: str) -> int:
    """시드·도메인·팩 v0.2(잠금 상태)·사용자. 돌려주는 값: user_id."""
    with psycopg.connect(uri, autocommit=True) as conn:
        for path in sorted((ROOT / "backend/db/seeds").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT 운영','active') "
                     "ON CONFLICT DO NOTHING")
        pack = load_pack(conn, pilot.PACK)
        # 제품 잠금은 독립 검증 기록이 필요합니다. 임시 DB라 상태만 바꿉니다.
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        return conn.execute("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()::text,'파일럿') "
                            "RETURNING user_id").fetchone()[0]


def use_db(uri: str, user: int, monkeypatch, tmp_path) -> str:
    info = psycopg.conninfo.conninfo_to_dict(uri)   # DATABASE_URL 은 postgresql:// 모양만 받음
    monkeypatch.setenv("DATABASE_URL", f"postgresql://{info['user']}@{info['host']}:{info['port']}/{info['dbname']}")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    monkeypatch.setattr(pilot, "STATE", tmp_path / "pilot_state_1205.json")
    monkeypatch.setattr(gates, "STATE", tmp_path / "gate_state.json")
    return uri


@pytest.fixture(scope="module")
def loaded(engine_db):
    return engine_db, prepare(engine_db)


@pytest.fixture
def pilot_db(loaded, monkeypatch, tmp_path):
    return use_db(*loaded, monkeypatch, tmp_path)


@pytest.fixture
def fresh_db(pg, monkeypatch, tmp_path):
    """held 열람·풀이처럼 되돌릴 수 없는 기록을 남기는 시험용 새 DB."""
    params = psycopg.conninfo.conninfo_to_dict(pg)
    name = "pilot_" + uuid4().hex
    admin_uri = psycopg.conninfo.make_conninfo(**{**params, "dbname": "postgres"})
    uri = psycopg.conninfo.make_conninfo(**{**params, "dbname": name})
    with psycopg.connect(admin_uri, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(uri, autocommit=True) as conn:
                for path in sorted((ROOT / "backend/db/migrations").glob("*.sql")):
                    conn.execute(path.read_text(encoding="utf-8"))
            yield use_db(uri, prepare(uri), monkeypatch, tmp_path)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def experiment(conn, exp):
    labels = [r[0] for r in conn.execute("SELECT label FROM sa_experiment_candidates WHERE experiment_id=%s "
                                         "ORDER BY label", (exp,)).fetchall()]
    prereg, plan, reps = conn.execute("SELECT prereg, plan, reps FROM sa_experiments WHERE experiment_id=%s",
                                      (exp,)).fetchone()
    return labels, prereg, plan, reps


def test_plan_scope_has_no_gaps(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "STATE", tmp_path / "s.json")
    assert pilot.cmd_plan(None) == 0
    spec = pilot.agent_spec()
    comps = pilot.components(spec)
    assert len(spec["tools"]) == 50 and len(comps["A"]["tools"]) == len(comps["S"]["tools"]) == 29
    assert comps["S"]["search"] == {"method": "bm25", "top_k": 5}
    snap = pilot.snapshot(spec, comps["S"])
    assert len(snap["tool_search"]["deferred"]) == 29 and len(snap["tools"]) == 50
    assert {t["name"] for t in comps["B"]["tools"]} < {t["name"] for t in comps["A"]["tools"]}


def test_pilot_end_to_end_on_temp_db(pilot_db):
    assert pilot.main(["register"]) == 0
    st = pilot.state()
    assert set(st["candidates"]) == {"A", "S", "B"}
    assert pilot.main(["register"]) == 0 and pilot.state() == st   # 다시 불러도 새로 안 만듦
    assert pilot.main(["create", "--stage", "gate"]) == 0
    assert pilot.main(["create", "--stage", "main", "--budget", "60000"]) == 0
    with pytest.raises(SystemExit):
        pilot.main(["create", "--stage", "nope"])
    st = pilot.state()
    # 가이드 8절 E3: 기준과 같은 명세를 A2 로 다시 등록할 수 있는지 (멱등 키·라벨 제약에 안 걸림)
    a2 = pilot.call(pilot.api(), "POST", f"/api/slots/{st['slot_id']}/candidates",
                    {"label": "A2", "name": "A2 (A 와 같음)", "component_spec": pilot.components(pilot.agent_spec())["A"],
                     "idempotency_key": "pilot1205-test-A2"})
    assert a2["candidate_id"] not in st["candidates"].values()
    with psycopg.connect(pilot_db, autocommit=True) as conn:
        for stage, n_tasks, reps in (("gate", 30, 1), ("main", 122, 3)):
            labels, prereg, plan, got_reps = experiment(conn, st[f"{stage}_experiment_id"])
            assert labels == ["A", "B", "S"] and got_reps == reps and len(plan["tasks"]) == n_tasks
            assert "llm_api_429" in prereg["outcome_rules"]["env_error_reasons"]
            assert prereg["max_env_retries"] == 1
            assert prereg["secondary_metrics"] == ["cost_per_success_krw", "latency_p50_sec"]
        splits = conn.execute(
            "SELECT DISTINCT t.split FROM sa_tasks k JOIN sa_templates t USING (template_id) WHERE k.task_id = ANY(%s)",
            ([t["task_id"] for t in experiment(conn, st["main_experiment_id"])[2]["tasks"]],)).fetchall()
        assert splits == [("dev",)]   # held 노출 없음
        gate = st["gate_experiment_id"]
        lock_and_enqueue(conn, gate)
        assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s", (gate,)).fetchone()[0] == 90
        assert pilot.search_record(conn, gate) == []   # 끝난 풀이만 셈
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed' WHERE experiment_id=%s", (gate,))
        search = pilot.search_record(conn, gate)
        assert [r[:2] for r in search] == [("A", 30), ("B", 30), ("S", 30)]
        assert [r[2] for r in pilot.unsupported(conn, gate)] == [30, 30, 30]


def test_model_gates_create_on_temp_db(pilot_db):
    assert gates.main(["create", "--model", "openai:gpt-5.4-mini"]) == 0
    st = gates.state()["gpt-5.4-mini"]
    with psycopg.connect(pilot_db, autocommit=True) as conn:
        labels, prereg, plan, reps = experiment(conn, st["experiment_id"])
        assert labels == ["A", "S"] and reps == 2 and len(plan["tasks"]) == 30
        lock_and_enqueue(conn, st["experiment_id"])
        assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s",
                            (st["experiment_id"],)).fetchone()[0] == 120
        report = gates.report_one(conn, st["experiment_id"])
        assert report["rep_agreement"] == [] and report["outcomes"] == []
    # 시드 0007~0009 의 저가형 3종도 가격이 있어 생성됨
    assert gates.main(["create", "--model", "anthropic:claude-haiku-5-5", "--model", "google:gemini-3.1-flash-lite",
                       "--model", "deepseek:deepseek-flash"]) == 0
    assert set(gates.state()) == {"gpt-5.4-mini", "claude-haiku-5-5", "gemini-3.1-flash-lite", "deepseek-flash"}
    with pytest.raises(SystemExit, match="가격 시드"):
        gates.main(["create", "--model", "anthropic:no-such-model"])

    # 본 실험 held: 확인 플래그 없으면 거절, 있으면 held 문항만으로 A·S
    held = ["held", "--reps", "2", "--budget", "50000"]
    with pytest.raises(SystemExit, match="i-registered"):
        gates.main([*held, "--model", "claude-haiku-5-5"])
    assert gates.main([*held, "--model", "claude-haiku-5-5", "--i-registered"]) == 0
    exp = gates.state()["claude-haiku-5-5"]["held_experiment_id"]
    with psycopg.connect(pilot_db, autocommit=True) as conn:
        labels, prereg, plan, reps = experiment(conn, exp)
        assert labels == ["A", "S"] and reps == 2 and len(plan["tasks"]) == 90
        splits = conn.execute("SELECT DISTINCT t.split FROM sa_tasks k JOIN sa_templates t USING (template_id) "
                              "WHERE k.task_id = ANY(%s)", ([t["task_id"] for t in plan["tasks"]],)).fetchall()
        assert splits == [("held",)]
        lock_and_enqueue(conn, exp)   # held 풀이가 생긴 뒤에는 다른 모델도 held 실험을 못 만듦
    with pytest.raises(SystemExit, match="held 문항 풀이"):
        gates.main([*held, "--model", "deepseek-flash", "--i-registered"])


def test_state_loss_returns_same_rows(pilot_db):
    """F1·F2: 상태 파일을 잃어도 register·create 가 새 에이전트·409 없이 같은 행을 돌려줌."""
    assert pilot.main(["register"]) == 0 and pilot.main(["create", "--stage", "gate"]) == 0
    before = pilot.state()
    with psycopg.connect(pilot_db) as conn:
        agents = conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0]
    pilot.STATE.unlink()
    assert pilot.main(["register"]) == 0 and pilot.main(["create", "--stage", "gate"]) == 0
    assert pilot.state() == before
    with psycopg.connect(pilot_db) as conn:
        assert conn.execute("SELECT count(*) FROM sa_agents").fetchone()[0] == agents
    # F8: 같은 키에 다른 요청(반복 수)이면 그 실험을 돌려주지 않음
    with pytest.raises(SystemExit, match=r"요청이 다릅니다: \['reps'\]"):
        pilot.create(pilot.api(), before, ["A", "S", "B"], tasks_per_type="first", reps=3, budget_krw=10000,
                     expected_tasks=30, key=f"{pilot.TAG}-gate-{before['agent_version_id']}")
    # F11: 관문을 새로 할 때는 새 상태 파일 + --round 2 → 새 에이전트 버전·새 실험
    pilot.STATE.unlink()
    assert pilot.main(["register", "--round", "2"]) == 0 and pilot.main(["create", "--stage", "gate"]) == 0
    again = pilot.state()
    assert again["agent_version_id"] != before["agent_version_id"]
    assert again["gate_experiment_id"] != before["gate_experiment_id"] and again["round"] == 2


def span(conn, trial, attempt=1, error=None, result=None):
    conn.execute("INSERT INTO sa_spans(trial_id,attempt,seq,kind,name,started_at,duration_sec,error,tool_result,attributes) "
                 "VALUES (%s,%s,1,'tool','search_tools',now(),0,%s,%s,%s)",
                 (trial, attempt, error, result, Jsonb({"tool_search.found": ["x"], "tool_search.loaded": ["x"]})))


def grading(conn, exp, purpose="initial", tags=()):
    pv = conn.execute("SELECT pack_version_id FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
    run = conn.execute("INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose) "
                       "VALUES (%s,%s,'test',%s) RETURNING grading_run_id", (exp, pv, purpose)).fetchone()[0]
    if purpose != "calibration":
        conn.execute("INSERT INTO sa_trial_grades(grading_run_id,trial_id,success,result_class,first_fail_type,fail_tags) "
                     "SELECT %s,trial_id,%s,%s,%s,%s FROM sa_effective_trials WHERE experiment_id=%s",
                     (run, not tags, "ask_or_giveup" if tags else "correct", "final_answer" if tags else None,
                      list(tags), exp))
    conn.execute("UPDATE sa_grading_runs SET finished_at=now() WHERE grading_run_id=%s", (run,))


def test_rerun_counted_once_and_gate_needs_initial_grading(fresh_db, capsys):
    """F3·F4·F7: 환경 오류 재실행은 한 번만, 비용은 재실행 포함 ÷ 논리적 풀이, calibration·미완료로는 관문 통과 안 함."""
    gates.main(["create", "--model", "openai:gpt-5.4-mini"])
    exp = gates.state()["gpt-5.4-mini"]["experiment_id"]
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        lock_and_enqueue(conn, exp)
        tid, ec, task, rep, batch = conn.execute(
            "SELECT t.trial_id,t.experiment_candidate_id,t.task_id,t.rep,t.batch_no FROM sa_trials t "
            "JOIN sa_experiment_candidates ec USING (experiment_candidate_id) WHERE t.experiment_id=%s AND ec.label='S' "
            "ORDER BY t.task_id,t.rep LIMIT 1", (exp,)).fetchone()
        conn.execute("UPDATE sa_trials SET status='running' WHERE trial_id=%s", (tid,))
        span(conn, tid, error="env", result="unsupported_task_query")
        conn.execute("UPDATE sa_trials SET status='error',run_outcome='env_error',outcome_reason='env_mcp_server_down',"
                     "cost_krw=10 WHERE trial_id=%s", (tid,))
        tid2 = conn.execute("INSERT INTO sa_trials(experiment_id,experiment_candidate_id,task_id,rep,batch_no,run_no) "
                            "VALUES (%s,%s,%s,%s,%s,2) RETURNING trial_id", (exp, ec, task, rep, batch)).fetchone()[0]
        conn.execute("UPDATE sa_trials SET status='running' WHERE trial_id=%s", (tid2,))
        span(conn, tid2)
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=2 WHERE trial_id=%s", (tid2,))
        other = conn.execute("SELECT trial_id FROM sa_trials WHERE experiment_id=%s AND status='pending' LIMIT 1",
                             (exp,)).fetchone()[0]
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=2 WHERE experiment_id=%s "
                     "AND status='pending' AND trial_id<>%s", (exp, other))
        grading(conn, exp, "calibration")
        with pytest.raises(SystemExit, match="끝나지 않은 풀이 1개"):
            pilot.gate_numbers(conn, exp)
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=2 WHERE trial_id=%s", (other,))
        with pytest.raises(SystemExit, match="본 채점"):
            pilot.gate_numbers(conn, exp)
        grading(conn, exp, tags=["submission_missing"])
        assert pilot.gate_numbers(conn, exp)["trials"] == 120
        s_search = next(r for r in pilot.search_record(conn, exp) if r[0] == "S")
        assert s_search[1:3] == (60, 1)
        assert next(r for r in pilot.unsupported(conn, exp) if r[0] == "S")[1:] == (0, 60)
        report = gates.report_one(conn, exp)
    assert report["outcomes"] == [["A", "completed", 60], ["S", "completed", 60]]
    assert report["reruns"] == [["S", "env_mcp_server_down", 1]] and report["tool_error_spans"] == []
    assert report["cost_per_trial_krw"] == [["A", 2.0, 0], ["S", 130 / 60, 0]]
    assert report["graded"]["submission_missing"] == [["A", 60, 60], ["S", 60, 60]]
    assert report["rep_agreement"] == [["A", 30, 30, 1.0], ["S", 30, 30, 1.0]]


def test_held_run_report_and_exposure_recheck(fresh_db, capsys):
    """F5·F6: run·report --stage held 가 held 실험을 가리키고, 생성 뒤 생긴 열람이 있으면 시작하지 않음."""
    gates.main(["create", "--model", "openai:gpt-5.4-mini", "--model", "anthropic:claude-haiku-5-5"])
    held = ["held", "--reps", "3", "--budget", "50000", "--i-registered", "--model", "gpt-5.4-mini",
            "--model", "claude-haiku-5-5"]
    assert gates.main(held) == 0
    ids = gates.experiments("held")
    assert gates.main(["run", "--stage", "held"]) == 0   # 둘 다 시작 (서로의 풀이는 막지 않음)
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        pilot.check_held_before_run(conn, list(ids.values()))   # 묶음 안의 풀이는 다시 run 해도 안 막힘
        got = conn.execute("SELECT experiment_id, status FROM sa_experiments WHERE experiment_id = ANY(%s)",
                           (list(ids.values()),)).fetchall()
        assert {s for _, s in got} == {"running"}
        assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id = ANY(%s)",
                            (list(ids.values()),)).fetchone()[0] == 1080
        assert conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s",
                            (gates.state()["gpt-5.4-mini"]["experiment_id"],)).fetchone()[0] == "draft"
        capsys.readouterr()
        assert gates.main(["report", "--stage", "held"]) == 0
        assert {v["experiment_id"] for v in json.loads(capsys.readouterr().out).values()} == set(ids.values())
        # F9: 반복 일치율은 실험의 reps(3) 기준
        exp = ids["gpt-5.4-mini"]
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=CASE WHEN trial_id="
                     "(SELECT min(trial_id) FROM sa_trials WHERE experiment_id=%s) THEN NULL ELSE 1 END "
                     "WHERE experiment_id=%s", (exp, exp))
        grading(conn, exp)
        report = gates.report_one(conn, exp)
        assert report["rep_agreement"] == [["A", 90, 90, 1.0], ["S", 90, 90, 1.0]]
        # F10: 비용 없는 실행 수를 내고(값은 덜 센 것), 예산 제안은 거절
        assert sorted(m for *_, m in report["cost_per_trial_krw"]) == [0, 1]
    pilot.save(gate_experiment_id=exp)
    with pytest.raises(SystemExit, match="비용이 기록되지 않은 실행"):
        pilot.cmd_cost(None)
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        # 열람 기록이 생기면 held 실행을 시작하지 않음
        task = conn.execute("SELECT k.task_id FROM sa_tasks k JOIN sa_templates t USING (template_id) "
                            "WHERE t.split='held' LIMIT 1").fetchone()[0]
        user = conn.execute("SELECT user_id FROM sa_users LIMIT 1").fetchone()[0]
        conn.execute("INSERT INTO sa_task_exposures(task_id,seen_by,reason) VALUES (%s,%s,'시험')", (task, user))
    with pytest.raises(SystemExit, match="held 문항 열람 기록"):
        gates.main(["run", "--stage", "held"])


def test_bm25_offline_uses_all_dev_tasks():
    result = bm25.check()
    assert result["total"]["tasks"] == 122 and len(result["templates"]) == 30
    assert result["deferred"] == 29 and result["top_k"] == 5


def test_cost_includes_completed_judging(fresh_db, capsys):
    pilot.main(["register"])
    pilot.main(["create", "--stage", "gate"])
    exp = pilot.state()["gate_experiment_id"]
    with psycopg.connect(fresh_db, autocommit=True) as conn:
        lock_and_enqueue(conn, exp)
        conn.execute("UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=2 "
                     "WHERE experiment_id=%s", (exp,))
        with pytest.raises(SystemExit, match="본 채점"):
            pilot.cmd_cost(None)
        grading(conn, exp)
        conn.execute("INSERT INTO sa_cost_ledger(source,ref_id,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                     "SELECT 'judge',trial_id,experiment_id,'test',0,0,3 FROM sa_trials WHERE experiment_id=%s", (exp,))
    capsys.readouterr()
    assert pilot.cmd_cost(None) == 0
    output = capsys.readouterr().out
    assert output.count("풀이당 2.0원 + 채점 3.0원 = 합계 5.0원") == 3
    assert "본 실행 예산 제안: 7137원" in output
    assert "풀이 + 채점 실측 비용" in output
