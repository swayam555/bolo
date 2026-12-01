"""SQLite storage for history, dictionary words/replacements and snippets.

Mirrors the shape of Wispr Flow's local tables (History; Dictionary with a
`toReplace` column and an `isSnippet` flag), designed independently.
"""
import sqlite3
import threading
import time

from .config import DB_FILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    duration REAL NOT NULL DEFAULT 0,
    raw_text TEXT NOT NULL DEFAULT '',
    final_text TEXT NOT NULL DEFAULT '',
    words INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL            -- inserted | copied | cancelled | no_text | failed
);
CREATE INDEX IF NOT EXISTS history_ts ON history(ts);
CREATE TABLE IF NOT EXISTS dictionary (
    id INTEGER PRIMARY KEY,
    phrase TEXT NOT NULL,            -- word to recognise, or text to replace / snippet trigger
    replacement TEXT,                -- NULL = vocabulary word only
    is_snippet INTEGER NOT NULL DEFAULT 0,
    uses INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    UNIQUE(phrase COLLATE NOCASE, is_snippet)
);
CREATE TABLE IF NOT EXISTS learned (   -- word fixes seen in the editor; two sightings make a correction
    wrong TEXT NOT NULL COLLATE NOCASE,
    right TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (wrong, right)
);
"""


class Store:
    def __init__(self, path=None):
        path = path or DB_FILE
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def _exec(self, sql, args=()):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def _all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # history
    def add_history(self, raw, final, duration, status):
        words = len(final.split()) if final else 0
        cur = self._exec(
            "INSERT INTO history(ts, duration, raw_text, final_text, words, status) VALUES (?,?,?,?,?,?)",
            (time.time(), duration, raw, final, words, status))
        return cur.lastrowid

    def history(self, limit=200, query=""):
        if query:
            return self._all("SELECT * FROM history WHERE final_text LIKE ? ORDER BY ts DESC LIMIT ?",
                             (f"%{query}%", limit))
        return self._all("SELECT * FROM history ORDER BY ts DESC LIMIT ?", (limit,))

    def delete_history(self, hid=None):
        if hid is None:
            self._exec("DELETE FROM history")
        else:
            self._exec("DELETE FROM history WHERE id=?", (hid,))

    def stats(self):
        r = self._all("""SELECT COUNT(*) n, COALESCE(SUM(words),0) words, COALESCE(SUM(duration),0) secs
                         FROM history WHERE status IN ('inserted','copied')""")[0]
        r["wpm"] = round(r["words"] / (r["secs"] / 60)) if r["secs"] > 5 else 0
        return r

    # dictionary + snippets
    def entries(self, snippets=False):
        return self._all("SELECT * FROM dictionary WHERE is_snippet=? ORDER BY phrase COLLATE NOCASE",
                         (1 if snippets else 0,))

    def add_entry(self, phrase, replacement=None, snippet=False):
        phrase = phrase.strip()
        replacement = replacement.strip() if replacement and replacement.strip() else None
        if not phrase or (snippet and not replacement):
            raise ValueError("phrase (and, for snippets, the text) is required")
        self._exec("""INSERT INTO dictionary(phrase, replacement, is_snippet, created) VALUES (?,?,?,?)
                      ON CONFLICT(phrase COLLATE NOCASE, is_snippet) DO UPDATE SET replacement=excluded.replacement""",
                   (phrase, replacement, 1 if snippet else 0, time.time()))

    def note_correction(self, wrong, right):
        """Counts one more time that `wrong` was fixed to `right`; returns the count."""
        self._exec("""INSERT INTO learned(wrong, right) VALUES (?,?)
                      ON CONFLICT(wrong, right) DO UPDATE SET count = count + 1""", (wrong, right))
        return self._all("SELECT count FROM learned WHERE wrong=? AND right=?", (wrong, right))[0]["count"]

    def has_entry(self, phrase, snippet=False):
        return bool(self._all("SELECT 1 FROM dictionary WHERE phrase=? AND is_snippet=?",
                              (phrase, 1 if snippet else 0)))

    def delete_entry(self, eid):
        self._exec("DELETE FROM dictionary WHERE id=?", (eid,))

    def mark_used(self, ids):
        for i in ids:
            self._exec("UPDATE dictionary SET uses = uses + 1 WHERE id=?", (i,))
