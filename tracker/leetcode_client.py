"""Thin client for LeetCode's public GraphQL API."""
from __future__ import annotations

import json
import time
from typing import Any

import requests

from .config import config

RECENT_AC_QUERY = """
query recentAc($username: String!, $limit: Int!) {
  recentAcSubmissionList(username: $username, limit: $limit) {
    id title titleSlug timestamp
  }
}"""

CALENDAR_QUERY = """
query calendar($username: String!, $year: Int) {
  matchedUser(username: $username) {
    userCalendar(year: $year) { activeYears streak totalActiveDays submissionCalendar }
  }
}"""

PROFILE_QUERY = """
query profile($username: String!) {
  matchedUser(username: $username) {
    username
    submitStatsGlobal { acSubmissionNum { difficulty count } }
    tagProblemCounts {
      advanced { tagName tagSlug problemsSolved }
      intermediate { tagName tagSlug problemsSolved }
      fundamental { tagName tagSlug problemsSolved }
    }
  }
}"""

QUESTION_QUERY = """
query question($titleSlug: String!) {
  question(titleSlug: $titleSlug) {
    questionFrontendId title titleSlug difficulty isPaidOnly
    topicTags { name slug }
  }
}"""

PROBLEM_LIST_QUERY = """
query problemList($categorySlug: String, $limit: Int, $skip: Int, $filters: QuestionListFilterInput) {
  questionList(categorySlug: $categorySlug, limit: $limit, skip: $skip, filters: $filters) {
    total: totalNum
    data { questionFrontendId title titleSlug difficulty acRate isPaidOnly topicTags { name slug } }
  }
}"""

DAILY_QUERY = """
query daily {
  activeDailyCodingChallengeQuestion {
    date link
    question { questionFrontendId title titleSlug difficulty topicTags { name slug } }
  }
}"""


class LeetCodeError(RuntimeError):
    pass


class LeetCodeClient:
    def __init__(self, url: str | None = None, session: requests.Session | None = None,
                 retries: int = 3, timeout: float = 15.0):
        self.url = url or config.graphql_url
        self.session = session or requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "Referer": "https://leetcode.com",
            "User-Agent": "leetcode-discipline-tracker/1.0",
        })
        self.retries = retries
        self.timeout = timeout

    def _post(self, query: str, variables: dict[str, Any] | None = None) -> dict:
        last_exc: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self.session.post(self.url, json={"query": query, "variables": variables or {}},
                                         timeout=self.timeout)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise LeetCodeError(f"HTTP {resp.status_code}")
                resp.raise_for_status()
                body = resp.json()
                if body.get("errors"):
                    raise LeetCodeError(body["errors"][0].get("message", "GraphQL error"))
                return body["data"]
            except (requests.RequestException, LeetCodeError) as exc:
                last_exc = exc
                time.sleep(2 ** attempt)
        raise LeetCodeError(f"LeetCode request failed: {last_exc}")

    # --- user data -------------------------------------------------------
    def recent_accepted(self, username: str, limit: int = 20) -> list[dict]:
        """Most recent accepted submissions (the public API caps this at 20)."""
        data = self._post(RECENT_AC_QUERY, {"username": username, "limit": limit})
        return data.get("recentAcSubmissionList") or []

    def submission_calendar(self, username: str, year: int | None = None) -> dict[int, int]:
        """Map of UTC-midnight unix timestamp -> number of submissions that day."""
        data = self._post(CALENDAR_QUERY, {"username": username, "year": year})
        user = data.get("matchedUser")
        if not user:
            raise LeetCodeError(f"User '{username}' not found")
        raw = (user.get("userCalendar") or {}).get("submissionCalendar") or "{}"
        return {int(k): int(v) for k, v in json.loads(raw).items()}

    def profile(self, username: str) -> dict:
        data = self._post(PROFILE_QUERY, {"username": username})
        if not data.get("matchedUser"):
            raise LeetCodeError(f"User '{username}' not found")
        return data["matchedUser"]

    # --- problems --------------------------------------------------------
    def question(self, title_slug: str) -> dict | None:
        return self._post(QUESTION_QUERY, {"titleSlug": title_slug}).get("question")

    def problem_list(self, difficulty: str | None = None, tags: list[str] | None = None,
                     limit: int = 50, skip: int = 0) -> list[dict]:
        filters: dict[str, Any] = {}
        if difficulty:
            filters["difficulty"] = difficulty.upper()
        if tags:
            filters["tags"] = tags
        data = self._post(PROBLEM_LIST_QUERY, {"categorySlug": "algorithms", "limit": limit,
                                               "skip": skip, "filters": filters})
        return (data.get("questionList") or {}).get("data") or []

    def daily_challenge(self) -> dict | None:
        return self._post(DAILY_QUERY).get("activeDailyCodingChallengeQuestion")
