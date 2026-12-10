"""Command-line entry point.

    python -m tracker add-user <username> [--chat-id ID] [--goal N]
    python -m tracker sync [--user NAME] [--full]
    python -m tracker stats <username>
    python -m tracker plan <username> [--send]
    python -m tracker remind            # streak-protection reminders
    python -m tracker send-plans        # morning plans for all users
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
    r = sub.add_parser("remove-user"); r.add_argument("username")
    sub.add_parser("users")
    s = sub.add_parser("sync"); s.add_argument("--user"); s.add_argument("--full", action="store_true",
                                                                      help="pull the last 5 years of calendar data")
    st = sub.add_parser("stats"); st.add_argument("username")
    pl = sub.add_parser("plan"); pl.add_argument("username"); pl.add_argument("--send", action="store_true")
    sub.add_parser("remind")
    sub.add_parser("send-plans")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    client = LeetCodeClient()

    with db.session(args.db) as conn:
        if args.cmd == "add-user":
            client.profile(args.username)  # validates the username exists
            db.add_user(conn, args.username, args.chat_id, args.goal)
            print(f"Added {args.username}. Run `python -m tracker sync --user {args.username} --full`.")
        elif args.cmd == "remove-user":
            db.remove_user(conn, args.username)
            print(f"Removed {args.username}")
        elif args.cmd == "users":
            for u in db.list_users(conn):
                print(f"{u['username']:<24} chat={u['telegram_chat_id'] or '-':<14} goal={u['daily_goal'] or '-'}")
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
                if not user or not user["telegram_chat_id"]:
                    print("No Telegram chat id for this user.", file=sys.stderr)
                    return 1
                notifier.send_telegram(user["telegram_chat_id"], text)
        elif args.cmd == "remind":
            print(f"Sent {notifier.send_streak_reminders(conn, client)} reminder(s)")
        elif args.cmd == "send-plans":
            print(f"Sent {notifier.send_daily_plans(conn, client)} plan(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
