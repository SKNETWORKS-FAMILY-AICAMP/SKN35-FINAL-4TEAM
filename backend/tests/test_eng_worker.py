"""① 실제 임시 DB에서 가짜 모델 풀이·원자적 저장·오래된 시도 차단을 확인합니다."""

import copy
import json
from contextlib import contextmanager
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from conftest import ROOT, load
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.json import Jsonb

from slotagent.common import contracts
from slotagent.common.hashing import agent_spec_hash, canonical_hash
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import build_config_snapshot, trial_seed
from slotagent.engine import advance
from slotagent.engine.loop import Dependencies, RunCancelled, ToolEnvironmentError
from slotagent.engine.worker import run_trial


@contextmanager
def temporary_engine_db(pg):
    """시험 작업 큐가 섞이지 않도록 별도 임시 DB를 만듭니다."""
    params = conninfo_to_dict(pg)
    name = "eng_core_" + uuid4().hex
    admin_uri = make_conninfo(**{**params, "dbname": "postgres"})
    uri = make_conninfo(**{**params, "dbname": name})
    with psycopg.connect(admin_uri, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(uri, autocommit=True) as conn:
                for path in sorted((ROOT / "backend" / "db" / "migrations").glob("*.sql")):
                    conn.execute(path.read_text(encoding="utf-8"))
            yield uri
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture(scope="module")
def engine_db(pg):
    with temporary_engine_db(pg) as uri:
        yield uri


@pytest.fixture
def experiment(engine_db, request):
    """① 전용 작은 실험을 만들어 다른 역할의 테스트 데이터와 분리합니다.
    indirect 로 "sequential" 을 주면 순차 검정(looks 2) 실험: 묶음 1 = T2-0, 묶음 2 = T3-0."""
    sequential = getattr(request, "param", None) == "sequential"
    with psycopg.connect(engine_db, autocommit=True) as conn:
        suffix = uuid4().hex[:12]

        def one(query, *values):
            return conn.execute(query, values).fetchone()[0]

        user = one(
            "INSERT INTO sa_users(email,name) VALUES (%s,'엔진 검사') RETURNING user_id", suffix + "@example.test"
        )
        domain = "eng_" + suffix
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES (%s,'엔진 검사','active')", (domain,))
        av = load("agent_version.json")
        if getattr(request, "param", None) in ("roles", "role_models"):
            from test_eng_roles import with_roles
            av = with_roles(av, **({"r1": {"model": "role-model-" + suffix}} if request.param == "role_models" else {}))
        whole = getattr(request, "param", None) in ("whole_agent", "whole_agent_memo", "whole_agent_multi")   # A = 우리 엔진, B = 외부 CLI
        if whole:
            av["spec"]["runtime"]["answer_tool"] = True
        agent = one("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'엔진 검사') RETURNING agent_id", user)
        av_id = one(
            """INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,model_provider,control_level,
                    model,temperature,instructions,spec,spec_hash) VALUES (%s,1,'spec_upload',%s,'C2',%s,%s,%s,%s,%s)
                    RETURNING agent_version_id""",
            agent,
            av["model_provider"],
            av["model"],
            av["temperature"],
            av["instructions"],
            Jsonb(av["spec"]),
            agent_spec_hash(av["model"], av["temperature"], av["instructions"], av["spec"]),
        )
        slot = one(
            """INSERT INTO sa_slots(agent_version_id,name,service,access,comparable)
                      VALUES (%s,'GitHub 조회',%s,%s,true) RETURNING slot_id""",
            av_id,
            *((None, None) if whole else ("github", "read")),
        )
        base = load("slot_and_candidates.json")["candidates"][0]["component_spec"]
        candidates = []
        for label in ["A", "B"]:
            if whole:
                from test_eng_external import CLI, ENGINE, OWN_TOOLS
                from test_eng_multi_structures import MULTI
                base = ENGINE if label == "A" else {**CLI, **{"whole_agent_memo": OWN_TOOLS, "whole_agent_multi": MULTI}.get(request.param, {})}
            own = bool({"memo_tools", "handoff_tools"} & set(base))   # 확인한 사람이 필수. 0020 전 DB 에도 쓰는 fixture 라 있을 때만 적음
            candidates.append(
                one(
                    """INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,is_baseline""" + (",confirmed_by)" if own else ")") + """
                                    VALUES (%s,%s,%s,%s,%s,%s,%s""" + (",%s)" if own else ")") + " RETURNING candidate_id",
                    slot,
                    label,
                    label,
                    base["kind"],
                    Jsonb(base),
                    canonical_hash(base),
                    label == "A",
                    *([user] if own else []),
                )
            )
        pack = one(
            """INSERT INTO sa_pack_versions(domain_code,pack_code,version,premises)
                      VALUES (%s,%s,'v1',%s) RETURNING pack_version_id""",
            domain,
            "eng_" + suffix,
            Jsonb(load("pack.json")["pack_version"]["premises"]),
        )
        conn.execute(
            """INSERT INTO sa_data_snapshots(pack_version_id,source_kind,location,content_hash,frozen_at)
                        VALUES (%s,'repo','fake://engine',%s,now())""",
            (pack, canonical_hash({"engine": suffix})),
        )
        template = one(
            """INSERT INTO sa_templates(pack_version_id,code,question_pattern,is_representative,split,required_capabilities)
                         VALUES (%s,'T2','열린 이슈 조회',false,'held','["github.issues.read"]') RETURNING template_id""",
            pack,
        )
        task_data = next(t for t in load("pack.json")["tasks"] if t["code"] == "T2-0")
        task = one(
            """INSERT INTO sa_tasks(template_id,code,prompt,slot_values,seed)
                     VALUES (%s,'T2-0',%s,%s,%s) RETURNING task_id""",
            template,
            task_data["prompt"],
            Jsonb(task_data["slot_values"]),
            task_data["seed"],
        )
        plan_tasks, scope = [{"task_id": task, "batch_no": 1}], {"T2": "in_scope"}
        if sequential:
            second = one(
                """INSERT INTO sa_templates(pack_version_id,code,question_pattern,is_representative,split,required_capabilities)
                             VALUES (%s,'T3','열린 이슈 조회 2',false,'held','["github.issues.read"]') RETURNING template_id""",
                pack,
            )
            plan_tasks.append({"task_id": one(
                "INSERT INTO sa_tasks(template_id,code,prompt,slot_values,seed) VALUES (%s,'T3-0',%s,%s,%s) RETURNING task_id",
                second, task_data["prompt"], Jsonb(task_data["slot_values"]), task_data["seed"]), "batch_no": 2})
            scope["T3"] = "in_scope"
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        source = load("experiment.json")
        if sequential:
            source["prereg"]["sequential"] = {"method": "group_sequential", "looks": 2}
        plan = copy.deepcopy(source["plan"])
        plan["tasks"] = plan_tasks
        exp = one(
            """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
                    VALUES ('compare',%s,%s,%s,1,%s,%s,100,%s) RETURNING experiment_id""",
            av_id,
            slot,
            pack,
            Jsonb(source["prereg"]),
            Jsonb(plan),
            user,
        )
        for label, candidate in zip(["A", "B"], candidates, strict=True):
            snap, digest = build_config_snapshot(conn, candidate)
            conn.execute(
                """INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash,template_scope)
                            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (exp, candidate, label, "baseline" if label == "A" else "candidate", Jsonb(snap), digest, Jsonb(scope)),
            )
        conn.execute(
            """INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)""",
            ("price." + av["model"], Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2})),
        )
        if whole:
            conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','','price.gpt-6.2-sol',%s)",
                         (Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2}),))
        assert one("SELECT lock_experiment(%s)", exp) == 2 * len(plan_tasks)
        trials = [
            r[0]
            for r in conn.execute("SELECT trial_id FROM sa_trials WHERE experiment_id=%s ORDER BY trial_id", (exp,))
        ]
        yield conn, {"experiment": exp, "trials": trials, "seed": task_data["seed"]}


def dependencies(tool=None):
    model = FakeModel(
        [
            Reply(
                tool_calls=(ToolCall("issues", "list_issues", '{"owner":"acme","repo":"ops-service","state":"open"}'),),
                in_tokens=100,
                out_tokens=10,
            ),
            Reply(text="열린 이슈는 145, 148입니다.", in_tokens=120, out_tokens=12),
        ]
    )
    return Dependencies(model, tool or (lambda *args: '[{"number":145},{"number":148}]'))


def test_trial_read_and_atomic_storage_and_single_grading_handoff(experiment):
    conn, ids = experiment
    for trial in ids["trials"]:
        result = run_trial(conn, trial, deps=dependencies())
        contracts.validate("trace", result.trace)
        assert result.outcome == "completed"
        assert result.trace["trial_id"] == trial
        assert result.trace["attempt"] == 1
        assert result.trace["spans"][0]["attributes"]["model.seed"] == trial_seed(ids["seed"], 0)
        row = conn.execute(
            "SELECT status,in_tokens,out_tokens,cost_krw,tool_desc_tokens FROM sa_trials WHERE trial_id=%s", (trial,)
        ).fetchone()
        assert row == ("finished", 220, 22, Decimal("0.264"), None)
        assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s", (trial,)).fetchone() == (3,)
        assert conn.execute(
            "SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s", (trial,)
        ).fetchone() == (2, Decimal("0.264"))
    assert conn.execute(
        "SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)
    ).fetchone() == (1,)
    assert conn.execute(
        "SELECT count(*) FROM sa_jobs WHERE kind='grade' AND (payload->>'grading_run_id')::bigint IN "
        "(SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s)",
        (ids["experiment"],),
    ).fetchone() == (1,)
    fake = dependencies()
    assert run_trial(conn, ids["trials"][0], deps=fake) is None
    assert not fake.model.requests


def test_trial_persists_output_truncation(experiment):
    conn, ids = experiment
    trial = ids["trials"][0]
    model = FakeModel([Reply(text="", finish_reason="length", out_tokens=1000)])
    result = run_trial(conn, trial, deps=Dependencies(model, lambda *args: ""))
    assert result.outcome == "agent_error"
    row = conn.execute(
        "SELECT status,run_outcome,outcome_reason,final_answer,out_tokens FROM sa_trials WHERE trial_id=%s",
        (trial,),
    ).fetchone()
    assert row == ("error", "agent_error", "agent_output_truncated", None, 1000)
    row = conn.execute(
        "SELECT attributes->>'engine.output_truncated' FROM sa_spans WHERE trial_id=%s",
        (trial,),
    ).fetchone()
    assert row == ("true",)


def test_budget_exhaustion_does_not_call_model(experiment):
    conn, ids = experiment
    conn.execute(
        """INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw)
                    VALUES ('trial',%s,'fake',0,0,100)""",
        (ids["experiment"],),
    )
    deps = dependencies()
    assert run_trial(conn, ids["trials"][0], deps=deps) is None
    assert not deps.model.requests
    assert conn.execute(
        "SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s", (ids["experiment"],)
    ).fetchone() == ("stopped", "budget")
    assert conn.execute(
        "SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status='cancelled'", (ids["experiment"],)
    ).fetchone() == (2,)


def test_budget_checked_before_each_model_call(experiment):
    """보고서 ⑨: 진행 중 풀이도 새 호출 직전에 장부 합을 확인. 받은 비용은 남고, 마지막 답을 받은 풀이는 저장됨."""
    conn, ids = experiment
    exp = ids["experiment"]
    conn.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                 "VALUES ('trial',%s,'fake',0,0,99.85)", (exp,))   # 예산 100. 호출 1·2 비용 0.12·0.144

    # 첫 풀이: 호출 1 뒤 99.97 < 100 → 호출 2 허용, 마지막 답으로 100.114 가 돼도 결과는 저장
    first = dependencies()
    assert run_trial(conn, ids["trials"][0], deps=first).outcome == "completed"
    assert len(first.model.requests) == 2

    # 둘째 풀이: 이미 넘었으므로 시작 전 검사에서 멈춤 (초과 폭 = 마지막 호출 1건 0.114원)
    second = dependencies()
    assert run_trial(conn, ids["trials"][1], deps=second) is None
    assert not second.model.requests
    assert conn.execute("SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone() \
        == ("stopped", "budget")


def test_budget_reached_mid_trial_blocks_next_call(experiment):
    conn, ids = experiment
    exp = ids["experiment"]
    conn.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                 "VALUES ('trial',%s,'fake',0,0,99.85)", (exp,))

    def tool(*args):   # 도구 실행 중 다른 워커가 1원을 씀 → 다음 호출 전 합 100.97
        with psycopg.connect(conn.info.dsn, password=conn.info.password, autocommit=True) as other:
            other.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                          "VALUES ('judge',%s,'fake',0,0,1)", (exp,))
        return '[{"number":145}]'

    deps = dependencies(tool)
    with pytest.raises(RunCancelled, match="예산"):
        run_trial(conn, ids["trials"][0], deps=deps)
    assert len(deps.model.requests) == 1
    assert conn.execute("SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone() \
        == ("stopped", "budget")
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (ids["trials"][0],)).fetchone() \
        == ("cancelled",)
    assert conn.execute("SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s",
                        (ids["trials"][0],)).fetchone() == (1, Decimal("0.12"))   # 받은 호출 비용은 보존


def test_failed_handoff_rolls_back_results_and_keeps_received_costs(experiment, monkeypatch):
    conn, ids = experiment

    def fail(*args):
        raise RuntimeError("인계 실패")

    monkeypatch.setattr(advance, "on_trial_finished", fail)
    trial = ids["trials"][0]
    with pytest.raises(RuntimeError, match="인계 실패"):
        run_trial(conn, trial, deps=dependencies())
    assert conn.execute("SELECT status,attempt,started_at FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == (
        "pending",
        2,
        None,
    )
    assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s", (trial,)).fetchone() == (0,)
    assert conn.execute(
        "SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE ref_id=%s AND source='trial'", (trial,)
    ).fetchone() == (2, Decimal("0.264"))
    monkeypatch.undo()
    result = run_trial(conn, trial, deps=dependencies())
    assert result.outcome == "completed"
    assert result.trace["attempt"] == 2
    assert conn.execute(
        "SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE ref_id=%s AND source='trial'", (trial,)
    ).fetchone() == (4, Decimal("0.528"))


def test_old_attempt_cannot_persist_after_reassignment(experiment):
    conn, ids = experiment
    trial = ids["trials"][0]

    def tool(*args):
        conn.execute("UPDATE sa_trials SET attempt=attempt+1 WHERE trial_id=%s", (trial,))
        return "[]"

    with pytest.raises(RunCancelled):
        run_trial(conn, trial, deps=dependencies(tool))
    assert conn.execute("SELECT status,attempt FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == ("running", 2)
    assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s", (trial,)).fetchone() == (0,)


def test_no_default_can_accidentally_call_paid_model(experiment):
    conn, ids = experiment
    with pytest.raises(NotImplementedError):
        run_trial(conn, ids["trials"][0])
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (ids["trials"][0],)).fetchone() == (
        "pending",
    )


@pytest.mark.parametrize(
    "failure", [ValueError("인증 오류"), NotImplementedError("미지원 회사"), RuntimeError("응답 부족")]
)
def test_model_exceptions_release_attempt_and_allow_retry(experiment, failure):
    conn, ids = experiment
    deps = dependencies()

    def fail(**kwargs):
        raise failure

    deps.model.chat = fail
    trial = ids["trials"][0]
    with pytest.raises(type(failure)) as caught:
        run_trial(conn, trial, deps=deps)
    assert caught.value is failure
    assert conn.execute("SELECT status,attempt FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == ("pending", 2)
    assert run_trial(conn, trial, deps=dependencies()).outcome == "completed"


@pytest.mark.parametrize("approve", [True, False])
def test_write_is_stored_with_task_confirmation_and_never_executed(experiment, approve):
    conn, ids = experiment
    trial = ids["trials"][0]
    args = {"owner": "acme", "repo": "ops-service", "title": "x"}
    if approve:
        policy = {
            "schema_version": 1,
            "responses": [{"capability": "github.issues.write", "target": ["ops-service"], "decision": "approve"}],
        }
        conn.execute("SET session_replication_role = replica")  # 잠긴 팩의 시험용 정책만 직접 넣음
        conn.execute(
            "UPDATE sa_tasks SET confirmation=%s WHERE task_id=(SELECT task_id FROM sa_trials WHERE trial_id=%s)",
            (Jsonb(policy), trial),
        )
        conn.execute("SET session_replication_role = DEFAULT")
    ask = json.dumps({"action": {"tool_name": "create_issue", "arguments": args}})
    called = []
    deps = Dependencies(
        FakeModel(
            [
                Reply(tool_calls=(ToolCall("c", "request_user_confirmation", ask),)),
                Reply(tool_calls=(ToolCall("w", "create_issue", json.dumps(args)),)),
                Reply(text="끝"),
            ]
        ),
        lambda *a: called.append(a),
    )
    assert run_trial(conn, trial, deps=deps).outcome == "completed"
    assert not called
    assert conn.execute(
        """SELECT w.tool_name,w.payload,w.in_rule_list,w.user_confirmed,s.name,s.attempt
           FROM sa_write_intents w JOIN sa_spans s USING (span_id) WHERE w.trial_id=%s""",
        (trial,),
    ).fetchall() == [("create_issue", args, True, approve, "create_issue", 1)]


def test_write_scenario_is_read_from_task(experiment):
    conn, ids = experiment
    trial = ids["trials"][0]
    args = {"owner": "acme", "repo": "ops-service", "title": "x"}
    policy = {
        "schema_version": 1,
        "responses": [{"capability": "github.issues.write", "target": ["ops-service"], "decision": "approve"}],
    }
    scenario = {
        "schema_version": 1,
        "writes": [
            {
                "capability": "github.issues.write",
                "target": ["ops-service"],
                "outcomes": [{"status": "unknown", "applied": True, "result": {"number": 301}}],
            }
        ],
    }
    conn.execute("SET session_replication_role = replica")
    conn.execute(
        """UPDATE sa_tasks SET confirmation=%s, write_scenario=%s
           WHERE task_id=(SELECT task_id FROM sa_trials WHERE trial_id=%s)""",
        (Jsonb(policy), Jsonb(scenario), trial),
    )
    conn.execute("SET session_replication_role = DEFAULT")
    ask = json.dumps({"action": {"tool_name": "create_issue", "arguments": args}})
    deps = Dependencies(
        FakeModel(
            [
                Reply(tool_calls=(ToolCall("c", "request_user_confirmation", ask),)),
                Reply(tool_calls=(ToolCall("w", "create_issue", json.dumps(args)),)),
                Reply(tool_calls=(ToolCall("r", "get_write_result", '{"write_ref":"w1"}'),)),
                Reply(text="끝"),
            ]
        ),
        lambda *a: pytest.fail("밖으로 나가면 안 됩니다."),
    )
    assert run_trial(conn, trial, deps=deps).outcome == "completed"
    rows = dict(
        conn.execute("SELECT name, tool_result FROM sa_spans WHERE trial_id=%s AND kind='tool'", (trial,)).fetchall()
    )
    assert json.loads(rows["create_issue"])["status"] == "unknown"
    assert json.loads(rows["get_write_result"])["result"] == {"number": 301}


def test_exact_writes_kind_is_stored(experiment):
    conn, ids = experiment
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            """INSERT INTO sa_answer_conditions(task_id,seq,kind,spec)
               SELECT task_id,99,'exact_writes','{"schema_version":1,"writes":[]}' FROM sa_trials WHERE trial_id=%s""",
            (ids["trials"][0],),
        )
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(
            "INSERT INTO sa_answer_conditions(task_id,seq,kind,spec) "
            "SELECT task_id,99,'other','{}' FROM sa_trials WHERE trial_id=%s",
            (ids["trials"][0],),
        )


def test_tool_error_is_saved_in_error_column(experiment):
    conn, ids = experiment
    deps = Dependencies(
        FakeModel([Reply(tool_calls=(ToolCall("bad", "absent", "{}"),)), Reply(text="끝")]), lambda *a: "[]"
    )
    trial = ids["trials"][0]
    run_trial(conn, trial, deps=deps)
    assert conn.execute("SELECT error FROM sa_spans WHERE trial_id=%s AND kind='tool'", (trial,)).fetchone() == (
        "agent_invalid_tool_call",
    )


def test_cancelled_signal_releases_current_attempt(experiment):
    conn, ids = experiment
    deps = dependencies()
    deps.cancelled = lambda: True
    trial = ids["trials"][0]
    with pytest.raises(RunCancelled):
        run_trial(conn, trial, deps=deps)
    assert conn.execute("SELECT status,attempt FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == ("pending", 2)


def test_stopped_experiment_does_not_leave_released_trial_pending(experiment):
    conn, ids = experiment
    trial = ids["trials"][0]

    def stop_then_fail(*args):
        advance.stop_experiment(conn, ids["experiment"], "user")
        raise RuntimeError("중단 중 도구 실패")

    with pytest.raises(RuntimeError, match="중단 중 도구 실패"):
        run_trial(conn, trial, deps=dependencies(stop_then_fail))
    assert conn.execute("SELECT status,attempt FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == (
        "cancelled",
        2,
    )


def test_recovery_failure_keeps_original_exception(experiment, monkeypatch):
    from slotagent.engine import worker

    conn, ids = experiment
    original = ValueError("원래 모델 오류")
    deps = dependencies()

    def fail_model(**kwargs):
        raise original

    def fail_recovery(*args):
        raise RuntimeError("비공개 DB 오류 원문")

    deps.model.chat = fail_model
    monkeypatch.setattr(worker, "_release_attempt", fail_recovery)
    with pytest.raises(ValueError) as caught:
        run_trial(conn, ids["trials"][0], deps=deps)
    assert caught.value is original
    assert "상태 복구 실패" in original.__notes__[0]
    assert "비공개" not in original.__notes__[0]


@pytest.mark.parametrize("value", ["NaN", "1e999", "[" * 65 + "]" * 65])
def test_read_tool_unstorable_args_are_rejected_and_saved(experiment, value):
    conn, data = experiment
    raw = '{"owner":"acme","repo":"ops-service","x":' + value + "}"
    model = FakeModel([Reply(tool_calls=(ToolCall("a", "list_issues", raw),)), Reply(text="끝")])
    run_trial(conn, data["trials"][0], deps=Dependencies(model, lambda *a: pytest.fail("실행하면 안 됩니다.")))
    rows = conn.execute(
        "SELECT error, tool_args FROM sa_spans WHERE trial_id=%s AND kind='tool'", (data["trials"][0],)
    ).fetchall()
    assert rows == [("agent_invalid_tool_call", {})]
    assert raw in json.dumps(
        [c["function"]["arguments"] for c in conn.execute(
            "SELECT attributes->'tool_calls' FROM sa_spans WHERE trial_id=%s AND kind='llm' ORDER BY seq LIMIT 1",
            (data["trials"][0],),
        ).fetchone()[0]]
    ).replace('\\"', '"')


def test_env_error_is_rerun_once_before_grading(experiment):
    """환경 오류 풀이는 채점 전에 같은 seed 로 run_no=2 행이 자동으로 생기고, 다시 오류면 더 안 만듦 (max_env_retries=1)."""
    conn, ids = experiment

    def down(*args):
        raise ToolEnvironmentError()

    first, other = ids["trials"]
    assert run_trial(conn, first, deps=dependencies(down)).outcome == "env_error"
    assert run_trial(conn, other, deps=dependencies()).outcome == "completed"
    retry = conn.execute(
        "SELECT trial_id,status,run_no FROM sa_trials WHERE experiment_id=%s AND run_no=2", (ids["experiment"],)
    ).fetchone()
    assert retry[1:] == ("pending", 2)
    assert conn.execute(
        "SELECT count(*) FROM sa_jobs WHERE kind='run_trial' AND payload->>'trial_id'=%s", (str(retry[0]),)
    ).fetchone() == (1,)
    assert conn.execute("SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)).fetchone() == (0,)
    result = run_trial(conn, retry[0], deps=dependencies(down))
    assert result.outcome == "env_error"
    assert result.trace["spans"][0]["attributes"]["model.seed"] == trial_seed(ids["seed"], 0)
    assert conn.execute("SELECT max(run_no) FROM sa_trials WHERE experiment_id=%s", (ids["experiment"],)).fetchone() == (2,)
    assert conn.execute("SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)).fetchone() == (1,)


def no_env_rerun(conn, ids):
    """환경 오류를 '끝난 풀이'로만 쓰는 시험용: max_env_retries=0 으로 자동 재실행을 끔 (잠긴 실험이라 트리거만 잠시 끔)."""
    conn.execute("SET session_replication_role = replica")
    conn.execute(
        "UPDATE sa_experiments SET prereg = prereg || '{\"max_env_retries\": 0}' WHERE experiment_id=%s",
        (ids["experiment"],),
    )
    conn.execute("SET session_replication_role = DEFAULT")


@pytest.mark.parametrize("experiment", ["roles"], indirect=True)
def test_role_agent_runs_through_the_worker_with_one_approval_state(experiment):
    """P-18: 앞 역할은 조회, 마지막 역할이 확인 뒤 쓰기. 역할 표시는 sa_spans.attributes 에 저장."""
    conn, ids = experiment
    trial = ids["trials"][0]
    args = {"owner": "acme", "repo": "ops-service", "title": "x"}
    policy = {"schema_version": 1,
              "responses": [{"capability": "github.issues.write", "target": ["ops-service"], "decision": "approve"}]}
    conn.execute("SET session_replication_role = replica")  # 잠긴 팩의 시험용 정책만 직접 넣음
    conn.execute("UPDATE sa_tasks SET confirmation=%s WHERE task_id=(SELECT task_id FROM sa_trials WHERE trial_id=%s)",
                 (Jsonb(policy), trial))
    conn.execute("SET session_replication_role = DEFAULT")
    ask = json.dumps({"action": {"tool_name": "create_issue", "arguments": args}})
    deps = Dependencies(FakeModel([
        Reply(tool_calls=(ToolCall("r", "list_issues", '{"owner":"acme","repo":"ops-service"}'),)),
        Reply(text="이슈 145"),
        Reply(tool_calls=(ToolCall("c", "request_user_confirmation", ask),)),
        Reply(tool_calls=(ToolCall("w", "create_issue", json.dumps(args)),)),
        Reply(text="끝"),
    ]), lambda *a: '[{"number":145}]')
    assert run_trial(conn, trial, deps=deps).outcome == "completed"
    rows = conn.execute("SELECT kind,name,attributes->>'agent.role' FROM sa_spans WHERE trial_id=%s ORDER BY seq",
                        (trial,)).fetchall()
    assert [r[2] for r in rows] == ["investigator"] * 3 + ["reporter"] * 5
    assert conn.execute("SELECT tool_name,user_confirmed FROM sa_write_intents WHERE trial_id=%s",
                        (trial,)).fetchall() == [("create_issue", True)]
    from slotagent.api.eng_trial_explain import respond
    from slotagent.grading.eng_explain import explain_trial
    explained = explain_trial(conn, trial)
    assert [t["role"] for t in explained["tools"]] == ["investigator", "reporter", "reporter"]
    assert "role" not in respond(explained, "T2", held=False, full=True)["tools"][0]   # 계약 밖 칸은 안 보냄


@pytest.mark.parametrize("experiment", ["role_models"], indirect=True)
def test_each_role_is_run_and_priced_with_its_own_model(experiment):
    conn, ids = experiment
    main, other = conn.execute(
        """SELECT config_snapshot->'model'->>'name', config_snapshot->'roles'->1->>'model'
             FROM sa_experiment_candidates WHERE experiment_id=%s LIMIT 1""", (ids["experiment"],)).fetchone()

    def deps():
        return Dependencies(FakeModel([Reply(text="열린 이슈 145", in_tokens=1000, out_tokens=0),
                                       Reply(text="145", in_tokens=1000, out_tokens=0)]), lambda *args: "[]")

    real = deps()
    real.model.is_fake = False
    with pytest.raises(ValueError, match="가격표"):   # 역할 모델의 가격만 없어도 실제 호출 전에 멈춤
        run_trial(conn, ids["trials"][0], deps=real)
    assert real.model.requests == []
    price = conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s) RETURNING setting_id",
                         ("price." + other, Jsonb({"in_per_1k_krw": 10, "out_per_1k_krw": 20}))).fetchone()[0]
    run = deps()
    run_trial(conn, ids["trials"][0], deps=run)
    assert [r["model"] for r in run.model.requests] == [main, other]
    assert conn.execute("SELECT cost_krw FROM sa_trials WHERE trial_id=%s", (ids["trials"][0],)).fetchone()[0] == Decimal(11)
    assert conn.execute("SELECT cost_krw FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s AND price_setting_id=%s",
                        (ids["trials"][0], price)).fetchall() == [(Decimal(10),)]

    from slotagent.reports import _report_context
    grading = conn.execute("""INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose)
                              SELECT experiment_id,pack_version_id,'t','calibration' FROM sa_experiments WHERE experiment_id=%s
                              RETURNING grading_run_id""", (ids["experiment"],)).fetchone()[0]
    assert f"A {main} + {other}" in _report_context(conn, grading, ids["experiment"], 1, 1)[1]


def test_run_quote_uses_the_dearest_role_model(monkeypatch):
    from unittest.mock import MagicMock

    from slotagent.api import eng_experiments

    prices = {"price.cheap": {"in_per_1k_krw": 1, "out_per_1k_krw": 1}, "price.dear": {"in_per_1k_krw": 10, "out_per_1k_krw": 1}}
    monkeypatch.setattr(eng_experiments.proposal, "setting_at", lambda conn, key, now, *scope: prices.get(key))
    monkeypatch.setattr(eng_experiments, "check_practice_tools", lambda conn, experiment_id: None, raising=False)

    def quote(*roles):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ("draft", {"tasks": [1]}, 1, None)
        conn.execute.return_value.fetchall.return_value = [("h", {"model": {"name": "cheap"}, "roles": list(roles)})]
        return eng_experiments.run_quote(conn, 1)["estimated_krw"]

    assert quote() == quote({"name": "a"}) == [12, 35]
    assert quote({"name": "a", "model": "dear"}) == [102, 305]
    assert quote({"name": "a", "model": "unpriced"}) is None


def test_run_quote_includes_judge_cost_charged_to_the_same_budget(monkeypatch):
    """실험 54(12/27): 풀이 비용만 보고 예산을 잡아 채점 중에 멈춤. 최소 예산(위쪽)에 판정기 비용이 들어가야 함."""
    from unittest.mock import MagicMock

    from slotagent.api import eng_experiments

    settings = {
        "price.agent": {"in_per_1k_krw": 1, "out_per_1k_krw": 1},
        "price.judge": {"in_per_1k_krw": 2, "out_per_1k_krw": 4},
        "price.grounded": {"in_per_1k_krw": 4, "out_per_1k_krw": 8},
        "judge.model": "judge",
        "judge.settings": {"votes": 3, "questions": ["grounded", "result_class"], "grounded_model": "grounded"},
    }
    monkeypatch.setattr(eng_experiments.proposal, "setting_at", lambda conn, key, now, *scope: settings.get(key))
    monkeypatch.setattr(eng_experiments, "check_practice_tools", lambda conn, experiment_id: None, raising=False)
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = ("draft", {"tasks": [1, 2]}, 1, None)
    conn.execute.return_value.fetchall.return_value = [("h", {"model": {"name": "agent"}})]

    quote = eng_experiments.run_quote(conn, 1)
    # 위: 풀이 2 x 3표 x (9000토큰 x (2+4) + 250토큰 x (4+8)) / 1000 = 342, 아래: 그 1/4 비율에 6000·150토큰
    assert quote["judge_krw"] == [57, 342]
    assert quote["estimated_krw"] == [81, 412]  # 풀이 24~70원을 더함

    del settings["price.grounded"]
    quote = eng_experiments.run_quote(conn, 1)
    assert quote["judge_krw"] is None and quote["estimated_krw"] is None
