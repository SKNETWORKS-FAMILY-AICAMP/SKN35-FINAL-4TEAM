CREATE TABLE sa_candidate_create_keys (
  user_id bigint NOT NULL REFERENCES sa_users(user_id),
  create_key text NOT NULL CHECK (length(create_key) BETWEEN 1 AND 200),
  candidate_id bigint NOT NULL UNIQUE REFERENCES sa_candidates(candidate_id),
  request_hash text NOT NULL,
  PRIMARY KEY (user_id, create_key)
);

CREATE TRIGGER candidate_create_keys_append_only BEFORE UPDATE OR DELETE ON sa_candidate_create_keys
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change('추가만');
