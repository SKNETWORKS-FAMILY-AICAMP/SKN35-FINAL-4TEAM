"""build_config_snapshot — 후보 하나를 '실행할 수 있는 완성 구성'으로 합침 (담당 ①, 부르는 쪽 ④).

④는 실험에 후보를 넣을 때 이 함수로 config_snapshot·config_hash 를 만들어 experiment_candidates 에 저장한다.
①의 워커는 후보 구성을 이 묶음에서만 읽는다 (agent_versions·candidates 를 다시 읽지 않음).
문항(tasks.prompt·seed)과 연습 환경(data_snapshots.location)은 평가팩에서 읽는다.

합치는 규칙 (tool_bundle / custom_tool / tool_search)
1. agent_spec.tools 에서 자리 (service, access) 와 같은 도구를 모두 뺀다
2. 후보 component_spec.tools 를 넣는다
3. 이름순 정렬, 이름이 겹치면 오류
4. write_tools = access 가 write 인 도구 이름 전부 (쓰기 가로채기 대상)
5. mcp_servers = 남은 도구가 실제로 쓰는 서버만 (후보가 서버를 주면 같은 이름을 바꿔 끼움)
   단, 자리 밖 도구도 그 서버를 쓰는데 내용(버전 등)이 다르면 거절 — 다른 자리까지 바뀌어 "한 자리만 바꿈"이 깨짐
6. tool_search 는 1~5 를 똑같이 하고, tool_search 칸에 검색 설정과 deferred(검색해야 보이는 도구 이름)를 붙인다
prompt / model 후보는 도구는 그대로 두고 지시문·모델만 바꾼다.
whole_agent 후보는 도구·서버·실행 한도를 그대로 두고 에이전트를 통째로 바꾼다 (12/19).
   engine = 다른 에이전트 버전(없으면 이 자리의 에이전트)의 모델·지시문·역할. cli = 외부 에이전트라 모델·지시문·역할 칸이 없음

실행 때 정해지는 값은 스냅숏에 넣지 않는다 (11/22 검토 36)
- 엔진 버전: 워커가 trials.harness_version 에 기록 (0003)
- 풀이별 seed: trial_seed(task.seed, rep) → spans.attributes['model.seed']
- 모델 고정 버전: spans.attributes['model.resolved']
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from . import checks, contracts, db_names
from .hashing import agent_spec_hash, canonical_hash

PHASE1_KINDS = ("tool_bundle", "custom_tool", "tool_search")   # 기획서 1.3: Tool 자리 먼저. Skill·MCP 서버 교체·프롬프트는 그다음
# 실행할 수 있는 후보 종류. 프롬프트는 기획서 1.3 5주차(12/09 사용자 결정)부터: 도구는 그대로, 지시문만 바꿈.
# 오케스트레이터 후보 고르기는 Tool 자리(PHASE1_KINDS)만 그대로 봄.
RUNNABLE_KINDS = (*PHASE1_KINDS, "prompt", "whole_agent")
# 0.3.1: 모델 출력 잘림을 별도 종료 사유로 저장 (12/13). 0.3.2: 쓰기의 안 쓰는 선택 인자 null 을 생략과 같게 봄 (12/24). 0.3.3: 역할 연결(graph)·역할별 모델 (12/26)
HARNESS_VERSION = "0.3.3"
DEFAULT_RUNTIME = {"max_steps": 30, "timeout_sec": 300, "max_api_retries": 3}


def trial_seed(task_seed: int, rep: int) -> int:
    """풀이 하나의 seed. 같은 (문항, 반복)이면 후보가 달라도 같은 값 → 짝지은 비교. 0 ~ 2^31-1."""
    return int.from_bytes(hashlib.sha256(f"{task_seed}:{rep}".encode()).digest()[:4], "big") & 0x7FFFFFFF


class SnapshotError(ValueError):
    pass


def merge_snapshot(agent_version: Mapping[str, Any], slot: Mapping[str, Any], candidate: Mapping[str, Any],
                   other: Mapping[str, Any] | None = None, cli: Mapping[str, Any] | None = None) -> dict:
    """DB 행(dict) 3개로 config_snapshot 을 만든다. 순수 함수 (DB 안 씀).

    other: whole_agent 후보가 가리킨 에이전트 버전의 행. 써도 되는 버전인지(checks.comparable_version)는 부르는 쪽이 확인한다.
    cli: 고객 PC 의 에이전트에서 도구 자리만 바꿀 때 문제를 풀 에이전트 (이 버전의 "에이전트 전체" 기준 후보 component_spec)."""
    spec = contracts.validate("agent_spec", agent_version["spec"])
    comp = contracts.validate("component_spec", candidate["component_spec"])
    if comp["kind"] != candidate.get("component_kind", "tool_bundle"):
        raise SnapshotError("component_spec.kind 와 candidates.component_kind 가 다릅니다")
    if comp["kind"] not in RUNNABLE_KINDS:
        raise SnapshotError(f"{comp['kind']} 후보는 다음 단계입니다 (기획서 1.3: Tool 자리 → 프롬프트 다음)")
    if candidate["slot_id"] != slot["id"] or slot["agent_version_id"] != agent_version["id"]:
        raise SnapshotError("후보·자리·에이전트 버전이 서로 이어지지 않습니다")

    model, temperature, instructions = agent_version["model"], agent_version["temperature"], agent_version["instructions"]
    provider = agent_version["model_provider"]
    tools = list(spec["tools"])
    servers = {s["name"]: s for s in spec.get("mcp_servers", [])}

    search = None
    roles, routing = spec.get("roles"), spec.get("routing")
    whole = None
    replaced: set[str] = set()
    on_pc = agent_version.get("connection_type") == "cli"
    if on_pc and comp["kind"] in ("prompt", "model"):   # 지시문과 모델은 고객 PC 의 프로그램 안에 있어 우리가 못 바꿈
        raise SnapshotError("내 PC 에서 실행하는 에이전트의 지시문·모델은 고친 버전을 새로 연결해 비교하세요")
    if comp["kind"] in ("tool_bundle", "custom_tool", "tool_search"):
        try:
            checks.check_component(comp, slot)
        except checks.CheckError as e:
            raise SnapshotError(str(e)) from e
        if candidate.get("is_baseline"):
            try:
                checks.check_baseline(comp, spec, slot)
            except checks.CheckError as e:
                raise SnapshotError(str(e)) from e
        kept = [t for t in tools if (t["service"], t["access"]) != (slot["service"], slot["access"])]
        replaced = {t["name"] for t in tools} - {t["name"] for t in kept}
        new_server = comp.get("mcp_server")
        if new_server and new_server["name"] in servers and canonical_hash(servers[new_server["name"]]) != canonical_hash(new_server):
            shared = sorted(t["name"] for t in kept if t["origin"] == f"mcp:{new_server['name']}")
            if shared:
                name = new_server["name"]
                raise SnapshotError(f"MCP 서버 {name} 을(를) 바꾸면 다른 자리 도구({', '.join(shared)})도 함께 바뀝니다. "
                                    f"후보의 서버 이름을 다르게 하세요 (예: {name}-b)")
        if new_server and (new_server["name"] not in servers or canonical_hash(servers[new_server["name"]]) != canonical_hash(new_server)):
            raise SnapshotError("MCP 서버를 새로 넣거나 바꾸는 후보는 다음 단계입니다 (기획서 1.3: Tool 자리 = 같은 MCP 서버 안의 도구·자체 도구)")
        tools = kept + list(comp["tools"])
        if new_server:
            servers[new_server["name"]] = new_server
        if comp["kind"] == "tool_search":
            always = set(comp["search"].get("always_loaded", []))
            search = {"method": comp["search"]["method"], "top_k": comp["search"]["top_k"],
                      "deferred": sorted(t["name"] for t in comp["tools"] if t["name"] not in always)}
    elif comp["kind"] == "whole_agent":
        if agent_version.get("connection_type") == "runner":
            # 러너에 보내면 남의 에이전트 지시문이 그 PC 로 나가고, 외부 에이전트를 격리해 실행할 방법도 없음
            raise SnapshotError("러너로 연결한 에이전트에서는 에이전트 전체 비교를 할 수 없습니다")
        if on_pc and not (comp["run_by"] == "cli" and comp["network"] == "open"):   # 어느 버전인지는 engine/eng_cli.check_experiment
            raise SnapshotError("내 PC 에서 실행하는 에이전트는 같은 에이전트의 다른 버전과만 비교할 수 있습니다")
        if not spec.get("runtime", {}).get("answer_tool"):
            raise SnapshotError("에이전트 전체 비교는 최종 답 제출 도구(runtime.answer_tool)를 켠 에이전트에서만 할 수 있습니다")
        try:
            checks.check_component(comp, slot)
            checks.check_whole_agent(comp, spec, other)
        except checks.CheckError as e:
            raise SnapshotError(str(e)) from e
        whole = {k: v for k, v in comp.items() if k not in ("schema_version", "kind")}
        if comp["run_by"] == "cli":
            roles = None
        elif other is not None:
            provider, model = other["model_provider"], other["model"]
            temperature, instructions = other["temperature"], other["instructions"]
            roles, routing = other["spec"].get("roles"), other["spec"].get("routing")
    elif comp["kind"] == "prompt":
        instructions = comp["instructions"]
    elif comp["kind"] == "model":
        model = comp["model"]
        temperature = comp.get("temperature", temperature)
    else:  # skill, workflow
        raise SnapshotError(f"{comp['kind']} 후보는 아직 실행하지 않습니다 (확장)")

    if on_pc and whole is None:
        if cli is None:
            raise SnapshotError("내 PC 에서 실행하는 에이전트의 연결 정보가 없습니다")
        whole = {k: v for k, v in cli.items() if k not in ("schema_version", "kind")}

    names = [t["name"] for t in tools]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise SnapshotError(f"도구 이름이 겹칩니다: {', '.join(dup)}")
    tools.sort(key=lambda t: t["name"])
    used = {t["origin"].split(":", 1)[1] for t in tools if t["origin"].startswith("mcp:")}
    missing = used - servers.keys()
    if missing:
        raise SnapshotError(f"도구가 쓰는 MCP 서버 정보가 없습니다: {', '.join(sorted(missing))}")

    snap = {
        "schema_version": 1,
        "source": {
            "agent_version_id": agent_version["id"],
            "slot_id": slot["id"],
            "candidate_id": candidate["id"],
            "agent_spec_hash": agent_spec_hash(agent_version["model"], agent_version["temperature"],
                                               agent_version["instructions"], spec),
            "component_spec_hash": canonical_hash(comp),
        },
        "model": {"name": model, "provider": provider, "temperature": temperature if temperature is None else float(temperature)},
        "instructions": instructions,
        "tools": tools,
        "write_tools": sorted(t["name"] for t in tools if t["access"] == "write"),
        "mcp_servers": [servers[n] for n in sorted(used)],
        "runtime": {**DEFAULT_RUNTIME, **spec.get("runtime", {})},
    }
    if search:
        snap["tool_search"] = search
    if whole:
        snap["whole_agent"] = whole
        if whole["run_by"] == "cli":
            del snap["model"], snap["instructions"]
    if roles:
        # 자리 교체 뒤에도 남은 이름은 원래 역할에 그대로, 사라진 이름은 빠짐. 새 이름만 자리 도구를 갖던 역할에 줍니다
        # (P-18 12/18 공지; 자리 도구를 여러 역할에 나눠 뒀으면 그 역할들 모두에. Codex 12/18: 기준 후보가 배정을 넓히지 않게).
        names = {t["name"] for t in tools}
        new = names - {t["name"] for t in spec["tools"]}
        snap["roles"] = [{"name": r["name"], "instructions": r["instructions"], **({"model": r["model"]} if r["model"] else {}),
                          **{k: r[k] for k in ("provider", "temperature", "reasoning_effort", "receive_tool_results") if k in r},
                          "tools": sorted((set(r["tools"]) & names) | (new if set(r["tools"]) & replaced else set()))}
                         for r in roles]
        snap["routing"] = dict(routing)
    return contracts.validate("config_snapshot", snap)


def model_names(snap: dict) -> list[str]:
    """우리 엔진이 실행할 때 쓰는 모델 이름들. 첫째 = 에이전트 기본 모델."""
    return list(dict.fromkeys([snap["model"]["name"], *(r["model"] for r in snap.get("roles", []) if "model" in r)]))


def build_config_snapshot(conn, candidate_id: int) -> tuple[dict, str]:
    """④가 부르는 DB 판. (config_snapshot, config_hash) 를 돌려준다. conn = psycopg 연결 (dict_row 아니어도 됨)."""
    cur = conn.cursor()

    def row(table: str, arg: int) -> dict | None:
        """DB 칸 이름(db_names 대응표)을 짧은 이름으로 바꿔 돌려줌 — merge_snapshot 은 예시 JSON 과 같은 모양(id, slot_id, spec …)을 읽음."""
        r = cur.execute(f"SELECT * FROM {db_names.table(table)} WHERE {db_names.col(table, 'id')} = %s", (arg,)).fetchone()
        if r is None:
            return None
        return db_names.plain(table, dict(zip([c.name for c in cur.description], r, strict=True)))

    cand = row("candidates", candidate_id)
    if cand is None:
        raise SnapshotError(f"후보 {candidate_id} 가 없습니다")
    slot = row("slots", cand["slot_id"])
    av = row("agent_versions", slot["agent_version_id"])
    other = None
    if cand["component_kind"] == "whole_agent" and (wanted := cand["component_spec"].get("agent_version_id")) is not None:
        owner = row("agents", av["agent_id"])["owner_id"]
        if checks.comparable_version(conn, wanted, owner) is None:   # 공개는 취소될 수 있어 실험을 만들 때마다 확인
            raise SnapshotError("비교할 에이전트 버전을 찾을 수 없습니다")
        other = row("agent_versions", wanted)
    cli = None
    if av["connection_type"] == "cli" and cand["component_kind"] != "whole_agent":
        cli, = cur.execute("""SELECT c.component_spec FROM sa_candidates c JOIN sa_slots s USING (slot_id)
                               WHERE s.agent_version_id = %s AND s.service IS NULL AND c.is_baseline""", (av["id"],)).fetchone()
    snap = merge_snapshot(av, slot, cand, other, cli)
    return snap, canonical_hash(snap)
