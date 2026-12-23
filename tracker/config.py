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
    # Email (SMTP). Port 465 uses implicit TLS; any other port uses STARTTLS.
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "") or os.getenv("SMTP_USER", "")


config = Config()
