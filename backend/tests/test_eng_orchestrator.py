"""① 오케스트레이터 1차 (docs/eng_orchestrator_design_1127.md 8절 완료 기준). 가짜 Backend·가짜 모델, 체크포인트는 pgserver."""

import json
import os
import pathlib
import subprocess
import sys
import uuid

import psycopg
import pytest
from conftest import database_url
from eng_orch_fakes import CANDIDATES, FINAL, DbBackend, FakeBrain, MemBackend

from slotagent.common.llm import FakeModel, ModelError, Reply
from slotagent.orchestrator import graph, runtime
from slotagent.orchestrator.brain import LLMBrain

PROC = str(pathlib.Path(__file__).with_name("eng_orch_proc.py"))
START = {"user_id": 1, "text": "비용을 줄이고 싶어. 정확도 차이 비교", "agent_version_id": 1, "slot_id": 1,
         "pack_version_id": 1}


@pytest.fixture
def url(pg):
    """시험마다 빈 DB — tick 이 다른 시험의 대기 스레드를 깨우지 않게."""
    name = "orch_" + uuid.uuid4().hex[:12]
    with psycopg.connect(pg, autocommit=True) as c:
        c.execute(f"CREATE DATABASE {name}")
    return database_url(pg, name)


@pytest.fixture
def saver(url):
    with runtime.checkpointer(url) as s:
        yield s


def compiled(backend, saver):
    """그래프 객체를 새로 만듦 (재생성 시험: 같은 체크포인트로 이어져야 함)."""
    return graph.build(backend, FakeBrain()).compile(checkpointer=saver)


def kinds(g, tid):
    return [v["kind"] for v in runtime.waiting(g, tid)]


def resume(backend, saver, tid, value):
    g = compiled(backend, saver)
    runtime.resume(g, tid, value)
    return g


def to_plan(backend, saver, tid):
    g = compiled(backend, saver)
    runtime.step(g, START, tid)
    assert kinds(g, tid) == ["goal"]
    g = resume(backend, saver, tid, {"action": "approve", "by": 1})
    (plan,) = runtime.waiting(g, tid)
    assert plan["kind"] == "plan"
    return plan


def approve_plan(backend, saver, tid, plan):
    return resume(backend, saver, tid, {"action": "approve", "by": 1, "hash": plan["hash"]})


def to_running(backend, saver, tid):
    plan = to_plan(backend, saver, tid)
    g = approve_plan(backend, saver, tid, plan)
    (run,) = runtime.waiting(g, tid)
    assert run["kind"] == "run"
    return resume(backend, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})


def test_full_flow_rebuilding_graph(saver):
    b, tid = MemBackend(), "t-full"
    plan = to_plan(b, saver, tid)
    # 코드가 거른 목록 안에서만: 없는 99, 1단계 밖 4 는 빠지고 기준 1 + 최대 2개
    assert plan["summary"]["candidates"] == [1, 2, 3]
    assert plan["summary"]["estimated_cost_krw"] == "산정 전"
    g = approve_plan(b, saver, tid, plan)
    assert len(b.exps) == 1 and kinds(g, tid) == ["run"]
    (run,) = runtime.waiting(g, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    assert kinds(g, tid) == ["wait"] and b.exps[1]["starts"] == 1
    # 재개 25번을 넘어도 반복 한도에 안 걸림
    for _ in range(30):
        assert runtime.tick(compiled(b, saver), saver) == [tid]
    assert kinds(g, tid) == ["wait"]
    b.exps[1]["status"] = "done"
    g = compiled(b, saver)
    runtime.tick(g, saver)
    values = g.get_state(runtime.config(tid)).values
    assert kinds(g, tid) == []
    assert (values["analysis_id"], values["report_ids"]) == (7, [70, 71])
    assert values["explanation"] == {"facts": FINAL, "text": "기준 후보보다 나쁘지 않습니다",
                                     "template": "기준 후보보다 나쁘지 않습니다"}
    assert set(values["approvals"]) == {"goal", "save_draft", "start_run"} and b.exps[1]["starts"] == 1


@pytest.mark.parametrize("edit", [{"reps": 5}, {"budget_krw": 10000}, {"candidate_ids": [1, 2]}])
def test_any_edit_invalidates_old_approval(saver, edit):
    b, tid = MemBackend(), "t-edit"
    old = to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "edit", "edits": edit})
    (new,) = runtime.waiting(g, tid)
    assert new["kind"] == "plan" and new["hash"] != old["hash"]
    g = approve_plan(b, saver, tid, old)  # 옛 계획에 대한 승인
    assert kinds(g, tid) == ["plan"] and b.exps == {}
    g = approve_plan(b, saver, tid, new)
    assert kinds(g, tid) == ["run"] and len(b.exps) == 1
    assert b.create_calls == [f"{tid}:{new['hash']}"]


def test_reject_ends_without_writes(saver):
    b, tid = MemBackend(), "t-reject"
    to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "reject", "by": 1})
    assert kinds(g, tid) == [] and b.exps == {}


def test_tick_wakes_only_wait(saver):
    b = MemBackend()
    to_plan(b, saver, "t-a")
    to_running(b, saver, "t-b")
    g = compiled(b, saver)
    assert runtime.tick(g, saver) == ["t-b"]
    assert kinds(g, "t-a") == ["plan"]
    # wait 가 tick 아닌 값(승인)을 받아도 다시 wait
    g = resume(b, saver, "t-b", {"action": "approve", "by": 1})
    assert kinds(g, "t-b") == ["wait"] and b.exps[1]["starts"] == 1


def test_not_ready_blocks_then_retries_same_node(saver):
    b, tid = MemBackend(), "t-501"
    b.not_ready = True
    g = compiled(b, saver)
    runtime.step(g, START, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1})
    (blk,) = runtime.waiting(g, tid)
    assert blk["kind"] == "blocked" and blk["error"]["node"] == "propose" and blk["error"]["code"] == "not_ready"
    b.not_ready = False
    g = resume(b, saver, tid, {"action": "retry"})
    assert kinds(g, tid) == ["plan"]


