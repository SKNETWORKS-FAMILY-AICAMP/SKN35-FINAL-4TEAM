"""Adapt the platform Runner queue to the lease response and assignment record."""

from slotagent.common import queue
from slotagent.engine import runner_queue


def lease_work(conn, agent_id):
    runner_queue.reclaim_expired(conn)
    with queue.transaction(conn):
        assignment = runner_queue.assign_trial(conn, agent_id, f"runner:{agent_id}")
        if assignment is None:
            return None
        job, trial, snapshot, price_id, price = assignment
        prices = None
        if isinstance(price, dict):   # 역할별 모델: 기본 모델 가격은 전과 같은 칸에, 전체는 prices 에
            prices, main = price, snapshot["model"]["name"]
            price_id, price = price_id[main], price[main]
        conn.execute(
            """INSERT INTO sa_runner_assignments(trial_id,attempt,agent_id,job_id,lease_attempt,lease_id,price_setting_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (trial["trial_id"], trial["attempt"], agent_id, job["job_id"], job["attempts"], job["leased_by"], price_id),
        )
        return {
            "job": job["payload"],
            "lease": {"job_id": job["job_id"], "lease_id": job["leased_by"], "lease_attempt": job["attempts"],
                      "expires_at": job["lease_until"].isoformat()},
            "trial": {"attempt": trial["attempt"], "config_snapshot": snapshot, "config_hash": trial["config_hash"]},
            "task": {
                "code": trial["task_code"],
                **{key: trial[key] for key in ("prompt", "seed", "rep", "confirmation", "write_scenario")},
                "price": {"in_per_1k_krw": price.in_per_1k_krw, "out_per_1k_krw": price.out_per_1k_krw},
                **({"prices": {name: {"in_per_1k_krw": p.in_per_1k_krw, "out_per_1k_krw": p.out_per_1k_krw}
                               for name, p in prices.items()}} if prices else {}),
            },
            "prereg": trial["prereg"],
        }


def renew_work(conn, agent_id, job_id, lease_id):
    record = conn.execute(
        """SELECT lease_attempt FROM sa_runner_assignments WHERE agent_id=%s AND job_id=%s AND lease_id=%s""",
        (agent_id, job_id, lease_id),
    ).fetchone()
    if record is None:
        return None
    return queue.renew(conn, {"job_id": job_id, "attempts": record[0], "leased_by": lease_id})
