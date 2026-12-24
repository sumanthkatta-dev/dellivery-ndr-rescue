-- Room for the other outcomes. 001 has already run, so changes go in a new file.

ALTER TABLE conversations
    ADD COLUMN is_eval          boolean NOT NULL DEFAULT true,  -- eval chats never get reminders
    ADD COLUMN city             text,         -- copied from the shipment, never asked
    ADD COLUMN phone_hash       text,         -- keyed hash of the phone, never the number
    ADD COLUMN draft_action     text,         -- the change being discussed, besides day and slot
    ADD COLUMN draft_house      text,
    ADD COLUMN draft_landmark   text,
    ADD COLUMN draft_pincode    text,
    ADD COLUMN opted_out_at     timestamptz,  -- set the moment the customer says STOP
    ADD COLUMN reminder_sent_at timestamptz,
    ADD COLUMN ops_label        text;         -- for example "Fixed, needs a slot"

-- Phones that opted out in live chats. Eval chats block only themselves.
CREATE TABLE opt_outs (
    phone_hash text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE tms_writes ADD CONSTRAINT tms_writes_action
    CHECK (action IN ('reattempt', 'address_update', 'prepaid', 'rto', 'opt_out'));
