"""① 등록·실험 초안 HTTP. 저장은 ④ intake.service 함수가 하고 여기서는 계약 검사·사용자·응답 모양만.

POST /api/agents                      에이전트 + 첫 버전 + 자리별 기준 후보 A
GET  /api/agents                      내 에이전트 목록 (보관한 것 포함, 삭제한 것 제외, runner = 러너를 연결하는 에이전트(이름만 등록해 버전이 아직 없는 것 포함), 최신 버전의 도구 이름과 비교할 수 있는 자리)
POST /api/agents/{agent_id}/archive   보관. 새 후보·실험·시작에 못 쓰고 등록 개수에서 빠짐. 돌던 실험과 기록은 그대로
POST /api/agents/{agent_id}/restore   보관 풀기. 새로 등록할 때와 같은 요금제 제한
DELETE /api/agents/{agent_id}         삭제. 목록에서 빠지고 되돌릴 수 없음. 지난 실험·리포트는 남고, 진행 중인 실험이 있으면 거절
POST /api/slots/{slot_id}/candidates  기준이 아닌 후보
POST /api/slots/{slot_id}/candidates/auto  지금 도구로 비교 후보를 자동으로 만듦 (LLM 없음)
GET  /api/slots/{slot_id}/opponents   "에이전트 전체" 자리에서 고를 수 있는 상대 에이전트 (내 것 + 공개한 것, 무료는 빈 목록)
GET  /api/slots/{slot_id}/candidates  내 자리의 후보 목록 (오케스트레이터 후보 고르기)
GET  /api/packs                      고를 수 있는 평가팩(팩마다 가장 최근에 잠근 버전)과 소개(다루는 서비스, 연습 문항 예시)
GET  /api/slots/{slot_id}/pack-fit    평가팩마다 내 도구가 연습 서버와 맞는지. 시작 전 대조와 같은 규칙
POST /api/slots/{slot_id}/practice-version  지시문·모델은 그대로, 도구만 평가팩의 연습 도구로 바꾼 새 에이전트 버전
POST /api/experiments                 실험 초안 (plan-proposal 응답 값 + proposal 출처, idempotency_key 선택)

후보와 실험은 내 에이전트의 자리에만 만들 수 있음. 남의 자리와 없는 자리는 같은 404.
만든 사람은 로그인한 사용자. 로그인을 켜지 않은 서버(SLOTAGENT_PUBLIC_URL 없음)는 SLOTAGENT_USER_ID (MCP 서버와 같은 값), 없으면 501.
"""

import os
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb

from slotagent.api import eng_limits
from slotagent.common import contracts, session
from slotagent.common.checks import (
    CheckError,
    baseline_component,
    build_slots,
    check_registration,
    check_whole_agent,
    shared_sql,
)
from slotagent.common.hashing import agent_spec_hash, canonical_hash
from slotagent.common.snapshot import SnapshotError
from slotagent.engine import eng_cli
from slotagent.engine.advance import comparison_kind, complete_analysis_ids, final_analysis_id
from slotagent.engine.eng_tool_check import pack_fit, practice_spec
from slotagent.intake import github_spec, runner_credentials, service

router = APIRouter(prefix="/api")
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


ARCHIVED = "보관하거나 삭제한 에이전트입니다. 보관한 것은 보관을 푼 뒤 사용하세요."


def _user() -> int:
    if session.public_url():
        return session.user_id()
    user = os.environ.get("SLOTAGENT_USER_ID", "")
    if not user.isdigit():
        raise NotImplementedError("SLOTAGENT_USER_ID 가 없습니다.")
    return int(user)


def check_slot_owner(conn, slot_id: int, user: int) -> None:
    row = conn.execute(
        """SELECT a.archived_at FROM sa_slots s JOIN sa_agent_versions v USING (agent_version_id)
           JOIN sa_agents a USING (agent_id) WHERE s.slot_id = %s AND a.owner_id = %s""",
        (slot_id, user),
    ).fetchone()
    if row is None:
        raise CheckError("not_found", ["슬롯이 없습니다."])
    if row[0] is not None:
        raise CheckError("invalid_spec", [ARCHIVED])


