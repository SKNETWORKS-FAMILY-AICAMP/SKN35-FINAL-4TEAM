"""① 실험 잠금·풀이 생성·작업 등록을 한 트랜잭션으로 처리합니다."""
import random

from slotagent.common import contracts, queue
from slotagent.common.checks import CheckError
from slotagent.engine import advance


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


def lock_and_enqueue(conn, experiment_id: int) -> dict:
    """같은 요청을 반복해도 풀이와 작업은 한 번만 만듭니다."""
    with queue.transaction(conn):
        row = conn.execute(
            "SELECT status FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (experiment_id,)
        ).fetchone()
        if row is None:
            raise CheckError("not_found", ["실험이 없습니다."])
        if row[0] == "draft":
            conn.execute("SELECT lock_experiment(%s)", (experiment_id,))
            trials = conn.execute(
                "SELECT trial_id, task_id, rep, batch_no FROM sa_trials WHERE experiment_id=%s ORDER BY trial_id",
                (experiment_id,),
            ).fetchall()
            # 러너로 등록한 에이전트의 풀이는 플랫폼 워커가 아니라 러너가 가져갑니다.
            connection = conn.execute(
                """SELECT v.connection_type FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
                   WHERE e.experiment_id=%s""",
                (experiment_id,),
            ).fetchone()[0]
            source = "runner" if connection == "runner" else "platform"
            if source == "runner":
                conn.execute("UPDATE sa_trials SET record_source='runner' WHERE experiment_id=%s", (experiment_id,))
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
