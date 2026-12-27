"""① 실험을 시작하기 전에 후보의 조회 도구를 평가팩 연습 서버의 도구 목록과 대조합니다 (12/27).

워커도 풀이마다 같은 규칙으로 대조하지만, 그때는 이미 잠겨 모든 풀이가 env_mcp_server_down 이 됩니다.
도구가 안 맞는 에이전트도 등록은 되고, 이 평가팩으로 시작하는 것만 막습니다.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

from slotagent.common.checks import CheckError
from slotagent.engine import fixed_tools

PACKS = Path(__file__).resolve().parents[4] / "packs"
SHOWN = 5


def comparable(schema: dict) -> dict:
    return {key: value for key, value in schema.items() if key != "$schema"}


@functools.lru_cache(maxsize=16)
def _practice_tools(pack_code: str, version: str) -> dict[tuple[str, str], dict] | None:
    """(출처, 도구 이름) → 인자 스키마. 도구 목록 파일이 없는 팩은 None."""
    path = PACKS / pack_code / version / "practice" / "servers.json"
    if not path.is_file():
        return None
    tools = json.loads(path.read_text(encoding="utf-8")).get("tools")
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
    return {"read_tools": total, "matched": total - len(bad), "mismatched": sorted(bad)[:SHOWN]}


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