def test_no_candidates_blocks(saver):
    b, tid = MemBackend([c for c in CANDIDATES if c["is_baseline"] or c["component_kind"] == "prompt"]), "t-none"
    g = compiled(b, saver)
    runtime.step(g, START, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1})
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["code"] == "no_candidates"


def test_retry_after_save_does_not_restart(saver):
    b, tid = MemBackend(), "t-saved"
    to_running(b, saver, tid)
    g = compiled(b, saver)
    real = b.status
    b.status = lambda eid: (_ for _ in ()).throw(graph.BackendError("not_found"))
    runtime.tick(g, saver)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["node"] == "watch"
    b.status = real
    g = resume(b, saver, tid, {"action": "retry"})
    assert kinds(g, tid) == ["wait"] and len(b.exps) == 1 and b.exps[1]["starts"] == 1


@pytest.mark.parametrize("status,text", [("done", "기준 후보보다 나쁘지 않습니다"), ("stopped", "stopped 상태로 끝나")])
def test_run_after_finished_recovers(saver, status, text):
    """실행 요청 뒤 체크포인트 전에 죽었고 그사이 끝남 → 재요청이 experiment_locked → 상태로 복구."""
    b, tid = MemBackend(), "t-locked-" + status
    plan = to_plan(b, saver, tid)
    g = approve_plan(b, saver, tid, plan)
    (run,) = runtime.waiting(g, tid)
    b.exps[1]["status"] = status  # 이미 실행돼 끝난 실험
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    assert kinds(g, tid) == [] and text in g.get_state(runtime.config(tid)).values["explanation"]["text"]


def test_done_without_final_is_blocked(saver):
    b, tid = MemBackend(), "t-nofinal"
    to_running(b, saver, tid)
    b.exps[1]["status"] = "done"
    b.final_result = lambda eid: None
    g = compiled(b, saver)
    runtime.tick(g, saver)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["code"] == "analysis_missing"


def proc(url, tid, cmd, value=None, crash=None):
    env = {k: v for k, v in os.environ.items() if k != "ORCH_CRASH"} | ({"ORCH_CRASH": crash} if crash else {})
    args = [sys.executable, PROC, url, tid, cmd] + ([json.dumps(value)] if value is not None else [])
    out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    return out.returncode, (json.loads(out.stdout) if out.returncode == 0 else out.stderr)


def test_process_kill_creates_once_and_runs_once(url):
    tid = "t-proc"
    assert proc(url, tid, "start")[1]["waiting"][0]["kind"] == "goal"
    code, out = proc(url, tid, "resume", {"action": "approve", "by": 1})
    plan = out["waiting"][0]
    # 저장 직후·체크포인트 전에 종료 → 새 프로세스가 이어서 같은 키로 다시 저장
    assert proc(url, tid, "resume", {"action": "approve", "by": 1, "hash": plan["hash"]}, crash="create")[0] == 3
    code, out = proc(url, tid, "continue")
    assert code == 0 and out["waiting"][0]["kind"] == "run"
    run = out["waiting"][0]
    # 실행 직후 종료 → 그사이 실험이 끝남 → 재시작 시 experiment_locked → 설명
    assert proc(url, tid, "resume", {"action": "approve", "by": 1, "hash": run["hash"]}, crash="run")[0] == 3
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("UPDATE orch_fake.experiments SET status='done'")
    code, out = proc(url, tid, "continue")
    assert code == 0 and out["waiting"] == [] and out["values"]["analysis_id"] == 7
    with psycopg.connect(url) as c:
        rows = c.execute("SELECT create_key, starts FROM orch_fake.experiments").fetchall()
    assert rows == [(f"{tid}:{plan['hash']}", 1)]


def test_db_backend_matches_mem_semantics(url):
    b = DbBackend(url)
    eid = b.create_experiment({}, "k")
    assert b.create_experiment({}, "k") == eid
    b.run(eid)
    b.run(eid)
    assert b._get(eid) == {"status": "running", "starts": 1}


def test_llm_brain_filters_model_output():
    model = FakeModel([
        Reply(text='{"focus": ["cost", "speed", "accuracy"]}'),
        Reply(text='{"candidate_ids": [2, "x", 3], "reason": "싸다"}'),
        Reply(text="그냥 글"),
        Reply(text="나쁘지 않습니다"),
    ])
    brain = LLMBrain(model, "openai", "fake")
    assert brain.goal("비용") == {"focus": ["cost", "accuracy"], "text": "비용"}
    assert brain.pick({}, []) == {"candidate_ids": [2, 3], "reason": "싸다"}
    assert brain.pick({}, []) == {"candidate_ids": [], "reason": ""}  # JSON 아님 → 빈 선택 → 그래프가 blocked
    assert brain.explain({}, {"analysis_id": 7}) == "나쁘지 않습니다"
    assert all(r["tools"] == [] and r["temperature"] == 0 for r in model.requests)
    assert all(type(r["max_tokens"]) is int for r in model.requests)  # Anthropic 은 필수


def test_llm_brain_works_with_anthropic_adapter():
    # 실제 어댑터 경로: max_tokens 없이는 Anthropic 호출이 ValueError 였음 (11/29).
    from types import SimpleNamespace

    from slotagent.common.llm import ProviderModel

    class Client:
        def __init__(self):
            self.requests = []

        def with_options(self, **_):
            return self

        @property
        def messages(self):
            return self

        def create(self, **request):
            self.requests.append(request)
            return SimpleNamespace(
                usage=SimpleNamespace(input_tokens=5, output_tokens=3), model="claude-x", stop_reason="end_turn",
                content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text='{"focus": ["cost"]}')],
            )

    client = Client()
    brain = LLMBrain(ProviderModel({"anthropic": client}), "anthropic", "claude-x")
    assert brain.goal("비용") == {"focus": ["cost"], "text": "비용"}
    assert client.requests[0]["max_tokens"] == 4000 and "temperature" not in client.requests[0]


@pytest.mark.parametrize("ids", [[2, 3], [1, 4], [1, 99], [1, 2, 3, 2], [1]])
def test_candidate_edit_stays_inside_pool(saver, ids):
    """서버는 자리만 확인 → 기준 빠짐·1단계 밖(4)·없는 후보·중복은 그래프가 막음."""
    b, tid = MemBackend(), "t-pool"
    old = to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "edit", "edits": {"candidate_ids": ids}})
    (plan,) = runtime.waiting(g, tid)
    assert plan["hash"] == old["hash"] and plan["summary"]["edit_error"]


