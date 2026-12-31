from contextlib import closing
import datetime
import os
import sqlite3

from modules.paths import data_dir


class HistoryManager:
    def __init__(self, db_path=None):
        if db_path is None:
            db_path = os.path.join(data_dir(), "history.db")
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _init_db(self):
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS posted_videos
                   (url TEXT PRIMARY KEY,
                    title TEXT,
                    date TEXT,
                    account TEXT,
                    status TEXT,
                    file_path TEXT,
                    platform TEXT DEFAULT '')"""
            )
            conn.execute("""CREATE TABLE IF NOT EXISTS post_attempts(
                source TEXT,target TEXT,slot TEXT,part INTEGER,state TEXT,stamp TEXT,
                PRIMARY KEY(source,target,slot,part))""")
            cols = [row[1] for row in conn.execute("PRAGMA table_info(posted_videos)")]
            if "platform" not in cols:
                conn.execute("ALTER TABLE posted_videos ADD COLUMN platform TEXT DEFAULT ''")

            if "fingerprint" not in cols:
                conn.execute("ALTER TABLE posted_videos ADD COLUMN fingerprint TEXT DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS recent_posts ON posted_videos(date DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS posting_dates ON posted_videos(status,date)")
            conn.execute("CREATE INDEX IF NOT EXISTS media_hash ON posted_videos(fingerprint)")

    def claim(self, source, target, slot, part):
        """Persist before invoking the uploader. A crash must leave a reviewable hold."""
        with closing(self._connect()) as conn, conn:
            cursor=conn.execute("INSERT OR IGNORE INTO post_attempts VALUES (?,?,?,?,?,datetime('now'))",
                                (source,target,slot,part,"Review"))
            if cursor.rowcount: return "New"
            return conn.execute("SELECT state FROM post_attempts WHERE source=? AND target=? AND slot=? AND part=?",
                                (source,target,slot,part)).fetchone()[0]

    def settle(self, source, target, slot, part, posted):
        with closing(self._connect()) as conn, conn:
            statement="UPDATE post_attempts SET state='Posted'" if posted else "DELETE FROM post_attempts"
            conn.execute(statement+" WHERE source=? AND target=? AND slot=? AND part=? AND state='Review'",
                         (source,target,slot,part))

    def holds(self):
        with closing(self._connect()) as conn:
            return conn.execute("SELECT source,target,slot,part FROM post_attempts WHERE state='Review' ORDER BY stamp").fetchall()

    def posted_to(self,url,platform):
        with closing(self._connect()) as conn:
            return bool(conn.execute("""SELECT 1 FROM posted_videos WHERE url=? AND status='Posted'
                AND (platform='' OR lower(platform) LIKE ?)""",(url,'%'+platform+'%')).fetchone())

    def has_content(self, fingerprint, platform=None):
        with closing(self._connect()) as conn:
            if platform:
                return bool(conn.execute("""SELECT 1 FROM posted_videos WHERE fingerprint=? AND status='Posted'
                    AND (platform='' OR lower(platform) LIKE ?)""",(fingerprint,'%'+platform+'%')).fetchone())
            return bool(conn.execute("SELECT 1 FROM posted_videos WHERE fingerprint=?", (fingerprint,)).fetchone())

    def add_entry(self, url, title, account, status="Posted", file_path="", platform="", fingerprint=""):
        try:
            date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with closing(self._connect()) as conn, conn:
                conn.execute(
                    """INSERT OR REPLACE INTO posted_videos
                       (url, title, date, account, status, file_path, platform, fingerprint)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (url, title or "", date_str, account or "", status, file_path or "", platform or "", fingerprint),
                )
            return True
        except Exception as e:
            print(f"DB Error: {e}")
            return False

    def check_exists(self, url):
        try:
            with closing(self._connect()) as conn, conn:
                cur = conn.execute("SELECT 1 FROM posted_videos WHERE url=?", (url,))
                return cur.fetchone() is not None
        except Exception as e:
            print(f"DB Error: {e}")
            return False

    def scheduled_history(self):
        """Propagate read failures so scheduling cannot mistake them for empty history."""
        with closing(self._connect()) as conn:
            return [row[0] for row in conn.execute("SELECT url FROM posted_videos")]

    def overview(self, first_day):
        """Bound UI data without truncating total counts or history exports."""
        with closing(self._connect()) as db:
            recent = db.execute("SELECT url,title,date,account,status,file_path,platform "
                                "FROM posted_videos ORDER BY date DESC LIMIT 200").fetchall()
            count = db.execute("SELECT COUNT(*) FROM posted_videos WHERE status='Posted'").fetchone()[0]
            days = dict(db.execute("SELECT substr(date,1,10),COUNT(*) FROM posted_videos "
                                   "WHERE status='Posted' AND date>=? GROUP BY 1", (first_day,)))
            return recent, count, days

    def get_all_history(self):
        try:
            with closing(self._connect()) as conn, conn:
                cur = conn.execute(
                    "SELECT url, title, date, account, status, file_path, platform "
                    "FROM posted_videos ORDER BY date DESC"
                )
                return cur.fetchall()
        except Exception as e:
            print(f"DB Error: {e}")
            return []

    def clear_history(self):
        try:
            with closing(self._connect()) as conn, conn:
                conn.execute("DELETE FROM posted_videos")
            return True
        except Exception:
            return False

    def export_to_txt(self, output_path):
        rows = self.get_all_history()
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(f"{'Date':<20} | {'Platform':<8} | {'Status':<10} | {'Title':<40} | {'URL'}\n")
                f.write("-" * 120 + "\n")
                for r in rows:
                    url, title, date, _account, status, _path, platform = r
                    f.write(
                        f"{(date or ''):<20} | {(platform or ''):<8} | {(status or ''):<10} | "
                        f"{(title or ''):<40} | {url}\n"
                    )
            return True
        except Exception as e:
            print(f"Export Error: {e}")
            return False
