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
- **Streak protection:** Telegram reminders, deduplicated to one streak reminder per user per day
- **Animated dashboard:** a dark Streamlit UI with count-up stat cards, a streak status badge, a 12-month heatmap, hover-highlighted charts and topic progress bars
- **Accessible motion:** CSS animations switch off for users who prefer reduced motion

## 🖼️ Demo

![Streak stats, activity heatmap and trends](docs/dashboard-overview.png)
![Weekday and hour patterns, weakest topics and solved over time](docs/dashboard-patterns.png)
![Recent accepted submissions](docs/recent-submissions.png)

## 🏗️ Architecture

```mermaid
flowchart LR
    A[LeetCode GraphQL API] --> B[Ingest]
    B --> C[(SQLite)]
    C --> D[Analytics]
    D --> E[Planner and recommender]
    D --> F[Streamlit dashboard]
    D --> G[Telegram notifier]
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
| `tracker/notifier.py` | Telegram plans and reminders |
| `dashboard.py` | Streamlit UI |
| `assets/dashboard.css` | Dashboard styling and animations |

## 🛠️ Tech Stack

Python · SQLite · LeetCode GraphQL API · Streamlit · Altair · pandas · Telegram Bot API · pytest

## 🚀 Getting Started

```bash
git clone https://github.com/rangeshj13/leetcode_tracker.git
cd leetcode_tracker
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # add your Telegram bot token from @BotFather
```

To find a chat ID, message your bot, open `https://api.telegram.org/bot<TOKEN>/getUpdates` and read `message.chat.id`.

## 💻 Usage

```bash
python -m tracker add-user <leetcode_username> --chat-id <telegram_chat_id> --goal 3
python -m tracker sync --full          # first run: up to 5 years of calendar history
python -m tracker stats <username>
python -m tracker plan <username> --send
python -m tracker remind               # nudge anyone who hasn't solved today
streamlit run dashboard.py
```

### ⏰ Automate with cron

Times are in UTC, and LeetCode days roll over at 00:00 UTC.

```cron
0 */3 * * *   cd /path/to/leetcode_tracker && .venv/bin/python -m tracker sync
0 6 * * *     cd /path/to/leetcode_tracker && .venv/bin/python -m tracker send-plans
0 18,22 * * * cd /path/to/leetcode_tracker && .venv/bin/python -m tracker remind
```

## 🧪 Tests

```bash
pytest -q
```

## ⚠️ Limitations

- The public API returns only the latest 20 accepted submissions, so sync every few hours to keep problem-level history complete.
- The submission calendar counts all submissions, not only accepted ones.
- The GraphQL API is unofficial and can change without notice.

## 🗺️ Roadmap

- [ ] Time reminders to each user's usual solving hour (the IST calculation is written and has tests; the notifier doesn't use it yet)

## 👤 Author

[@rangeshj13](https://github.com/rangeshj13)

---

<sub>This is an independent project and is not affiliated with or endorsed by LeetCode.</sub>
