"""SQLite calculation history."""
import json
import sqlite3
from contextlib import closing

SCHEMA = """CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation TEXT NOT NULL,
    operands TEXT NOT NULL,
    result REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"""


class HistoryError(RuntimeError):
    """The history database is unavailable or failed."""


def _connect(db_path):
    try:
        conn = sqlite3.connect(db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute(SCHEMA)
        return conn
    except sqlite3.Error as exc:
        raise HistoryError(f"History database unavailable: {exc}") from exc


def add_record(db_path, operation, operands, result):
    try:
        with closing(_connect(db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO history (operation, operands, result) VALUES (?, ?, ?)",
                (operation, json.dumps(operands), result),
            )
    except sqlite3.Error as exc:
        raise HistoryError(f"Could not write history: {exc}") from exc


def list_records(db_path, limit=50):
    try:
        with closing(_connect(db_path)) as conn:
            rows = conn.execute(
                "SELECT id, operation, operands, result, created_at FROM history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    except sqlite3.Error as exc:
        raise HistoryError(f"Could not read history: {exc}") from exc
    return [{**dict(r), "operands": json.loads(r["operands"])} for r in rows]


def clear_records(db_path):
    try:
        with closing(_connect(db_path)) as conn, conn:
            conn.execute("DELETE FROM history")
    except sqlite3.Error as exc:
        raise HistoryError(f"Could not clear history: {exc}") from exc
