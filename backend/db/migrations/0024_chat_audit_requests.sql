-- Durable intent and completion for SlotBot audit history. Keep checkpoints separate.
CREATE TABLE sa_chat_audit_requests (
  chat_audit_request_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES sa_users(user_id),
  request_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  operation text NOT NULL CHECK (operation IN ('ask', 'result', 'start', 'handoff', 'approval')),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  response jsonb CHECK (response IS NULL OR jsonb_typeof(response) = 'object'),
  cited_experiment_ids bigint[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  UNIQUE (user_id, request_id),
  CHECK ((response IS NULL) = (completed_at IS NULL))
);
CREATE INDEX sa_chat_audit_pending ON sa_chat_audit_requests(user_id, created_at) WHERE completed_at IS NULL;

-- An accepted request is immutable; only its first completion may be recorded.
CREATE FUNCTION trg_chat_audit_complete_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'chat audit request cannot be deleted';
  END IF;
  IF OLD.completed_at IS NOT NULL OR NEW.completed_at IS NULL
     OR ROW(OLD.chat_audit_request_id, OLD.user_id, OLD.request_id, OLD.conversation_id, OLD.operation, OLD.payload, OLD.created_at)
        IS DISTINCT FROM ROW(NEW.chat_audit_request_id, NEW.user_id, NEW.request_id, NEW.conversation_id, NEW.operation, NEW.payload, NEW.created_at) THEN
    RAISE EXCEPTION 'chat audit request can only be completed once';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER chat_audit_complete_only BEFORE UPDATE OR DELETE ON sa_chat_audit_requests
  FOR EACH ROW EXECUTE FUNCTION trg_chat_audit_complete_only();

-- Read-only chatbot actions; retain the existing approval checks unchanged.
ALTER TABLE sa_chat_messages DROP CONSTRAINT sa_chat_messages_function_name_check;
ALTER TABLE sa_chat_messages ADD CONSTRAINT sa_chat_messages_function_name_check
  CHECK (function_name IN ('get_results', 'create_experiment', 'calc_sample_size',
                           'start_run', 'write_report', 'search_guide', 'get_status'));

COMMENT ON COLUMN sa_chat_messages.function_name IS 'Existing MCP functions plus SlotBot audit-only search_guide and get_status; write approvals still required';
