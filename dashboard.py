"""Streamlit dashboard:  streamlit run dashboard.py"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st

from tracker import analytics, db
from tracker.ingest import sync_user
from tracker.leetcode_client import LeetCodeClient, LeetCodeError

st.set_page_config(page_title="LeetCode Discipline Tracker", page_icon="🔥", layout="wide")


# One connection per script run: Streamlit reruns on different threads, and
# sqlite3 connections can't be shared across threads.
conn = db.connect()
users = [u["username"] for u in db.list_users(conn)]

# --- sidebar -------------------------------------------------------------------
st.sidebar.title("🔥 Discipline Tracker")
with st.sidebar.form("add"):
    new_user = st.text_input("Track a LeetCode username")
    if st.form_submit_button("Add & sync") and new_user.strip():
        try:
            db.add_user(conn, new_user.strip())
            sync_user(conn, LeetCodeClient(), new_user.strip(), full_history=True)
            st.success(f"Synced {new_user}")
            st.rerun()
        except LeetCodeError as exc:
            conn.rollback()
            st.error(str(exc))

if not users:
    st.info("Add a LeetCode username in the sidebar to get started.")
    st.stop()

username = st.sidebar.selectbox("User", users)
if st.sidebar.button("Sync now"):
    with st.spinner("Fetching from LeetCode…"):
        try:
            res = sync_user(conn, LeetCodeClient(), username)
            st.sidebar.success(f"+{res['new_submissions']} new submissions")
        except LeetCodeError as exc:
            st.sidebar.error(str(exc))

# --- headline metrics ------------------------------------------------------------
o = analytics.user_overview(conn, username)
s = o["streak"]
st.title(f"{username}'s progress")
c = st.columns(5)
c[0].metric("Current streak", f"{s.current} d", "solved today ✅" if s.solved_today else
            ("at risk ⚠️" if s.at_risk else None), delta_color="off")
c[1].metric("Longest streak", f"{s.longest} d")
c[2].metric("Total solved", o["total_solved"])
c[3].metric("Active days (30d)", o["active_days_30"])
c[4].metric("E / M / H", f"{o['easy']} / {o['medium']} / {o['hard']}")

df = analytics.activity_frame(conn, username)
if df.empty:
    st.warning("No activity yet — try syncing.")
    st.stop()

# --- calendar heatmap (last 52 weeks) ------------------------------------------------
st.subheader("Activity — last 12 months")
today = datetime.now(timezone.utc).date()
start = today - timedelta(days=364)
full = pd.DataFrame({"day": pd.date_range(start, today)})
cal = full.merge(df, on="day", how="left").fillna({"count": 0})
cal["week"] = ((cal["day"] - pd.Timestamp(start)).dt.days + pd.Timestamp(start).day_of_week) // 7
cal["weekday"] = cal["day"].dt.day_name().str[:3]
st.altair_chart(
    alt.Chart(cal).mark_rect(cornerRadius=2).encode(
        x=alt.X("week:O", axis=None),
        y=alt.Y("weekday:O", sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], title=None),
        color=alt.Color("count:Q", scale=alt.Scale(scheme="greens"), legend=None),
        tooltip=[alt.Tooltip("day:T"), "count:Q"],
    ).properties(height=150),
    width="stretch",
)

# --- weekly / monthly trends -----------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("Monthly active days")
    monthly = analytics.period_summary(df, "M").tail(18)
    st.altair_chart(alt.Chart(monthly).mark_bar().encode(
        x=alt.X("yearmonth(period):O", title=None), y=alt.Y("active_days:Q", title="Active days"),
        tooltip=["yearmonth(period):T", "active_days", "submissions"]), width="stretch")
with right:
    st.subheader("Weekly submissions")
    weekly = analytics.period_summary(df, "W").tail(26)
    st.altair_chart(alt.Chart(weekly).mark_line(point=True).encode(
        x=alt.X("period:T", title=None), y=alt.Y("submissions:Q"),
        tooltip=["period:T", "submissions", "active_days"]), width="stretch")

# --- patterns ------------------------------------------------------------------
left, mid, right = st.columns(3)
with left:
    st.subheader("By weekday")
    st.bar_chart(analytics.weekday_pattern(df).set_index("weekday"))
with mid:
    st.subheader("By hour (UTC)")
    st.bar_chart(analytics.hour_pattern(conn, username).set_index("hour"))
with right:
    st.subheader("Weakest topics")
    weak = analytics.weak_topics(conn, username, n=8)
    if weak:
        st.dataframe(pd.DataFrame(weak)[["name", "solved", "level"]], hide_index=True,
                     width="stretch")
    else:
        st.caption("Sync to load topic stats.")

snaps = pd.DataFrame([dict(r) for r in db.snapshots(conn, username)])
if len(snaps) > 1:
    st.subheader("Solved over time")
    snaps["day"] = pd.to_datetime(snaps["day"])
    melted = snaps.melt("day", ["easy", "medium", "hard"], var_name="difficulty", value_name="solved")
    st.altair_chart(alt.Chart(melted).mark_area().encode(
        x="day:T", y=alt.Y("solved:Q", stack=True), color="difficulty:N"), width="stretch")

st.subheader("Recent accepted submissions")
recent = db.submissions_with_problems(conn, username)[-20:][::-1]
if recent:
    st.dataframe(pd.DataFrame([{
        "day": r["day"], "problem": r["title"], "difficulty": r["difficulty"],
        "link": f"https://leetcode.com/problems/{r['title_slug']}/"} for r in recent]),
        hide_index=True, width="stretch",
        column_config={"link": st.column_config.LinkColumn()})