def test_approve_needs_approver(saver):
    b, tid = MemBackend(), "t-by"
    plan = to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "approve", "hash": plan["hash"]})
    assert kinds(g, tid) == ["plan"] and b.exps == {}


def test_model_error_blocks_then_retries(saver):
    b, tid = MemBackend(), "t-model"
    brain = FakeBrain()
    calls = []

    def flaky(text):
        calls.append(text)
        if len(calls) == 1:
            raise ModelError("timeout")
        return FakeBrain().goal(text)

    brain.goal = flaky
    g = graph.build(b, brain).compile(checkpointer=saver)
    runtime.step(g, START, tid)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"] == {"node": "goal", "code": "model_error", "detail": "timeout"}
    runtime.resume(g, tid, {"action": "retry"})
    assert kinds(g, tid) == ["goal"]


def test_tick_survives_broken_thread_and_resumes_it(saver, caplog):
    b = MemBackend()
    to_running(b, saver, "t-x")
    to_running(b, saver, "t-y")
    real = b.status
    b.status = lambda eid: (_ for _ in ()).throw(RuntimeError("연결 끊김")) if eid == 1 else real(eid)
    g = compiled(b, saver)
    assert runtime.tick(g, saver) == ["t-y"] and "연결 끊김" not in caplog.text  # t-x 는 watch 에서 예외, t-y 는 계속
    assert kinds(g, "t-x") == [] and g.get_state(runtime.config("t-x")).next == ("watch",)
    b.status = real
    assert runtime.tick(g, saver) == ["t-x", "t-y"]
    assert kinds(g, "t-x") == ["wait"]


# --- Codex 감사(D:\final_test\orch_audit) 반영 ---


def test_candidate_listing_error_blocks(saver):
    b, tid = MemBackend(), "t-list"
    real = b.list_candidates
    b.list_candidates = lambda slot_id: (_ for _ in ()).throw(graph.BackendError("unavailable"))
    g = compiled(b, saver)
    runtime.step(g, START, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1})
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["node"] == "candidates" and blk["error"]["code"] == "unavailable"
    b.list_candidates = real
    g = resume(b, saver, tid, {"action": "retry"})
    assert kinds(g, tid) == ["plan"]


@pytest.mark.parametrize("reply", [
    "성공률 999%, analysis_id=888", "성공률 １２３", "구십구 퍼센트", "Ⅻ", "비용은 ½입니다", "효과는 ²입니다",
    "후보 ①입니다", "十 배 좋아졌습니다",
])
def test_numbers_in_model_prose_rejected(saver, reply):
    """숫자는 facts(저장값)로만 보여 주고 모델 글에는 없어야 함 — 근거와 맞추는 비교 대신 아예 금지."""
    b, tid = MemBackend(), "t-explain"
    to_running(b, saver, tid)
    b.exps[1]["status"] = "done"
    g = graph.build(b, LLMBrain(FakeModel([Reply(text=reply)]), "openai", "fake")).compile(checkpointer=saver)
    runtime.tick(g, saver)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["code"] == "explanation_rejected"
    assert "explanation" not in g.get_state(runtime.config(tid)).values


@pytest.mark.parametrize("text", ["기준 후보보다 나쁘지 않습니다", "프로젝트 비용 목표에 맞습니다", "이 후보는 비열등입니다",
                                  "프로세스를 확인하세요", "포인트를 짚으면 비용입니다", "LLM 호출 비용을 확인하세요",
                                  "CLI 도구를 확인하세요", "CI 작업을 확인하세요"])
def test_plain_prose_passes(text):
    from slotagent.orchestrator.brain import prose_problems
    assert prose_problems(text) == []


def test_partial_does_not_call_model(saver):
    """정상 완료가 아니면 모델 없이 정해진 글 — 추천 말투가 섞일 길이 없음."""
    b, tid = MemBackend(), "t-partial"
    to_running(b, saver, tid)
    b.exps[1]["status"] = "failed"
    model = FakeModel([])
    g = graph.build(b, LLMBrain(model, "openai", "fake")).compile(checkpointer=saver)
    runtime.tick(g, saver)
    exp = g.get_state(runtime.config(tid)).values["explanation"]
    assert model.requests == [] and exp["facts"]["status"] == "failed" and "추천에 쓰지 않습니다" in exp["text"]


def _deep(n):
    v = {}
    for _ in range(n):
        v = {"x": v}
    return v


def _cycle():
    v = {"action": "edit"}
    v["edits"] = v
    return v


@pytest.mark.parametrize("answer", [None, [], ["x"], "approve", 3, {"action": "edit", "edits": {"candidate_ids": [1, 2**70]}},
                                    {1: "x"}, {"action": object()},
                                    *({"action": "edit", "edits": {"budget_krw": x}} for x in (float("nan"), float("inf"), float("-inf"))),
                                    {"action": "approve", "meta": _deep(400)}, _cycle()])
def test_resume_rejects_bad_answer_before_graph(saver, answer):
    b, tid = MemBackend(), "t-bad-answer"
    plan = to_plan(b, saver, tid)
    with pytest.raises(ValueError, match="invalid_answer"):
        runtime.resume(compiled(b, saver), tid, answer)
    g = approve_plan(b, saver, tid, plan)  # 거절된 응답이 남지 않아 정상 승인이 그대로 됨
    assert kinds(g, tid) == ["run"]


@pytest.mark.parametrize("edits", ["oops", ["oops"], 42, {}, {"reps": 0}, {"reps": 11}, {"reps": "3"},
                                   {"budget_krw": 0}, {"budget_krw": -1}])
def test_bad_edits_keep_plan(saver, edits):
    b, tid = MemBackend(), "t-edits"
    old = to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "edit", "edits": edits})
    (plan,) = runtime.waiting(g, tid)
    assert plan["hash"] == old["hash"] and plan["summary"]["edit_error"]


