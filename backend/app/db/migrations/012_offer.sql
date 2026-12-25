-- The other day we offered after refusing a change to a booked delivery. A "yes" to it only
-- leads to the usual confirmation.
ALTER TABLE conversations ADD COLUMN offer_date date, ADD COLUMN offer_slot text;
