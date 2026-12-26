"""SQLite persistence. Each operation owns its connection and transaction."""

import sqlite3
from contextlib import closing, contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS counter (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    value INTEGER NOT NULL CHECK (typeof(value) = 'integer')
);
INSERT OR IGNORE INTO counter VALUES (1, 0);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    status TEXT NOT NULL CHECK (status IN ('open', 'investigating', 'resolved')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    status TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS event_history ON events(incident_id, id);
CREATE INDEX IF NOT EXISTS incident_status ON incidents(status, id);
"""


class InvalidTransition(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = path
        with self.connection() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=3)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db

    def counter(self, increment=None):
        with self.connection() as db:
            if increment is not None:
                db.execute(
                    "UPDATE counter SET value = value + ? WHERE id = 1", (increment,)
                )
            return db.execute("SELECT value FROM counter WHERE id = 1").fetchone()[0]

    def create(self, title, severity):
        with self.connection() as db:
            row = db.execute(
                "INSERT INTO incidents(title, severity, status) VALUES (?, ?, 'open') RETURNING *",
                (title, severity),
            ).fetchone()
            self._record(db, row)
            return dict(row)

    @staticmethod
    def _record(db, row):
        db.execute(
            "INSERT INTO events(incident_id,status) VALUES (?,?)",
            (row["id"], row["status"]),
        )

    def list_incidents(self, status, limit, offset):
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM incidents WHERE (? IS NULL OR status = ?) "
                "ORDER BY id DESC LIMIT ? OFFSET ?",
                (status, status, limit, offset),
            )
            return [dict(row) for row in rows]

    def detail(self, incident_id):
        with self.connection() as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if row is None:
                return None
            events = db.execute(
                "SELECT status, recorded_at FROM events WHERE incident_id = ? ORDER BY id",
                (incident_id,),
            )
            return dict(row, history=[dict(event) for event in events])

    def transition(self, incident_id, status):
        with self.connection() as db:
            # Acquire the writer lock before checking the current state.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if row is None:
                return None
            if row["status"] == status:
                return dict(row)
            allowed = {
                "open": {"investigating", "resolved"},
                "investigating": {"resolved"},
            }
            if status not in allowed.get(row["status"], set()):
                raise InvalidTransition
            updated = db.execute(
                "UPDATE incidents SET status = ? WHERE id = ? RETURNING *",
                (status, incident_id),
            ).fetchone()
            self._record(db, updated)
            return dict(updated)
