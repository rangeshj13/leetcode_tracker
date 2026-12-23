import sqlite3

import pytest

from tracker import db, notifier
from tracker.config import Config


class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.sent, self.logged_in, self.tls = host, port, [], None, False
        FakeSMTP.instances.append(self)

    def starttls(self, context=None):
        self.tls = True

    def login(self, user, password):
        self.logged_in = (user, password)

    def send_message(self, msg):
        self.sent.append(msg)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(notifier.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(notifier.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(notifier, "config", Config(
        smtp_host="smtp.example.com", smtp_port=587, smtp_user="bot@example.com",
        smtp_password="pw", smtp_from="bot@example.com", telegram_token=""))
    return FakeSMTP


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    yield c
    c.close()


def test_send_email_uses_starttls_and_login(smtp):
    assert notifier.send_email("me@example.com", "Subj", "Body")
    s = smtp.instances[0]
    assert (s.host, s.port, s.tls, s.logged_in) == ("smtp.example.com", 587, True, ("bot@example.com", "pw"))
    msg = s.sent[0]
    assert (msg["To"], msg["From"], msg["Subject"]) == ("me@example.com", "bot@example.com", "Subj")
    assert msg.get_content().strip() == "Body"


def test_send_email_port_465_uses_ssl(smtp, monkeypatch):
    # Every SMTP field is explicit: Config's defaults come from the developer's .env.
    monkeypatch.setattr(notifier, "config", Config(smtp_host="h", smtp_port=465, smtp_from="f@x",
                                                   smtp_user="", smtp_password=""))
    assert notifier.send_email("me@example.com", "S", "B")
    assert smtp.instances[0].tls is False and smtp.instances[0].logged_in is None


def test_send_email_unconfigured_returns_false(monkeypatch):
    monkeypatch.setattr(notifier, "config", Config(smtp_host="", smtp_from=""))
    assert not notifier.send_email("me@example.com", "S", "B")


def test_send_email_failure_returns_false(smtp, monkeypatch):
    def boom(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(notifier.smtplib, "SMTP", boom)
    assert not notifier.send_email("me@example.com", "S", "B")


def test_streak_reminder_goes_to_email_only_user(conn, smtp):
    db.add_user(conn, "bob", email="bob@example.com")
    db.add_user(conn, "nobody")  # no channel: skipped
    assert notifier.send_streak_reminders(conn, client=None, sync_first=False) == 1
    [s] = smtp.instances
    assert s.sent[0]["To"] == "bob@example.com"
    assert "No LeetCode problem" in s.sent[0]["Subject"]
    # deduplicated for the rest of the day
    assert notifier.send_streak_reminders(conn, client=None, sync_first=False) == 0


def test_deliver_sends_on_both_channels(monkeypatch, smtp):
    calls = []
    monkeypatch.setattr(notifier, "send_telegram", lambda chat, text: calls.append(chat) or True)
    user = {"telegram_chat_id": "42", "email": "a@example.com"}
    assert notifier.deliver(user, "S", "T")
    assert calls == ["42"] and smtp.instances[0].sent[0]["To"] == "a@example.com"


def test_add_user_keeps_email_on_update(conn):
    db.add_user(conn, "bob", email="bob@example.com")
    db.add_user(conn, "bob", chat_id="7")
    u = db.get_user(conn, "bob")
    assert (u["email"], u["telegram_chat_id"]) == ("bob@example.com", "7")


def test_old_database_gets_email_column(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE users (username TEXT PRIMARY KEY, telegram_chat_id TEXT, "
                "daily_goal INTEGER, created_at TEXT)")
    old.execute("INSERT INTO users(username) VALUES ('carol')")
    old.commit(); old.close()
    c = db.connect(str(path))
    assert db.get_user(c, "carol")["email"] is None
    c.close()


def test_failed_send_is_retried_on_next_run(conn, smtp, monkeypatch):
    db.add_user(conn, "bob", email="bob@example.com")
    real_send = notifier.send_email
    monkeypatch.setattr(notifier, "send_email", lambda *a: False)        # e.g. Gmail down
    assert notifier.send_streak_reminders(conn, client=None, sync_first=False) == 0
    monkeypatch.setattr(notifier, "send_email", real_send)               # next run works
    assert notifier.send_streak_reminders(conn, client=None, sync_first=False) == 1
    assert notifier.send_streak_reminders(conn, client=None, sync_first=False) == 0  # then deduplicated


def test_plan_build_error_releases_claim(conn, smtp, monkeypatch):
    db.add_user(conn, "bob", email="bob@example.com")
    def broken(*a, **k):
        raise RuntimeError("LeetCode down")
    monkeypatch.setattr(notifier.planner, "build_plan", broken)
    assert notifier.send_daily_plans(conn, client=None) == 0
    monkeypatch.setattr(notifier.planner, "build_plan", lambda c, cl, n: {"x": 1})
    monkeypatch.setattr(notifier.planner, "format_plan", lambda plan: "Plan text")
    assert notifier.send_daily_plans(conn, client=None) == 1
