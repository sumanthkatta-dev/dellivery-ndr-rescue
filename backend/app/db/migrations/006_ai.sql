-- The customer's name is kept, encrypted, so it can be removed from text sent to the AI.
ALTER TABLE conversations ADD COLUMN name_encrypted bytea;

-- One row per request to the AI: what it cost. Never the message.
CREATE TABLE ai_calls (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    model           text NOT NULL,
    result          text NOT NULL,
    input_tokens    integer NOT NULL,
    output_tokens   integer NOT NULL,
    cost_usd        numeric(12, 8) NOT NULL,
    ms              integer NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
