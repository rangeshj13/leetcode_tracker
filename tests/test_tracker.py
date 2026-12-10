import time
from datetime import date, datetime, timezone

import pytest

from tracker import analytics, db, planner, recommender
from tracker.ingest import sync_user, utc_day
from tracker.notifier import streak_message


def ts(day: str, hour: int = 12) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(hour=hour, tzinfo=timezone.utc).timestamp())


class FakeClient:
    def __init__(self):
        self.subs = [
            {"id": "1", "title": "Two Sum", "titleSlug": "two-sum", "timestamp": str(ts("2026-12-08"))},
            {"id": "2", "title": "Valid Parentheses", "titleSlug": "valid-parentheses",
             "timestamp": str(ts("2026-12-09"))},
        ]
        self.calendar = {ts("2026-12-07", 0): 2, ts("2026-12-08", 0): 1, ts("2026-12-09", 0): 3}

    def recent_accepted(self, username, limit=20):
        return self.subs

    def submission_calendar(self, username, year=None):
        return self.calendar

    def profile(self, username):
        return {"submitStatsGlobal": {"acSubmissionNum": [
                    {"difficulty": "All", "count": 60}, {"difficulty": "Easy", "count": 40},
                    {"difficulty": "Medium", "count": 18}, {"difficulty": "Hard", "count": 2}]},
                "tagProblemCounts": {
                    "fundamental": [{"tagName": "Array", "tagSlug": "array", "problemsSolved": 30}],
                    "intermediate": [{"tagName": "Graph", "tagSlug": "graph", "problemsSolved": 1}],
                    "advanced": [{"tagName": "Dynamic Programming", "tagSlug": "dynamic-programming",
                                  "problemsSolved": 3}]}}

    def question(self, slug):
        return {"questionFrontendId": "1", "title": slug, "difficulty": "Easy",
                "topicTags": [{"slug": "array"}]}

    def problem_list(self, difficulty=None, tags=None, limit=50, skip=0):
        tag = (tags or ["any"])[0]
        return [{"title": f"{tag} {i}", "titleSlug": f"{tag}-{i}", "difficulty": "Medium",
                 "acRate": 50 + i, "isPaidOnly": i == 0} for i in range(5)] + \
               [{"title": "Two Sum", "titleSlug": "two-sum", "difficulty": "Easy", "acRate": 99,
                 "isPaidOnly": False}]

    def daily_challenge(self):
        return {"question": {"title": "Daily", "titleSlug": "daily-q", "difficulty": "Hard"}}


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.add_user(c, "alice", chat_id="42", daily_goal=3)
    yield c
    c.close()


def test_streaks_basic():
    s = analytics.compute_streaks({"2026-12-07", "2026-12-08", "2026-12-09"}, today=date(2026, 12, 9))
    assert (s.current, s.longest, s.solved_today, s.at_risk) == (3, 3, True, False)


def test_streak_at_risk_when_only_yesterday():
    s = analytics.compute_streaks({"2026-12-08", "2026-12-09"}, today=date(2026, 12, 10))
    assert s.current == 2 and s.at_risk and not s.solved_today


def test_streak_broken_and_longest():
    days = {"2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-12-01"}
    s = analytics.compute_streaks(days, today=date(2026, 12, 10))
    assert s.current == 0 and s.longest == 4 and not s.at_risk


def test_empty_streak():
    s = analytics.compute_streaks(set(), today=date(2026, 12, 10))
    assert s.current == s.longest == 0


def test_sync_is_idempotent(conn):
    client = FakeClient()
    first = sync_user(conn, client, "alice")
    second = sync_user(conn, client, "alice")
    assert first["new_submissions"] == 2 and second["new_submissions"] == 0
    days = db.active_days(conn, "alice")
    assert days == {"2026-12-07": 2, "2026-12-08": 1, "2026-12-09": 3}


def test_period_summaries(conn):
    sync_user(conn, FakeClient(), "alice")
    df = analytics.activity_frame(conn, "alice")
    monthly = analytics.period_summary(df, "M")
    assert monthly["active_days"].tolist() == [3]
    assert monthly["submissions"].tolist() == [6]
    wd = analytics.weekday_pattern(df).set_index("weekday")["submissions"]
    assert wd["Mon"] == 2 and wd["Tue"] == 1 and wd["Wed"] == 3  # 7th Dec 2026 is a Monday


def test_weak_topics_and_recommendations(conn):
    client = FakeClient()
    sync_user(conn, client, "alice")
    assert analytics.weak_topics(conn, "alice", n=1)[0]["slug"] == "graph"
    recs = recommender.recommend(conn, client, "alice", count=2, seed="x")
    slugs = [r["titleSlug"] for r in recs]
    assert len(slugs) == 2 and len(set(slugs)) == 2
    assert "two-sum" not in slugs                       # already solved
    assert not any(s.endswith("-0") for s in slugs)     # paid-only filtered
    assert recs == recommender.recommend(conn, client, "alice", count=2, seed="x")  # deterministic


def test_target_difficulty():
    assert recommender.target_difficulty(10, 5, 0) == "EASY"
    assert recommender.target_difficulty(80, 60, 5) == "MEDIUM"
    assert recommender.target_difficulty(100, 150, 10) == "HARD"


def test_plan_includes_daily_and_goal(conn):
    client = FakeClient()
    sync_user(conn, client, "alice")
    plan = planner.build_plan(conn, client, "alice")
    assert plan["problems"][0]["reason"] == "Daily challenge"
    assert len(plan["problems"]) == 3
    assert "daily-q" in planner.format_plan(plan)


def test_notifications_deduplicated(conn):
    assert db.mark_notified(conn, "alice", "2026-12-10", "streak")
    assert not db.mark_notified(conn, "alice", "2026-12-10", "streak")


def test_streak_message():
    done = analytics.StreakInfo(5, 5, True, False, "2026-12-10")
    risk = analytics.StreakInfo(5, 9, False, True, "2026-12-09")
    assert streak_message("a", done) is None
    assert "5-day streak" in streak_message("a", risk)


def test_utc_day():
    assert utc_day(ts("2026-12-09", 23)) == "2026-12-09"
