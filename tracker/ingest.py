"""Pull a user's activity from LeetCode and store it in SQLite."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from . import db
from .leetcode_client import LeetCodeClient

log = logging.getLogger(__name__)


def utc_day(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def sync_user(conn, client: LeetCodeClient, username: str, full_history: bool = False) -> dict:
    """Sync recent accepted submissions, calendar, profile counts and tag stats.

    Returns a summary dict: {"new_submissions": int, "calendar_days": int}.
    """
    summary = {"new_submissions": 0, "calendar_days": 0}

    # 1. Recent accepted submissions (the API returns at most the latest 20).
    for sub in client.recent_accepted(username):
        ts = int(sub["timestamp"])
        slug = sub["titleSlug"]
        if db.insert_submission(conn, str(sub["id"]), username, slug, sub["title"], ts, utc_day(ts)):
            summary["new_submissions"] += 1
        _ensure_problem(conn, client, slug)

    # 2. Submission calendar — gives day-level history going back years.
    years: list[int | None] = [None]
    if full_history:
        this_year = datetime.now(timezone.utc).year
        years = list(range(this_year - 4, this_year + 1))
    for year in years:
        for ts, count in client.submission_calendar(username, year).items():
            db.upsert_daily_activity(conn, username, utc_day(ts), count)
            summary["calendar_days"] += 1

    # 3. Solved counts by difficulty (one snapshot per day → progress over time).
    profile = client.profile(username)
    counts = {row["difficulty"]: row["count"] for row in profile["submitStatsGlobal"]["acSubmissionNum"]}
    db.upsert_snapshot(conn, username, today_utc(),
                       counts.get("Easy", 0), counts.get("Medium", 0), counts.get("Hard", 0))

    # 4. Per-topic solved counts (drives weak-topic recommendations).
    for level, tags in (profile.get("tagProblemCounts") or {}).items():
        for tag in tags or []:
            db.upsert_tag_stat(conn, username, tag["tagSlug"], tag["tagName"], level, tag["problemsSolved"])

    conn.commit()
    log.info("synced %s: %s", username, summary)
    return summary


def _ensure_problem(conn, client: LeetCodeClient, slug: str) -> None:
    if conn.execute("SELECT 1 FROM problems WHERE title_slug = ?", (slug,)).fetchone():
        return
    q = client.question(slug)
    if q:
        db.upsert_problem(conn, slug, q.get("questionFrontendId"), q.get("title"),
                          q.get("difficulty"), [t["slug"] for t in q.get("topicTags") or []])
