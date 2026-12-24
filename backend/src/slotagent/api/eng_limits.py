"""① 요금제 제한 (무료/구독). 로그인 모드에서만 겁니다. 로그인을 켜지 않은 서버는 제한이 없습니다.

            무료                             구독
등록         에이전트 3개 (보관한 것 빼고)       제한 없음
러너         안 됨 (등록·연결 코드·시작)       됨
비교 시작     연결한 로그인 제공자마다 1회        제한 없음   (탈퇴 뒤 다시 가입해도 쓴 횟수는 안 돌아옴)
기록 보기     최초 최종 분석 후 7일            활성 구독 중 기간 제한 없음

구독이 끝나면 등록해 둔 것은 그대로 두고 새 등록·새 시작만 막습니다.
"""

from __future__ import annotations

from slotagent.common import session
from slotagent.common.checks import CheckError, comparable_version

FREE_AGENTS = 3
PLAN = "CASE WHEN u.plan_expires_at > now() THEN u.plan ELSE 'free' END"   # u = sa_users
# 서버 문제로 실패한 실험은 세지 않음. 사용자 멈춤·예산 도달은 셈
STARTED = "SELECT count(*) FROM sa_experiments WHERE created_by=%s AND status NOT IN ('draft', 'failed')"


def _refuse(message: str):
    raise CheckError("limit_exceeded", [message])


def _is_free(conn, user: int) -> bool:
    """요금제를 읽으며 사용자 행을 잠가, 동시에 온 요청이 같은 개수를 보고 둘 다 통과하지 못하게 함 (트랜잭션 안에서 부를 것)."""
    return conn.execute(f"SELECT {PLAN} FROM sa_users u WHERE user_id=%s FOR NO KEY UPDATE", (user,)).fetchone()[0] == "free"


EXTERNAL_AGENT_MESSAGE = "정식 외부 에이전트 평가는 Plus 구독 회원만 이용할 수 있습니다. 구독 후 다시 시도해 주세요."


def can_evaluate_external(conn, user: int) -> bool:
    return not session.public_url() or not _is_free(conn, user)


def _require_external_plan(conn, user: int) -> None:
    if not can_evaluate_external(conn, user):
        raise CheckError("subscription_required", [EXTERNAL_AGENT_MESSAGE])


def requires_external_plan(conn, user: int, component: dict) -> bool:
    """CLI and another owner's whole-agent version, not ordinary API diagnostics."""
    if component.get("kind") != "whole_agent":
        return False
    if component.get("run_by") == "cli":
        return True
    version = component.get("agent_version_id")
    if version is None:
        return False
    row = conn.execute(
        "SELECT a.owner_id FROM sa_agent_versions v JOIN sa_agents a USING (agent_id) "
        "WHERE v.agent_version_id=%s", (version,),
    ).fetchone()
    return row is None or row[0] != user


def check_candidate_registration(conn, user: int, component: dict) -> None:
    if component.get("kind") != "whole_agent":
        return
    version = component.get("agent_version_id")
    if version is not None and comparable_version(conn, version, user) is None:
        raise CheckError("not_found", ["비교 에이전트 버전을 찾을 수 없습니다."])
    if requires_external_plan(conn, user, component):
        _require_external_plan(conn, user)


def check_candidate_selection(conn, user: int, slot_id: int, candidate_ids: list[int]) -> None:
    if not session.public_url():
        return
    rows = conn.execute(
        "SELECT component_spec FROM sa_candidates WHERE slot_id=%s AND candidate_id=ANY(%s)",
        (slot_id, candidate_ids),
    )
    if any(requires_external_plan(conn, user, component) for (component,) in rows):
        _require_external_plan(conn, user)


def check_external_execution(conn, user: int, experiment_id: int) -> None:
    if not session.public_url():
        return
    # Check the frozen experiment snapshot, not the mutable candidate selection.
    rows = conn.execute(
        "SELECT config_snapshot->'whole_agent' FROM sa_experiment_candidates WHERE experiment_id=%s",
        (experiment_id,),
    )
    if any(requires_external_plan(conn, user, {**whole, "kind": "whole_agent"})
           for (whole,) in rows if whole):
        _require_external_plan(conn, user)