def test_bool_candidate_id_rejected(saver):
    b = MemBackend([{"candidate_id": 9, "is_baseline": True, "component_kind": "tool_bundle"},
                    {"candidate_id": 1, "is_baseline": False, "component_kind": "custom_tool"}])
    brain = LLMBrain(FakeModel([Reply(text='{"focus":["cost"]}'), Reply(text='{"candidate_ids":[true]}')]),
                     "openai", "fake")
    g = graph.build(b, brain).compile(checkpointer=saver)
    runtime.step(g, START, "t-bool")
    runtime.resume(g, "t-bool", {"action": "approve", "by": 1})
    (blk,) = runtime.waiting(g, "t-bool")
    assert blk["error"]["code"] == "no_pick"


@pytest.mark.parametrize("ids", [[1, {}], [1, True], [1, 2.0], "12"])
def test_malformed_candidate_edit_keeps_plan(saver, ids):
    b, tid = MemBackend(), "t-bad-edit"
    old = to_plan(b, saver, tid)
    g = resume(b, saver, tid, {"action": "edit", "edits": {"candidate_ids": ids}})
    (plan,) = runtime.waiting(g, tid)
    assert plan["hash"] == old["hash"] and plan["summary"]["edit_error"]


@pytest.mark.parametrize("where", ["goal", "plan", "run", "blocked"])
def test_typo_keeps_waiting(saver, where):
    b, tid = MemBackend(), "t-typo-" + where
    if where == "goal":
        runtime.step(compiled(b, saver), START, tid)
    elif where == "blocked":
        b.not_ready = True
        runtime.step(compiled(b, saver), START, tid)
        resume(b, saver, tid, {"action": "approve", "by": 1})
    else:
        plan = to_plan(b, saver, tid)
        if where == "run":
            approve_plan(b, saver, tid, plan)
    g = resume(b, saver, tid, {"action": "aprove", "by": 1})
    assert kinds(g, tid) == [where]
    g = resume(b, saver, tid, {"action": "reject", "by": 1})
    assert kinds(g, tid) == []


def test_goal_approval_needs_approver(saver):
    b, tid = MemBackend(), "t-goal-by"
    runtime.step(compiled(b, saver), START, tid)
    g = resume(b, saver, tid, {"action": "approve"})
    assert kinds(g, tid) == ["goal"]
    g = resume(b, saver, tid, {"action": "approve", "by": 1})
    assert g.get_state(runtime.config(tid)).values["approvals"]["goal"]["by"] == 1


@pytest.mark.parametrize("text", [None, [], 2, {"focus": []}])
def test_non_text_reply_blocks(saver, text):
    g = graph.build(MemBackend(), LLMBrain(FakeModel([Reply(text=text)]), "openai", "fake")).compile(checkpointer=saver)
    runtime.step(g, START, "t-type")
    (blk,) = runtime.waiting(g, "t-type")
    assert blk["error"] == {"node": "goal", "code": "model_error", "detail": "bad_reply"}


def test_step_writes_checkpoint_synchronously():
    """프로세스 종료 시험은 타이밍상 async 로도 통과함(Codex 대조) → sync 를 넘기는지 직접 확인."""
    seen = {}

    class Spy:
        def invoke(self, value, config, **kw):
            seen.update(kw)

    runtime.step(Spy(), None, "t")
    assert seen == {"durability": "sync"}


@pytest.mark.parametrize("text", ["", "   \n"])
def test_llm_brain_empty_reply_is_model_error(text):
    # 생각 블록만 온 응답 = 빈 글. 그래프의 ModelError 처리로 blocked 가 되게 합니다 (Codex F2).
    from slotagent.common.llm import ModelError

    for call in (lambda b: b.goal("비용"), lambda b: b.pick({}, []), lambda b: b.explain({}, {})):
        with pytest.raises(ModelError):
            call(LLMBrain(FakeModel([Reply(text=text)]), "openai", "fake"))


class _BadAdapter:
    """어댑터가 응답을 못 읽을 때(빈 choices 등) 내는 ValueError 를 흉내 냅니다."""

    is_fake = True

    def chat(self, **_):
        raise ValueError("모델 API 응답 또는 사용량이 올바르지 않습니다.")


def test_llm_brain_adapter_value_error_is_model_error_on_every_node():
    # 전에는 goal·pick 이 JSON 실패처럼 삼키고 explain 은 예외가 그래프 밖으로 샜음 (Codex 11/29 오케스트레이터 F1).
    from slotagent.common.llm import ModelError

    brain = LLMBrain(_BadAdapter(), "openai", "fake")
    for call in (lambda: brain.goal("비용"), lambda: brain.pick({}, []), lambda: brain.explain({}, {})):
        with pytest.raises(ModelError, match="bad_response"):
            call()


@pytest.mark.parametrize("reason", ["length", "refusal"])
def test_llm_brain_truncated_or_refused_reply_is_model_error(reason):
    from slotagent.common.llm import ModelError

    brain = LLMBrain(FakeModel([Reply(text='{"focus": ["co', finish_reason=reason)]), "openai", "fake")
    with pytest.raises(ModelError, match=f"reply_{reason}"):
        brain.goal("비용")


def test_llm_brain_reads_one_json_fence_only():
    one = '```json\n{"focus": ["cost"]}\n```'
    two = one + '\n```json\n{"focus": ["latency"]}\n```'
    brain = LLMBrain(FakeModel([Reply(text=one), Reply(text=two)]), "openai", "fake")
    assert brain.goal("비용")["focus"] == ["cost"]
    assert brain.goal("비용")["focus"] == []  # 블록 둘은 고르지 않음


def test_llm_brain_explain_does_not_send_ids():
    # 실제 Haiku 가 받은 ID 를 "분석 ID: 7" 처럼 붙여 설명이 숫자 검사에 걸렸음 (11/29). facts 는 그대로 화면에.
    model = FakeModel([Reply(text="나쁘지 않습니다")])
    LLMBrain(model, "openai", "fake").explain({}, {"analysis_id": 7, "report_ids": [70, 71], "verdict": "noninferior"})
    sent = json.loads(model.requests[0]["messages"][1]["content"])
    assert sent["result"] == {"verdict": "noninferior"}
    assert sent["placeholders"] == ["verdict"]


RICH = {"analysis_id": 7, "report_ids": [70, 71], "verdict": "noninferior",
        "comparisons": [{"candidate_id": 2, "metric": "cost", "delta": -12.5, "ok": True, "ci": None}]}


