-- A live STOP also opts out the phone's other open orders, in the background.
-- conversation_id: the chat that said STOP (its TMS key is used to look for the orders).
-- others_done_at: set once every other order has its opt-out saved.
ALTER TABLE opt_outs
    ADD COLUMN conversation_id uuid REFERENCES conversations (id),
    ADD COLUMN others_done_at  timestamptz;
