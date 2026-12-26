"""① 외부 에이전트 등록 계약(whole_agent): 스키마·등록 검사·DB 0020. 실행은 test_eng_external.py (12/19 통보, P-15 CLI 쪽)."""

import copy
from unittest.mock import MagicMock, Mock

import psycopg
import pytest
from conftest import load
from psycopg.types.json import Jsonb

from slotagent.common import checks, contracts
from slotagent.common.snapshot import SnapshotError, merge_snapshot
from slotagent.intake.service import register_candidate

H = "sha256:" + "a" * 64
ENGINE = {"schema_version": 1, "kind": "whole_agent", "run_by": "engine"}
CLI = {"schema_version": 1, "kind": "whole_agent", "run_by": "cli", "agent": {"name": "codex-cli", "version": "1.2.3"},
       "image_digest": H, "setup_hash": H, "network": "sealed", "model_access": "relay",
       "models": [{"provider": "openai", "name": "gpt-6.2-sol"}]}
SPEC = load("agent_version.json")["spec"]
READ, WRITE = (next(t["name"] for t in SPEC["tools"] if t["access"] == a) for a in ("read", "write"))
ROLES = [{"name": "finder", "tools": [READ], "final": False}, {"name": "closer", "tools": [WRITE], "final": True}]
HANDOFF = [{"name": "transfer_task", "description": "다음 담당에게 넘김", "parameters": {"type": "object"}}]
MEMO = [{"name": "todo_write", "description": "할 일 저장", "parameters": {"type": "object"}, "basis": "소스를 읽음"}]
OLD = {k: v for k, v in load("config_snapshot.B.json").items() if not k.startswith(("$", "_"))}
OLD = OLD.get("config_snapshot", OLD)


def snap(agent, **change):
    out = copy.deepcopy(OLD)
    out["whole_agent"] = {k: v for k, v in agent.items() if k not in ("schema_version", "kind")}
    out["runtime"]["answer_tool"] = True
    if agent["run_by"] == "cli":
        for key in ("model", "instructions", "tool_search"):
            out.pop(key, None)
    return {**out, **change}


def without(value, key):
    return {k: v for k, v in value.items() if k != key}


@pytest.mark.parametrize("spec", [
    ENGINE, {**ENGINE, "agent_version_id": 7}, CLI, {**CLI, "roles": ROLES, "handoff_tools": HANDOFF, "memo_tools": MEMO},
    {**CLI, "image_digest": None, "network": "open", "model_access": "direct", "models": []},
])
def test_component_is_accepted(spec):
    contracts.validate("component_spec", spec)
    contracts.validate("config_snapshot", snap(spec))


@pytest.mark.parametrize("spec", [
    {**CLI, "agent": {"name": "codex-cli", "version": "latest"}}, {**CLI, "image_digest": None}, {**ENGINE, "network": "sealed"},
    {**CLI, "agent_version_id": 7}, {**ENGINE, "agent_version_id": 0}, without(CLI, "setup_hash"), {**CLI, "token": "x"}, {**CLI, "roles": ROLES[:1]},
    {**CLI, "handoff_tools": [{"name": "t", "parameters": {}}]}, {**CLI, "memo_tools": HANDOFF}, {**ENGINE, "memo_tools": MEMO},
    {**CLI, "memo_tools": MEMO, "network": "open"}, {**CLI, "memo_tools": MEMO, "model_access": "direct"},
])
def test_component_is_rejected(spec):
    assert contracts.errors("component_spec", spec)
    assert contracts.errors("config_snapshot", snap(spec))


def test_snapshot_shape():
    contracts.validate("config_snapshot", OLD)   # 지금까지의 스냅숏은 그대로
    for bad in (without(OLD, "model"), without(OLD, "instructions"), without(snap(ENGINE), "model"),
                snap(CLI, model=OLD["model"]), snap(CLI, instructions="x"),
                snap(CLI, runtime={**OLD["runtime"], "answer_tool": False}), snap(CLI, runtime=without(snap(CLI)["runtime"], "answer_tool"))):
        assert contracts.errors("config_snapshot", bad)


