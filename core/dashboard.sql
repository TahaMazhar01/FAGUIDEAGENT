CREATE TABLE IF NOT EXISTS members (
    username text PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('lead', 'trainee')),
    password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS lead_setup (
    token_hash text PRIMARY KEY,
    expires timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS login_limits (
    bucket text PRIMARY KEY,
    attempts integer NOT NULL,
    expires timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash text PRIMARY KEY,
    username text NOT NULL REFERENCES members ON DELETE CASCADE,
    expires timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    id uuid PRIMARY KEY,
    owner text NOT NULL REFERENCES members ON DELETE CASCADE,
    title text NOT NULL,
    revision integer NOT NULL DEFAULT 0,
    updated timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chats_by_owner ON chats (owner, updated DESC);
CREATE TABLE IF NOT EXISTS turns (
    chat_id uuid NOT NULL REFERENCES chats ON DELETE CASCADE,
    seq integer NOT NULL,
    request_id uuid NOT NULL,
    author text NOT NULL REFERENCES members,
    question text NOT NULL,
    answer text,
    PRIMARY KEY (chat_id, seq),
    UNIQUE (chat_id, request_id)
);
