import sqlite3
import os
import datetime


class HistoryManager:
    def __init__(self, db_path="history.db"):
        self.db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', db_path))
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _init_db(self):
        """Initialize the database table if it doesn't exist."""
        with self._connect() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS posted_videos
                            (url TEXT PRIMARY KEY,
                             title TEXT,
                             date TEXT,
                             account TEXT,
                             status TEXT,
                             file_path TEXT)''')

    def add_entry(self, url, title, account, status="Posted", file_path=""):
        """Add or update a video entry."""
        try:
            date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with self._connect() as conn:
                conn.execute('''INSERT OR REPLACE INTO posted_videos
                                (url, title, date, account, status, file_path)
                                VALUES (?, ?, ?, ?, ?, ?)''',
                             (url, title or "", date_str, account or "", status, file_path or ""))
            return True
        except Exception as e:
            print(f"DB Error: {e}")
            return False

    def check_exists(self, url):
        """Check if a URL has already been posted."""
        try:
            with self._connect() as conn:
                cur = conn.execute("SELECT 1 FROM posted_videos WHERE url=?", (url,))
                return cur.fetchone() is not None
        except Exception as e:
            print(f"DB Error: {e}")
            return False

    def get_all_history(self):
        """Retrieve all history for export."""
        try:
            with self._connect() as conn:
                cur = conn.execute("SELECT * FROM posted_videos ORDER BY date DESC")
                return cur.fetchall()
        except Exception as e:
            print(f"DB Error: {e}")
            return []

    def export_to_txt(self, output_path="history_export.txt"):
        """Export history to a readable TXT file."""
        rows = self.get_all_history()
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(f"{'Date':<22} | {'Account':<15} | {'Status':<10} | {'Title':<40} | {'URL'}\n")
                f.write("-" * 120 + "\n")
                for r in rows:
                    # r: url, title, date, account, status, file_path
                    title = (r[1] or "")[:38]
                    f.write(f"{(r[2] or ''):<22} | {(r[3] or ''):<15} | {(r[4] or ''):<10} | {title:<40} | {r[0]}\n")
            return True
        except Exception as e:
            print(f"Export Error: {e}")
            return False
