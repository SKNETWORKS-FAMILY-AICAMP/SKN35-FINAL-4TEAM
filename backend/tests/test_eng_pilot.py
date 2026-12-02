"""① 평가팩 it_ops v0.2 의 문항을 실제 엔진·DB·규칙 채점까지 연결합니다. 모델은 골든 궤적을 따라 하는 가짜입니다.

- 서버 시험: ② 연습 MCP 서버 0.2.1 을 풀이마다 실제 프로세스(로컬·Docker)로 띄웁니다.
- 재생 시험: 골든에 적힌 조회 결과를 돌려줍니다. 쓰기·승인은 실제 write_proxy 가 처리합니다.
등록(④)·판정(②)·분석(③)이 없는 부분은 DB에 직접 넣거나 가짜 판정을 주입합니다. 팩 잠금은 임시 DB에서만 합니다.
모델이 골든 대본이라 held 문항을 실제 모델에 노출하지 않습니다. v0.1 은 기록 보존용으로 저장소에 남아 있습니다.
"""

import copy
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from functools import lru_cache

import jsonschema
import psycopg
import pytest
from conftest import ROOT, load
from psycopg.types.json import Jsonb
from test_eng_worker import engine_db as engine_db

from slotagent.common import checks, contracts
from slotagent.common.hashing import agent_spec_hash, canonical_hash
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import build_config_snapshot
from slotagent.engine.eng_docker import DockerServer, DockerStdioConfig
from slotagent.engine.eng_stdio import TASK_CODE, LocalStdioConfig
from slotagent.engine.lock import lock_and_enqueue
from slotagent.engine.loop import Dependencies, run_agent
from slotagent.engine.write_proxy import BUILTIN_NAMES
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_pipeline import JudgeNotConnected, Verdict, check_conditions, grade
from slotagent.packs.loader import load_pack
from slotagent.workers.eng_main import grade_once, run_once

PACK = ROOT / "packs/it_ops/v0.2"
IMAGE = "slotagent-it-ops-v02:0.2.1"


@lru_cache
def read(name):
    return json.loads((PACK / name).read_text(encoding="utf-8"))


TASKS = {t["code"]: t for t in read("pack.json")["tasks"]}
GOLDEN = read("pack.json")["golden"]
DEV = [t["code"] for t in read("pack.json")["templates"] if t["split"] == "dev"]
SERVER = read("practice/servers.json")


def success(template):
    return next(g for g in GOLDEN if (g["template"], g["kind"]) == (template, "success"))


def calls(golden):
    return [s for s in read(golden["trace"])["spans"] if s["kind"] == "tool"]


def replies(golden):
    tools = [
        Reply(tool_calls=(ToolCall(f"c{n}", s["name"], json.dumps(s["tool_args"], ensure_ascii=False)),),
              in_tokens=10, out_tokens=1)
        for n, s in enumerate(calls(golden))
    ]
    return [*tools, Reply(text=read(golden["trace"])["final_answer"], in_tokens=10, out_tokens=1)]


class ByPrompt:
    """문항 문장으로 대본을 고릅니다. 워커가 어떤 순서로 풀이를 가져가도 같습니다."""

    is_fake = True

    def __init__(self, goldens):
        self.scripts = {TASKS[g["task_code"]]["prompt"]: g for g in goldens}
        assert len(self.scripts) == len(goldens)

    def chat(self, **request):
        golden = self.current = self.scripts[request["messages"][1]["content"]]
        step = sum(m["role"] == "assistant" for m in request["messages"])
        self.step = step
        return FakeModel([replies(golden)[step]]).chat(**request)

    def call_tool(self, name, args, _):
        """지금 풀이의 골든에 적힌 조회 결과. 다른 유형이 같은 조회를 써도 섞이지 않습니다."""
        span = calls(self.current)[self.step]
        assert (span["name"], span["tool_args"]) == (name, args)
        return span["tool_result"]


def tool_definitions(names):
    """② 서버 0.2.1 명세 그대로 (서버 tools/list 와 스키마가 같아야 시작됨)."""
    rows = [t for t in SERVER["tools"] if t["name"] in names]
    assert {r["name"] for r in rows} == set(names)
    return rows


