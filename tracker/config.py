import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional
    pass


@dataclass(frozen=True)
class Config:
    db_path: str = os.getenv("TRACKER_DB_PATH", "data/tracker.db")
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    daily_goal: int = int(os.getenv("DAILY_GOAL", "3"))
    graphql_url: str = os.getenv("LEETCODE_GRAPHQL_URL", "https://leetcode.com/graphql")


config = Config()
