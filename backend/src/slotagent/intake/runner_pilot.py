"""Opt-in Runner scheduling for one explicitly selected local pilot experiment."""

from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slotagent.common import contracts, queue
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine import advance
from slotagent.engine.lock import run_order


def lease_pilot_work(conn, runner_id, experiment_id):
    with queue.transaction(conn):
        experiment = conn.execute(
            "SELECT status, prereg FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (experiment_id,),
        ).fetchone()
        if experiment is None or experiment[0] not in {"draft", "running"}:
            return None
        status, prereg = experiment
        if status == "draft":
            conn.execute("SELECT lock_experiment(%s)", (experiment_id,))
            trials = conn.execute(
                "SELECT trial_id, task_id, rep, batch_no FROM sa_trials WHERE experiment_id=%s ORDER BY trial_id",
                (experiment_id,),
            ).fetchall()
            for trial_id in run_order(experiment_id, trials):
                conn.execute(
                    "INSERT INTO sa_jobs(kind,payload) VALUES ('runner_trial',%s)",
                    (Jsonb({"schema_version": 1, "kind": "runner_trial", "trial_id": trial_id}),),
                )
            conn.execute("UPDATE sa_trials SET record_source='runner' WHERE experiment_id=%s", (experiment_id,))
            advance.mark_running(conn, experiment_id)
        if not advance.check_budget(conn, experiment_id):
            return None
        with conn.cursor(row_factory=dict_row) as cursor:
            trial = cursor.execute(
                """SELECT j.job_id, j.status AS job_status, j.payload, t.trial_id, t.attempt, t.rep,
                          k.code, k.prompt, k.seed, k.confirmation, k.write_scenario, ec.config_snapshot, ec.config_hash
                   FROM sa_jobs j JOIN sa_trials t ON t.trial_id=(j.payload->>'trial_id')::bigint
                   JOIN sa_tasks k USING (task_id) JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                   WHERE j.kind='runner_trial' AND t.experiment_id=%s AND t.record_source='runner'
                     AND ((j.status='queued' AND t.status='pending') OR
                          (j.status='leased' AND j.lease_until<=clock_timestamp() AND t.status='running'))
                   ORDER BY j.priority DESC, j.job_id FOR UPDATE OF j SKIP LOCKED LIMIT 1""",
                (experiment_id,),
            ).fetchone()
        if trial is None:
            return None
        return _assign(conn, runner_id, trial, prereg)


def _assign(conn, runner_id, trial, prereg):
    snapshot = trial["config_snapshot"]
    model = snapshot["model"]["name"]
    pricing = conn.execute(
        """SELECT setting_id,value FROM sa_settings WHERE scope='global' AND scope_ref='' AND key=%s
           AND valid_from<=now() ORDER BY valid_from DESC,setting_id DESC LIMIT 1""",
        ("price." + model,),
    ).fetchone()
    if pricing is None:
        raise ValueError("Runner model price must be configured")
    price_id, price = pricing
    contracts.validate("settings", price, part="price")
    seconds = advance.latest_setting(conn, "queue.lease_sec", "global", "") or 600
    contracts.validate("settings", seconds, part="queue.lease_sec")
    lease_id = f"runner:{runner_id}#{uuid4().hex}"
    job_id, trial_id = trial["job_id"], trial["trial_id"]
    lease_attempt, expires_at = conn.execute(
        """UPDATE sa_jobs SET status='leased', attempts=attempts+1, leased_by=%s,
               lease_until=clock_timestamp()+%s*interval '1 second', updated_at=clock_timestamp()
           WHERE job_id=%s RETURNING attempts,lease_until""",
        (lease_id, seconds, job_id),
    ).fetchone()
    attempt = trial["attempt"] + int(trial["job_status"] == "leased")
    conn.execute(
        "UPDATE sa_trials SET status='running',attempt=%s,started_at=now(),harness_version=%s WHERE trial_id=%s",
        (attempt, HARNESS_VERSION, trial_id),
    )
    conn.execute(
        """INSERT INTO sa_runner_assignments(trial_id,attempt,runner_id,job_id,lease_attempt,lease_id,price_setting_id)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (trial_id, attempt, runner_id, job_id, lease_attempt, lease_id, price_id),
    )
    return {
        "job": trial["payload"],
        "lease": {"job_id": job_id, "lease_id": lease_id, "lease_attempt": lease_attempt,
                  "expires_at": expires_at.isoformat()},
        "trial": {"attempt": attempt, "config_snapshot": snapshot, "config_hash": trial["config_hash"]},
        "task": {**{name: trial[name] for name in ("code", "prompt", "seed", "rep", "confirmation", "write_scenario")},
                 "price": price},
        "prereg": prereg,
    }