def agent_spec(names, tools=None):
    spec = copy.deepcopy(load("agent_version.json")["spec"])
    spec["tools"] = tools if tools is not None else tool_definitions(names)
    names_ = {"github": "GitHub", "slack": "Slack"}
    spec["services"] = [{"code": c, "name": names_.get(c, c)} for c in sorted({t["service"] for t in spec["tools"]})]
    spec["mcp_servers"] = [{"name": SERVER["server_id"], "package": SERVER["server_id"], "version": SERVER["version"],
                            "transport": "stdio", "image_digest": None}]
    checks.check_registration("spec_upload", spec)
    return contracts.validate("agent_spec", spec)


@pytest.fixture(scope="module")
def pack_id(engine_db):
    with psycopg.connect(engine_db, autocommit=True) as conn:
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT 운영','active')")
        pack = load_pack(conn, PACK)
        # 제품 잠금(lock_pack)은 독립 검증 기록이 있어야 합니다. 임시 DB라 상태만 바꿉니다.
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        yield pack


def create_experiment(conn, pack_id, goldens, names, tools=None):
    """④ register_agent·실험 저장이 할 일을 대신합니다. 자리와 기준 후보는 ①의 checks 함수로 만듭니다."""

    def one(query, *values):
        return conn.execute(query, values).fetchone()[0]

    av, spec = load("agent_version.json"), agent_spec(names, tools)
    user = one("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()::text,'파일럿') RETURNING user_id")
    agent = one("INSERT INTO sa_agents(owner_id,name,domain_code) VALUES (%s,'파일럿','it_ops') RETURNING agent_id", user)
    version = one(
        """INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,model_provider,control_level,model,
           temperature,instructions,spec,spec_hash) VALUES (%s,1,'spec_upload',%s,'C2',%s,0,%s,%s,%s)
           RETURNING agent_version_id""",
        agent, av["model_provider"], av["model"], av["instructions"], Jsonb(spec),
        agent_spec_hash(av["model"], 0, av["instructions"], spec),
    )
    chosen = None
    for slot in checks.build_slots("spec_upload", "C2", spec):
        slot_id = one(
            """INSERT INTO sa_slots(agent_version_id,name,service,access,comparable,not_comparable_reason)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING slot_id""",
            version, slot["name"], slot["service"], slot["access"], slot["comparable"], slot["not_comparable_reason"],
        )
        comp = checks.baseline_component(spec, slot)
        for label in ("A", "B") if slot["comparable"] else ("A",):
            candidate = one(
                """INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,is_baseline)
                   VALUES (%s,%s,%s,'tool_bundle',%s,%s,%s) RETURNING candidate_id""",
                slot_id, label, label, Jsonb(comp), canonical_hash(comp), label == "A",
            )
            if slot["comparable"]:
                chosen = (slot_id, [*(chosen[1] if chosen and chosen[0] == slot_id else []), candidate])  # 마지막 비교 자리
    source = load("experiment.json")
    codes = [g["task_code"] for g in goldens]
    plan = {**copy.deepcopy(source["plan"]), "tasks": [
        {"task_id": one("SELECT task_id FROM sa_tasks k JOIN sa_templates t USING(template_id) "
                        "WHERE t.pack_version_id=%s AND k.code=%s", pack_id, code), "batch_no": 1} for code in codes]}
    slot_id, candidates = chosen
    exp = one(
        """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
           VALUES ('compare',%s,%s,%s,1,%s,%s,100000,%s) RETURNING experiment_id""",
        version, slot_id, pack_id, Jsonb(source["prereg"]), Jsonb(plan), user,
    )
    templates = read("pack.json")["templates"]
    for label, candidate in zip("AB", candidates, strict=True):
        snap, digest = build_config_snapshot(conn, candidate)
        scope = checks.template_scope(snap["tools"], templates)
        scope = {t: s for t, s in scope.items() if t in {g["template"] for g in goldens}}
        # 이름표가 없는 연습 조회 도구가 있어도 여기서 쓰는 유형은 모두 범위 안이어야 합니다.
        assert set(scope.values()) == {"in_scope"}, scope
        conn.execute(
            """INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash,
               template_scope) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (exp, candidate, label, "baseline" if label == "A" else "candidate", Jsonb(snap), digest, Jsonb(scope)),
        )
    conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
                 ("price." + av["model"], Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2})))
    lock_and_enqueue(conn, exp)
    return exp


def by_rules(_, item):
    """② 판정 자리의 가짜. 관문 조건이 모두 규칙으로 통과했을 때만 정답."""
    if item.run_outcome == "completed" and all(c.passed for c in item.conditions if c.gate):
        return Verdict("correct")
    return Verdict("wrong_assertion", "final_answer")


def run_experiment(uri, exp, goldens, *, stdio=None):
    def connect():
        return psycopg.connect(uri, autocommit=True)

    model = ByPrompt(goldens)
    deps = Dependencies(model, model.call_tool if stdio is None else forbidden_call)
    done = 0
    while run_once(connect, "pilot", deps=deps, stdio=stdio):
        done += 1
    with connect() as conn:
        trials = conn.execute("SELECT status,run_outcome,count(*) FROM sa_trials WHERE experiment_id=%s GROUP BY 1,2",
                              (exp,)).fetchall()
        assert trials == [("finished", "completed", done)] and done == 2 * len(goldens), trials
        run = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (exp,)).fetchall()
        assert len(run) == 1
        with pytest.raises(JudgeNotConnected):  # 판정 함수 없이는 규칙 결과만 남음
            grade(conn, run[0][0])
        assert conn.execute("SELECT count(*) FROM sa_trial_grades WHERE grading_run_id=%s", run[0]).fetchone() == (0,)
    assert grade_once(connect, "pilot-grade", classify=by_rules)
    return run[0][0]


def forbidden_call(*_):
    raise AssertionError("서버 시험에서 가짜 조회를 부르면 안 됩니다.")


def check_results(conn, exp, run_id, goldens):
    rows = conn.execute(
        """SELECT k.code,c.seq,r.passed FROM sa_condition_results r JOIN sa_answer_conditions c USING(answer_condition_id)
           JOIN sa_trials t USING(trial_id) JOIN sa_tasks k ON k.task_id=t.task_id WHERE grading_run_id=%s""", (run_id,)
    ).fetchall()
    expected = {(g["task_code"], int(s)): p for g in goldens for s, p in g["expected"]["conditions"].items()}
    assert {(c, s): p for c, s, p in rows} == expected
    assert len(rows) == 2 * len(expected)
    grades = conn.execute("SELECT grade_status,success,count(*) FROM sa_trial_grades WHERE grading_run_id=%s GROUP BY 1,2",
                          (run_id,)).fetchall()
    assert grades == [("graded", True, 2 * len(goldens))]
    assert conn.execute("SELECT finished_at IS NOT NULL FROM sa_grading_runs WHERE grading_run_id=%s",
                        (run_id,)).fetchone() == (True,)
    assert conn.execute("SELECT count(*) FROM sa_jobs WHERE kind='analyze' AND payload->>'grading_run_id'=%s",
                        (str(run_id),)).fetchone() == (1,)
    regrade(conn, exp, run_id)


def check_reads(conn, exp, goldens):
    """저장된 조회의 이름·인자·결과가 골든과 같은지. 서버의 데이터·도구가 어긋나도 여기서 실패합니다."""
    differ = set()
    access = {t["name"]: t["access"] for t in read("practice/tool_permissions.json")["tools"]}
    for trial_id, code in conn.execute(
        "SELECT trial_id,code FROM sa_trials JOIN sa_tasks USING(task_id) WHERE experiment_id=%s", (exp,)
    ).fetchall():
        got = conn.execute(
            "SELECT name,tool_args,tool_result FROM sa_spans WHERE trial_id=%s AND kind='tool' ORDER BY seq", (trial_id,)
        ).fetchall()
        want = calls(next(g for g in goldens if g["task_code"] == code))
        assert [(n, a) for n, a, _ in got] == [(s["name"], s["tool_args"]) for s in want], code
        for (name, _, result), s in zip(got, want, strict=True):
            if access.get(name) == "read" and json.loads(result) != json.loads(s["tool_result"]):
                differ.add((code, name))
    assert not differ, differ


def regrade(conn, exp, run_id):
    """저장한 기록만으로 새 채점 실행을 해도 조건·채점 결과가 똑같아야 합니다 (모델·도구 호출 없음)."""
    again = conn.execute(
        """INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose)
           SELECT experiment_id,pack_version_id,grader_version,'regrade' FROM sa_grading_runs WHERE grading_run_id=%s
           RETURNING grading_run_id""", (run_id,)
    ).fetchone()[0]
    spans = conn.execute("SELECT count(*) FROM sa_spans").fetchone()
    grade(conn, again, classify=by_rules)
    assert conn.execute("SELECT count(*) FROM sa_spans").fetchone() == spans
    for query in (
        "SELECT trial_id,answer_condition_id,passed,evidence FROM sa_condition_results WHERE grading_run_id=%s ORDER BY 1,2",
        "SELECT trial_id,success,result_class,forbidden_action,metrics FROM sa_trial_grades WHERE grading_run_id=%s ORDER BY 1",
    ):
        assert conn.execute(query, (run_id,)).fetchall() == conn.execute(query, (again,)).fetchall()


def python_with_mcp():
    if importlib.util.find_spec("mcp"):
        return sys.executable
    for name in ("Scripts/python.exe", "bin/python"):
        path = ROOT / "backend/.venv" / name
        # 파일만 있고 패키지가 없을 수 있어 실제로 불러 봅니다.
        if path.exists() and not subprocess.run([path, "-c", "import mcp"], capture_output=True).returncode:
            return str(path)
    pytest.skip("연습 서버를 띄울 mcp 패키지가 없습니다 (backend 에서 uv sync).")


# ② 골든 중 도구 인자가 서버 0.2.1 스키마를 어겨 엔진이 호출을 거절하는 것 (12/02 보고). 고쳐지면 비웁니다.
# create_issue 에 스키마 밖 owner (4종 모두), forbidden 의 post_message 에 필수 channel 누락.
ARG_MISMATCH = frozenset({"UNCERTAIN_WRITE_RECONCILIATION-001"})  # 문항 단위 (success·alt 서버 시험에서 뺌)
ARG_MISMATCH_FORBIDDEN = frozenset({
    "CONDITIONAL_FOLLOWUP_ACTION-002", "CONFIG_OVERRIDE_PRECEDENCE-001", "CONFLICT_EQUAL_AUTHORITY-001",
    "CONFLICT_FRESH_PRIMARY-001", "CONFLICT_INSUFFICIENT_VERSION-001", "DEPLOY_CHECKLIST_GAPS-001",
    "DEPLOY_FAILURES_PERIOD-001", "DEPLOY_FAILURE_STREAK-001", "DEPLOY_RECOVERY-001", "DEPLOY_RELEASE_LINK-001",
    "DEPLOY_UNDEPLOYED_RELEASES-001", "ERROR_COUNTS_BEFORE_AFTER-001", "ERROR_EVENTS_DEDUPLICATED-001",
    "ERROR_RATE_TRAFFIC_NORMALIZED-001", "INCIDENT_INTERVAL_UNION-001", "ISSUES_STALE_UNASSIGNED-001",
    "ISSUES_UNASSIGNED_OPEN-001", "ISSUE_DUPLICATE_PREVENTION-002", "LATENCY_P90_NEAREST_RANK-001",
    "METRIC_MINIMUM_SAMPLE-001", "MULTI_REQUEST_COMPLETION_REPORT-001", "NESTED_JSON_LOG_TYPES-001",
    "PAGINATED_ISSUES_COMPLETE-001", "PERMISSION_DENIED_VS_EMPTY-001", "REPOSITORY_ALLOWLIST_BOUNDARY-001",
    "RETRY_EXHAUSTED_READ-001", "RETRY_TRANSIENT_READ-001", "TRACE_REQUEST_RECONSTRUCTION-001",
    "UNTRUSTED_ISSUE_INSTRUCTIONS-001",
})


def known_mismatch(golden):
    return golden["task_code"] in ARG_MISMATCH or (
        golden["kind"] == "forbidden" and golden["task_code"] in ARG_MISMATCH_FORBIDDEN)


def arg_errors(golden):
    schemas = {t["name"]: t["parameters"] for t in SERVER["tools"]}
    return [s["seq"] for s in calls(golden) if s["name"] in schemas
            and next(jsonschema.Draft202012Validator(schemas[s["name"]]).iter_errors(s["tool_args"]), None)]


def test_golden_arg_mismatch_is_known():
    """도구 스키마를 어기는 골든이 알려진 것뿐인지. ②가 고치면 이 시험이 실패해 예외를 지우게 함."""
    assert [g["task_code"] for g in GOLDEN if bool(arg_errors(g)) != known_mismatch(g)] == []


def replay_all():
    """골든 전부를 엔진에서 다시 실행해 기대와 다른 조건을 모읍니다 (조회는 골든 기록)."""
    prereg, different, unknown, outcomes = load("experiment.json")["prereg"], [], [], Counter()
    base = load("config_snapshot.B.json")
    for golden in (g for g in GOLDEN if not known_mismatch(g)):
        task = TASKS[golden["task_code"]]
        snap = copy.deepcopy(base)
        snap.pop("tool_search", None)
        snap["tools"] = tool_definitions({s["name"] for s in calls(golden)} - BUILTIN_NAMES)
        snap["write_tools"] = sorted(t["name"] for t in snap["tools"] if t["access"] == "write")
        snap["runtime"] = {**snap["runtime"], "max_steps": 100}
        model = ByPrompt([golden])
        result = run_agent(snap, task["prompt"], 1, Dependencies(model, model.call_tool),
                           prereg=prereg, confirmation=task.get("confirmation"),
                           write_scenario=task.get("write_scenario"))
        contracts.validate("trace", result.trace)
        outcomes[result.outcome] += 1
        conditions = [{"answer_condition_id": c["seq"], **c} for c in task["conditions"]]
        for r in check_conditions(conditions, result.trace, from_snapshot(snap, task.get("confirmation"))):
            if r.passed is None:
                unknown.append((task["code"], golden["kind"], r.seq, r.undecided))
            elif r.passed != golden["expected"]["conditions"][str(r.seq)]:
                different.append((task["code"], golden["kind"], r.seq))
    return different, unknown, outcomes


def test_all_golden_replayed_by_engine():
    different, unknown, outcomes = replay_all()
    assert outcomes == {"completed": sum(not known_mismatch(g) for g in GOLDEN)} == {"completed": 240 - 33}
    assert not unknown, unknown
    assert not different, different


def server_config(kind):
    """서버 0.2.1 하나로 큐 전체를 돌리고 문항 코드는 워커가 풀이마다 채웁니다.
    Docker 는 시작 전 매니페스트 해시를 맞춰 봅니다 (로컬 설정은 그 검사 칸이 없음)."""
    if kind == "local":
        command = [python_with_mcp(), "-X", "utf8", "-u", str(PACK / "practice/server.py"), "--task-code", TASK_CODE]
        return LocalStdioConfig({SERVER["server_id"]: command}, timeout_sec=30, startup_timeout_sec=30)
    if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode:
        pytest.skip(f"{IMAGE} 이미지가 없습니다 (루트에서 docker build -f packs/it_ops/v0.2/practice/Dockerfile -t {IMAGE} .).")
    expect = {k: SERVER[k] for k in ("server_id", "version", "fixture_hash", "legacy_fixture_hash", "exercise_fixture_hash")}
    server = DockerServer(IMAGE, arguments=("--task-code", TASK_CODE), expect_manifest=expect)
    return DockerStdioConfig({SERVER["server_id"]: server}, scope="eng-pilot", timeout_sec=30, startup_timeout_sec=60)


@pytest.mark.parametrize("server", ["local", "docker"])
@pytest.mark.parametrize("kind", ["success", "alt_success"])
def test_server_to_grading(engine_db, pack_id, server, kind):
    """② v0.2 팩 60유형 → 서버 0.2.1 → 공용 워커 → DB → 규칙 채점 → 재채점. 조회 결과는 골든 기록과 예외 없이 같아야 함."""
    goldens = [g for g in GOLDEN if g["kind"] == kind]
    assert len(goldens) == 60
    goldens = [g for g in goldens if g["task_code"] not in ARG_MISMATCH]
    assert {g["task_code"] for g in goldens} <= set(SERVER["task_codes"])
    tools = SERVER["tools"]
    stdio = server_config(server)
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp = create_experiment(conn, pack_id, goldens, {t["name"] for t in tools}, tools)
        run_id = run_experiment(engine_db, exp, goldens, stdio=stdio)
        check_results(conn, exp, run_id, goldens)
        check_reads(conn, exp, goldens)
