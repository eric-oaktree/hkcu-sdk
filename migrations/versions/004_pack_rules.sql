-- What the admin site needs to know of the running pack: its wording, which systems
-- are on, and the numbers behind combat strength. The bot refreshes it on startup.
CREATE TABLE IF NOT EXISTS pack_rules (
    id     BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (id),
    rules  JSONB NOT NULL
);
