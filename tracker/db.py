"""SQLite storage for users, problems, submissions and daily activity."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username         TEXT PRIMARY KEY,
    telegram_chat_id TEXT,
    email            TEXT,
    daily_goal       INTEGER,
    created_at       TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS problems (
    title_slug  TEXT PRIMARY KEY,
    frontend_id TEXT,
    title       TEXT,
    difficulty  TEXT,
    tags        TEXT          -- comma separated tag slugs
);

CREATE TABLE IF NOT EXISTS submissions (
    id          TEXT PRIMARY KEY,
    username    TEXT NOT NULL REFERENCES users(username),
    title_slug  TEXT NOT NULL,
    title       TEXT,
    ts          INTEGER NOT NULL,   -- unix seconds
    day         TEXT NOT NULL       -- YYYY-MM-DD (UTC)
);
CREATE INDEX IF NOT EXISTS idx_sub_user_day ON submissions(username, day);

-- Daily submission counts from the LeetCode calendar (covers history before tracking began)
CREATE TABLE IF NOT EXISTS daily_activity (
    username    TEXT NOT NULL,
    day         TEXT NOT NULL,
    submissions INTEGER NOT NULL,
    PRIMARY KEY (username, day)
);

CREATE TABLE IF NOT EXISTS profile_snapshots (
    username   TEXT NOT NULL,
    day        TEXT NOT NULL,
    easy       INTEGER, medium INTEGER, hard INTEGER, total INTEGER,
    PRIMARY KEY (username, day)
);

CREATE TABLE IF NOT EXISTS tag_stats (
    username   TEXT NOT NULL,
    tag_slug   TEXT NOT NULL,
    tag_name   TEXT,
    level      TEXT,
    solved     INTEGER,
    PRIMARY KEY (username, tag_slug)
);

CREATE TABLE IF NOT EXISTS notifications (
    username TEXT NOT NULL,
    day      TEXT NOT NULL,
    kind     TEXT NOT NULL,
    sent_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (username, day, kind)
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or config.db_path
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn) -> None:
    """Bring databases created by older versions up to the current schema."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if "email" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        conn.commit()


@contextmanager
def session(path: str | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# --- users -------------------------------------------------------------------
def add_user(conn, username: str, chat_id: str | None = None, daily_goal: int | None = None,
             email: str | None = None) -> None:
    conn.execute(
        """INSERT INTO users(username, telegram_chat_id, daily_goal, email) VALUES (?, ?, ?, ?)
           ON CONFLICT(username) DO UPDATE SET
             telegram_chat_id = COALESCE(excluded.telegram_chat_id, users.telegram_chat_id),
             daily_goal       = COALESCE(excluded.daily_goal, users.daily_goal),
             email            = COALESCE(excluded.email, users.email)""",
        (username, chat_id, daily_goal, email),
    )


def remove_user(conn, username: str) -> None:
    for table in ("submissions", "daily_activity", "profile_snapshots", "tag_stats", "notifications"):
        conn.execute(f"DELETE FROM {table} WHERE username = ?", (username,))
    conn.execute("DELETE FROM users WHERE username = ?", (username,))


def list_users(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM users ORDER BY username").fetchall()


def get_user(conn, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


# --- writes ------------------------------------------------------------------
def upsert_problem(conn, slug: str, frontend_id: str | None, title: str | None,
                   difficulty: str | None, tags: list[str]) -> None:
    conn.execute(
        """INSERT INTO problems(title_slug, frontend_id, title, difficulty, tags) VALUES (?,?,?,?,?)
           ON CONFLICT(title_slug) DO UPDATE SET frontend_id=excluded.frontend_id,
             title=excluded.title, difficulty=excluded.difficulty, tags=excluded.tags""",
        (slug, frontend_id, title, difficulty, ",".join(tags)),
    )


def insert_submission(conn, sub_id: str, username: str, slug: str, title: str, ts: int, day: str) -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO submissions(id, username, title_slug, title, ts, day) VALUES (?,?,?,?,?,?)",
        (sub_id, username, slug, title, ts, day),
    )
    return cur.rowcount > 0


def upsert_daily_activity(conn, username: str, day: str, count: int) -> None:
    conn.execute(
        """INSERT INTO daily_activity(username, day, submissions) VALUES (?,?,?)
           ON CONFLICT(username, day) DO UPDATE SET submissions = excluded.submissions""",
        (username, day, count),
    )


def upsert_snapshot(conn, username: str, day: str, easy: int, medium: int, hard: int) -> None:
    conn.execute(
        """INSERT INTO profile_snapshots(username, day, easy, medium, hard, total) VALUES (?,?,?,?,?,?)
           ON CONFLICT(username, day) DO UPDATE SET easy=excluded.easy, medium=excluded.medium,
             hard=excluded.hard, total=excluded.total""",
        (username, day, easy, medium, hard, easy + medium + hard),
    )


def upsert_tag_stat(conn, username: str, slug: str, name: str, level: str, solved: int) -> None:
    conn.execute(
        """INSERT INTO tag_stats(username, tag_slug, tag_name, level, solved) VALUES (?,?,?,?,?)
           ON CONFLICT(username, tag_slug) DO UPDATE SET tag_name=excluded.tag_name,
             level=excluded.level, solved=excluded.solved""",
        (username, slug, name, level, solved),
    )


def mark_notified(conn, username: str, day: str, kind: str) -> bool:
    """Record a notification; returns False if one of this kind was already sent today."""
    cur = conn.execute("INSERT OR IGNORE INTO notifications(username, day, kind) VALUES (?,?,?)",
                       (username, day, kind))
    return cur.rowcount > 0


def unmark_notified(conn, username: str, day: str, kind: str) -> None:
    """Release a claim from mark_notified after a failed send, so a later run retries it."""
    conn.execute("DELETE FROM notifications WHERE username = ? AND day = ? AND kind = ?",
                 (username, day, kind))


# --- reads -------------------------------------------------------------------
def active_days(conn, username: str) -> dict[str, int]:
    """Day -> activity count, merging calendar counts with tracked accepted submissions."""
    rows = conn.execute(
        """SELECT day, MAX(n) AS n FROM (
             SELECT day, submissions AS n FROM daily_activity WHERE username = ?
             UNION ALL
             SELECT day, COUNT(*) AS n FROM submissions WHERE username = ? GROUP BY day
           ) GROUP BY day""",
        (username, username),
    ).fetchall()
    return {r["day"]: r["n"] for r in rows if r["n"] > 0}


def solved_slugs(conn, username: str) -> set[str]:
    rows = conn.execute("SELECT DISTINCT title_slug FROM submissions WHERE username = ?", (username,))
    return {r["title_slug"] for r in rows}


def submissions_with_problems(conn, username: str) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT s.*, p.difficulty, p.tags, p.frontend_id FROM submissions s
           LEFT JOIN problems p ON p.title_slug = s.title_slug
           WHERE s.username = ? ORDER BY s.ts""",
        (username,),
    ).fetchall()


def tag_stats(conn, username: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM tag_stats WHERE username = ? ORDER BY solved DESC",
                        (username,)).fetchall()


def snapshots(conn, username: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM profile_snapshots WHERE username = ? ORDER BY day",
                        (username,)).fetchall()
