"""Build a personalised daily practice plan."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import analytics, db, recommender
from .config import config
from .leetcode_client import LeetCodeClient, LeetCodeError

PROBLEM_URL = "https://leetcode.com/problems/{}/"
REVIEW_INTERVALS = (7, 30)  # spaced-repetition review: problems solved N days ago


def review_candidates(conn, username: str, today=None) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    out = []
    for gap in REVIEW_INTERVALS:
        day = (today - timedelta(days=gap)).isoformat()
        row = conn.execute(
            """SELECT s.title_slug, s.title, p.difficulty FROM submissions s
               LEFT JOIN problems p ON p.title_slug = s.title_slug
               WHERE s.username = ? AND s.day = ? ORDER BY s.ts LIMIT 1""",
            (username, day),
        ).fetchone()
        if row:
            out.append({"titleSlug": row["title_slug"], "title": row["title"],
                        "difficulty": row["difficulty"] or "?", "reason": f"Review (solved {gap}d ago)"})
    return out


def build_plan(conn, client: LeetCodeClient, username: str) -> dict:
    user = db.get_user(conn, username)
    goal = (user["daily_goal"] if user and user["daily_goal"] else None) or config.daily_goal
    today = datetime.now(timezone.utc).date()

    items: list[dict] = []
    try:
        daily = client.daily_challenge()
    except LeetCodeError:
        daily = None
    if daily:
        q = daily["question"]
        if q["titleSlug"] not in db.solved_slugs(conn, username):
            items.append({"titleSlug": q["titleSlug"], "title": q["title"],
                          "difficulty": q["difficulty"], "reason": "Daily challenge"})

    remaining = max(goal - len(items), 0)
    items += recommender.recommend(conn, client, username, count=remaining,
                                   seed=f"{username}:{today}", exclude={i["titleSlug"] for i in items})
    reviews = review_candidates(conn, username, today)

    streak = analytics.compute_streaks(db.active_days(conn, username), today)
    return {"username": username, "date": today.isoformat(), "goal": goal,
            "streak": streak, "problems": items, "reviews": reviews}


def format_plan(plan: dict) -> str:
    s = plan["streak"]
    lines = [f"📅 Plan for {plan['username']} — {plan['date']}",
             f"🔥 Streak: {s.current} days (best {s.longest})", ""]
    for i, p in enumerate(plan["problems"], 1):
        lines.append(f"{i}. [{p['difficulty']}] {p['title']} — {p['reason']}")
        lines.append(f"   {PROBLEM_URL.format(p['titleSlug'])}")
    if plan["reviews"]:
        lines += ["", "🔁 Quick reviews:"]
        for r in plan["reviews"]:
            lines.append(f"• {r['title']} — {r['reason']}  {PROBLEM_URL.format(r['titleSlug'])}")
    return "\n".join(lines)