def _checked(body, part: str) -> dict:
    # ④ 함수의 contracts.validate 는 ContractError(500) 라 여기서 먼저 422 로 돌려보냄
    if errs := contracts.errors("api", body, part=part):
        raise CheckError("invalid_spec", errs[:5])
    return body


@router.post("/agent-spec/github")
def import_github_spec(body: Annotated[dict, Body()]):
    _user()
    if contracts.errors("api", body, part="github_spec_request"):
        raise CheckError("invalid_spec", ["GitHub 저장소와 파일 경로를 확인해 주세요."])
    content = github_spec.fetch_spec(**body)
    return JSONResponse(contracts.validate("api", content, part="github_spec_response"),
                        headers={"Cache-Control": "no-store"})


@router.post("/agents")
def register_agent_route(request: Request, body: Annotated[dict, Body()]):
    req, user = _checked(body, "register_agent_request"), _user()
    with request.app.state.connect() as conn, conn.transaction():
        eng_limits.check_register(conn, user, req["version"]["connection_type"])
        return contracts.validate("api", service.register_agent(conn, req, user), part="register_agent_response")


@router.get("/agents")
def list_agents_route(request: Request):
    user = _user()
    with request.app.state.connect() as conn:
        rows = conn.execute(
            """SELECT a.agent_id, a.name, a.archived_at IS NOT NULL, coalesce(latest.connection_type, 'cli') IN ('runner', 'cli'),
                 coalesce(latest.connection_type, 'cli')='cli', latest.agent_version_id, latest.model_provider,
                 ARRAY(SELECT s->>'name' FROM jsonb_array_elements(coalesce(latest.spec->'mcp_servers', '[]')) s),
                 COALESCE((SELECT jsonb_agg(jsonb_build_object('id', s.slot_id, 'name', s.name) ORDER BY s.slot_id)
                   FROM sa_slots s WHERE s.agent_version_id=latest.agent_version_id AND s.comparable), '[]'),
                 (SELECT coalesce(jsonb_agg(t.tool->>'name' ORDER BY t.no), '[]')
                   FROM jsonb_array_elements(latest.spec->'tools') WITH ORDINALITY t(tool, no))
               FROM sa_agents a LEFT JOIN LATERAL (SELECT agent_version_id, connection_type, model_provider, spec FROM sa_agent_versions v
                 WHERE v.agent_id=a.agent_id ORDER BY version_no DESC LIMIT 1) latest ON true
               WHERE a.owner_id=%s AND a.deleted_at IS NULL ORDER BY a.agent_id DESC""", (user,)
        ).fetchall()
    return {"agents": [{"agent_id": i, "name": name, "archived": archived, "runner": runner, "cli": cli,
                        "agent_version_id": version, "model_provider": provider, "mcp_servers": servers, "slots": slots, "tools": tools}
                       for i, name, archived, runner, cli, version, provider, servers, slots, tools in rows],
            "cli_open": eng_cli.opened()}


@router.post("/agents/{agent_id}/{action}")
def archive_agent_route(request: Request, agent_id: Id, action: Literal["archive", "restore"]):
    user, archive = _user(), action == "archive"
    with request.app.state.connect() as conn, conn.transaction():
        row = conn.execute(
            """SELECT a.archived_at IS NOT NULL, coalesce(v.connection_type, 'cli') FROM sa_agents a LEFT JOIN sa_agent_versions v USING (agent_id)
                WHERE a.agent_id=%s AND a.owner_id=%s AND a.deleted_at IS NULL ORDER BY v.version_no DESC LIMIT 1""", (agent_id, user)).fetchone()
        if row is None:
            raise CheckError("not_found", ["에이전트가 없습니다."])
        if row[0] != archive:   # 이미 그 상태면 그대로
            if not archive:
                eng_limits.check_register(conn, user, row[1])
            if not conn.execute("""UPDATE sa_agents SET archived_at = CASE WHEN %s THEN now() END
                                    WHERE agent_id=%s AND deleted_at IS NULL""", (archive, agent_id)).rowcount:
                raise CheckError("not_found", ["에이전트가 없습니다."])   # 그 사이 삭제됨
    return {"agent_id": agent_id, "archived": archive}