def test_placeholders_are_filled_from_facts(saver):
    """모델은 {자리} 만 쓰고 코드가 facts 에서 채움. 숫자는 행 단위로만 — 칸 이름과 같이 나와 엉뚱한 칸을 써도 드러남.
    원래 글(template)도 남겨 어느 부분을 코드가 채웠는지 보임."""
    b, tid = MemBackend(), "t-fill"
    to_running(b, saver, tid)
    b.exps[1]["status"] = "done"
    b.final_result = lambda eid: RICH
    reply = "후보 비용 결과는 {comparisons.0} 이고 판정은 {verdict} 입니다"
    g = graph.build(b, LLMBrain(FakeModel([Reply(text=reply)]), "openai", "fake")).compile(checkpointer=saver)
    runtime.tick(g, saver)
    exp = g.get_state(runtime.config(tid)).values["explanation"]
    assert exp == {"facts": RICH, "template": reply,
                   "text": '후보 비용 결과는 (metric="cost", delta=-12.5, ok=true) 이고 판정은 noninferior 입니다'}


def test_wrong_row_still_shows_its_own_label():
    """비용을 말하며 정확도 행을 가리켜도 채운 글에 metric=accuracy 가 같이 나옴 — 숫자만 몰래 바뀌지 않음."""
    from slotagent.orchestrator.brain import fill_placeholders
    facts = {"comparisons": [{"metric": "cost", "delta": -12.5}, {"metric": "accuracy", "delta": 0.02}]}
    assert fill_placeholders("비용은 {comparisons.1} 만큼 바뀜", facts) == (
        '비용은 (metric="accuracy", delta=0.02) 만큼 바뀜', [])



def test_known_comparison_rows_read_as_sentences():
    """결과 API 모양의 비교 행은 사람이 읽는 글로. 판정 문자열도 한국어로. 모르는 지표는 날것 그대로."""
    from slotagent.orchestrator.brain import fill_placeholders
    facts = {"comparisons": [
        {"comparison_id": 1, "label": "B", "baseline_label": "A", "metric": "success_rate", "diff": 0.1,
         "ci_low": 0.02, "ci_high": 0.18, "ci_level": 0.95, "verdict": "adopt", "reason": None},
        {"label": "B", "baseline_label": "A", "metric": "cost_per_success_krw", "diff": -1250.0,
         "ci_low": -1500.0, "ci_high": -1000.0, "verdict": None},
        {"metric": "latency_p50_sec", "diff": 0},
        {"metric": "latency_p50_sec", "diff": float("nan")},
    ]}
    filled, problems = fill_placeholders(
        "{comparisons.0.verdict}: {comparisons.0} / {comparisons.1} / {comparisons.2} / {comparisons.3}", facts)
    assert problems == []
    assert filled == ("채택: 후보 B, 기준 A 대비 성공률 10%p 상승 (신뢰구간 2~18%p) · 채택 / "
                      "후보 B, 기준 A 대비 성공 1건당 비용 1,250원 감소 (신뢰구간 -1,500~-1,000원) / "
                      "응답 시간(중앙값) 변화 없음 / "
                      '(metric="latency_p50_sec")')



@pytest.mark.parametrize("text,bad", [
    ("판정은 {verdikt} 입니다", "{verdikt}"),                # 없는 이름
    ("근거는 {analysis_id} 입니다", "{analysis_id}"),          # ID 는 자리로도 못 씀
    ("근거는 {comparisons.0.candidate_id}", "{comparisons.0.candidate_id}"),  # 안쪽 ID 도
    ("변화는 {comparisons.0.delta}", "{comparisons.0.delta}"),  # 숫자 홀로는 자리가 아님 (행으로만)
    ("{comparisons.0.ok} 입니다", "{comparisons.0.ok}"),     # 참·거짓도 홀로는 아님
    ("{comparisons.0.ci} 입니다", "{comparisons.0.ci}"),     # 값이 없는 칸(null)
    ("{comparisons} 전체", "{comparisons}"),                  # 목록 칸
    ("{} 비었음", "{}"),
])
def test_unknown_placeholder_rejected(text, bad):
    from slotagent.orchestrator.brain import fill_placeholders
    _, problems = fill_placeholders(text, RICH)
    assert problems and bad in problems[0]


def test_row_without_values_is_not_a_placeholder():
    from slotagent.orchestrator.brain import placeholder_values
    assert placeholder_values({"rows": [{"candidate_id": 2, "ci": None, "detail": {"x": "y"}}]}) == {
        "rows.0.detail": "(x=\"y\")", "rows.0.detail.x": "y"}


def test_digits_outside_placeholders_still_rejected():
    from slotagent.orchestrator.brain import fill_placeholders
    filled, problems = fill_placeholders("{comparisons.0} 로 12% 좋아짐", RICH)
    assert problems and "1" in problems[-1] and "%" in problems[-1]
    # 자리 이름 속 목록 번호는 숫자로 치지 않음
    assert fill_placeholders("{comparisons.0}", RICH) == ('(metric="cost", delta=-12.5, ok=true)', [])


def test_decimal_and_date_rows_keep_values():
    """psycopg 가 주는 numeric(Decimal)·날짜도 행 글에 남음. 전에는 조용히 빠졌음 (Codex 11/30 F1)."""
    import datetime
    from decimal import Decimal

    from slotagent.orchestrator.brain import facts_problems, fill_placeholders
    facts = {"row": {"metric": "cost", "delta": Decimal("12.50"), "at": datetime.date(2026, 11, 30), "n": 10**400}}
    assert facts_problems(facts) == []
    filled, problems = fill_placeholders("{row}", facts)
    assert problems == []
    assert filled == f'(metric="cost", delta=12.50, at=2026-11-30, n={10**400})'


def test_row_string_values_cannot_impersonate_fields():
    from slotagent.orchestrator.brain import fill_placeholders
    a = fill_placeholders("{row}", {"row": {"metric": "cost, delta=-99, ok=true"}})[0]
    b = fill_placeholders("{row}", {"row": {"metric": "cost", "delta": -99, "ok": True}})[0]
    assert a != b and a == '(metric="cost, delta=-99, ok=true")'


