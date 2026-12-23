"""Command-line entry point.

    python -m tracker add-user <username> [--chat-id ID] [--email ADDR] [--goal N]
    python -m tracker sync [--user NAME] [--full]
    python -m tracker stats <username>
    python -m tracker plan <username> [--send]
    python -m tracker remind            # streak-protection reminders
    python -m tracker send-plans        # morning plans for all users
    python -m tracker test-notify <username>   # check Telegram / email delivery
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import analytics, db, notifier, planner
from .ingest import sync_user
from .leetcode_client import LeetCodeClient, LeetCodeError


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tracker", description="LeetCode Discipline Tracker")
    p.add_argument("--db", help="SQLite path (default from TRACKER_DB_PATH)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add-user");  a.add_argument("username"); a.add_argument("--chat-id"); a.add_argument("--goal", type=int)
    a.add_argument("--email", help="send reminders and plans to this address")
    r = sub.add_parser("remove-user"); r.add_argument("username")
    sub.add_parser("users")
    s = sub.add_parser("sync"); s.add_argument("--user"); s.add_argument("--full", action="store_true",
                                                                      help="pull the last 5 years of calendar data")
    st = sub.add_parser("stats"); st.add_argument("username")
    pl = sub.add_parser("plan"); pl.add_argument("username"); pl.add_argument("--send", action="store_true")
    sub.add_parser("remind")
    sub.add_parser("send-plans")
    tn = sub.add_parser("test-notify", help="send a test message on every channel the user has")
    tn.add_argument("username")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    client = LeetCodeClient()

    with db.session(args.db) as conn:
        if args.cmd == "add-user":
            client.profile(args.username)  # validates the username exists
            db.add_user(conn, args.username, args.chat_id, args.goal, email=args.email)
            print(f"Added {args.username}. Run `python -m tracker sync --user {args.username} --full`.")
        elif args.cmd == "remove-user":
            db.remove_user(conn, args.username)
            print(f"Removed {args.username}")
        elif args.cmd == "users":
            for u in db.list_users(conn):
                print(f"{u['username']:<24} chat={u['telegram_chat_id'] or '-':<14} "
                      f"email={u['email'] or '-':<28} goal={u['daily_goal'] or '-'}")
        elif args.cmd == "sync":
            names = [args.user] if args.user else [u["username"] for u in db.list_users(conn)]
            failures = 0
            for name in names:
                if not db.get_user(conn, name):
                    db.add_user(conn, name)
                try:
                    res = sync_user(conn, client, name, full_history=args.full)
                    print(f"{name}: +{res['new_submissions']} submissions, {res['calendar_days']} calendar days")
                except LeetCodeError as exc:
                    failures += 1
                    print(f"{name}: FAILED — {exc}", file=sys.stderr)
            return 1 if failures else 0
        elif args.cmd == "stats":
            o = analytics.user_overview(conn, args.username)
            s = o["streak"]
            print(f"{o['username']}: {o['total_solved']} solved "
                  f"(E{o['easy']}/M{o['medium']}/H{o['hard']})")
            print(f"Streak: {s.current} current, {s.longest} longest, solved today: {s.solved_today}")
            print(f"Active days: {o['active_days_30']} in last 30, {o['total_active_days']} total")
            weak = analytics.weak_topics(conn, args.username)
            if weak:
                print("Weakest topics: " + ", ".join(f"{t['name']} ({t['solved']})" for t in weak))
        elif args.cmd == "plan":
            plan = planner.build_plan(conn, client, args.username)
            text = planner.format_plan(plan)
            print(text)
            if args.send:
                user = db.get_user(conn, args.username)
                if not user or not notifier.has_channel(user):
                    print("No Telegram chat id or email for this user.", file=sys.stderr)
                    return 1
                if not notifier.deliver(user, f"📋 Your LeetCode plan for {plan['date']}", text):
                    print("Sending failed; run with -v for details.", file=sys.stderr)
                    return 1
        elif args.cmd == "remind":
            print(f"Sent {notifier.send_streak_reminders(conn, client)} reminder(s)")
        elif args.cmd == "send-plans":
            print(f"Sent {notifier.send_daily_plans(conn, client)} plan(s)")
        elif args.cmd == "test-notify":
            user = db.get_user(conn, args.username)
            if not user or not notifier.has_channel(user):
                print("No Telegram chat id or email for this user.", file=sys.stderr)
                return 1
            ok = notifier.deliver(user, "✅ LeetCode tracker test",
                                  f"Notifications for {args.username} are working.")
            print("Sent." if ok else "Sending failed; run with -v for details.")
            return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
