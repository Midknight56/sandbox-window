"""A small local database: what was seeded, saved snapshots and events."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = [
    "CREATE TABLE IF NOT EXISTS objects(kind TEXT, key TEXT, remote_id TEXT, fixture TEXT, created_utc TEXT, PRIMARY KEY(kind, key))",
    "CREATE TABLE IF NOT EXISTS snapshots(name TEXT PRIMARY KEY, created_utc TEXT, path TEXT)",
    "CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, utc TEXT, detail_type TEXT, catalog TEXT, identifier TEXT, raw TEXT)",
]


class Store:
    def __init__(self, data_dir: Path | str):
        self.path = Path(data_dir) / "sbw.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            for statement in _SCHEMA:
                db.execute(statement)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """A connection that commits and is closed at the end (a plain `with` leaves it open)."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def remember(self, kind: str, key: str, remote_id: str, fixture: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?)",
                       (kind, key, remote_id, fixture, datetime.now(timezone.utc).isoformat()))

    def lookup(self, kind: str, key: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM objects WHERE kind=? AND key=?", (kind, key)).fetchone()
        return dict(row) if row else None

    def all(self, kind: str) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM objects WHERE kind=? ORDER BY created_utc, rowid", (kind,))]

    def add_snapshot(self, name: str, path: Path | str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO snapshots VALUES (?,?,?)",
                       (name, datetime.now(timezone.utc).isoformat(), str(path)))

    def snapshots(self) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM snapshots ORDER BY created_utc, rowid")]

    def snapshot(self, name: str) -> dict | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM snapshots WHERE name=?", (name,)).fetchone()
        return dict(row) if row else None

    def add_event(self, event: dict) -> None:
        with self._db() as db:
            db.execute("INSERT INTO events(utc, detail_type, catalog, identifier, raw) VALUES (?,?,?,?,?)",
                       (event["utc"], event["detail_type"], event["catalog"], event["identifier"],
                        json.dumps(event.get("raw", {}), default=str)))

    def events(self, since: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM events", ()
        if since:
            sql, args = sql + " WHERE utc > ?", (since,)
        with self._db() as db:
            rows = [dict(r) for r in db.execute(sql + " ORDER BY utc, id", args)]
        for r in rows:
            r["raw"] = json.loads(r["raw"])
        return rows

    def last_event_utc(self) -> str | None:
        with self._db() as db:
            row = db.execute("SELECT MAX(utc) AS m FROM events").fetchone()
        return row["m"]