@router.delete("/agents/{agent_id}", status_code=204)
def delete_agent_route(request: Request, agent_id: Id):
    user = _user()
    with request.app.state.connect() as conn, conn.transaction():
        # 실험 시작(run)이 이 행을 FOR SHARE 로 잡으므로, 확인한 뒤에 새로 시작되지 않음
        if conn.execute("SELECT 1 FROM sa_agents WHERE agent_id=%s AND owner_id=%s AND deleted_at IS NULL FOR UPDATE",
                        (agent_id, user)).fetchone() is None:
            raise CheckError("not_found", ["에이전트가 없습니다."])
        if conn.execute("""SELECT 1 FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
                            WHERE v.agent_id=%s AND e.status IN ('locked', 'running') LIMIT 1""", (agent_id,)).fetchone():
            raise CheckError("invalid_spec", ["진행 중인 비교가 있습니다. 멈추거나 끝난 뒤에 삭제해 주세요."])
        conn.execute("""UPDATE sa_agents SET deleted_at=now(), archived_at=coalesce(archived_at, now()),
                               runner_link_code_hash=NULL, runner_link_expires_at=NULL WHERE agent_id=%s""", (agent_id,))
        runner_credentials.revoke(conn, agent_id)
        conn.execute("""UPDATE sa_agent_version_shares SET revoked_at=now() WHERE revoked_at IS NULL AND agent_version_id IN
                          (SELECT agent_version_id FROM sa_agent_versions WHERE agent_id=%s)""", (agent_id,))
    return Response(status_code=204)


@router.post("/slots/{slot_id}/candidates")
def register_candidate_route(request: Request, slot_id: Id, body: Annotated[dict, Body()]):
    req, user = _checked(body, "register_candidate_request"), _user()
    key = req.get("idempotency_key")
    with request.app.state.connect() as conn, conn.transaction():
        check_slot_owner(conn, slot_id, user)
        eng_limits.check_candidate_registration(conn, user, req["component_spec"])
        candidate_id = (
            service.register_candidate(conn, slot_id, req, user_id=user)
            if key is None else _register_candidate_once(conn, slot_id, req, key, user)
        )
    return {"candidate_id": candidate_id}


def _register_candidate_once(conn, slot_id: int, req: dict, key: str, user: int) -> int:
    payload = {name: value for name, value in req.items() if name != "idempotency_key"}
    request_hash = canonical_hash({"slot_id": slot_id, "request": payload})
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, %s))", ("candidate:" + key, user))
        row = conn.execute(
            """SELECT candidate_id, request_hash FROM sa_candidate_create_keys
                WHERE user_id = %s AND create_key = %s""",
            (user, key),
        ).fetchone()
        if row is not None:
            if row[1] != request_hash:
                raise CheckError("idempotency_conflict", ["같은 키로 다른 요청을 보냈습니다."])
            return row[0]
        candidate_id = service.register_candidate(conn, slot_id, payload, user_id=user)
        conn.execute(
            """INSERT INTO sa_candidate_create_keys (user_id, create_key, candidate_id, request_hash)
               VALUES (%s, %s, %s, %s)""",
            (user, key, candidate_id, request_hash),
        )
        return candidate_id


AUTO_TOP_K = 5   # 파일럿 S 후보와 같은 값


