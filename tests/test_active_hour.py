from datetime import datetime, timedelta, timezone

from tracker.analytics import DEFAULT_REMINDER_HOUR, IST, active_hour

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)


def ist(days_ago: int, hour: int, minute: int = 0) -> int:
    """Unix timestamp for an IST wall-clock time, `days_ago` days before NOW."""
    day = NOW.astimezone(IST).date() - timedelta(days=days_ago)
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST).timestamp())


def utc(days_ago: int, hour: int, minute: int = 0) -> int:
    day = NOW.date() - timedelta(days=days_ago)
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc).timestamp())


# --- normal history ----------------------------------------------------------
def test_picks_most_common_hour():
    history = [ist(d, 19) for d in range(1, 9)] + [ist(d, 10) for d in range(9, 12)]
    assert active_hour(history, NOW) == 19


def test_only_first_solve_of_each_day_counts():
    history = [ist(d, 9) for d in range(1, 8)]
    history += [ist(d, 21, m) for d in range(1, 8) for m in (0, 10, 20)]
    assert active_hour(history, NOW) == 9


def test_input_order_does_not_matter():
    history = [ist(d, h) for d in range(1, 8) for h in (21, 9)]
    assert active_hour(history, NOW) == active_hour(history[::-1], NOW) == 9


# --- no or little history ----------------------------------------------------
def test_no_history_uses_default():
    assert active_hour([], NOW) == DEFAULT_REMINDER_HOUR


def test_six_days_uses_default_and_seven_is_enough():
    assert active_hour([ist(d, 10) for d in range(1, 7)], NOW) == DEFAULT_REMINDER_HOUR
    assert active_hour([ist(d, 10) for d in range(1, 8)], NOW) == 10


def test_many_solves_on_one_day_are_still_little_history():
    assert active_hour([ist(1, 10, m) for m in range(30)], NOW) == DEFAULT_REMINDER_HOUR


def test_old_history_is_ignored():
    assert active_hour([ist(d, 10) for d in range(70, 90)], NOW) == DEFAULT_REMINDER_HOUR


# --- spread across midnight --------------------------------------------------
def test_hours_either_side_of_midnight_are_neighbours():
    # 23:00 and 00:00 together outweigh the single-hour group at 14:00.
    history = [ist(d, 23) for d in range(1, 5)] + [ist(d, 0, 15) for d in range(5, 9)]
    history += [ist(d, 14) for d in range(10, 15)]
    assert active_hour(history, NOW) == 22   # night peak, limited to 22:00


def test_after_midnight_habit_is_limited_to_22():
    assert active_hour([ist(d, 1) for d in range(1, 9)], NOW) == 22


def test_early_morning_is_limited_to_7():
    assert active_hour([ist(d, 6) for d in range(1, 9)], NOW) == 7


def test_ist_midnight_does_not_split_a_leetcode_day():
    # 23:50 IST and 00:10 IST fall in the same UTC day, so each pair is one active day.
    pairs = [t for d in range(2, 8) for t in (ist(d, 23, 50), ist(d - 1, 0, 10))]
    assert active_hour(pairs, NOW) == DEFAULT_REMINDER_HOUR   # 6 days, not 12


# --- UTC to IST --------------------------------------------------------------
def test_utc_timestamps_are_read_as_ist():
    # 09:00 UTC is 14:30 IST.
    assert active_hour([utc(d, 9) for d in range(1, 9)], NOW) == 14


def test_half_hour_offset_changes_the_hour():
    # 09:30 UTC is 15:00 IST.
    assert active_hour([utc(d, 9, 30) for d in range(1, 9)], NOW) == 15


def test_conversion_can_cross_into_the_next_ist_date():
    # 20:00 UTC is 01:30 IST the next day: a night habit, limited to 22:00.
    assert active_hour([utc(d, 20) for d in range(1, 9)], NOW) == 22
