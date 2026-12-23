# 🔥 LeetCode Discipline Tracker

**Automated progress tracking, streak protection and daily practice planning for LeetCode.**

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram_Bot-26A5E4?logo=telegram&logoColor=white)
![GraphQL](https://img.shields.io/badge/GraphQL-E10098?logo=graphql&logoColor=white)

## 📈 Impact

| 👥 Users | 📅 Practice consistency | ✅ Problems solved | 🗓️ Active days | 🏅 Milestone |
|:---:|:---:|:---:|:---:|:---:|
| **5+ peers** | **2× monthly active days** | **270** | **141** | **LeetCode 100 Days Badge** |

<sub>Problems solved and active days are the author's, as of 23 December 2026.</sub>

## 🎯 The Problem

Consistency is the hardest part of interview preparation. Streaks break, motivation fades, and it is difficult to see whether you are actually improving over weeks and months.

This project turns daily practice into a feedback loop: **collect → analyse → remind → recommend → visualise**.

## ✨ Features

- **Automatic sync:** pulls accepted submissions, the submission calendar and topic stats from LeetCode's GraphQL API
- **Full progress history:** stores it per user in SQLite, with syncs that are safe to re-run
- **Pattern analysis:** streaks, weekly and monthly summaries, weekday and hour patterns
- **Weak-topic recommendations:** unsolved, free problems from your weakest topics, at a difficulty that fits your level
- **Daily practice plans:** the daily challenge, recommendations and spaced-repetition reviews (7 and 30 days)
- **Streak protection:** reminders by Telegram and/or email, deduplicated to one streak reminder per user per day
- **Hands-free scheduling:** one script sets up sync, morning plans and evening reminders on macOS (launchd), with cron lines for Linux
- **Animated dashboard:** a dark Streamlit UI with count-up stat cards, a streak status badge, a 12-month heatmap, hover-highlighted charts and topic progress bars
- **Accessible motion:** CSS animations switch off for users who prefer reduced motion

## 🖼️ Demo
![Streak stats, activity heatmap and trends](dashboard-overview_1.png)
![Weekday and hour patterns, weakest topics and solved over time](dashboard-patterns_1.png)
![Recent accepted submissions](recent-submissions_1.png)
## 🏗️ Architecture

```mermaid
flowchart LR
    A[LeetCode GraphQL API] --> B[Ingest]
    B --> C[(SQLite)]
    C --> D[Analytics]
    D --> E[Planner and recommender]
    D --> F[Streamlit dashboard]
    D --> G[Notifier: Telegram + email]
    E --> G
```

| Module | Responsibility |
|---|---|
| `tracker/leetcode_client.py` | GraphQL queries, with retries and exponential backoff |
| `tracker/db.py` | SQLite schema and data access |
| `tracker/ingest.py` | Idempotent user sync |
| `tracker/analytics.py` | Streaks, summaries, patterns, weak topics |
| `tracker/recommender.py` | Problem selection |
| `tracker/planner.py` | Daily plan building |
| `tracker/notifier.py` | Plans and reminders over Telegram and email (SMTP) |
| `dashboard.py` | Streamlit UI |
| `assets/dashboard.css` | Dashboard styling and animations |
| `scripts/install-launchd.sh` | Schedules sync, plans and reminders on macOS |

## 🛠️ Tech Stack

Python · SQLite · LeetCode GraphQL API · Streamlit · Altair · pandas · Telegram Bot API · SMTP · pytest

## 🚀 Getting Started

```bash
git clone https://github.com/rangeshj13/leetcode_tracker.git
cd leetcode_tracker
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # add a Telegram bot token and/or SMTP settings
```

To find a chat ID, message your bot, open `https://api.telegram.org/bot<TOKEN>/getUpdates` and read `message.chat.id`.

For email, fill in the `SMTP_*` settings in `.env` (see [Email setup](#-email-setup-gmail)). Port 465 uses
implicit TLS; any other port uses STARTTLS. A user can have Telegram, email or both, and gets messages on every
channel they have.

## 💻 Usage

```bash
python -m tracker add-user <leetcode_username> --chat-id <telegram_chat_id> --email <address> --goal 3
python -m tracker test-notify <username>   # send a test message on each of the user's channels
python -m tracker sync --full          # first run: up to 5 years of calendar history
python -m tracker stats <username>
python -m tracker plan <username> --send
python -m tracker remind               # nudge anyone who hasn't solved today
streamlit run dashboard.py
```

### 📬 Email setup (Gmail)

1. Turn on 2-Step Verification, then create an [app password](https://myaccount.google.com/apppasswords).
2. Put it in `.env` (Gmail accepts it with or without the spaces):
   ```ini
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=you@gmail.com
   SMTP_PASSWORD=abcd efgh ijkl mnop
   SMTP_FROM=you@gmail.com
   ```
3. Attach the address to a user and send a test:
   ```bash
   python -m tracker add-user <username> --email you@gmail.com
   python -m tracker test-notify <username>   # prints "Sent." on success
   ```

If a reminder or plan fails to send (wrong password, network down), nothing is recorded, so the next scheduled
run tries again. `test-notify` has no daily limit, so use it while setting up.

### ⏰ Automate

| Job | Default time (local) | What it does |
|---|---|---|
| `sync` | every 3 hours | pulls the latest activity (the API only returns the last 20 accepted submissions) |
| `send-plans` | 08:00, 12:00 | sends each user's daily practice plan; 12:00 only sends if 08:00 didn't get through |
| `remind` | 20:00, 23:00 | reminds anyone who hasn't solved today; 23:00 only sends if 20:00 didn't get through |

Each user gets at most one plan and one reminder per day. A send that fails isn't counted, so the later run retries it.

LeetCode days roll over at 00:00 UTC (05:30 IST), so both reminder times fall before the streak can break.

**macOS (launchd).** Editing a crontab on macOS needs Full Disk Access for your terminal; launchd doesn't, and it
runs jobs that were missed while the Mac was asleep as soon as it wakes. Jobs are skipped if the Mac is shut down.

```bash
scripts/install-launchd.sh          # install or update the three jobs
scripts/install-launchd.sh remove   # remove them
launchctl list | grep leetcode-tracker
```

Jobs are saved as `~/Library/LaunchAgents/com.leetcode-tracker.{sync,plans,remind}.plist` and write to
`logs/sync.log`, `logs/plans.log` and `logs/remind.log`.

**Linux (cron).** Cron uses the server's time zone; these lines match the times above:

```cron
0 */3 * * *   cd /path/to/leetcode_tracker && .venv/bin/python -m tracker sync       >> logs/cron.log 2>&1
0 8,12 * * *  cd /path/to/leetcode_tracker && .venv/bin/python -m tracker send-plans >> logs/cron.log 2>&1
0 20,23 * * * cd /path/to/leetcode_tracker && .venv/bin/python -m tracker remind     >> logs/cron.log 2>&1
```

## 🧪 Tests

```bash
pytest -q
```

## ⚠️ Limitations

These come from LeetCode's public API, so the tracker works around them rather than removing them.

| Limitation | How it's handled |
|---|---|
| Only the latest 20 accepted submissions are returned | Sync runs every 3 hours and keeps every submission it sees; run `sync` more often if you solve 20+ between syncs |
| The calendar counts all submissions, not only accepted ones | Affects only streaks and the activity charts; solved counts, recommendations and reviews use accepted submissions |
| The GraphQL API is unofficial and can change without notice | Requests retry with backoff, one user's failed sync doesn't stop the others, and failed notifications retry on the next run |

## 🗺️ Roadmap

- [ ] Time reminders to each user's usual solving hour (the IST calculation is written and has tests; the notifier doesn't use it yet)

## 👤 Author

[@rangeshj13](https://github.com/rangeshj13)

---

<sub>This is an independent project and is not affiliated with or endorsed by LeetCode.</sub>
