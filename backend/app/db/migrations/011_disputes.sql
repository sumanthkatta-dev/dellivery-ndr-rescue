-- What the customer says is wrong with the courier's failure reason. A fixed word, never their
-- message: 'nobody_called', 'nobody_came' or 'never_refused'. ops_label can be replaced later,
-- so the numbers page counts from this column.
ALTER TABLE conversations ADD COLUMN dispute text;
