"""① 요금제 제한 (무료/구독). 로그인 모드에서만 겁니다. 로그인을 켜지 않은 서버는 제한이 없습니다.

            무료                             구독
등록         에이전트 3개 (보관한 것 빼고)       제한 없음
러너         안 됨 (등록·연결 코드·시작)       됨
비교 시작     연결한 로그인 제공자마다 1회        제한 없음   (탈퇴 뒤 다시 가입해도 쓴 횟수는 안 돌아옴)
기록 보기     끝난 실험 7일                    30일 (지난 기록은 숨기기만 하고 지우지 않음)

구독이 끝나면 등록해 둔 것은 그대로 두고 새 등록·새 시작만 막습니다.
"""

from __future__ import annotations

from slotagent.common import session
from slotagent.common.checks import CheckError

FREE_AGENTS = 3
KEEP_DAYS = {"free": 7, "subscription": 30}
PLAN = "CASE WHEN u.plan_expires_at > now() THEN u.plan ELSE 'free' END"   # u = sa_users
# 서버 문제로 실패한 실험은 세지 않음. 사용자 멈춤·예산 도달은 셈
STARTED = "SELECT count(*) FROM sa_experiments WHERE created_by=%s AND status NOT IN ('draft', 'failed')"


def _refuse(message: str):
    raise CheckError("limit_exceeded", [message])


def _is_free(conn, user: int) -> bool:
    """요금제를 읽으며 사용자 행을 잠가, 동시에 온 요청이 같은 개수를 보고 둘 다 통과하지 못하게 함 (트랜잭션 안에서 부를 것)."""
    return conn.execute(f"SELECT {PLAN} FROM sa_users u WHERE user_id=%s FOR NO KEY UPDATE", (user,)).fetchone()[0] == "free"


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
    if status != "draft":   # 이미 시작한 실험에 같은 요청을 반복한 경우
        return
    if connection == "runner":
        _refuse("러너 연결은 구독에서 쓸 수 있습니다.")
    if not comparisons_left(conn, user):
        _refuse("무료 비교 횟수를 모두 썼습니다. 다른 로그인을 연결하면 1회씩 늘어납니다.")


def check_retention(conn, user: int, experiment_id: int) -> None:
    """내 실험이 끝난 지 보관 기간을 넘었으면 거절. 내 실험이 아니면 부르는 쪽이 원래대로 404."""
    if not session.public_url():
        return
    row = conn.execute(
        f"""SELECT {PLAN}, extract(epoch FROM now() - coalesce(
                     (SELECT max(a.created_at) FROM sa_analyses a WHERE a.experiment_id=e.experiment_id), e.locked_at)) / 86400
              FROM sa_experiments e JOIN sa_users u ON u.user_id=e.created_by
             WHERE e.experiment_id=%s AND e.created_by=%s AND e.status IN ('done', 'stopped', 'failed')""",
        (experiment_id, user)).fetchone()
    if row and row[1] > KEEP_DAYS[row[0]]:
        raise CheckError("not_found", [f"보관 기간({KEEP_DAYS[row[0]]}일)이 지난 기록입니다."])


def chat_keep_days(conn, user: int) -> int | None:
    """Use the same effective plan as experiments; internal no-login mode is unrestricted."""
    if not session.public_url():
        return None
    row = conn.execute(f"SELECT {PLAN} FROM sa_users u WHERE user_id=%s", (user,)).fetchone()
    if row is None:
        raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
    return KEEP_DAYS[row[0]]