def auto_components(baseline: dict, needed: set[str]) -> tuple[list[tuple[str, str, dict]], list[str]]:
    """기준 후보의 도구로 만든 후보 [(이름표, 이름, component_spec)] 과 못 만든 이유. 도구 정의는 바꾸지 않음.

    S = 도구를 검색해서 쓰기, B = 문항에 필요한 기능(needed)의 도구만. 이름표가 없는 도구는 필요한지 몰라 B 에 남김."""
    made, skipped, tools = [], [], baseline["tools"]
    if len(tools) <= AUTO_TOP_K:
        skipped.append(f"도구가 {len(tools)}개뿐이라 도구 검색 후보는 만들지 않았어요.")
    else:
        made.append(("S", "도구를 검색해서 쓰기",
                     {**baseline, "kind": "tool_search", "search": {"method": "bm25", "top_k": AUTO_TOP_K}}))
    picked = [t for t in tools if not t.get("capabilities") or needed & set(t["capabilities"])]
    if not needed:
        skipped.append("평가팩에 필요한 기능 정보가 없어 도구를 줄인 후보는 만들지 않았어요.")
    elif not picked:
        skipped.append("평가팩에 필요한 도구가 이 부분에 없어 도구를 줄인 후보는 만들지 않았어요.")
    elif len(picked) == len(tools):
        skipped.append("뺄 수 있는 도구를 찾지 못해 도구를 줄인 후보는 만들지 않았어요.")
    else:
        made.append(("B", f"필요한 도구만 {len(picked)}개", {**baseline, "tools": picked}))
    return made, skipped


@router.post("/slots/{slot_id}/candidates/auto")
def auto_candidates_route(request: Request, slot_id: Id, pack_version_id: Annotated[int, Body(embed=True, ge=1, le=2**63 - 1)]):
    """같은 구성의 후보가 이미 있으면 새로 만들지 않고 그것을 돌려줌."""
    user = _user()
    with request.app.state.connect() as conn, conn.transaction():
        check_slot_owner(conn, slot_id, user)
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('auto-candidates', %s))", (slot_id,))
        baseline, = conn.execute("SELECT component_spec FROM sa_candidates WHERE slot_id = %s AND is_baseline", (slot_id,)).fetchone()
        if baseline["kind"] != "tool_bundle":
            raise CheckError("wrong_slot", ["도구를 바꾸는 부분에서만 후보를 자동으로 만들 수 있습니다."])
        if conn.execute("SELECT 1 FROM sa_pack_versions WHERE pack_version_id = %s AND status = 'locked'",
                        (pack_version_id,)).fetchone() is None:
            raise CheckError("not_found", ["쓸 수 있는 평가팩 버전이 없습니다."])
        # held 를 포함한 모든 유형의 필요 기능 이름만 봄 (사용자 결정 12/24). 문항 내용·정답은 안 봄. dev 만 보면 held 에 필요한 도구가 빠짐
        needed = {c for (caps,) in conn.execute(
            "SELECT required_capabilities FROM sa_templates WHERE pack_version_id = %s",
            (pack_version_id,)) for c in caps}
        made, skipped = auto_components(baseline, needed)
        rows = conn.execute("SELECT candidate_id, label, name, spec_hash FROM sa_candidates WHERE slot_id = %s", (slot_id,)).fetchall()
        labels, same = {r[1] for r in rows}, {r[3]: r[:3] for r in rows}
        out = []
        for label, name, component in made:
            found = same.get(canonical_hash(component))
            if found is None:
                free = next(x for x in (label, *(f"{label}{n}" for n in range(2, len(labels) + 3))) if x not in labels)
                req = {"label": free, "name": name, "component_spec": component}
                found = (service.register_candidate(conn, slot_id, req, user_id=user), free, name)
            out.append(dict(zip(("candidate_id", "label", "name"), found, strict=True)))
    return {"candidates": out, "skipped": skipped}


