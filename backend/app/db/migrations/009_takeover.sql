-- Who is handling a chat, what still needs a person, and which chats are test chats.
ALTER TABLE conversations
    ADD COLUMN owner           text NOT NULL DEFAULT 'agent' CHECK (owner IN ('agent', 'human')),
    ADD COLUMN taken_over_by   text,
    ADD COLUMN taken_over_at   timestamptz,
    ADD COLUMN human_active_at timestamptz,  -- last thing the person did here
    ADD COLUMN attention_at    timestamptz,  -- last time the chat was flagged for the team
    ADD COLUMN done_at         timestamptz,  -- problems older than this are settled
    ADD COLUMN done_by         text,
    ADD COLUMN is_test         boolean NOT NULL DEFAULT false,  -- made with the console's test chat
    ADD COLUMN created_role    text,
    ADD COLUMN created_session text,
    ADD COLUMN test_key        text UNIQUE;  -- one form submission makes one chat

-- A person's reply is its own kind of message, with their name.
ALTER TABLE messages DROP CONSTRAINT messages_sender_check;
ALTER TABLE messages ADD CONSTRAINT messages_sender_check
    CHECK (sender IN ('customer', 'agent', 'human'));
ALTER TABLE messages ADD COLUMN author text;

-- Stamp the time whenever a chat is handed to the team or labelled, wherever in the code it happens.
CREATE FUNCTION stamp_attention() RETURNS trigger AS $$
BEGIN
    IF (NEW.state = 'needs_ops' AND OLD.state IS DISTINCT FROM 'needs_ops')
       OR (NEW.ops_label IS NOT NULL AND OLD.ops_label IS DISTINCT FROM NEW.ops_label) THEN
        NEW.attention_at := now();
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER conversations_attention BEFORE UPDATE ON conversations
    FOR EACH ROW EXECUTE FUNCTION stamp_attention();
