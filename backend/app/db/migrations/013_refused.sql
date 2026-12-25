-- What the customer has ruled out, so no later question lists it again.
ALTER TABLE conversations
    ADD COLUMN refused_days  date[] NOT NULL DEFAULT '{}',
    ADD COLUMN refused_slots text[] NOT NULL DEFAULT '{}';
