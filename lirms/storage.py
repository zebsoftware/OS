"""Local SQLite telemetry store. No network operations."""
import csv
import os
import sqlite3
from pathlib import Path
from lirms.monitor import Snapshot

FIELDS = tuple(Snapshot.__dataclass_fields__)

class Store:
    def __init__(self, path=None):
        default = Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local/share"))/"lirms"/"telemetry.sqlite3"
        self.path = Path(path) if path is not None else default
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        cols = ", ".join(f"{f} REAL" for f in FIELDS if f != "ts")
        self.db.execute(f"CREATE TABLE IF NOT EXISTS samples (ts REAL PRIMARY KEY, {cols})")
        self.db.commit()

    def add(self, snapshot):
        values = snapshot.values()
        self.db.execute(f"INSERT OR REPLACE INTO samples ({','.join(FIELDS)}) VALUES ({','.join('?' for _ in FIELDS)})",
                        tuple(values[f] for f in FIELDS))
        self.db.commit()

    def recent(self, limit=20000):
        rows = self.db.execute("SELECT * FROM samples ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def count(self):
        return self.db.execute("SELECT count(*) FROM samples").fetchone()[0]

    def export(self, path):
        with open(path, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(dict(r) for r in self.db.execute("SELECT * FROM samples ORDER BY ts"))

    def close(self):
        self.db.close()
