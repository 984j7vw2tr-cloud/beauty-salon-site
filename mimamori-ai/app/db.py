import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS seniors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    dialect_note TEXT DEFAULT '',
    profile TEXT DEFAULT '',          -- 趣味・家族・持病など、会話のネタになる情報
    family_line_user_id TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    senior_id INTEGER NOT NULL REFERENCES seniors(id),
    call_sid TEXT UNIQUE,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    transcript TEXT NOT NULL DEFAULT '[]',   -- JSON: [{"role","text"}]
    summary TEXT DEFAULT '',
    alert_level TEXT DEFAULT 'none',         -- none / watch / urgent
    notified INTEGER NOT NULL DEFAULT 0
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)


def add_senior(name, phone, profile="", dialect_note="", family_line_user_id="") -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO seniors(name,phone,profile,dialect_note,family_line_user_id,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (name, phone, profile, dialect_note, family_line_user_id, now()),
        )
        return cur.lastrowid


def get_senior(senior_id):
    with conn() as c:
        return c.execute("SELECT * FROM seniors WHERE id=?", (senior_id,)).fetchone()


def list_seniors():
    with conn() as c:
        return c.execute("SELECT * FROM seniors").fetchall()


def create_call(senior_id, call_sid) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO calls(senior_id,call_sid,started_at) VALUES(?,?,?)",
            (senior_id, call_sid, now()),
        )
        return cur.lastrowid


def get_call_by_sid(call_sid):
    with conn() as c:
        return c.execute("SELECT * FROM calls WHERE call_sid=?", (call_sid,)).fetchone()


def get_transcript(call_id) -> list[dict]:
    with conn() as c:
        row = c.execute("SELECT transcript FROM calls WHERE id=?", (call_id,)).fetchone()
    return json.loads(row["transcript"]) if row else []


def append_turn(call_id, role, text) -> None:
    turns = get_transcript(call_id)
    turns.append({"role": role, "text": text})
    with conn() as c:
        c.execute(
            "UPDATE calls SET transcript=? WHERE id=?",
            (json.dumps(turns, ensure_ascii=False), call_id),
        )


def finish_call(call_id, summary, alert_level) -> None:
    with conn() as c:
        c.execute(
            "UPDATE calls SET ended_at=?, summary=?, alert_level=? WHERE id=?",
            (now(), summary, alert_level, call_id),
        )


def mark_notified(call_id) -> None:
    with conn() as c:
        c.execute("UPDATE calls SET notified=1 WHERE id=?", (call_id,))


def get_call(call_id):
    with conn() as c:
        return c.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
