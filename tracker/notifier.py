"""Telegram notifications: daily plans and streak-protection reminders."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import requests

from . import analytics, db, planner
from .config import config
from .leetcode_client import LeetCodeClient

log = logging.getLogger(__name__)
TELEGRAM_URL = "https://api.telegram.org/bot{token}/sendMessage"


def send_telegram(chat_id: str, text: str, token: str | None = None) -> bool:
    token = token or config.telegram_token
    if not token:
        log.warning("TELEGRAM_BOT_TOKEN not set; message not sent:\n%s", text)
        return False
    resp = requests.post(TELEGRAM_URL.format(token=token),
                         json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
                         timeout=15)
    if not resp.ok:
        log.error("Telegram send failed (%s): %s", resp.status_code, resp.text)
    return resp.ok


def streak_message(username: str, streak: analytics.StreakInfo) -> str | None:
    if streak.solved_today:
        return None
    hours_left = 24 - datetime.now(timezone.utc).hour
    if streak.at_risk:
        return (f"⚠️ {username}, your {streak.current}-day streak ends in ~{hours_left}h (UTC midnight)!\n"
                f"Solve one problem now to keep it alive. Best so far: {streak.longest} days.")
    return (f"👋 {username}, no problems solved today yet. "
            f"Start a new streak — one Easy is enough to begin.")


def send_streak_reminders(conn, client: LeetCodeClient, sync_first: bool = True) -> int:
    """Remind every user with a chat id who hasn't solved anything today. Returns messages sent."""
    from .ingest import sync_user, today_utc

    sent = 0
    for user in db.list_users(conn):
        if not user["telegram_chat_id"]:
            continue
        name = user["username"]
        if sync_first:
            try:
                sync_user(conn, client, name)
            except Exception as exc:  # keep reminding others if one user fails
                log.error("sync failed for %s: %s", name, exc)
        streak = analytics.compute_streaks(db.active_days(conn, name))
        msg = streak_message(name, streak)
        if msg and db.mark_notified(conn, name, today_utc(), "streak"):
            sent += send_telegram(user["telegram_chat_id"], msg)
            conn.commit()
    return sent


def send_daily_plans(conn, client: LeetCodeClient) -> int:
    from .ingest import today_utc

    sent = 0
    for user in db.list_users(conn):
        if not user["telegram_chat_id"]:
            continue
        name = user["username"]
        if not db.mark_notified(conn, name, today_utc(), "plan"):
            continue
        plan = planner.build_plan(conn, client, name)
        sent += send_telegram(user["telegram_chat_id"], planner.format_plan(plan))
        conn.commit()
    return sent
