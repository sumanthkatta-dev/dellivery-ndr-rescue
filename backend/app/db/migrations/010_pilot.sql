-- The pilot: orders we decided to message first. A row is one of the PILOT_LIMIT places, so a
-- restart cannot start a second batch. Held orders are here before they have a chat.
CREATE TABLE pilot_orders (
    tms_key_hash    text NOT NULL,
    awb             text NOT NULL,
    attempted_at    timestamptz NOT NULL,                  -- the failed delivery
    held            boolean NOT NULL DEFAULT false,        -- waited because it was night
    conversation_id uuid REFERENCES conversations (id),
    contacted_at    timestamptz,                           -- when the first message was saved
    skipped         text,                                  -- why no message will ever be sent
    PRIMARY KEY (tms_key_hash, awb)
);

ALTER TABLE conversations ADD COLUMN is_pilot boolean NOT NULL DEFAULT false;