@router.get("/packs")
def list_packs_route(request: Request):
    """팩(pack_code)마다 가장 최근에 잠근 버전 하나. 옛 버전과 최종 평가 문항이 없는 팩(연결 확인용)은 숨기기만 하고 지난 실험·리포트는 그대로. 예시는 연습(dev) 유형의 질문 틀만. 최종 평가(held) 문항은 안 내보냄.
    최종 평가 문항이 0개인 버전은 비교에 못 쓰므로 빼고, 그런 버전이 가장 최근이면 그 앞의 쓸 수 있는 버전을 보여 줌."""
    _user()
    with request.app.state.connect() as conn:
        rows = conn.execute(
            """WITH usable AS (
                 SELECT u.pack_version_id, u.pack_code, u.locked_at FROM sa_pack_versions u
                  WHERE u.status='locked' AND EXISTS (SELECT 1 FROM sa_templates s JOIN sa_tasks k USING (template_id)
                                                       WHERE s.pack_version_id = u.pack_version_id AND s.split = 'held'))
               SELECT p.pack_version_id, d.name, p.version,
                      count(k.task_id) FILTER (WHERE t.split='dev'), count(k.task_id) FILTER (WHERE t.split='held'),
                      count(DISTINCT t.template_id),
                      ARRAY(SELECT split_part(c, '.', 1) FROM sa_templates s, jsonb_array_elements_text(s.required_capabilities) c
                             WHERE s.pack_version_id = p.pack_version_id AND c NOT LIKE 'slotagent.%'
                             GROUP BY 1 ORDER BY count(DISTINCT s.template_id) DESC, 1),
                      ARRAY(SELECT s.question_pattern FROM sa_templates s
                             WHERE s.pack_version_id = p.pack_version_id AND s.split = 'dev'
                             ORDER BY s.is_representative DESC, s.template_id LIMIT 3)
                 FROM sa_pack_versions p JOIN sa_domains d USING (domain_code)
                 LEFT JOIN sa_templates t USING (pack_version_id) LEFT JOIN sa_tasks k USING (template_id)
                WHERE p.pack_version_id IN (SELECT u.pack_version_id FROM usable u WHERE NOT EXISTS (SELECT 1 FROM usable n
                        WHERE n.pack_code = u.pack_code AND (n.locked_at, n.pack_version_id) > (u.locked_at, u.pack_version_id)))
                GROUP BY p.pack_version_id, d.name
                ORDER BY p.locked_at DESC, p.pack_version_id DESC""").fetchall()
    return {"packs": [dict(zip(("pack_version_id", "name", "version", "dev_tasks", "held_tasks",
                                "task_types", "services", "examples"), row, strict=True))
                      for row in rows]}


@router.get("/slots/{slot_id}/pack-fit")
def pack_fit_route(request: Request, slot_id: Id):
    with request.app.state.connect() as conn:
        check_slot_owner(conn, slot_id, _user())
        connection, spec = conn.execute(
            """SELECT v.connection_type, v.spec FROM sa_slots s JOIN sa_agent_versions v USING (agent_version_id)
                WHERE s.slot_id = %s""", (slot_id,)).fetchone()
        packs = conn.execute("SELECT pack_version_id, pack_code, version FROM sa_pack_versions WHERE status='locked'").fetchall()
    return {"fits": [{"pack_version_id": i, "fit": pack_fit(connection, spec, code, version)} for i, code, version in packs],
            "own_tasks": os.environ.get("SLOTAGENT_OWN_TASKS") == "1"}


@router.post("/slots/{slot_id}/practice-version")
def practice_version_route(request: Request, slot_id: Id, pack_version_id: Annotated[int, Body(embed=True, ge=1, le=2**63 - 1)]):
    """등록한 버전은 안 고치고 새 버전을 더함. 같은 구성의 버전이 이미 있으면 그것을 돌려줌."""
    user = _user()
    with request.app.state.connect() as conn, conn.transaction():
        check_slot_owner(conn, slot_id, user)
        agent, connection, control, provider, model, temperature, instructions, spec = conn.execute(
            """SELECT v.agent_id, v.connection_type, v.control_level, v.model_provider, v.model, v.temperature, v.instructions, v.spec
                 FROM sa_slots s JOIN sa_agent_versions v USING (agent_version_id) WHERE s.slot_id = %s""", (slot_id,)).fetchone()
        if connection != "spec_upload":
            raise CheckError("invalid_spec", ["파일로 등록한 에이전트만 연습 도구로 바꿀 수 있습니다."])
        pack = conn.execute("SELECT pack_code, version FROM sa_pack_versions WHERE pack_version_id = %s AND status = 'locked'",
                            (pack_version_id,)).fetchone()
        if pack is None:
            raise CheckError("not_found", ["쓸 수 있는 평가팩 버전이 없습니다."])
        if (new := practice_spec(spec, *pack)) is None:
            raise CheckError("invalid_spec", ["이 평가팩은 연습 도구 목록이 없어 바꿀 수 없습니다."])
        contracts.validate("agent_spec", new)
        check_registration(connection, new, {"model": model, "model_provider": provider, "temperature": float(temperature)})
        conn.execute("SELECT 1 FROM sa_agents WHERE agent_id = %s FOR UPDATE", (agent,))   # 두 번 눌러도 버전 하나
        digest = agent_spec_hash(model, float(temperature), instructions, new)
        found = conn.execute("SELECT agent_version_id FROM sa_agent_versions WHERE agent_id = %s AND spec_hash = %s "
                             "ORDER BY version_no DESC LIMIT 1", (agent, digest)).fetchone()
        version = found[0] if found else add_version(conn, agent, digest, new, (connection, control, provider, model, temperature, instructions))
        slots = conn.execute(
            """SELECT s.slot_id, s.name, s.service, s.access, s.comparable, s.not_comparable_reason, c.candidate_id
                 FROM sa_slots s JOIN sa_candidates c ON c.slot_id = s.slot_id AND c.is_baseline
                WHERE s.agent_version_id = %s ORDER BY s.slot_id""", (version,)).fetchall()
    keys = ("slot_id", "name", "service", "access", "comparable", "not_comparable_reason", "baseline_candidate_id")
    return contracts.validate("api", {"agent_id": agent, "agent_version_id": version,
                                      "slots": [dict(zip(keys, row, strict=True)) for row in slots]}, part="register_agent_response")