@pytest.mark.parametrize("facts", [
    {"a.b": "x", "a": {"b": "y"}},   # 경로가 겹침
    {"rows": {0: "x", "0": "y"}},    # 문자열이 아닌 키
    {"": "x"},                       # 빈 키
    {"a{b}": "x"},                   # 중괄호
    {"a=b, (x)": "v"},               # 행 구분자
    {"x": object()},                 # 모르는 값 종류
])
def test_facts_with_ambiguous_keys_or_types_rejected(facts):
    from slotagent.orchestrator.brain import facts_problems
    assert facts_problems(facts)


def test_deep_or_cyclic_facts_rejected_without_recursion_error():
    from slotagent.orchestrator.brain import facts_problems
    deep = cur = {}
    for _ in range(1500):
        cur["a"] = cur = {}
    cyc = {}
    cyc["self"] = cyc
    assert facts_problems(deep) and facts_problems(cyc)


@pytest.mark.parametrize("text", ["{{verdict}}", "{verdict", "verdict}", "{{", "}}"])
def test_broken_braces_rejected(text):
    from slotagent.orchestrator.brain import fill_placeholders
    _, problems = fill_placeholders(text, RICH)
    assert problems


def test_bad_facts_block_explain_before_model(saver):
    """깨진 facts 는 예외로 새지 않고 모델 호출 전에 blocked 로 멈춤. 고친 뒤 retry 로 이어짐 (Codex 11/30 F5)."""
    b, tid = MemBackend(), "t-badfacts"
    to_running(b, saver, tid)
    b.exps[1]["status"] = "done"
    b.final_result = lambda eid: {"analysis_id": 7, "report_ids": [], "deep": {"a.b": "x"}}
    model = FakeModel([Reply(text="판정은 {verdict} 입니다")])
    g = graph.build(b, LLMBrain(model, "openai", "fake")).compile(checkpointer=saver)
    runtime.tick(g, saver)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["code"] == "facts_unexplainable" and model.requests == []
    b.final_result = lambda eid: {"analysis_id": 7, "report_ids": [], "verdict": "ok"}
    runtime.resume(g, tid, {"action": "retry"})
    assert g.get_state(runtime.config(tid)).values["explanation"]["text"] == "판정은 ok 입니다"


# ---- 개선 (split="dev" 실험 뒤, 설계 9장) --------------------------------
SPEC = {"schema_version": 1, "kind": "tool_search", "service": "github", "access": "read",
        "search": {"method": "bm25", "top_k": 2, "always_loaded": ["a"]}, "tools": []}
DRAFTS = [
    {"source_id": 2, "label": "B", "method": "promote", "status": "draft", "focus": ["q"], "component_spec": SPEC,
     "reason": "r1"},
    {"source_id": 2, "label": "B", "method": "describe", "status": "empty_proposal", "focus": ["q"],
     "component_spec": None, "reason": ""},
    {"source_id": 3, "label": "C", "method": "describe", "status": "draft", "focus": ["w"], "component_spec": SPEC,
     "reason": "r2"},
    {"source_id": 9, "label": "Z", "method": "describe", "status": "draft", "focus": [], "component_spec": SPEC,
     "reason": "실험 밖 후보"},
]
DRAFTS = [{**d, "fold": {"which": "fit", "holdout": 0, "templates": 3, "templates_sha": "sha256:t"},
           "grading_run_id": 55} for d in DRAFTS]
BASIS = {"grading_run_id": 55, "templates_sha": "sha256:t"}


def dev_done(b, saver, tid):
    """split=dev 로 시작해 실험이 끝날 때까지."""
    g = compiled(b, saver)
    runtime.step(g, {**START, "split": "dev"}, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1})
    (plan,) = runtime.waiting(g, tid)
    g = approve_plan(b, saver, tid, plan)
    (run,) = runtime.waiting(g, tid)
    resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    b.exps[1]["status"] = "done"
    g = compiled(b, saver)
    runtime.tick(g, saver)
    return g


def test_held_experiment_without_split_ends_after_explain(saver):
    b, tid = MemBackend(), "t-noimp"
    b.draft_list = DRAFTS
    to_running(b, saver, tid)
    b.exps[1]["status"] = "done"
    g = compiled(b, saver)
    runtime.tick(g, saver)
    assert kinds(g, tid) == [] and "drafts" not in g.get_state(runtime.config(tid)).values
    assert "split" not in b.proposal_reqs[0]


def test_dev_experiment_with_no_drafts_ends(saver):
    b, tid = MemBackend(), "t-nodraft"
    b.draft_list = [DRAFTS[1]]
    g = dev_done(b, saver, tid)
    assert kinds(g, tid) == [] and b.proposal_reqs[0]["split"] == "dev" and b.registered == []


def to_select_plan(b, saver, tid, pick):
    """초안을 승인해 등록하고 select 계획 승인 대기까지."""
    b.draft_list = DRAFTS
    g = dev_done(b, saver, tid)
    (d,) = runtime.waiting(g, tid)
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": d["hash"], "pick": pick})
    (plan,) = runtime.waiting(g, tid)
    return plan


def select_done(b, saver, tid, plan):
    g = approve_plan(b, saver, tid, plan)
    (run,) = runtime.waiting(g, tid)
    resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    b.exps[2]["status"] = "done"
    g = compiled(b, saver)
    runtime.tick(g, saver)
    return g, g.get_state(runtime.config(tid)).values


