"""① 고객 PC 에서 돌릴 에이전트 등록 (계약 api register_cli_agent_*·cli_agent_*, 12/28).

POST /api/agents/cli         웹 로그인. 이름만 등록하고 러너 연결 코드를 줌. 에이전트 버전은 아직 없음
GET  /api/agents/cli/{id}    웹 로그인. 연결됐는지, 러너가 알려 준 정보, 버전 목록, 도구를 바꿔 볼 자리, 가장 최근 풀이의 통과·보류·실패 수. 계약에 응답 모양이 없음
POST /api/agents/cli/{id}/versions/{version}/against/{other}   웹 로그인. version 을 기준으로 other 를 비교 후보로 넣음. 이미 있으면 그대로
POST /runner/v1/cli/agent    러너 토큰. 에이전트 이름·버전·설정 해시를 알리면 버전·자리·기준 후보를 만듦. 전에 알린 것과 같으면 그 버전 그대로

비교는 두 가지입니다 (12/28). 버전 비교 = "에이전트 전체" 자리에 다른 버전을 후보로. 도구 비교 = 서비스별 조회 자리에 명세 방식과 같은 후보를
(/api/slots/{slot_id}/candidates/auto·candidates). 도구는 관문이 보여 주므로 에이전트를 고치지 않아도 바뀝니다.

풀이를 주고받는 /runner/v1/cli/{start,heartbeat,finish,mcp} 는 다른 프로세스(engine/eng_cli_gateway)가 받음.
서버에 SLOTAGENT_CLI_AGENTS=1 을 넣은 곳에서만 켜짐. 고객 PC 에 붙여 둔 진짜 도구를 끄는 방법이 시험될 때까지 우리 팀만 씀.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, Request

from slotagent.api import eng_intake, eng_limits
from slotagent.api.eng_runner_link import _error, new_code
from slotagent.common import contracts
from slotagent.common.checks import CheckError, check_registration
from slotagent.common.hashing import canonical_hash
from slotagent.engine import eng_cli
from slotagent.engine.eng_tool_check import practice_spec
from slotagent.intake import service
from slotagent.intake.runner_credentials import token_hash

PROTOCOL = 1


def _enabled() -> None:
    if not eng_cli.opened():
        raise CheckError("not_found", ["내 PC 에서 실행하는 에이전트 등록은 아직 열지 않았습니다."])


router = APIRouter(dependencies=[Depends(_enabled)])


@router.post("/api/agents/cli")
def register_cli_agent_route(request: Request, body: Annotated[dict, Body()]):
    req, user = eng_intake._checked(body, "register_cli_agent_request"), eng_intake._user()
    with request.app.state.connect() as conn, conn.transaction():
        eng_limits.check_register(conn, user, eng_cli.KIND)
        agent, = conn.execute("INSERT INTO sa_agents (owner_id, name, purpose) VALUES (%s,%s,%s) RETURNING agent_id",
                              (user, req["name"].strip(), req.get("purpose"))).fetchone()
        return contracts.validate("api", {"agent_id": agent, **new_code(conn, agent)}, part="register_cli_agent_response")


@router.get("/api/agents/cli/{agent_id}")
def cli_agent_state_route(request: Request, agent_id: eng_intake.Id):
    user = eng_intake._user()
    with request.app.state.connect() as conn:
        row = conn.execute(
            """SELECT a.name, a.runner_link_code_hash IS NOT NULL AND a.runner_link_expires_at > now(),
                      a.runner_token_hash IS NOT NULL AND a.runner_token_revoked_at IS NULL,
                      v.agent_version_id, v.version_no, s.slot_id, c.candidate_id, c.component_spec
                 FROM sa_agents a LEFT JOIN LATERAL (SELECT * FROM sa_agent_versions WHERE agent_id=a.agent_id ORDER BY version_no DESC LIMIT 1) v ON true
                 LEFT JOIN sa_slots s ON s.agent_version_id=v.agent_version_id AND s.service IS NULL LEFT JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline
                WHERE a.agent_id=%s AND a.owner_id=%s AND a.archived_at IS NULL AND a.deleted_at IS NULL
                  AND coalesce(v.connection_type, 'cli')='cli'""", (agent_id, user)).fetchone()
        if row is None:
            raise CheckError("not_found", ["에이전트가 없습니다."])
        name, waiting, linked, version, number, slot, candidate, spec = row
        out = {"agent_id": agent_id, "name": name, "waiting": waiting, "linked": linked, "version": None, "versions": [], "tool_slots": [], "run": None}
        if version:
            code, pack = eng_cli.latest_pack(conn)
            pack_id, = conn.execute("SELECT pack_version_id FROM sa_pack_versions WHERE pack_code=%s AND version=%s", (code, pack)).fetchone()
            out["version"] = {"agent_version_id": version, "version_no": number, "slot_id": slot, "candidate_id": candidate, "pack_version_id": pack_id,
                              "agent": spec["agent"], "models": [m["name"] for m in spec["models"]]}
            out["versions"] = [
                {"agent_version_id": i, "version_no": no, "agent": comp["agent"], "models": [m["name"] for m in comp["models"]]}
                for i, no, comp in conn.execute(
                    """SELECT v.agent_version_id, v.version_no, c.component_spec FROM sa_agent_versions v JOIN sa_slots s USING (agent_version_id)
                         JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline
                        WHERE v.agent_id=%s AND s.service IS NULL ORDER BY v.version_no DESC LIMIT 20""", (agent_id,))]
            out["tool_slots"] = [
                {"slot_id": i, "name": label, "tools": tools, "candidate_id": base} for i, label, tools, base in conn.execute(
                    """SELECT s.slot_id, s.name, jsonb_array_length(c.component_spec->'tools'), c.candidate_id
                         FROM sa_slots s JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline
                        WHERE s.agent_version_id=%s AND s.service IS NOT NULL AND s.comparable ORDER BY s.slot_id""", (version,))]
        run = conn.execute(
            """SELECT e.experiment_id, e.status, count(t.trial_id), count(*) FILTER (WHERE t.status IN ('finished','error','cancelled')),
                      count(*) FILTER (WHERE g.success), count(*) FILTER (WHERE g.judge_status='undecidable'),
                      count(*) FILTER (WHERE NOT g.success AND g.judge_status<>'undecidable'), count(*) FILTER (WHERE t.status='running')
                 FROM (SELECT experiment_id, status FROM sa_experiments JOIN sa_agent_versions USING (agent_version_id)
                        WHERE agent_id=%s AND status<>'draft' AND kind='diagnose' ORDER BY experiment_id DESC LIMIT 1) e
                 JOIN sa_trials t USING (experiment_id)
                 LEFT JOIN sa_trial_grades g ON g.trial_id=t.trial_id AND g.grading_run_id=(
                   SELECT max(grading_run_id) FROM sa_grading_runs r WHERE r.experiment_id=e.experiment_id AND r.finished_at IS NOT NULL)
                GROUP BY 1, 2""", (agent_id,)).fetchone()
        compared = conn.execute("""SELECT experiment_id, status FROM sa_experiments JOIN sa_agent_versions USING (agent_version_id)
                                    WHERE agent_id=%s AND status<>'draft' AND kind='compare' ORDER BY experiment_id DESC LIMIT 1""", (agent_id,)).fetchone()
    out["compare"] = compared and dict(zip(("experiment_id", "status"), compared, strict=True))
    if run:
        out["run"] = dict(zip(("experiment_id", "status", "total", "ended", "passed", "held", "failed", "running"), run, strict=True))
    return out


@router.post("/api/agents/cli/{agent_id}/versions/{version}/against/{other}")
def version_candidate_route(request: Request, agent_id: eng_intake.Id, version: eng_intake.Id, other: eng_intake.Id):
    user = eng_intake._user()
    with request.app.state.connect() as conn, conn.transaction():
        rows = {row[0]: row[1:] for row in conn.execute(
            """SELECT v.agent_version_id, v.version_no, s.slot_id, c.candidate_id, c.component_spec, c.spec_hash
                 FROM sa_agents a JOIN sa_agent_versions v USING (agent_id) JOIN sa_slots s USING (agent_version_id)
                 JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline
                WHERE a.agent_id=%s AND a.owner_id=%s AND a.archived_at IS NULL AND a.deleted_at IS NULL AND v.connection_type='cli'
                  AND s.service IS NULL AND v.agent_version_id=ANY(%s) FOR UPDATE OF s""", (agent_id, user, [version, other]))}
        if version == other or len(rows) != 2:
            raise CheckError("not_found", ["비교할 버전을 찾을 수 없습니다."])
        slot, baseline = rows[version][1:3]
        number, _, _, component, digest = rows[other]
        if digest == rows[version][4]:
            raise CheckError("invalid_spec", ["두 버전의 에이전트가 같습니다. 연습 도구 목록만 바뀐 버전입니다."])
        eng_limits.check_candidate_registration(conn, user, component)
        found = conn.execute("SELECT candidate_id FROM sa_candidates WHERE slot_id=%s AND spec_hash=%s AND NOT is_baseline", (slot, digest)).fetchone()
        candidate = found[0] if found else service.register_candidate(
            conn, slot, {"label": f"V{number}", "name": f"{component['agent']['name']} {number}번째 버전", "component_spec": component}, user_id=user)
    return {"slot_id": slot, "baseline_candidate_id": baseline, "candidate_id": candidate}


@router.post("/runner/v1/cli/agent")
def cli_agent_route(request: Request, body: Annotated[Any, Body()] = None, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    with request.app.state.connect() as conn, conn.transaction():
        row = scheme.lower() == "bearer" and token and conn.execute(
            """SELECT agent_id FROM sa_agents WHERE runner_token_hash=%s AND runner_token_revoked_at IS NULL AND archived_at IS NULL
               FOR UPDATE""", (token_hash(token),)).fetchone()   # 두 번 보내도 버전 하나
        if not row:
            return _error(401, "unauthorized")
        if contracts.errors("api", body, part="cli_agent_request"):
            return _error(422, "invalid_request")
        if body["protocol"] != PROTOCOL:
            return _error(409, "protocol_mismatch")
        agent = row[0]
        last = conn.execute("""SELECT agent_version_id, version_no, connection_type, spec_hash FROM sa_agent_versions
                                WHERE agent_id=%s ORDER BY version_no DESC LIMIT 1""", (agent,)).fetchone()
        if last and last[2] != eng_cli.KIND:   # 설정 파일이나 옛 러너로 등록한 에이전트의 연결 방식은 안 바꿈
            return _error(422, "invalid_request")
        spec = contracts.validate("agent_spec", practice_spec({"schema_version": 1}, *eng_cli.latest_pack(conn)))
        check_registration(eng_cli.KIND, spec)
        whole = contracts.validate("component_spec", {
            "schema_version": 1, "kind": "whole_agent", "run_by": "cli", "agent": body["agent"], "setup_hash": body["setup_hash"],
            "models": body["models"], "image_digest": None, "network": "open", "model_access": "direct"})
        digest = canonical_hash({"spec": spec, "whole_agent": whole})
        same = conn.execute("SELECT agent_version_id FROM sa_agent_versions WHERE agent_id=%s AND spec_hash=%s ORDER BY version_no DESC LIMIT 1",
                            (agent, digest)).fetchone()
        if same:   # 두 버전을 비교하느라 옛 버전을 다시 알려도 버전이 늘지 않게
            version = same[0]
        else:   # C1: 구성은 고정하지만 실행 환경은 고객 것. 모델·온도·지시문은 모름
            version = eng_intake.add_version(conn, agent, digest, spec, (eng_cli.KIND, "C1", None, None, None, None), whole)
        number, slot = conn.execute("SELECT v.version_no, s.slot_id FROM sa_agent_versions v JOIN sa_slots s USING (agent_version_id) "
                                    "WHERE s.service IS NULL AND v.agent_version_id=%s", (version,)).fetchone()
        return contracts.validate("api", {"agent_version_id": version, "slot_id": slot, "version_no": number}, part="cli_agent_response")