def add_version(conn, agent: int, digest: str, spec: dict, same: tuple, whole: dict | None = None) -> int:
    """service.register_agent 의 버전·자리·기준 후보 저장과 같은 모양. 그 함수는 새 에이전트의 첫 버전만 만듦.
    whole: 고객 PC 의 에이전트(cli)의 기준 후보. 명세에서 만들 수 없어 받음."""
    version, = conn.execute(
        """INSERT INTO sa_agent_versions (agent_id, version_no, connection_type, control_level, model_provider, model, temperature,
                                          instructions, spec, spec_schema_version, spec_hash)
           SELECT %s, coalesce(max(version_no), 0) + 1, %s, %s, %s, %s, %s, %s, %s, %s, %s FROM sa_agent_versions WHERE agent_id = %s
           RETURNING agent_version_id""", (agent, *same, Jsonb(spec), spec["schema_version"], digest, agent)).fetchone()
    for slot in build_slots(same[0], same[1], spec):
        slot_id, = conn.execute(
            """INSERT INTO sa_slots (agent_version_id, name, service, access, comparable, not_comparable_reason)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING slot_id""",
            (version, slot["name"], slot["service"], slot["access"], slot["comparable"], slot["not_comparable_reason"])).fetchone()
        comp = whole if whole and slot["service"] is None else baseline_component(spec, slot)
        conn.execute(
            """INSERT INTO sa_candidates (slot_id, label, name, component_kind, component_spec, spec_schema_version, spec_hash, is_baseline)
               VALUES (%s, 'A', %s, %s, %s, %s, %s, TRUE)""",
            (slot_id, slot["name"], comp["kind"], Jsonb(comp), comp["schema_version"], canonical_hash(comp)))
    return version