def test_roles_and_handoff_tools_match_the_evaluation_tools():
    checks.check_whole_agent(ENGINE, SPEC)
    checks.check_whole_agent({**CLI, "roles": ROLES, "handoff_tools": HANDOFF}, SPEC)
    finder, closer = ROLES

    def handoff(*names):
        return {"handoff_tools": [{**HANDOFF[0], "name": n} for n in names]}

    for change, message in (
        ({"roles": [finder, {**closer, "name": "finder"}]}, "역할 이름"), ({"roles": [finder, {**closer, "final": False}]}, "final"),
        ({"roles": [{**finder, "final": True}, closer]}, "final"), ({"roles": [{**finder, "tools": ["no_such"]}, closer]}, "no_such"),
        (handoff("a", "a"), "겹칩니다"), (handoff(READ), READ), (handoff("mcp__slotagent__" + WRITE), WRITE),
        ({**handoff("todo_write"), "memo_tools": MEMO}, "겹칩니다"), ({"memo_tools": [{**MEMO[0], "name": READ}]}, READ),
        (handoff("submit_answer"), "submit_answer"), (handoff("request_user_confirmation"), "request_user_confirmation"),
    ):
        with pytest.raises(checks.CheckError, match=message):
            checks.check_whole_agent({**CLI, **change}, SPEC)


def test_another_agent_version_must_be_found_and_fit_the_evaluation_tools():
    comp = {**ENGINE, "agent_version_id": 7}
    checks.check_whole_agent(comp, SPEC, {"id": 7, "spec": SPEC})
    checks.check_whole_agent(comp, SPEC, {"id": 7, "spec": {**SPEC, "roles": ROLES}})
    for other in (None, {"id": 8, "spec": SPEC}):   # 남의 것이거나 없음, 다른 버전을 잘못 읽음
        with pytest.raises(checks.CheckError, match="찾을 수 없습니다"):
            checks.check_whole_agent(comp, SPEC, other)
    with pytest.raises(checks.CheckError, match="no_such"):
        checks.check_whole_agent(comp, SPEC, {"id": 7, "spec": {**SPEC, "roles": [{**ROLES[0], "tools": ["no_such"]}, ROLES[1]]}})


def test_whole_agent_goes_only_into_the_whole_agent_slot():
    whole, github = {"service": None, "access": None}, {"service": "github", "access": "read"}
    tool = load("slot_and_candidates.json")["candidates"][0]["component_spec"]
    prompt = {"schema_version": 1, "kind": "prompt", "instructions": "x"}
    checks.check_component(CLI, whole)
    checks.check_component(tool, github)
    checks.check_component(prompt, github)
    for comp, slot in ((CLI, github), (tool, whole), (prompt, whole)):
        with pytest.raises(checks.CheckError, match="에이전트 전체 자리"):
            checks.check_component(comp, slot)


def test_snapshot_refuses_a_tool_slot():
    rows = load("slot_and_candidates.json")
    candidate = {**rows["candidates"][1], "component_kind": "whole_agent", "component_spec": CLI}
    with pytest.raises(SnapshotError, match="answer_tool|에이전트 전체 자리"):
        merge_snapshot(load("agent_version.json"), rows["slot"], candidate)


@pytest.fixture
def db(pg):
    """(쓰기 함수, 거절 확인 함수, 에이전트 버전, 사용자, 연결). 끝나면 모두 되돌림."""
    with psycopg.connect(pg) as conn:
        def one(query, *values):
            return conn.execute(query, values).fetchone()[0]

        def refuse(error, query, *values):
            with pytest.raises(error), conn.transaction():
                conn.execute(query, values)

        user = one("INSERT INTO sa_users(email,name) VALUES ('whole@example.test','확인') RETURNING user_id")
        agent = one("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'비교') RETURNING agent_id", user)
        version = one("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,model,instructions,spec,spec_hash)
                         VALUES (%s,1,'spec_upload','C2','openai','m','i',%s,'h') RETURNING agent_version_id""", agent, Jsonb(SPEC))
        yield one, refuse, version, user, conn
        conn.rollback()


SHARE = "INSERT INTO sa_agent_version_shares(agent_version_id,document_version) VALUES (%s,'v1') RETURNING agent_version_share_id"


def test_only_own_or_consented_versions_can_be_compared(db):
    one, refuse, version, owner, conn = db
    other = one("INSERT INTO sa_users(email,name) VALUES ('other@example.test','남') RETURNING user_id")

    def found(user):
        return checks.comparable_version(conn, version, user)

    assert found(owner) == {"id": version, "spec": SPEC, "own": True}
    assert found(other) is None
    share = one(SHARE, version)
    assert found(other) == {"id": version, "spec": SPEC, "own": False}
    checks.check_whole_agent({**ENGINE, "agent_version_id": version}, SPEC, found(other))
    refuse(psycopg.errors.UniqueViolation, SHARE, version)
    newer = one("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,model,instructions,spec,spec_hash)
                   SELECT agent_id,2,connection_type,control_level,model_provider,model,'고친 지시문',spec,'h2' FROM sa_agent_versions
                   WHERE agent_version_id=%s RETURNING agent_version_id""", version)
    assert checks.comparable_version(conn, newer, other) is None            # 고친 버전은 저절로 공개되지 않음

    refuse(psycopg.errors.RaiseException, "UPDATE sa_agent_version_shares SET document_version='v2' WHERE agent_version_share_id=%s", share)
    refuse(psycopg.errors.RaiseException,
           "UPDATE sa_agent_version_shares SET document_version='v2',revoked_at=now() WHERE agent_version_share_id=%s", share)
    conn.execute("UPDATE sa_agent_version_shares SET revoked_at=now() WHERE agent_version_share_id=%s", (share,))
    assert found(other) is None and found(owner)
    refuse(psycopg.errors.RaiseException, "UPDATE sa_agent_version_shares SET revoked_at=NULL WHERE agent_version_share_id=%s", share)
    refuse(psycopg.errors.RaiseException, "DELETE FROM sa_agent_version_shares WHERE agent_version_share_id=%s", share)
    assert one(SHARE, version) and found(other)                             # 다시 공개는 새 행
    conn.execute("UPDATE sa_agents SET archived_at=now()")
    assert found(other) is None and found(owner) is None


