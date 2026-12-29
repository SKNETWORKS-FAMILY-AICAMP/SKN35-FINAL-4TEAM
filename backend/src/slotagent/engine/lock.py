"""① 실험 잠금·풀이 생성·작업 등록을 한 트랜잭션으로 처리합니다."""
import random

from slotagent.common import contracts, queue
from slotagent.common.checks import CheckError
from slotagent.engine import advance, eng_cli
from slotagent.engine.eng_tool_check import check_practice_tools


def run_order(experiment_id: int, trials) -> list[int]:
    """작업 넣는 순서 = 실행 순서. (묶음, 반복, 계획 문항 순) 블록마다 후보 순서를 섞어
    시간대·429 가 한 후보에 몰리지 않게 함. 난수 seed = experiment_id 라 다시 계산하면 같은 순서.
    trials = (trial_id, task_id, rep, batch_no), trial_id 순 (= 후보 → 계획 문항 → 반복)."""
    rng = random.Random(experiment_id)
    task_pos: dict[int, int] = {}
    blocks: dict[tuple, list[int]] = {}
    for trial_id, task_id, rep, batch_no in trials:
        task_pos.setdefault(task_id, len(task_pos))
        blocks.setdefault((batch_no, rep, task_pos[task_id]), []).append(trial_id)
    order = []
    for key in sorted(blocks):
        block = blocks[key]
        rng.shuffle(block)
        order += block
    return order


def _reject_runner_test_space(conn, experiment_id: int) -> None:
    """러너 실행은 아직 test_space 쓰기를 못 보내 모든 풀이가 env_error 가 되므로 시작 전에 거절합니다.
    shortcut: 러너가 test_space 를 보내게 되면 이 검사를 뺍니다 (등록 허용 값은 checks.WRITE_MODES 그대로)."""
    found = conn.execute(
        """SELECT ec.label, t->>'name' FROM sa_experiment_candidates ec,
                  jsonb_array_elements(COALESCE(ec.config_snapshot->'tools', '[]')) t
           WHERE ec.experiment_id=%s AND t->>'write_mode'='test_space' ORDER BY ec.label, t->>'name'""",
        (experiment_id,),
    ).fetchall()
    if found:
        names = ", ".join(f"{label}:{name}" for label, name in found)
        raise CheckError("not_lockable", [f"러너 실행은 아직 test_space 쓰기를 지원하지 않습니다 ({names}). fake 로 등록해 주세요."])


def lock_and_enqueue(conn, experiment_id: int) -> dict:
    """같은 요청을 반복해도 풀이와 작업은 한 번만 만듭니다."""
    with queue.transaction(conn):
        row = conn.execute(
            "SELECT status FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (experiment_id,)
        ).fetchone()
        if row is None:
            raise CheckError("not_found", ["실험이 없습니다."])
        if row[0] == "draft":
            # 러너로 등록한 에이전트의 풀이는 플랫폼 워커가 아니라 러너가, 고객 PC 의 에이전트 풀이는 원격 관문이 가져갑니다.
            connection = conn.execute(
                """SELECT v.connection_type FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
                   WHERE e.experiment_id=%s""",
                (experiment_id,),
            ).fetchone()[0]
            source = {"runner": "runner", "cli": "gateway"}.get(connection, "platform")
            if source == "runner":
                _reject_runner_test_space(conn, experiment_id)
            eng_cli.check_experiment(conn, experiment_id)
            check_practice_tools(conn, experiment_id)
            conn.execute("SELECT lock_experiment(%s)", (experiment_id,))
            trials = conn.execute(
                "SELECT trial_id, task_id, rep, batch_no FROM sa_trials WHERE experiment_id=%s ORDER BY trial_id",
                (experiment_id,),
            ).fetchall()
            if source != "platform":
                conn.execute("UPDATE sa_trials SET record_source=%s WHERE experiment_id=%s", (source, experiment_id))
            for trial_id in run_order(experiment_id, trials):
                advance.enqueue_trial(conn, trial_id, source)
            advance.mark_running(conn, experiment_id)
            status = "running"
        elif row[0] in {"locked", "running"}:
            status = row[0]
        else:
            raise CheckError("experiment_locked", ["종료된 실험은 다시 시작할 수 없습니다."])
        count = conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s", (experiment_id,)).fetchone()[0]
        return contracts.validate(
            "api", {"experiment_id": experiment_id, "status": status, "trials_total": count}, part="run_response"
        )