@router.get("/slots/{slot_id}/opponents")
def list_opponents_route(request: Request, slot_id: Id):
    """에이전트마다 최신 버전 하나. 역할 도구가 안 맞아 후보로 등록할 수 없는 것은 뺌. 남의 지시문·구성·주인은 안 내보냄."""
    user = _user()
    with request.app.state.connect() as conn:
        check_slot_owner(conn, slot_id, user)
        service_code, mine, spec = conn.execute(
            """SELECT s.service, v.agent_version_id, v.spec FROM sa_slots s JOIN sa_agent_versions v USING (agent_version_id)
                WHERE s.slot_id=%s""", (slot_id,)).fetchone()
        if service_code is not None:
            raise CheckError("wrong_slot", ["에이전트 전체를 바꾸는 부분에서만 상대 에이전트를 고를 수 있습니다."])
        if not eng_limits.can_compare_agents(conn, user):
            return {"opponents": []}
        rows = conn.execute(
            f"""SELECT v.agent_version_id, a.name, a.owner_id=%(user)s, v.spec
                  FROM sa_agents a JOIN sa_agent_versions v USING (agent_id)
                 WHERE a.archived_at IS NULL AND v.agent_version_id<>%(mine)s AND v.connection_type NOT IN ('api', 'cli')
                   AND NOT EXISTS (SELECT 1 FROM sa_agent_versions n WHERE n.agent_id=v.agent_id AND n.version_no>v.version_no)
                   AND (a.owner_id=%(user)s OR {shared_sql()})
                 ORDER BY a.owner_id=%(user)s DESC, v.agent_version_id DESC""", {"user": user, "mine": mine}).fetchall()
    out = []
    for version, name, own, other in rows:
        try:
            check_whole_agent({"kind": "whole_agent", "agent_version_id": version}, spec, {"id": version, "spec": other, "own": own})
        except CheckError:
            continue
        out.append({"agent_version_id": version, "name": name, "own": own})
    return {"opponents": out}


@router.get("/slots/{slot_id}/candidates")
def list_candidates_route(request: Request, slot_id: Id):
    user = _user()
    with request.app.state.connect() as conn:
        # 남의 슬롯과 없는 슬롯은 같은 404 (④ 함수)
        listed = service.list_candidates(conn, slot_id, user)
        components = dict(conn.execute("SELECT candidate_id, component_spec FROM sa_candidates WHERE slot_id=%s", (slot_id,)))
        for candidate in listed["candidates"]:
            if eng_limits.requires_plus(components[candidate["candidate_id"]]):
                candidate["requires_subscription"] = True
        return contracts.validate("api", listed, part="list_candidates_response")


@router.post("/experiments")
def create_experiment_route(request: Request, body: Annotated[dict, Body()]):
    req, user = _checked(body, "create_experiment_request"), _user()
    key = req.get("idempotency_key")
    with request.app.state.connect() as conn, conn.transaction():
        # 제안 출처(proposal.request)의 자리도 그대로 저장되므로 같이 확인
        for slot_id in {req["slot_id"], req["proposal"]["request"]["slot_id"]}:
            check_slot_owner(conn, slot_id, user)
        eng_limits.check_candidate_selection(conn, user, req["slot_id"], req["candidates"])
        selection = req["proposal"]["request"]
        eng_limits.check_candidate_selection(conn, user, selection["slot_id"], selection["candidate_ids"])
        try:
            if key is None:
                experiment_id, status = service.create_experiment_draft(conn, req, user), "draft"
            else:
                experiment_id, status = _create_once(conn, req, key, user)
        except SnapshotError as exc:   # 실행할 수 없는 후보 구성. 이유를 화면에 보임
            raise CheckError("invalid_spec", [str(exc)]) from None
        if eng_cli.opened():
            eng_cli.check_experiment(conn, experiment_id)   # 시작할 때는 늘 다시 봄(engine/lock)
    return contracts.validate("api", {"experiment_id": experiment_id, "status": status},
                              part="create_experiment_response")


def _create_once(conn, req: dict, key: str, user: int) -> tuple[int, str]:
    """같은 사용자·같은 키면 처음 실험을 돌려줌. 키와 실험은 한 트랜잭션 (④ 함수의 트랜잭션은 안쪽 savepoint)."""
    request_hash = canonical_hash({k: v for k, v in req.items() if k != "idempotency_key"})
    with conn.transaction():
        # 같은 키 동시 요청은 여기서 줄 세움 — 둘 다 "없음"을 보고 실험을 둘 만드는 것을 막음
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, %s))", (key, user))
        row = conn.execute(
            """SELECT k.experiment_id, k.request_hash, e.status FROM sa_create_keys AS k
               JOIN sa_experiments AS e USING (experiment_id) WHERE k.user_id = %s AND k.create_key = %s""",
            (user, key),
        ).fetchone()
        if row is not None:
            if row[1] != request_hash:
                raise CheckError("idempotency_conflict", ["같은 키로 다른 요청을 보냈습니다."])
            return row[0], row[2]
        experiment_id = service.create_experiment_draft(conn, req, user)
        conn.execute(
            "INSERT INTO sa_create_keys (user_id, create_key, experiment_id, request_hash) VALUES (%s, %s, %s, %s)",
            (user, key, experiment_id, request_hash),
        )
    return experiment_id, "draft"