SLOT = "INSERT INTO sa_slots(agent_version_id,name,service,access,comparable) VALUES (%s,%s,%s,%s,true) RETURNING slot_id"
CANDIDATE = """INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,confirmed_by)
               VALUES (%s,%s,%s,'whole_agent',%s,%s,%s) RETURNING candidate_id"""


def test_slot_and_candidate_rows(db):
    one, refuse, version, user, _ = db
    slot = one(SLOT, version, "에이전트 전체", None, None)
    refuse(psycopg.errors.UniqueViolation, SLOT, version, "에이전트 전체 2", None, None)
    refuse(psycopg.errors.CheckViolation, SLOT, version, "반쪽", "github", None)
    one(SLOT, version, "GitHub 조회", "github", "read")
    assert one(CANDIDATE, slot, "A", "우리", Jsonb(ENGINE), "a", None)
    handoff = Jsonb({**CLI, "handoff_tools": HANDOFF})
    refuse(psycopg.errors.CheckViolation, CANDIDATE, slot, "B", "codex", handoff, "b", None)   # 확인한 사람 없음
    assert one(CANDIDATE, slot, "B", "codex", handoff, "b", user)
    memo = Jsonb({**CLI, "memo_tools": MEMO})
    refuse(psycopg.errors.CheckViolation, CANDIDATE, slot, "C", "codex", memo, "c", None)
    assert one(CANDIDATE, slot, "C", "codex", memo, "c", user)


@pytest.mark.parametrize("component, confirmed", [
    (ENGINE, None),
    ({**CLI, "handoff_tools": HANDOFF}, 42),
    ({**CLI, "memo_tools": MEMO}, 42),
    ({**CLI, "handoff_tools": HANDOFF, "memo_tools": MEMO}, 42),
])
def test_candidate_registration_saves_confirmed_user(component, confirmed):
    conn = Mock()
    conn.execute.return_value.fetchone.side_effect = [(None, None, True, SPEC), (8,)]
    assert register_candidate(conn, 7, {"label": "B", "name": "test", "component_spec": component}, user_id=42) == 8
    sql, params = conn.execute.call_args.args
    assert "confirmed_by" in sql and params[-1] == confirmed


@pytest.mark.parametrize("component, user, code", [
    ({**CLI, "memo_tools": MEMO}, None, "invalid_spec"),
    ({**CLI, "handoff_tools": [{**HANDOFF[0], "name": "todo_write"}], "memo_tools": MEMO}, 42, "invalid_spec"),
    ({**CLI, "memo_tools": [{**MEMO[0], "name": READ}]}, 42, "invalid_spec"),
    ({**ENGINE, "agent_version_id": 99}, 42, "not_found"),
])
def test_candidate_registration_rejects_before_insert(component, user, code):
    conn = Mock()
    conn.execute.return_value.fetchone.side_effect = [(None, None, True, SPEC), None]
    with pytest.raises(checks.CheckError) as exc:
        register_candidate(conn, 7, {"label": "B", "name": "test", "component_spec": component}, user_id=user)
    assert exc.value.code == code
    assert not any("INSERT INTO sa_candidates" in call.args[0] for call in conn.execute.call_args_list)


def test_candidate_registration_checks_comparable_version():
    conn = Mock()
    conn.execute.return_value.fetchone.side_effect = [(None, None, True, SPEC), (99, SPEC, False), (8,)]
    component = {**ENGINE, "agent_version_id": 99}
    assert register_candidate(conn, 7, {"label": "B", "name": "test", "component_spec": component}, user_id=42) == 8
    assert conn.execute.call_args_list[1].args[1] == {"version": 99, "user": 42}
    assert conn.execute.call_args.args[1][-1] is None


