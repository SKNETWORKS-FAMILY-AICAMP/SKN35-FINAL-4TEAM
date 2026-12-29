"""① 고객 PC 에서 자기 에이전트를 돌려 푸는 연결 방식(connection_type=cli)의 문항 규칙. 등록·실험 만들기·시작·풀이 주기가 모두 이것을 봅니다.

여는 문항은 연습(dev) 문항 중 관문 밖을 볼 수 없어도 채점되는 것뿐입니다 (eng_remote_gateway.gradable_here).
"""

from __future__ import annotations

import functools
import os

from slotagent.common.checks import CheckError
from slotagent.engine.eng_tool_check import PACKS

KIND = "cli"


def opened() -> bool:
    """이 서버에서 등록을 열었는지. 고객 PC 에 붙여 둔 진짜 도구를 끄는 방법이 시험될 때까지 우리 팀 서버만 켬."""
    return os.environ.get("SLOTAGENT_CLI_AGENTS") == "1"


@functools.lru_cache(maxsize=4)
def open_pack(pack_code: str, version: str):
    """관문이 읽는 평가팩. 여는 법을 확인하지 않은 팩은 거절."""
    from slotagent.engine.eng_gateway import ReadOnlyPack  # MCP 서버 모듈은 쓸 때만

    try:
        return ReadOnlyPack(PACKS / pack_code / version, writes=True)
    except ValueError as exc:
        raise CheckError("invalid_plan", [f"평가팩 {version} 은 아직 내 PC 의 에이전트로 풀 수 없습니다."]) from exc


@functools.lru_cache(maxsize=4)
def gradable(pack_code: str, version: str) -> dict[str, str]:
    """풀 수 있는 {문항 code: 문항 유형 code}."""
    from slotagent.engine.eng_remote_gateway import gradable_here

    pack = open_pack(pack_code, version)
    return {code: task["template"] for code, task in pack.tasks.items() if gradable_here(task, pack.tools)}


def latest_pack(conn) -> tuple[str, str]:
    """등록할 때 연습 도구 목록을 가져올 평가팩: 풀 수 있는 것 중 가장 최근에 잠근 것."""
    for pack in conn.execute("SELECT pack_code, version FROM sa_pack_versions WHERE status='locked' ORDER BY locked_at DESC, pack_version_id DESC"):
        try:
            if gradable(*pack):
                return pack
        except CheckError:
            continue
    raise CheckError("not_found", ["내 PC 의 에이전트로 풀 수 있는 평가팩이 없습니다."])


def _is_cli(conn, agent_version_id: int) -> bool:
    return conn.execute("SELECT connection_type FROM sa_agent_versions WHERE agent_version_id=%s", (agent_version_id,)).fetchone() == (KIND,)


def plan_tasks(conn, agent_version_id: int, pack_version_id: int, *, compare: bool = False) -> list[dict] | None:
    """plan-proposal 에 낼 문항: 풀 수 있는 유형마다 하나, 비교면 풀 수 있는 문항 전부. cli 가 아니면 None (지금처럼 표본 크기로 고름)."""
    if not _is_cli(conn, agent_version_id):
        return None
    pack = conn.execute("SELECT pack_code, version FROM sa_pack_versions WHERE pack_version_id=%s", (pack_version_id,)).fetchone()
    codes = gradable(*pack)
    chosen = list(codes) if compare else list({template: code for code, template in sorted(codes.items(), reverse=True)}.values())
    rows = conn.execute("""SELECT k.task_id FROM sa_tasks k JOIN sa_templates t USING (template_id)
                            WHERE t.pack_version_id=%s AND t.split='dev' AND k.code=ANY(%s) ORDER BY k.task_id""",
                        (pack_version_id, chosen)).fetchall()
    if not rows:
        raise CheckError("invalid_plan", ["이 평가팩에는 내 PC 의 에이전트로 풀 수 있는 문항이 없습니다."])
    return [{"task_id": task, "batch_no": 1} for task, in rows]


def check_experiment(conn, experiment_id: int) -> None:
    """최종 평가(held) 문항, 이 실행 방식으로 채점할 수 없는 문항, 러너가 알린 적 없는 구성의 후보를 막음.
    만들 때와 시작할 때 부름. cli 가 아니면 아무것도 안 함."""
    version, pack_id, pack_code, pack_version, plan = conn.execute(
        """SELECT e.agent_version_id, e.pack_version_id, p.pack_code, p.version, e.plan
             FROM sa_experiments e JOIN sa_pack_versions p USING (pack_version_id) WHERE e.experiment_id=%s""", (experiment_id,)).fetchone()
    if not _is_cli(conn, version):
        return
    if conn.execute("""SELECT 1 FROM sa_experiment_candidates ec JOIN sa_candidates c USING (candidate_id)
                        WHERE ec.experiment_id=%s AND c.component_kind='whole_agent' AND NOT EXISTS (
                          SELECT 1 FROM sa_candidates b JOIN sa_slots s USING (slot_id) JOIN sa_agent_versions v USING (agent_version_id)
                           WHERE b.is_baseline AND b.spec_hash=c.spec_hash AND v.connection_type='cli'
                             AND v.agent_id=(SELECT agent_id FROM sa_agent_versions WHERE agent_version_id=%s)) LIMIT 1""",
                    (experiment_id, version)).fetchone():
        raise CheckError("invalid_spec", ["같은 에이전트에서 연결한 적이 있는 버전과만 비교할 수 있습니다."])
    wanted = [t["task_id"] for t in plan["tasks"]]
    allowed, = conn.execute("""SELECT count(*) FROM sa_tasks k JOIN sa_templates t USING (template_id)
                                WHERE t.pack_version_id=%s AND t.split='dev' AND k.task_id=ANY(%s) AND k.code=ANY(%s)""",
                            (pack_id, wanted, list(gradable(pack_code, pack_version)))).fetchone()
    if allowed != len(wanted):
        raise CheckError("invalid_plan", [f"내 PC 에서 실행하는 에이전트로 풀 수 없는 문항이 {len(wanted) - allowed}개 있습니다. "
                                          "제안받은 문항으로 다시 만들어 주세요."])
