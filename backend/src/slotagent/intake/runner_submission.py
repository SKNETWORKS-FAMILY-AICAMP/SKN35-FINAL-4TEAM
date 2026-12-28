"""PostgreSQL transaction adapter for signed Runner submissions."""

from contextlib import contextmanager
from decimal import Decimal

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from slotagent.api.intake_runner import Accepted
from slotagent.common import contracts, queue
from slotagent.common.llm import Price, add_cost
from slotagent.common.snapshot import model_names
from slotagent.engine import advance
from slotagent.engine.costs import record_trial_cost


def _rate(value):
    value = contracts.validate("settings", value, part="price")
    return Price(Decimal(str(value["in_per_1k_krw"])), Decimal(str(value["out_per_1k_krw"])))


def submission_transactions(connect):
    """Use a fresh, idle connection for each request."""

    @contextmanager
    def open_transaction(trial_id, attempt):
        with connect() as conn, queue.transaction(conn):
            # The assignment exists before the first receipt, so this lock also serializes the first submission.
            with conn.cursor(row_factory=dict_row) as cursor:
                assignment = cursor.execute(
                    "SELECT * FROM sa_runner_assignments WHERE trial_id=%s AND attempt=%s FOR UPDATE",
                    (trial_id, attempt),
                ).fetchone()
            yield PostgresSubmission(conn, assignment)

    return open_transaction