def test_only_drafts_better_on_select_go_to_held(saver):
    b, tid = MemBackend(), "t-select"
    b.select_scores = {101: (1, 1), 102: (1, 2)}   # 같은 성적은 나아진 것이 아님
    plan = to_select_plan(b, saver, tid, [0, 1])
    # 고르는 실험: dev, 기준 + 고친 후보, select 문항만, dev 실험과 같은 반복 수
    assert (plan["kind"], plan["summary"]["candidates"], plan["summary"]["n_tasks"], plan["summary"]["trials"]) == (
        "plan", [1, 101, 102], 1, 9)
    assert b.proposal_reqs[-1]["split"] == "dev" and b.proposal_reqs[-1]["reps"] == 3
    g, values = select_done(b, saver, tid, plan)
    assert b.exps[2]["req"]["plan"]["tasks"] == [{"task_id": 2, "batch_no": 1}]
    assert b.select_calls == [("plan", 1, BASIS), ("result", 1, 2, {101: 2, 102: 3}, BASIS)]
    (held,) = runtime.waiting(g, tid)
    assert held["summary"]["candidates"] == [1, 102] and b.proposal_reqs[-1]["split"] == "held"
    assert "reps" not in b.proposal_reqs[-1]   # 고르기용 반복 수가 held 계획에 남지 않음
    assert b.exps[1]["req"]["plan"]["tasks"] == [1, 2] and values["selection"]["experiment_id"] == 2
    g = resume(b, saver, tid, {"action": "edit", "edits": {"candidate_ids": [1, 101]}})   # 떨어진 초안은 다시 못 넣음
    (again,) = runtime.waiting(g, tid)
    assert again["summary"]["edit_error"] and again["summary"]["candidates"] == [1, 102]
    g = approve_plan(b, saver, tid, again)   # held 계획 승인 → 또 새 실험
    assert kinds(g, tid) == ["run"] and len(b.exps) == 3 and b.exps[3]["req"]["candidates"] == [1, 102]


def test_no_better_draft_ends_without_held(saver):
    b, tid = MemBackend(), "t-noselect"
    b.select_scores = {101: (2, 1)}
    g, values = select_done(b, saver, tid, to_select_plan(b, saver, tid, [0]))
    assert kinds(g, tid) == [] and len(b.exps) == 2
    assert all(r.get("split") == "dev" for r in b.proposal_reqs) and "held 실험을 하지 않습니다" in values["selection"]["text"]


def test_select_plan_keeps_reps_and_stopped_select_never_reaches_held(saver):
    b, tid = MemBackend(), "t-selreps"
    plan = to_select_plan(b, saver, tid, [0])
    for edits in ({"reps": 1}, {"candidate_ids": [1, 2]}):   # 고치기 전 후보는 다시 안 돌림
        g = resume(b, saver, tid, {"action": "edit", "edits": edits})
        (plan,) = runtime.waiting(g, tid)
        assert plan["summary"]["edit_error"] and plan["summary"]["candidates"] == [1, 101]
    g = approve_plan(b, saver, tid, plan)
    (run,) = runtime.waiting(g, tid)
    resume(b, saver, tid, {"action": "approve", "by": 1, "hash": run["hash"]})
    b.exps[2]["status"] = "stopped"
    g = compiled(b, saver)
    runtime.tick(g, saver)
    assert kinds(g, tid) == [] and all(r.get("split") == "dev" for r in b.proposal_reqs)
    assert [c[0] for c in b.select_calls] == ["plan"]


def test_select_failures_block_and_retry_same_node(saver):
    b, tid = MemBackend(), "t-selfail"
    b.select_fail = True
    blk = to_select_plan(b, saver, tid, [0])
    assert (blk["kind"], blk["error"]["node"]) == ("blocked", "select_plan") and len(b.exps) == 1
    b.select_fail = False
    g = resume(b, saver, tid, {"action": "retry"})
    (plan,) = runtime.waiting(g, tid)
    b.select_result, real = (lambda *a: (_ for _ in ()).throw(graph.BackendError("not_ready"))), b.select_result
    g, _ = select_done(b, saver, tid, plan)
    (blk,) = runtime.waiting(g, tid)
    assert blk["error"]["node"] == "choose"
    b.select_result = real
    g = resume(b, saver, tid, {"action": "retry"})
    assert kinds(g, tid) == ["plan"] and b.proposal_reqs[-1]["split"] == "held" and len(b.registered) == 1


