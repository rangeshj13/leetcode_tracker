"""Recommend unsolved problems that target a user's weakest topics."""
from __future__ import annotations

import random
from datetime import date

from . import analytics, db
from .leetcode_client import LeetCodeClient


NON_ALGO_TAGS = {"database", "shell", "concurrency"}


def target_difficulty(easy: int, medium: int, hard: int) -> str:
    total = easy + medium + hard
    if total < 50:
        return "EASY"
    if medium >= 100 and hard * 5 < medium:
        return "HARD"
    return "MEDIUM"


def recommend(conn, client: LeetCodeClient, username: str, count: int = 3,
              seed: str | None = None, exclude: set[str] | None = None) -> list[dict]:
    """Return up to `count` unsolved, free problems from the user's weakest topics.

    `seed` makes picks stable for a given day (same plan if run twice).
    """
    snaps = db.snapshots(conn, username)
    last = dict(snaps[-1]) if snaps else {"easy": 0, "medium": 0, "hard": 0}
    difficulty = target_difficulty(last["easy"], last["medium"], last["hard"])

    solved = db.solved_slugs(conn, username) | (exclude or set())
    rng = random.Random(seed or f"{username}:{date.today().isoformat()}")

    weak = analytics.weak_topics(conn, username, n=max(count, 5) + len(NON_ALGO_TAGS),
                                 exclude=NON_ALGO_TAGS)
    topics = [t["slug"] for t in weak] or [None]  # no tag data yet → any topic

    picks: list[dict] = []
    for topic in topics:
        if len(picks) >= count:
            break
        candidates = client.problem_list(difficulty=difficulty, tags=[topic] if topic else None, limit=100)
        candidates = [c for c in candidates
                      if not c.get("isPaidOnly") and c["titleSlug"] not in solved
                      and c["titleSlug"] not in {p["titleSlug"] for p in picks}]
        if not candidates:
            continue
        # Prefer higher acceptance problems (gentler entry into a weak topic), with some variety.
        candidates.sort(key=lambda c: -float(c.get("acRate") or 0))
        choice = rng.choice(candidates[:15])
        choice["reason"] = f"Weak topic: {topic}" if topic else "General practice"
        choice["difficulty"] = choice.get("difficulty") or difficulty.title()
        picks.append(choice)
    return picks