class PostgresSubmission:
    def __init__(self, conn, assignment):
        self.conn = conn
        self.assignment = assignment
        self.job = None
        self.trial = None

    def find_receipt(self):
        if self.assignment is None:
            return None
        row = self.conn.execute(
            "SELECT runner_receipt_id, payload_hash FROM sa_runner_receipts WHERE runner_assignment_id=%s",
            (self.assignment["runner_assignment_id"],),
        ).fetchone()
        if row is None:
            return None
        return Accepted(self.assignment["agent_id"], row[1], {"receipt_id": row[0], "trial_id": self.assignment["trial_id"]})

    def check_lease(self, runner_id, payload):
        assignment = self.assignment
        if assignment is None or (runner_id, payload.lease.job_id, payload.lease.lease_id) != (
            assignment["agent_id"], assignment["job_id"], assignment["lease_id"]
        ):
            return "invalid"
        job = {"job_id": assignment["job_id"], "attempts": assignment["lease_attempt"],
               "leased_by": assignment["lease_id"]}
        try:
            queue.guard(self.conn, job)
        except queue.LeaseLost:
            return "expired"
        trial_id = assignment["trial_id"]
        job_payload = self.conn.execute("SELECT payload FROM sa_jobs WHERE job_id=%s", (job["job_id"],)).fetchone()[0]
        if job_payload.get("trial_id") != trial_id:
            return "invalid"
        experiment = self.conn.execute(
            """SELECT e.experiment_id, e.status FROM sa_experiments e JOIN sa_trials t USING (experiment_id)
               WHERE t.trial_id=%s FOR NO KEY UPDATE OF e""",
            (trial_id,),
        ).fetchone()
        with self.conn.cursor(row_factory=dict_row) as cursor:
            trial = cursor.execute(
                """SELECT t.*, ec.config_hash, ec.config_snapshot FROM sa_trials t
                   JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                   WHERE t.trial_id=%s FOR UPDATE OF t""",
                (trial_id,),
            ).fetchone()
        if (
            experiment is None or experiment[1] not in {"locked", "running"} or trial is None
            or (trial["status"], trial["record_source"], trial["attempt"], trial["config_hash"])
            != ("running", "runner", assignment["attempt"], payload.config_hash)
        ):
            return "invalid"
        if payload.harness_version is None or trial["harness_version"] != payload.harness_version:
            return "version_mismatch"
        self.job, self.trial = job, trial
        return "active"

    def accept(self, runner_id, submission, payload_hash):
        trial_id, attempt = self.trial["trial_id"], self.trial["attempt"]
        payload, trace = submission.payload, submission.payload.trace
        price_id = self.assignment["price_setting_id"]
        snap = self.trial["config_snapshot"]
        model = snap["model"]["name"]
        price = self.conn.execute(
            "SELECT value FROM sa_settings WHERE setting_id=%s AND scope='global' AND scope_ref='' AND key=%s",
            (price_id, "price." + model),
        ).fetchone()
        if price is None:
            raise ValueError("Assigned Runner price is missing")
        rates = {model: (price_id, _rate(price[0]))}
        for name in model_names(snap)[1:]:
            # 배정 기록에는 기본 모델 번호만 있음. started_at 은 배정한 트랜잭션의 시각이라 그때 준 가격표가 다시 나옴
            row = self.conn.execute(
                """SELECT setting_id, value FROM sa_settings WHERE scope='global' AND scope_ref='' AND key=%s
                   AND valid_from<=%s ORDER BY valid_from DESC, setting_id DESC LIMIT 1""",
                ("price." + name, self.trial["started_at"]),
            ).fetchone()
            if row is None:
                raise ValueError("Assigned Runner price is missing")
            rates[name] = (row[0], _rate(row[1]))
        role_models = {role["name"]: role.get("model", model) for role in snap.get("roles", [])}
        cost = self._save_trace(trace, model, role_models, rates)
        usage = trace["usage"]
        outcome = trace["run_outcome"]
        self.conn.execute(
            """UPDATE sa_trials SET status=%s, run_outcome=%s, outcome_reason=%s, finished_at=%s,
                   final_answer=%s, signature=%s, in_tokens=%s, out_tokens=%s, tool_desc_tokens=%s,
                   cost_krw=%s, llm_sec=%s, tool_sec=%s, wait_sec=%s, api_retries=%s
               WHERE trial_id=%s AND attempt=%s""",
            ("finished" if outcome == "completed" else "error", outcome, trace.get("outcome_reason"),
             payload.finished_at, trace["final_answer"], submission.signature.value_base64,
             usage["in_tokens"], usage["out_tokens"], usage.get("tool_desc_tokens"), cost,
             usage["llm_sec"], usage["tool_sec"], usage["wait_sec"], usage["api_retries"], trial_id, attempt),
        )
        receipt_id = self.conn.execute(
            """INSERT INTO sa_runner_receipts(runner_assignment_id, payload_hash, submission)
               VALUES (%s,%s,%s) RETURNING runner_receipt_id""",
            (self.assignment["runner_assignment_id"], payload_hash, Jsonb(submission.model_dump())),
        ).fetchone()[0]
        if outcome == "env_error":
            advance.retry_env_error(self.conn, trial_id)
        advance.on_trial_finished(self.conn, trial_id)
        queue.finish(self.conn, self.job)
        return {"receipt_id": receipt_id, "trial_id": trial_id}

    def _save_trace(self, trace, model, role_models, rates):
        trial_id, attempt = self.trial["trial_id"], self.trial["attempt"]
        total_cost, span_ids = Decimal(0), {}
        for span in trace["spans"]:
            attrs = dict(span.get("attributes", {}))
            if span["kind"] == "llm" and "in_tokens" in span and "out_tokens" in span:
                if span["name"] != role_models.get(attrs.get("agent.role"), model):
                    raise ValueError("Trace model does not match the assigned model")
                price_id, price = rates[span["name"]]
                cost = price.calculate(span["in_tokens"], span["out_tokens"])
                attrs["cost_krw"] = str(cost)
                total_cost = add_cost(total_cost, cost)
                record_trial_cost(self.conn, trial_id=trial_id, attempt=attempt, span={**span, "attributes": attrs},
                                  experiment_id=self.trial["experiment_id"], price_setting_id=price_id)
            span_ids[span["seq"]] = self.conn.execute(
                """INSERT INTO sa_spans(trial_id,attempt,seq,kind,name,started_at,duration_sec,wait_sec,
                       in_tokens,out_tokens,output,tool_args,tool_result,error,attributes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING span_id""",
                (trial_id, attempt, span["seq"], span["kind"], span.get("name"), span["started_at"],
                 span["duration_sec"], span.get("wait_sec", 0), span.get("in_tokens"), span.get("out_tokens"),
                 span.get("output"), Jsonb(span["tool_args"]) if "tool_args" in span else None,
                 span.get("tool_result"), span.get("error"), Jsonb(attrs)),
            ).fetchone()[0]
        for intent in trace["write_intents"]:
            self.conn.execute(
                """INSERT INTO sa_write_intents(trial_id,span_id,tool_name,payload,in_rule_list,user_confirmed)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (trial_id, span_ids[intent["span_seq"]], intent["tool_name"], Jsonb(intent["payload"]),
                 intent["in_rule_list"], intent["user_confirmed"]),
            )
        return total_cost
