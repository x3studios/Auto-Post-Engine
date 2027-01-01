CREATE TABLE IF NOT EXISTS posted_videos(url TEXT PRIMARY KEY,title TEXT,date TEXT,account TEXT,status TEXT,file_path TEXT,platform TEXT DEFAULT '',fingerprint TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS post_attempts(source TEXT,target TEXT,slot TEXT,part INTEGER,state TEXT,stamp TEXT,PRIMARY KEY(source,target,slot,part));
CREATE INDEX IF NOT EXISTS recent_posts ON posted_videos(date DESC);
CREATE INDEX IF NOT EXISTS posting_dates ON posted_videos(status,date);
