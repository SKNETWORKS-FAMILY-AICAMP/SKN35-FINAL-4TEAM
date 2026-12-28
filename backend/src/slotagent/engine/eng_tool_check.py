"""① 실험을 시작하기 전에 후보의 조회 도구를 평가팩 연습 서버의 도구 목록과 대조합니다 (12/27).

워커도 풀이마다 같은 규칙으로 대조하지만, 그때는 이미 잠겨 모든 풀이가 env_mcp_server_down 이 됩니다.
도구가 안 맞는 에이전트도 등록은 되고, 이 평가팩으로 시작하는 것만 막습니다.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

from slotagent.common.checks import CheckError
from slotagent.common.snapshot import DEFAULT_RUNTIME
from slotagent.engine import fixed_tools

PACKS = Path(__file__).resolve().parents[4] / "packs"
SHOWN = 5


def comparable(schema: dict) -> dict:
    return {key: value for key, value in schema.items() if key != "$schema"}


def _practice(pack_code: str, version: str) -> dict | None:
    path = PACKS / pack_code / version / "practice" / "servers.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


@functools.lru_cache(maxsize=16)
def _practice_tools(pack_code: str, version: str) -> dict[tuple[str, str], dict] | None:
    """(출처, 도구 이름) → 인자 스키마. 도구 목록 파일이 없는 팩은 None."""
    tools = (_practice(pack_code, version) or {}).get("tools")
    return {(t["origin"], t["name"]): comparable(t["parameters"]) for t in tools} if tools else None


def _names(names: set[str]) -> str:
    rest = len(names) - SHOWN
    return ", ".join(sorted(names)[:SHOWN]) + (f" 외 {rest}개" if rest > 0 else "")


def _read_tools(snapshot: dict) -> list[dict]:
    """연습 서버로 가는 도구. 쓰기는 write_proxy, 자체 조회 도구는 고정 응답이 처리해 가지 않음."""
    return [t for t in snapshot.get("tools", []) if t["access"] == "read" and not fixed_tools.is_fixed_read(t)]


def _mismatch(snapshot: dict, practice: dict) -> tuple[set[str], set[str], set[str]]:
    """(연습 서버에 없는 도구, 입력 형식이 다른 도구, mcp_servers 에 안 적은 도구)"""
    missing, changed, unnamed = set(), set(), set()
    servers = {s["name"] for s in snapshot.get("mcp_servers", []) if s.get("transport", "stdio") == "stdio"}
    for tool in _read_tools(snapshot):
        schema = practice.get((tool["origin"], tool["name"]))
        if schema is None:
            missing.add(tool["name"])
        elif schema != comparable(tool["parameters"]):
            changed.add(tool["name"])
        elif tool["origin"].removeprefix("mcp:") not in servers:
            unnamed.add(tool["name"])
    return missing, changed, unnamed


def pack_fit(connection: str, spec: dict, pack_code: str, version: str) -> dict | None:
    """평가팩을 고를 때 보여 줄 값. 시작 전 대조와 같은 규칙. 미리 알 수 없으면(러너, 목록 없는 팩) None."""
    if connection == "runner" or (practice := _practice_tools(pack_code, version)) is None:
        return None
    missing, changed, unnamed = _mismatch(spec, practice)
    total = len({t["name"] for t in _read_tools(spec)})
    bad = missing | changed | unnamed
    # 이름표가 없는 도구가 있으면 도구가 맞아도 실험을 만들 때 범위를 못 정해 막힘 (checks.template_scope)
    return {"read_tools": total, "matched": total - len(bad), "mismatched": sorted(bad)[:SHOWN],
            "unlabeled": sum(not t.get("capabilities") for t in spec["tools"])}


SERVICE_NAMES = {"github": "GitHub", "slack": "Slack", "slotagent": "SlotAgent"}   # 예시 등록 파일과 같은 이름


def _practice_roles(spec: dict, tools: list[dict]) -> list[dict]:
    """역할마다 연습 도구에도 있는 이름은 그대로 두고, 남는 도구는 원래 조회(쓰기) 도구를 갖고 있던 역할들에 줌.
    조회 도구를 가진 역할이 없으면 첫 역할, 쓰기 도구를 가진 역할이 없으면 마지막 역할."""
    roles, access = spec["roles"], {t["name"]: t["access"] for t in spec["tools"]}
    new = {t["name"]: t["access"] for t in tools}
    # 같은 이름이라도 읽기·쓰기가 다르면 다른 도구로 봄 (동시에 도는 역할이 쓰기 도구를 얻지 않게)
    kept = [[n for n in r["tools"] if new.get(n) == access[n]] for r in roles]
    left = [n for n in new if not any(n in names for names in kept)]
    holders = {}
    for kind, fallback in (("read", 0), ("write", len(roles) - 1)):
        holders[kind] = {i for i, r in enumerate(roles) if any(access[n] == kind for n in r["tools"])} or {fallback}
    return [{**r, "tools": kept[i] + [n for n in left if i in holders[new[n]]]} for i, r in enumerate(roles)]


def practice_spec(spec: dict, pack_code: str, version: str) -> dict | None:
    """도구만 평가팩의 연습 도구로 바꾼 구성 명세. 실행 설정은 그대로 두고 (안 적은 칸은 실행 때 쓰는 기본값) 답 제출 도구만 켬. 목록 파일이 없는 팩은 None."""
    practice = _practice(pack_code, version)
    if not practice or not practice.get("tools"):
        return None
    tools = practice["tools"]
    names = sorted({t["origin"].removeprefix("mcp:") for t in tools})
    out = {**spec, "tools": tools,
           "services": [{"code": c, "name": SERVICE_NAMES.get(c, c)} for c in sorted({t["service"] for t in tools})],
           "mcp_servers": [{"name": n, "package": practice["server_id"], "version": practice["version"],
                            "transport": "stdio", "image_digest": None} for n in names],
           "runtime": {**DEFAULT_RUNTIME, **spec.get("runtime", {}), "answer_tool": True}}
    if spec.get("roles"):
        out["roles"] = _practice_roles(spec, tools)
    return out


def check_practice_tools(conn, experiment_id: int) -> None:
    """플랫폼 워커가 돌릴 실험만 봅니다. 러너는 고객 PC 의 서버를 쓰므로 여기서 알 수 없습니다.
    목록 파일이 없는 팩은 그대로 두고 워커의 대조에 맡깁니다."""
    connection, pack_code, version = conn.execute(
        """SELECT v.connection_type, p.pack_code, p.version FROM sa_experiments e
           JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_pack_versions p USING (pack_version_id)
           WHERE e.experiment_id=%s""",
        (experiment_id,),
    ).fetchone()
    if connection == "runner" or (practice := _practice_tools(pack_code, version)) is None:
        return
    missing, changed, unnamed = set(), set(), set()
    for (snapshot,) in conn.execute(
        "SELECT config_snapshot FROM sa_experiment_candidates WHERE experiment_id=%s", (experiment_id,)
    ):
        for total, found in zip((missing, changed, unnamed), _mismatch(snapshot, practice), strict=True):
            total |= found
    if missing or changed or unnamed:
        found = [f"연습 서버에 없는 도구 {len(missing)}개({_names(missing)})"] if missing else []
        if changed:
            found.append(f"입력 형식이 다른 도구 {len(changed)}개({_names(changed)})")
        if unnamed:
            found.append(f"등록 파일의 mcp_servers 에 stdio 서버로 적지 않은 도구 {len(unnamed)}개({_names(unnamed)})")
        raise CheckError("not_lockable", [
            f"에이전트 등록은 그대로지만, 도구가 평가팩 {version} 의 연습 서버와 달라 이 실험은 시작할 수 없습니다. "
            f"{', '.join(found)}. 도구를 예시 파일에 맞춰 다시 등록하거나 다른 평가팩을 골라 주세요."])
