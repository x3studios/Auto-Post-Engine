CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, source TEXT, identity TEXT, target TEXT,due TEXT, options TEXT, state TEXT, started TEXT);
CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, stamp TEXT, status TEXT, detail TEXT);
UPDATE jobs SET state='Review' WHERE state='Running';
CREATE INDEX IF NOT EXISTS due_jobs ON jobs(state,due);
