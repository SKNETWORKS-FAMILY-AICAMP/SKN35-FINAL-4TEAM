-- User-facing metadata only. Original transcripts, audits and checkpoints remain untouched.
CREATE TABLE sa_chat_conversation_metadata (
  chat_conversation_metadata_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id bigint NOT NULL REFERENCES sa_users(user_id),
  conversation_id uuid NOT NULL,
  title text CHECK (title IS NULL OR (char_length(title) BETWEEN 1 AND 70 AND btrim(title) <> '')),
  deleted_at timestamptz,
  UNIQUE (user_id, conversation_id)
);
