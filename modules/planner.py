"""Local-time calendar with durable reservations. One calendar entry = one whole video."""
import datetime as dt
import json
import random
import sqlite3
from pathlib import Path
from modules.channels import video_key


class Planner:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs(
                    id INTEGER PRIMARY KEY, source TEXT, identity TEXT, target TEXT,
                    due TEXT, options TEXT, state TEXT, started TEXT);
                CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, stamp TEXT, status TEXT, detail TEXT);
                UPDATE jobs SET state='Review' WHERE state='Running';
            """)

    def set(self, key, value):
        with self.db:
            self.db.execute("REPLACE INTO prefs VALUES(?,?)", (key, json.dumps(value)))

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM prefs WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def event(self, status, detail):
        with self.db:
            self.db.execute("INSERT INTO events(stamp,status,detail) VALUES(?,?,?)",
                            (dt.datetime.now().isoformat(' ', 'seconds'), status, detail))

    def add(self, source, target, when, options, jitter=0):
        source = source.strip()
        if target not in ('youtube', 'tiktok') or not 0 <= jitter <= 1440:
            raise ValueError('Invalid destination or delay.')
        if not (source.startswith(('https://','http://')) or Path(source).is_file()):
            raise ValueError('Enter a video link or an existing file.')
        if when <= dt.datetime.now():
            raise ValueError('Choose a future time.')
        due = when + dt.timedelta(minutes=random.randint(0,jitter))
        identity = video_key(source)
        opts = dict(options, platform=target, keep_full=True, autodel=False)
        with self.db:
            if self.db.execute("""SELECT 1 FROM jobs WHERE identity=? AND target=?
                                  AND state!='Cancelled'""",(identity,target)).fetchone():
                raise ValueError('Already scheduled for this destination. Check the calendar.')
            return self.db.execute("INSERT INTO jobs VALUES(NULL,?,?,?,?,?,'Pending',NULL)",
                (source,identity,target,due.isoformat(' ','seconds'),json.dumps(opts))).lastrowid

    def change(self, job, day=None):
        with self.db:
            row = self.db.execute("SELECT due,state FROM jobs WHERE id=?", (job,)).fetchone()
            if not row or row[1] not in ('Pending','Review'):
                raise ValueError('This entry is no longer editable.')
            if day is None:
                self.db.execute("UPDATE jobs SET state='Cancelled' WHERE id=?", (job,))
            else:
                if row[1]!='Pending':
                    raise ValueError('Check the destination before cancelling and re-adding.')
                when = dt.datetime.combine(day,dt.datetime.fromisoformat(row[0]).time())
                if when <= dt.datetime.now():
                    raise ValueError('Choose a future date.')
                self.db.execute("UPDATE jobs SET due=? WHERE id=?", (when.isoformat(' ','seconds'),job))

    def entries(self):
        return [dict(id=i,source=s,target=t,due=d,state=state,profile=json.loads(o)['profile'])
                for i,s,t,d,state,o in self.db.execute(
                    "SELECT id,source,target,due,state,options FROM jobs WHERE state!='Cancelled' ORDER BY due")]

    def reserve(self, now, missed="catch up"):

        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if missed in ("skip","reschedule"):
                cutoff=(now-dt.timedelta(minutes=15)).isoformat(" ","seconds")
                for job,due in self.db.execute("SELECT id,due FROM jobs WHERE state='Pending' AND due<?",(cutoff,)).fetchall():
                    if missed=="skip":
                        self.db.execute("UPDATE jobs SET state='Skipped' WHERE id=?",(job,))
                    else:
                        next_time=dt.datetime.combine(now.date(),dt.datetime.fromisoformat(due).time())
                        if next_time<=now: next_time+=dt.timedelta(days=1)
                        self.db.execute("UPDATE jobs SET due=? WHERE id=?",(next_time.isoformat(" ","seconds"),job))
            for job,source,target,opts in self.db.execute(
                    "SELECT id,source,target,options FROM jobs WHERE state='Pending' AND due<=? ORDER BY due,id",
                    (now.isoformat(' ','seconds'),)):
                used = self.db.execute("SELECT count(*) FROM jobs WHERE target=? AND started=?",
                                       (target,now.date().isoformat())).fetchone()[0]
                if used >= self.get(target,3):
                    continue
                self.db.execute("UPDATE jobs SET state='Running',started=? WHERE id=?",
                                (now.date().isoformat(),job))
                return source,dict(json.loads(opts),calendar_id=job,due=now.timestamp())

    def finish(self, job, success):
        with self.db:
            self.db.execute("UPDATE jobs SET state=? WHERE id=? AND state='Running'",
                            ('Posted' if success else 'Review',job))
