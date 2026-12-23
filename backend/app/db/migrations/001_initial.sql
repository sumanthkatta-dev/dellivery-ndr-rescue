CREATE TABLE conversations (
    id                uuid PRIMARY KEY,
    tms_key_hash      text NOT NULL,          -- keyed hash of the TMS key, never the key
    tms_key_encrypted bytea,                  -- removed 24 hours after the last message
    awb               text NOT NULL,
    reason_code       text NOT NULL,
    state             text NOT NULL,
    draft_date        date,                   -- the choice being discussed (a real date)
    draft_slot        text,
    decision_number   integer NOT NULL DEFAULT 0,
    unclear_count     integer NOT NULL DEFAULT 0,
    last_message_at   timestamptz NOT NULL DEFAULT now(),
    created_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tms_key_hash, awb)                -- one chat per shipment per key
);

CREATE TABLE messages (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    sender          text NOT NULL CHECK (sender IN ('customer', 'agent')),
    text            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_by_chat ON messages (conversation_id, id);

CREATE TABLE tms_writes (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    decision_number integer NOT NULL,
    action          text NOT NULL,
    payload         jsonb NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    status          text NOT NULL CHECK (status IN
                    ('pending', 'unknown', 'not_sent', 'confirmed',
                     'rejected', 'mismatch', 'superseded')),
    tries           integer NOT NULL DEFAULT 0,
    next_try_at     timestamptz NOT NULL DEFAULT now(),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, decision_number, action)
);
CREATE INDEX tms_writes_unfinished ON tms_writes (next_try_at)
    WHERE status IN ('pending', 'unknown', 'not_sent');

CREATE TABLE timeline_events (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    event           text NOT NULL,
    detail          text NOT NULL DEFAULT '',  -- never an address, phone number or key
    created_at      timestamptz NOT NULL DEFAULT now()
);
