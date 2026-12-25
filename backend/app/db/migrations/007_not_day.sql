-- The day they turned down while choosing another, so the confirmation can say "not Saturday".
ALTER TABLE conversations ADD COLUMN draft_not_date date;
