-- Proposed Runner submission tables for the PostgreSQL pilot.
CREATE TABLE sa_runner_assignments (
    trial_id bigint NOT NULL REFERENCES sa_trials(trial_id),
    attempt integer NOT NULL CHECK (attempt > 0),
    runner_id bigint NOT NULL CHECK (runner_id > 0),
    job_id bigint NOT NULL REFERENCES sa_jobs(job_id),
    lease_attempt integer NOT NULL CHECK (lease_attempt > 0),
    lease_id text NOT NULL,
    price_setting_id bigint NOT NULL REFERENCES sa_settings(setting_id),
    PRIMARY KEY (trial_id, attempt),
    UNIQUE (job_id, lease_attempt)
);

CREATE TABLE sa_runner_receipts (
    receipt_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trial_id bigint NOT NULL,
    attempt integer NOT NULL,
    payload_hash text NOT NULL,
    submission jsonb NOT NULL,
    UNIQUE (trial_id, attempt),
    FOREIGN KEY (trial_id, attempt) REFERENCES sa_runner_assignments(trial_id, attempt)
);
