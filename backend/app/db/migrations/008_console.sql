-- For the ops console.
-- english: the English version of a Hindi, Tamil or Hinglish reply, from the same template.
-- understood: fixed fields only (day, slot, refused days, request, yes/no). Never address text,
-- and never the masked text sent to Gemini.
ALTER TABLE messages
    ADD COLUMN english    text,
    ADD COLUMN understood jsonb,
    ADD COLUMN read_by    text;
ALTER TABLE conversations ADD COLUMN phone_last2 text;  -- the only part of a number we keep
