ALTER TABLE sa_agents ADD COLUMN runner_public_key bytea
    CHECK (runner_public_key IS NULL OR octet_length(runner_public_key) = 32);

CREATE TABLE sa_runner_assignments (
    runner_assignment_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trial_id bigint NOT NULL REFERENCES sa_trials(trial_id),
    attempt integer NOT NULL CHECK (attempt > 0),
    agent_id bigint NOT NULL REFERENCES sa_agents(agent_id),
    job_id bigint NOT NULL REFERENCES sa_jobs(job_id),
    lease_attempt integer NOT NULL CHECK (lease_attempt > 0),
    lease_id text NOT NULL,
    price_setting_id bigint NOT NULL REFERENCES sa_settings(setting_id),
    UNIQUE (trial_id, attempt),
    UNIQUE (job_id, lease_attempt)
);

CREATE TABLE sa_runner_receipts (
    runner_receipt_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    runner_assignment_id bigint NOT NULL UNIQUE REFERENCES sa_runner_assignments(runner_assignment_id),
    payload_hash text NOT NULL,
    submission jsonb NOT NULL
);