def comparisons_left(conn, user: int) -> int:
    """무료 사용자에게 남은 비교 횟수."""
    linked = conn.execute("SELECT count(*) FROM sa_user_identities WHERE user_id=%s AND NOT free_used", (user,)).fetchone()[0]
    return max(0, linked - conn.execute(STARTED, (user,)).fetchone()[0])


def check_register(conn, user: int, connection_type: str) -> None:
    if not session.public_url() or not _is_free(conn, user):
        return
    if connection_type == "runner":
        _refuse("러너 연결은 구독에서 쓸 수 있습니다.")
    agents = conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s AND archived_at IS NULL", (user,)).fetchone()[0]
    if agents >= FREE_AGENTS:
        _refuse(f"무료 요금제는 에이전트를 {FREE_AGENTS}개까지 쓸 수 있습니다. 쓰지 않는 에이전트를 보관하면 자리가 납니다.")


def check_runner_link(conn, user: int) -> None:
    """구독이 끝나도 러너 에이전트는 남으므로, 연결 코드를 줄 때도 다시 확인."""
    if session.public_url() and _is_free(conn, user):
        _refuse("러너 연결은 구독에서 쓸 수 있습니다.")


def check_run(conn, user: int, experiment_id: int) -> None:
    if not session.public_url() or not _is_free(conn, user):
        return
    status, connection = conn.execute(
        """SELECT e.status, v.connection_type FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
            WHERE e.experiment_id=%s""", (experiment_id,)).fetchone()
    check_external_execution(conn, user, experiment_id)
    if status != "draft":   # 이미 시작한 실험에 같은 요청을 반복한 경우
        return
    if connection == "runner":
        _refuse("러너 연결은 구독에서 쓸 수 있습니다.")
    if not comparisons_left(conn, user):
        _refuse("무료 비교 횟수를 모두 썼습니다. 다른 로그인을 연결하면 1회씩 늘어납니다.")


SUBSCRIPTION_MESSAGE = (
    "무료 회원은 실험의 최초 최종 분석 완료 후 7일 동안 결과와 리포트를 조회할 수 있어요. "
    "Plus 구독을 시작하거나 갱신하면 이전 결과와 리포트를 다시 조회할 수 있어요."
)


def check_result_access(conn, user: int, experiment_id: int) -> None:
    """Check ownership first, then the effective plan; never delete historical data.

    The first committed non-interim analysis starts the seven-day clock.
    Reanalysis and report regeneration cannot extend it. For terminal
    experiments without a final analysis, fall back to trial/lock timestamps.
    Internal no-login mode retains its existing unrestricted behavior.
    """
    if not session.public_url():
        if conn.execute("SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s",
                        (experiment_id, user)).fetchone() is None:
            raise CheckError("not_found", ["실험을 찾을 수 없습니다."])
        return
    row = conn.execute(
        f"""SELECT {PLAN},
                   (e.status IN ('done','stopped','failed') OR first_final.created_at IS NOT NULL),
                   coalesce(first_final.created_at, greatest(
                       (SELECT max(t.finished_at) FROM sa_trials t WHERE t.experiment_id=e.experiment_id),
                       e.locked_at, e.created_at
                   )) + interval '7 days' <= now()
            FROM sa_experiments e JOIN sa_users u ON u.user_id=e.created_by
            LEFT JOIN LATERAL (
                SELECT min(a.created_at) AS created_at FROM sa_analyses a
                WHERE a.experiment_id=e.experiment_id AND NOT a.is_interim
            ) first_final ON true
            WHERE e.experiment_id=%s AND e.created_by=%s""",
        (experiment_id, user),
    ).fetchone()
    if row is None:
        raise CheckError("not_found", ["실험을 찾을 수 없습니다."])
    if row[0] == "free" and row[1] and row[2]:
        raise CheckError("subscription_required", [SUBSCRIPTION_MESSAGE])


def subscription_expired(conn, user: int) -> bool:
    if not session.public_url():
        return False
    row = conn.execute(
        "SELECT plan='subscription' AND (plan_expires_at IS NULL OR plan_expires_at <= now()) "
        "FROM sa_users WHERE user_id=%s", (user,),
    ).fetchone()
    return bool(row and row[0])
