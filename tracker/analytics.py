"""Streaks and day / week / month problem-solving patterns."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from . import db

IST = ZoneInfo("Asia/Kolkata")
LOOKBACK_DAYS = 60
MIN_ACTIVE_DAYS = 7
DEFAULT_REMINDER_HOUR = 20                  # IST
EARLIEST_HOUR, LATEST_HOUR = 7, 22          # IST window for reminders


@dataclass
class StreakInfo:
    current: int
    longest: int
    solved_today: bool
    at_risk: bool          # streak alive (solved yesterday) but nothing yet today
    last_active: str | None


def _to_date(d: str) -> date:
    return datetime.strptime(d, "%Y-%m-%d").date()


def compute_streaks(days: set[str] | dict[str, int], today: date | None = None) -> StreakInfo:
    today = today or datetime.now(timezone.utc).date()
    active = sorted(_to_date(d) for d in days)
    if not active:
        return StreakInfo(0, 0, False, False, None)

    longest = run = 1
    for prev, cur in zip(active, active[1:]):
        run = run + 1 if (cur - prev).days == 1 else 1
        longest = max(longest, run)

    active_set = set(active)
    solved_today = today in active_set
    # A streak is still alive if the last active day is today or yesterday.
    anchor = today if solved_today else today - timedelta(days=1)
    current = 0
    while anchor in active_set:
        current += 1
        anchor -= timedelta(days=1)

    return StreakInfo(
        current=current,
        longest=longest,
        solved_today=solved_today,
        at_risk=current > 0 and not solved_today,
        last_active=active[-1].isoformat(),
    )


def active_hour(timestamps: list[int], now: datetime | None = None) -> int:
    """IST hour (7-22) at which to remind a user, from accepted-submission unix timestamps.

    Uses the first solve of each LeetCode (UTC) day in the last LOOKBACK_DAYS days.
    With fewer than MIN_ACTIVE_DAYS such days, returns DEFAULT_REMINDER_HOUR.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=LOOKBACK_DAYS)).timestamp()

    first_solves: dict[date, int] = {}
    for ts in sorted(timestamps):
        if ts >= cutoff:
            first_solves.setdefault(datetime.fromtimestamp(ts, tz=timezone.utc).date(), ts)
    if len(first_solves) < MIN_ACTIVE_DAYS:
        return DEFAULT_REMINDER_HOUR

    hours = Counter(datetime.fromtimestamp(ts, tz=IST).hour for ts in first_solves.values())
    # Neighbouring hours count half; 23 and 0 are neighbours. Ties go to the earlier hour.
    peak = max(range(24), key=lambda h: hours[h] + 0.5 * (hours[(h - 1) % 24] + hours[(h + 1) % 24]))

    if peak == 23 or peak < 6:
        return LATEST_HOUR
    return min(max(peak, EARLIEST_HOUR), LATEST_HOUR)


def activity_frame(conn, username: str) -> pd.DataFrame:
    """One row per active day with columns: day (datetime), count."""
    days = db.active_days(conn, username)
    df = pd.DataFrame({"day": pd.to_datetime(list(days.keys())), "count": list(days.values())})
    return df.sort_values("day").reset_index(drop=True)


def period_summary(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Aggregate activity by period. freq: 'W' (weekly) or 'M' (monthly)."""
    if df.empty:
        return pd.DataFrame(columns=["period", "active_days", "submissions"])
    rule = {"W": "W-MON", "M": "MS"}[freq]
    g = df.set_index("day")["count"].resample(rule, label="left", closed="left")
    out = pd.DataFrame({"active_days": g.apply(lambda s: int((s > 0).sum())),
                        "submissions": g.sum().astype(int)})
    out.index.name = "period"
    return out.reset_index()


def weekday_pattern(df: pd.DataFrame) -> pd.DataFrame:
    order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    if df.empty:
        return pd.DataFrame({"weekday": order, "submissions": 0})
    s = df.groupby(df["day"].dt.day_of_week)["count"].sum().reindex(range(7), fill_value=0)
    return pd.DataFrame({"weekday": order, "submissions": s.values})


def hour_pattern(conn, username: str) -> pd.DataFrame:
    """Accepted submissions by UTC hour (only for tracked submissions)."""
    rows = db.submissions_with_problems(conn, username)
    hours = Counter(datetime.fromtimestamp(r["ts"], tz=timezone.utc).hour for r in rows)
    return pd.DataFrame({"hour": range(24), "solved": [hours.get(h, 0) for h in range(24)]})


def difficulty_mix(conn, username: str) -> dict[str, int]:
    rows = db.submissions_with_problems(conn, username)
    seen: dict[str, str] = {}
    for r in rows:
        seen[r["title_slug"]] = r["difficulty"] or "Unknown"
    return dict(Counter(seen.values()))


def weak_topics(conn, username: str, n: int = 5, min_level: str | None = None,
                exclude: set[str] | None = None) -> list[dict]:
    """Topics with the fewest solved problems (from LeetCode's tag counts)."""
    rows = [r for r in db.tag_stats(conn, username) if r["tag_slug"] not in (exclude or set())]
    if min_level:
        rows = [r for r in rows if r["level"] == min_level]
    ranked = sorted(rows, key=lambda r: r["solved"])
    return [{"slug": r["tag_slug"], "name": r["tag_name"], "solved": r["solved"], "level": r["level"]}
            for r in ranked[:n]]


def monthly_active_days(df: pd.DataFrame) -> pd.DataFrame:
    return period_summary(df, "M")[["period", "active_days"]]


def user_overview(conn, username: str, today: date | None = None) -> dict:
    df = activity_frame(conn, username)
    streak = compute_streaks(set(df["day"].dt.strftime("%Y-%m-%d")), today)
    snaps = db.snapshots(conn, username)
    latest = dict(snaps[-1]) if snaps else {}
    today = today or datetime.now(timezone.utc).date()
    last30 = df[df["day"] >= pd.Timestamp(today - timedelta(days=29))]
    return {
        "username": username,
        "streak": streak,
        "total_solved": latest.get("total", 0),
        "easy": latest.get("easy", 0),
        "medium": latest.get("medium", 0),
        "hard": latest.get("hard", 0),
        "active_days_30": int(len(last30)),
        "total_active_days": int(len(df)),
    }
