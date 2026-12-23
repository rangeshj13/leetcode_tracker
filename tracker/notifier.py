"""Notifications (Telegram and email): daily plans and streak-protection reminders."""
from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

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


def send_email(to: str, subject: str, text: str) -> bool:
    """Send a plain-text email over SMTP. Returns False (and logs) if SMTP isn't configured or fails."""
    if not (config.smtp_host and config.smtp_from):
        log.warning("SMTP_HOST / SMTP_FROM not set; email to %s not sent:\n%s", to, text)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.smtp_from, to, subject
    msg.set_content(text)
    try:
        if config.smtp_port == 465:
            server = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=15,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=15)
            server.starttls(context=ssl.create_default_context())
        with server:
            if config.smtp_user:
                server.login(config.smtp_user, config.smtp_password)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        log.error("Email to %s failed: %s", to, exc)
        return False
    return True


def has_channel(user) -> bool:
    return bool(user["telegram_chat_id"] or user["email"])


def deliver(user, subject: str, text: str) -> bool:
    """Send to every channel the user has set up. True if at least one delivery succeeded."""
    ok = False
    if user["telegram_chat_id"]:
        ok |= send_telegram(user["telegram_chat_id"], text)
    if user["email"]:
        ok |= send_email(user["email"], subject, text)
    return ok


def streak_message(username: str, streak: analytics.StreakInfo) -> str | None:
    if streak.solved_today:
        return None
    hours_left = 24 - datetime.now(timezone.utc).hour
    if streak.at_risk:
        return (f"⚠️ {username}, your {streak.current}-day streak ends in ~{hours_left}h (UTC midnight)!\n"
                f"Solve one problem now to keep it alive. Best so far: {streak.longest} days.")
    return (f"👋 {username}, no problems solved today yet. "
            f"Start a new streak — one Easy is enough to begin.")


def streak_subject(streak: analytics.StreakInfo) -> str:
    if streak.at_risk:
        return f"⚠️ Your {streak.current}-day LeetCode streak ends tonight"
    return "👋 No LeetCode problem solved today yet"


def _send_once(conn, user, day: str, kind: str, compose) -> bool:
    """Send at most one `kind` message per user per day.

    The day's slot is claimed before sending, so overlapping runs can't both send, and released
    if nothing was delivered (or composing failed), so the next scheduled run retries.
    """
    name = user["username"]
    if not db.mark_notified(conn, name, day, kind):
        return False
    conn.commit()
    try:
        ok = deliver(user, *compose())
    except Exception:
        log.exception("%s for %s failed", kind, name)
        ok = False
    if not ok:
        db.unmark_notified(conn, name, day, kind)
        conn.commit()
        log.warning("%s for %s not delivered; will retry on the next run", kind, name)
    return ok


def send_streak_reminders(conn, client: LeetCodeClient, sync_first: bool = True) -> int:
    """Remind every user with a notification channel who hasn't solved anything today.

    Returns the number of users reminded.
    """
    from .ingest import sync_user, today_utc

    sent = 0
    for user in db.list_users(conn):
        if not has_channel(user):
            continue
        name = user["username"]
        if sync_first:
            try:
                sync_user(conn, client, name)
            except Exception as exc:  # keep reminding others if one user fails
                log.error("sync failed for %s: %s", name, exc)
        streak = analytics.compute_streaks(db.active_days(conn, name))
        msg = streak_message(name, streak)
        if msg:
            sent += _send_once(conn, user, today_utc(), "streak", lambda: (streak_subject(streak), msg))
    return sent


def send_daily_plans(conn, client: LeetCodeClient) -> int:
    from .ingest import today_utc

    sent = 0
    for user in db.list_users(conn):
        if not has_channel(user):
            continue
        name = user["username"]
        sent += _send_once(conn, user, today_utc(), "plan", lambda: (
            f"📋 Your LeetCode plan for {today_utc()}",
            planner.format_plan(planner.build_plan(conn, client, name))))
    return sent