@pytest.mark.parametrize("idempotency_key", [None, "memo-candidate"])
def test_candidate_api_passes_authenticated_user(monkeypatch, idempotency_key):
    from slotagent.api import eng_intake

    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None
    request = Mock()
    request.app.state.connect.return_value.__enter__ = Mock(return_value=conn)
    request.app.state.connect.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(eng_intake, "_user", lambda: 42)
    monkeypatch.setattr(eng_intake, "check_slot_owner", Mock())
    save = Mock(return_value=8)
    monkeypatch.setattr(eng_intake.service, "register_candidate", save)
    body = {"label": "B", "name": "test", "component_spec": {**CLI, "memo_tools": MEMO}}
    if idempotency_key:
        body["idempotency_key"] = idempotency_key
    assert eng_intake.register_candidate_route(request, 7, body) == {"candidate_id": 8}
    assert save.call_args.kwargs == {"user_id": 42}
    eng_intake.check_slot_owner.assert_called_once_with(conn, 7, 42)


def test_candidate_registration_persists_confirmation_in_db(db):
    one, _, version, user, conn = db
    slot = one(SLOT, version, "whole registration", None, None)
    for label, comp in [("B", {**CLI, "handoff_tools": HANDOFF}), ("C", {**CLI, "memo_tools": MEMO}), ("D", ENGINE)]:
        candidate = register_candidate(conn, slot, {"label": label, "name": label, "component_spec": comp}, user_id=user)
        assert conn.execute("SELECT confirmed_by FROM sa_candidates WHERE candidate_id=%s", (candidate,)).fetchone() == (
            user if label != "D" else None,
        )

    # Invalid configurations must not reach INSERT or abort the database transaction.
    for component, caller, code in [
        ({**CLI, "memo_tools": MEMO}, None, "invalid_spec"),
        ({**CLI, "handoff_tools": [{**HANDOFF[0], "name": "todo_write"}], "memo_tools": MEMO}, user, "invalid_spec"),
        ({**ENGINE, "agent_version_id": 2**63 - 1}, user, "not_found"),
    ]:
        with pytest.raises(checks.CheckError) as exc:
            register_candidate(conn, slot, {"label": "E", "name": "invalid", "component_spec": component}, user_id=caller)
        assert exc.value.code == code
    assert conn.execute("SELECT count(*) FROM sa_candidates WHERE slot_id=%s", (slot,)).fetchone() == (3,)


LEDGER = """INSERT INTO sa_cost_ledger(source,ref_id,attempt,span_seq,model,in_tokens,out_tokens,cost_krw)
            VALUES (%s,900001,%s,%s,%s,%s,%s,12) RETURNING cost_ledger_id"""


def test_cost_ledger_total_row(db):
    one, refuse, *_ = db
    assert one(LEDGER, "trial", 1, 1, "m", 10, 5)                                                # 지금의 호출별 줄
    assert one(LEDGER, "trial", 1, None, None, None, None)                                       # 금액만 아는 풀이 합계
    refuse(psycopg.errors.UniqueViolation, LEDGER, "trial", 1, None, None, None, None)           # 같은 풀이·시도를 두 번
    assert one(LEDGER, "trial", 2, None, "m", None, None)
    refuse(psycopg.errors.CheckViolation, LEDGER, "trial", 3, 1, None, 1, 1)                     # 호출별 줄은 모델이 있어야 함
    refuse(psycopg.errors.CheckViolation, LEDGER, "trial", None, None, None, None, None)         # 시도 번호 없이는 중복을 못 막음
    refuse(psycopg.errors.CheckViolation, LEDGER, "judge", 1, None, None, 1, 1)


def test_edges_need_roles_and_known_names():
    edges = [{"from": "finder", "to": "closer", "when": "자료를 찾았을 때"}]
    good = {**CLI, "roles": ROLES, "edges": edges}
    contracts.validate("component_spec", good)
    contracts.validate("config_snapshot", snap(good))
    checks.check_whole_agent(good, SPEC)
    for bad in ({**CLI, "edges": edges}, {**ENGINE, "edges": edges}):
        assert contracts.errors("component_spec", bad) and contracts.errors("config_snapshot", snap(bad))
    for wrong, message in (([{"from": "finder", "to": "nobody"}], "roles 에 없는 역할"), ([{"from": "closer", "to": "finder"}], "닿지 않는 역할")):
        with pytest.raises(checks.CheckError, match=message):
            checks.check_whole_agent({**good, "edges": wrong}, SPEC)