@pytest.mark.parametrize("node", ["select_plan", "choose", "propose"])
def test_tick_resumes_select_nodes_left_by_a_crash(saver, url, monkeypatch, node):
    """노드 도중 죽으면 interrupt 가 없음. tick 이 이어 돌리되 승인·등록·실험은 되풀이하지 않고,
    다른 연결이 그 스레드를 진행 중이면 건너뜀 (Codex 12/20)."""
    b, tid = MemBackend(), f"t-crash-{node}"
    method = {"select_plan": "select_plan", "choose": "select_result", "propose": "plan_proposal"}[node]

    class Killed(BaseException):
        pass

    def boom(*_):
        raise Killed

    if node == "select_plan":
        monkeypatch.setattr(b, method, boom)
        with pytest.raises(Killed):
            to_select_plan(b, saver, tid, [0])
    else:
        plan = to_select_plan(b, saver, tid, [0])
        monkeypatch.setattr(b, method, boom)
        with pytest.raises(Killed):
            select_done(b, saver, tid, plan)
    g = compiled(b, saver)
    assert g.get_state(runtime.config(tid)).next == (node,) and kinds(g, tid) == []
    monkeypatch.undo()
    before = (len(b.exps), len(b.registered))
    with runtime.checkpointer(url) as other, runtime._claim(compiled(b, other), tid, wait=False) as mine:
        assert mine and tid not in runtime.tick(g, saver)
        saver.conn.execute("SET lock_timeout='200ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):   # 사용자 요청은 기다렸다가 실패
            runtime.step(g, None, tid)
        saver.conn.execute("RESET lock_timeout")
    assert tid in runtime.tick(g, saver)
    assert kinds(g, tid) == ["plan"] and (len(b.exps), len(b.registered)) == before
    assert tid not in runtime.tick(g, saver)   # 승인 대기는 안 건드림


@pytest.mark.parametrize("node", ["select_plan", "choose", "propose"])
@pytest.mark.parametrize("bad_reply", [False, True])
def test_unexpected_error_is_shown_once_not_retried_forever(saver, monkeypatch, caplog, node, bad_reply):
    """백엔드가 예외를 던지거나 모양이 틀린 값을 돌려줘도 한 번만 멈춤. 예외 문구는 화면·로그에 안 남음 (Codex 12/20)."""
    b, tid = MemBackend(), f"t-bug-{node}-{bad_reply}"
    method, calls = {"select_plan": "select_plan", "choose": "select_result", "propose": "plan_proposal"}[node], []

    def bug(*_):
        calls.append(1)
        if bad_reply:
            return None
        raise RuntimeError("SECRET")

    if node == "select_plan":
        monkeypatch.setattr(b, method, bug)
        to_select_plan(b, saver, tid, [0])
    else:
        plan = to_select_plan(b, saver, tid, [0])
        monkeypatch.setattr(b, method, bug)
        select_done(b, saver, tid, plan)
    g = compiled(b, saver)
    runtime.tick(g, saver)
    assert len(calls) == 1 and "SECRET" not in caplog.text
    (shown,) = runtime.waiting(g, tid)
    assert shown["kind"] == "blocked" and shown["error"] == {
        "node": node, "code": "internal_error", "detail": "TypeError" if bad_reply else "RuntimeError"}


@pytest.mark.parametrize("broken", [{"grading_run_id": None}, {"grading_run_id": 56}])
def test_drafts_without_one_shared_grading_run_stop_before_register(saver, monkeypatch, broken):
    b, tid = MemBackend(), f"t-basis-{broken['grading_run_id']}"
    monkeypatch.setitem(globals(), "DRAFTS", [{**DRAFTS[0], **broken}, *DRAFTS[1:]])
    to_select_plan(b, saver, tid, [0, 1])
    (shown,) = runtime.waiting(compiled(b, saver), tid)
    assert shown["kind"] == "blocked" and shown["error"]["code"] == "draft_basis" and not b.registered


def test_dev_draft_approved_registers_and_proposes_select(saver):
    b, tid = MemBackend(), "t-imp"
    b.draft_list = DRAFTS
    g = dev_done(b, saver, tid)
    (d,) = runtime.waiting(g, tid)
    # 초안 없는 것·실험 밖 후보는 안 보임
    assert d["kind"] == "draft" and [(x["label"], x["method"]) for x in d["drafts"]] == [("B", "promote"), ("C", "describe")]
    for bad in ({"action": "approve", "by": 1, "hash": "x", "pick": [0]},          # 다른 hash
                {"action": "approve", "by": 1, "hash": d["hash"], "pick": [5]},     # 없는 번호
                {"action": "approve", "by": 1, "hash": d["hash"], "pick": [0, 0]},  # 중복
                {"action": "approve", "hash": d["hash"], "pick": [0]}):             # 승인자 없음
        g = resume(b, saver, tid, bad)
        assert kinds(g, tid) == ["draft"] and b.registered == []
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": d["hash"], "pick": [0, 1]})
    assert [(s, r["label"]) for s, r in b.registered] == [(1, "B-promote"), (1, "C-describe")]
    assert b.registered[0][1]["component_spec"] == SPEC
    (plan,) = runtime.waiting(g, tid)
    assert plan["kind"] == "plan" and plan["summary"]["candidates"] == [1, 101, 102]
    assert b.proposal_reqs[-1]["split"] == "dev"
    values = g.get_state(runtime.config(tid)).values
    assert (values["dev_experiment_id"], values.get("experiment_id")) == (1, None)
    # 고르기 계획 승인 → 새 실험 (dev 실험 재사용 안 함)
    g = approve_plan(b, saver, tid, plan)
    assert kinds(g, tid) == ["run"] and len(b.exps) == 2 and b.exps[2]["req"]["candidates"] == [1, 101, 102]


def test_register_failure_blocks_and_retry_does_not_reregister(saver):
    b, tid = MemBackend(), "t-regfail"
    b.draft_list = DRAFTS
    g = dev_done(b, saver, tid)
    (d,) = runtime.waiting(g, tid)
    b.register_fail = True
    g = resume(b, saver, tid, {"action": "approve", "by": 1, "hash": d["hash"], "pick": [0]})
    (blk,) = runtime.waiting(g, tid)
    assert (blk["kind"], blk["error"]["node"]) == ("blocked", "register")
    b.register_fail = False
    g = resume(b, saver, tid, {"action": "retry"})
    assert len(b.registered) == 1 and kinds(g, tid) == ["plan"]


def test_draft_reject_ends(saver):
    b, tid = MemBackend(), "t-rej"
    b.draft_list = DRAFTS
    dev_done(b, saver, tid)
    g = resume(b, saver, tid, {"action": "reject"})
    assert kinds(g, tid) == [] and b.registered == []


@pytest.mark.parametrize("tasks", [{}, [], "문항", {"x": 1}, [{"task_id": "2", "batch_no": 1}]])
def test_bad_select_tasks_stop_before_plan_approval_and_retry_reads_again(saver, monkeypatch, tasks):
    b, tid = MemBackend(), "t-bad-tasks"
    monkeypatch.setattr(b, "select_plan", lambda *_: tasks)
    shown = to_select_plan(b, saver, tid, [0])
    assert shown["kind"] == "blocked" and shown["error"]["node"] == "select_plan"
    monkeypatch.undo()
    resume(b, saver, tid, {"action": "retry"})
    assert kinds(compiled(b, saver), tid) == ["plan"]


@pytest.mark.parametrize("wrong", [{"passed": "false"}, {"passed": True}, {"passed": 1}, {"passed": None}, {"after": "0"}, {"candidate_id": 999}])
def test_held_gate_does_not_trust_a_wrong_passed_flag(saver, monkeypatch, wrong):
    """성공이 줄어든 초안은 passed 가 어떻게 와도 held 계획에 못 들어감 (Codex 12/20)."""
    b, tid = MemBackend(), "t-bad-flag"
    plan = to_select_plan(b, saver, tid, [0])
    monkeypatch.setattr(b, "select_result", lambda _d, _e, src, _b: {"baseline": {}, "drafts": [
        {"candidate_id": next(iter(src)), "before": 1, "after": 0, "passed": False, **wrong}]})
    g, _ = select_done(b, saver, tid, plan)
    (shown,) = runtime.waiting(g, tid)
    assert shown["kind"] == "blocked" and shown["error"]["node"] == "choose" and len(b.exps) == 2


def test_guarded_node_lets_graph_signals_through():
    """예상 못 한 오류만 blocked 로 바꾸고 interrupt 같은 제어 신호는 그대로 지나감 (Codex 12/20)."""
    from langgraph.errors import GraphInterrupt

    def propose(_state):
        raise GraphInterrupt(())

    with pytest.raises(GraphInterrupt):
        graph._guarded(propose)({})
