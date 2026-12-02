"""Durable model-request journal. Never retry a request with unknown outcome."""
import fcntl
import json
import os
import sqlite3
import time
from contextlib import contextmanager

from harness.guards import digest, stable_json


class Journal:
    def __init__(self, directory, manifest):
        self.path = directory
        self.db = sqlite3.connect(directory / "journal.sqlite")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS metadata(value TEXT NOT NULL)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls (
            trial TEXT NOT NULL, step INTEGER NOT NULL, fingerprint TEXT NOT NULL,
            response TEXT, elapsed_ms REAL, row TEXT, PRIMARY KEY(trial, step))""")
        value = stable_json(manifest)
        existing = self.db.execute("SELECT value FROM metadata").fetchall()
        if not existing:
            self.db.execute("INSERT INTO metadata VALUES (?)", (value,))
            self.db.commit()
        elif existing != [(value,)]:
            self.close()
            raise RuntimeError("resume manifest changed")
        if self.db.execute("SELECT 1 FROM calls WHERE response IS NULL LIMIT 1").fetchone():
            self.close()
            raise RuntimeError("unknown model request outcome; refusing to retry")
        self.export()

    def export(self):
        tmp = self.path / "steps.jsonl.tmp"
        with tmp.open("w") as f:
            for row, in self.db.execute("SELECT row FROM calls WHERE row IS NOT NULL ORDER BY rowid"):
                f.write(row + "\n")
        tmp.replace(self.path / "steps.jsonl")

    def completed(self, key):
        r = self.db.execute(
            "SELECT row FROM calls WHERE trial=? AND row IS NOT NULL ORDER BY step DESC LIMIT 1",
            (stable_json(key),)).fetchone()
        if not r:
            return None
        row = json.loads(r[0])
        return bool(row["verifier_passed"]) if row["trial_complete"] else None

    def saved_row(self, key, step):
        item = self.db.execute("SELECT row FROM calls WHERE trial=? AND step=?",
                               (stable_json(key), step)).fetchone()
        return json.loads(item[0]) if item and item[0] else None

    def request(self, key, step, messages, call):
        key = stable_json(key)
        fp = digest(messages)
        old = self.db.execute("SELECT fingerprint,response FROM calls WHERE trial=? AND step=?",
                              (key, step)).fetchone()
        if old:
            if old[0] != fp or old[1] is None:
                raise RuntimeError("changed or unresolved model request")
            return json.loads(old[1])
        self.db.execute("INSERT INTO calls(trial,step,fingerprint) VALUES (?,?,?)", (key, step, fp))
        self.db.commit()
        t = time.perf_counter()
        result = call()
        self.db.execute("UPDATE calls SET response=?,elapsed_ms=? WHERE trial=? AND step=?",
                        (stable_json(result), (time.perf_counter()-t)*1000, key, step))
        self.db.commit()
        return result

    def save(self, key, row):
        data = stable_json(row)
        cur = self.db.execute("UPDATE calls SET row=? WHERE trial=? AND step=? AND response IS NOT NULL AND row IS NULL",
                              (data, stable_json(key), row["step"]))
        if cur.rowcount != 1:
            self.db.rollback()
            raise RuntimeError("no resolved request for step")
        self.db.commit()
        with (self.path / "steps.jsonl").open("a") as f:
            f.write(data + "\n")

    def close(self):
        self.db.close()


@contextmanager
def exclusive(directory):
    with (directory / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
