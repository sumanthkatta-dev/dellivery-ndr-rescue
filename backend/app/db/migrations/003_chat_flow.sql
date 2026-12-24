-- fix_notice: the retry job found a fix was refused and the customer has not been told yet.
-- Holds the action's name (address_update or prepaid).
-- stop_pending: the customer said STOP and the opt-out write is not saved yet. If the server
-- stops in that gap, the retry job saves and sends it.
ALTER TABLE conversations
    ADD COLUMN fix_notice   text,
    ADD COLUMN stop_pending boolean NOT NULL DEFAULT false;