@router.get("/experiments/{experiment_id}/comparison-summary")
def read_comparison_summary(request: Request, experiment_id: Id):
    user = _user()
    with request.app.state.connect() as conn:
        owner = conn.execute(
            "SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s",
            (experiment_id, user),
        ).fetchone()
        if owner is None:
            raise CheckError("not_found", ["실험이 없습니다."])
        eng_limits.check_result_access(conn, user, experiment_id)
        kind = comparison_kind(conn, experiment_id)
        summary = None
        if kind == "e3" and (analyses := complete_analysis_ids(conn, experiment_id)):
            row = conn.execute(
                """SELECT diff::float8, ci_low::float8, ci_high::float8, ci_level::float8, n_tasks, n_templates
                     FROM sa_comparisons WHERE analysis_id=%s AND metric='success_rate'""",
                (analyses[-1],),
            ).fetchone()
            if row is not None:
                summary = dict(zip(("diff", "ci_low", "ci_high", "ci_level", "n_tasks", "n_templates"), row, strict=True))
    return {"kind": kind, "summary": summary}


@router.get("/reports/{report_id}")
def read_report(request: Request, report_id: Id):
    user_id = _user()
    with request.app.state.connect() as conn:
        row = conn.execute(
            """SELECT r.experiment_id, r.analysis_id, r.content
                 FROM sa_reports r JOIN sa_experiments e USING (experiment_id)
                WHERE r.report_id = %s AND e.created_by = %s AND e.status = 'done'""",
            (report_id, user_id),
        ).fetchone()
        if row is None or comparison_kind(conn, row[0]) == "e3" or final_analysis_id(conn, row[0]) != row[1]:
            raise CheckError("not_found", ["최종 리포트를 찾을 수 없습니다."])
        eng_limits.check_result_access(conn, user_id, row[0])
        from slotagent.reports import with_followup_evidence
        from slotagent.reports.comparison_table import with_comparison_table
        from slotagent.reports.public_view import public_content
        content = with_followup_evidence(conn, row[1], row[2])
        # Both the web response and PDF use this read-only projection. Do not
        # persist the formatted copy of the existing comparison rows.
        content = with_comparison_table(conn, row[1], content)
        # Keep the internal validation (including kind-dependent detail) before projecting.
        contracts.validate("report_content", content)
        content = public_content(content)
    return contracts.validate(
        "api", {"report_id": report_id, "experiment_id": row[0], "content": content},
        part="report_response",
    )



@router.get("/reports/{report_id}/pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def download_report(request: Request, report_id: Id,
                    monthly_calls: Annotated[int | None, Query(ge=1, le=2**53 - 1)] = None):
    from slotagent.reports.pdf import render_report_pdf

    report = read_report(request, report_id)
    if monthly_calls is not None:
        # Reuse the authorized attempt-cost endpoint; only the rendered copy changes.
        from slotagent.api.eng_experiments import attempt_costs_route
        from slotagent.reports.monthly_projection import with_monthly_projection

        costs = attempt_costs_route(request, report["experiment_id"])
        report = with_monthly_projection(report, monthly_calls, costs)
    return Response(
        render_report_pdf(report, hide_unavailable_monthly=True),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="slotagent-report-{report["experiment_id"]}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/demo-report/pdf", response_class=Response)
def download_demo_report(
    selection: Literal["A", "C", "AC", "CA"],
    preference: Literal["cost", "speed", "none"],
    daily_calls: Annotated[int, Query(ge=1, le=100000)],
):
    """Public, bounded sample-only export. Never reads or mutates DB."""
    from slotagent.reports.demo import render_demo_pdf

    return Response(
        render_demo_pdf(selection, preference, daily_calls),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="slotagent-demo-report.pdf"',
                 "Cache-Control": "private, no-store"},
    )
