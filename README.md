# LeetCode Discipline Tracker

Keeps a daily LeetCode habit going. It pulls each user's activity from LeetCode's GraphQL API and stores the full history in SQLite. From that history it works out streaks and patterns by day, week and month, sends Telegram reminders before a streak breaks, builds a daily practice plan, and shows progress in a Streamlit dashboard.

```
LeetCode GraphQL ──► ingest ──► SQLite ──► analytics ──┬─► planner / recommender ──► Telegram
                                                       └─► Streamlit dashboard
```

| Module | Responsibility |
|---|---|
| `tracker/leetcode_client.py` | GraphQL queries (recent ACs, submission calendar, profile/tag stats, problem list, daily challenge), with retries |
| `tracker/db.py` | SQLite schema and data access |
| `tracker/ingest.py` | Idempotent sync of a user into the DB |
| `tracker/analytics.py` | Streaks, weekly/monthly summaries, weekday/hour patterns, weak topics |
| `tracker/recommender.py` | Unsolved, free problems from the user's weakest topics at a difficulty that fits their level |
| `tracker/planner.py` | Daily plan: daily challenge + recommendations + spaced-repetition reviews (7d / 30d) |
| `tracker/notifier.py` | Telegram streak reminders and plans, sent at most once per user per day |
| `dashboard.py` | Streamlit UI |

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # add your Telegram bot token (from @BotFather)
```

To get a user's chat id, have them message your bot, then open
`https://api.telegram.org/bot<TOKEN>/getUpdates` and read `message.chat.id`.

## Usage

```bash
python -m tracker add-user <leetcode_username> --chat-id <telegram_chat_id> --goal 3
python -m tracker sync --full          # first run: pulls up to 5 years of calendar history
python -m tracker stats <username>
python -m tracker plan <username> --send
python -m tracker remind               # streak reminders for anyone who hasn't solved today
streamlit run dashboard.py
```

### Scheduling (cron, times in UTC; LeetCode days roll over at 00:00 UTC)

```cron
0 */3 * * *  cd /path/to/leetcode_tracker && .venv/bin/python -m tracker sync
0 6 * * *    cd /path/to/leetcode_tracker && .venv/bin/python -m tracker send-plans
0 18,22 * * * cd /path/to/leetcode_tracker && .venv/bin/python -m tracker remind
```

Reminders are deduplicated per day. If you want a second evening nudge, add another `kind` in `notifier.py`.

## Notes and limits

- LeetCode's public API returns only the **latest 20 accepted submissions**. Syncing often (every few hours) keeps the problem-level history complete. Day-level history comes from the submission calendar.
- The calendar counts *all* submissions, not only accepted ones, so an active day there means at least one submission that day.
- The GraphQL API is unofficial and can change without notice. All queries are in `leetcode_client.py`.

## Tests

```bash
pytest -q
```
