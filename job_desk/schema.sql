-- The whole database. One file on your own computer, nothing shared.
PRAGMA journal_mode = WAL;

-- Settings, facts from the CV, and the search rules, each stored as JSON.
CREATE TABLE IF NOT EXISTS store (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- The setup interview: every question asked and the answer given.
CREATE TABLE IF NOT EXISTS answers (
  id       TEXT PRIMARY KEY,
  position INTEGER NOT NULL,
  question TEXT NOT NULL,
  help     TEXT NOT NULL DEFAULT '',
  options  TEXT NOT NULL DEFAULT '[]',
  required INTEGER NOT NULL DEFAULT 0,
  answer   TEXT
);

-- Every opening and application.
-- stage: new, skipped, ready, held, site, sending, unclear, applied, test, interview, offer, rejected, closed
-- outcome: how it ended when the stage doesn't say: mine (they withdrew), silent, missed, hired
-- trail: steps from before Job Desk, as [{"k": kind, "d": date, "t": title, "n": note}]
-- asks: skills the advert asks for, in its own words, for the CV check
-- form: what the AI filled in on the employer's website, and how that went
CREATE TABLE IF NOT EXISTS jobs (
  id          TEXT PRIMARY KEY,
  role        TEXT NOT NULL,
  company     TEXT NOT NULL,
  place       TEXT NOT NULL DEFAULT '',
  kind        TEXT NOT NULL DEFAULT '',
  url         TEXT NOT NULL DEFAULT '',
  source      TEXT NOT NULL,
  posted      TEXT NOT NULL DEFAULT '',
  added       TEXT NOT NULL,
  ad          TEXT NOT NULL DEFAULT '',
  email       TEXT NOT NULL DEFAULT '',
  site_only   INTEGER NOT NULL DEFAULT 0,
  deadline    TEXT NOT NULL DEFAULT '',
  score       INTEGER,
  why         TEXT NOT NULL DEFAULT '',
  watch       TEXT NOT NULL DEFAULT '',
  missing     TEXT NOT NULL DEFAULT '[]',
  demands     TEXT NOT NULL DEFAULT '[]',
  scam        TEXT NOT NULL DEFAULT '',
  stage       TEXT NOT NULL DEFAULT 'new',
  peak        TEXT NOT NULL DEFAULT '',
  note        TEXT NOT NULL DEFAULT '',
  subject     TEXT NOT NULL DEFAULT '',
  message     TEXT NOT NULL DEFAULT '',
  cv          TEXT NOT NULL DEFAULT '{}',
  cv_file     TEXT NOT NULL DEFAULT '',
  applied_at  TEXT NOT NULL DEFAULT '',
  message_id  TEXT NOT NULL DEFAULT '',
  followups   INTEGER NOT NULL DEFAULT 0,
  followup_on TEXT NOT NULL DEFAULT '',
  brief       TEXT NOT NULL DEFAULT '',
  outcome     TEXT NOT NULL DEFAULT '',
  trail       TEXT NOT NULL DEFAULT '[]',
  form        TEXT NOT NULL DEFAULT '{}',
  asks        TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS jobs_stage ON jobs(stage);

-- What happened, newest last. The Updates page reads this.
CREATE TABLE IF NOT EXISTS updates (
  id     INTEGER PRIMARY KEY AUTOINCREMENT,
  at     TEXT NOT NULL,
  kind   TEXT NOT NULL,
  job_id TEXT,
  text   TEXT NOT NULL
);

-- The chat. undo holds what is needed to put a message's changes back.
CREATE TABLE IF NOT EXISTS chat (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  at      TEXT NOT NULL,
  who     TEXT NOT NULL,
  text    TEXT NOT NULL,
  changes TEXT NOT NULL DEFAULT '[]',
  undo    TEXT NOT NULL DEFAULT ''
);

-- Emails already read, so none is handled twice.
CREATE TABLE IF NOT EXISTS seen_mail (message_id TEXT PRIMARY KEY);
