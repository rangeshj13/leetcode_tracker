"""Streamlit dashboard:  streamlit run dashboard.py"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

from tracker import analytics, db
from tracker.config import config
from tracker.ingest import sync_user
from tracker.leetcode_client import LeetCodeClient, LeetCodeError

st.set_page_config(page_title="LeetCode Discipline Tracker", page_icon="🔥", layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'assets' / 'dashboard.css').read_text()}</style>",
            unsafe_allow_html=True)

ACCENT, ACCENT_2, MUTED = "#f59e0b", "#ef4444", "#8b93a7"
HOVER_DIM = 0.45


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def card(i: int, label: str, value: int, unit: str = "", extra: str = "", colors=(ACCENT, ACCENT_2)) -> str:
    return (f'<div class="card" style="--i:{i};--c1:{colors[0]};--c2:{colors[1]}">'
            f'<div class="label">{label}</div>'
            f'<div class="value"><span class="count" style="--target:{int(value)};--i:{i}"></span>'
            f'<span class="unit">{unit}</span></div>{extra}</div>')


def hover_bars(data: pd.DataFrame, x: alt.X, y: alt.Y, field: str, tooltip) -> alt.Chart:
    """Bar chart with a warm gradient fill; the hovered bar stays bright, others dim."""
    hover = alt.selection_point(on="pointerover", clear="pointerout", fields=[field], empty=True)
    return alt.Chart(data).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
        x=x, y=y, tooltip=tooltip,
        color=alt.value(alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,
                                     stops=[alt.GradientStop(color=ACCENT_2, offset=0),
                                            alt.GradientStop(color=ACCENT, offset=1)])),
        opacity=alt.condition(hover, alt.value(1), alt.value(HOVER_DIM)),
    ).add_params(hover)


def hosted_source() -> tuple[str, str] | None:
    """(data repo, token) from Streamlit secrets, or None when running locally."""
    try:
        return st.secrets["DATA_REPO"], st.secrets["DATA_TOKEN"]
    except (FileNotFoundError, KeyError):
        return None


@st.cache_data(ttl=600, show_spinner="Loading data…")
def download_db(repo: str, token: str) -> bytes:
    resp = requests.get(f"https://api.github.com/repos/{repo}/contents/data/tracker.db",
                        headers={"Authorization": f"Bearer {token}",
                                 "Accept": "application/vnd.github.raw+json"}, timeout=30)
    resp.raise_for_status()
    return resp.content


# Hosted: refresh the database from the private data repo and hide the write controls.
source = hosted_source()
if source:
    target = Path(config.db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{os.urandom(4).hex()}.tmp")
    tmp.write_bytes(download_db(*source))
    os.replace(tmp, target)

# One connection per script run: Streamlit reruns on different threads, and
# sqlite3 connections can't be shared across threads.
conn = db.connect()
users = [u["username"] for u in db.list_users(conn)]

# --- sidebar -------------------------------------------------------------------
st.sidebar.title("🔥 Discipline Tracker")
if not source:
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
    st.info("No users tracked yet.")
    st.stop()

username = st.sidebar.selectbox("User", users)
if not source and st.sidebar.button("Sync now"):
    with st.spinner("Fetching from LeetCode…"):
        try:
            res = sync_user(conn, LeetCodeClient(), username)
            st.sidebar.success(f"+{res['new_submissions']} new submissions")
            if res["new_submissions"]:
                st.balloons()
        except LeetCodeError as exc:
            st.sidebar.error(str(exc))

# --- headline metrics ------------------------------------------------------------
o = analytics.user_overview(conn, username)
s = o["streak"]
if s.solved_today:
    pill = '<span class="pill ok">✅ Solved today — streak safe</span>'
elif s.at_risk:
    pill = '<span class="pill risk">⚠️ Streak at risk — solve one today</span>'
else:
    pill = f'<span class="pill idle">Last active {escape(s.last_active or "never")}</span>'
html(f"""<div class="hero">
  <div><h1>{escape(username)}'s progress</h1>
       <div class="sub">Keep the fire going — one problem a day.</div></div>
  <div style="display:flex;align-items:center;gap:1rem"><span class="flame">🔥</span>{pill}</div>
</div>""")

total = max(o["easy"] + o["medium"] + o["hard"], 1)
split = (f'<div class="split"><span class="e" style="width:{o["easy"] / total:.1%}"></span>'
         f'<span class="m" style="width:{o["medium"] / total:.1%}"></span>'
         f'<span class="h" style="width:{o["hard"] / total:.1%}"></span></div>'
         f'<div class="legend"><span class="e"><b>{o["easy"]}</b> easy</span>'
         f'<span class="m"><b>{o["medium"]}</b> med</span><span class="h"><b>{o["hard"]}</b> hard</span></div>')
html('<div class="cards">'
     + card(0, "Current streak", s.current, "days")
     + card(1, "Longest streak", s.longest, "days", colors=("#fde68a", ACCENT))
     + card(2, "Total solved", o["total_solved"], extra=split, colors=("#22c55e", "#ef4444"))
     + card(3, "Active days (30d)", o["active_days_30"], "/ 30", colors=("#38bdf8", "#818cf8"))
     + card(4, "All-time active days", o["total_active_days"], "days", colors=("#a78bfa", "#f472b6"))
     + "</div>")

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
        color=alt.Color("count:Q", legend=None,
                        scale=alt.Scale(domain=[0, 1, max(cal["count"].max(), 2)],
                                        range=["#1c212c", "#7c2d12", "#fbbf24"])),
        tooltip=[alt.Tooltip("day:T"), "count:Q"],
    ).properties(height=150),
    width="stretch",
)

# --- weekly / monthly trends -----------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("Monthly active days")
    monthly = analytics.period_summary(df, "M").tail(18)
    st.altair_chart(hover_bars(
        monthly, alt.X("yearmonth(period):O", title=None), alt.Y("active_days:Q", title="Active days"),
        "period", ["yearmonth(period):T", "active_days", "submissions"]), width="stretch")
with right:
    st.subheader("Weekly submissions")
    weekly = analytics.period_summary(df, "W").tail(26)
    nearest = alt.selection_point(on="pointerover", clear="pointerout", nearest=True,
                                  fields=["period"], empty=False)
    base = alt.Chart(weekly).encode(x=alt.X("period:T", title=None))
    area = base.mark_area(
        line={"color": ACCENT, "strokeWidth": 2.5}, interpolate="monotone",
        color=alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,
                           stops=[alt.GradientStop(color="#f59e0b00", offset=0),
                                  alt.GradientStop(color="#f59e0b88", offset=1)]),
    ).encode(y=alt.Y("submissions:Q"))
    points = base.mark_circle(size=90, color=ACCENT, stroke="#0e1117", strokeWidth=2).encode(
        y="submissions:Q", opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
        tooltip=["period:T", "submissions", "active_days"]).add_params(nearest)
    rule = base.mark_rule(color=MUTED, strokeDash=[4, 4]).encode(
        opacity=alt.condition(nearest, alt.value(0.7), alt.value(0)))
    st.altair_chart(area + rule + points, width="stretch")

# --- patterns ------------------------------------------------------------------
left, mid, right = st.columns(3)
with left:
    st.subheader("By weekday")
    wd = analytics.weekday_pattern(df)
    st.altair_chart(hover_bars(wd, alt.X("weekday:N", sort=list(wd["weekday"]), title=None),
                               alt.Y("submissions:Q", title=None), "weekday",
                               ["weekday", "submissions"]), width="stretch")
with mid:
    st.subheader("By hour (UTC)")
    st.altair_chart(hover_bars(analytics.hour_pattern(conn, username), alt.X("hour:O", title=None),
                               alt.Y("solved:Q", title=None), "hour", ["hour", "solved"]),
                    width="stretch")
with right:
    st.subheader("Weakest topics")
    weak = analytics.weak_topics(conn, username, n=8)
    if weak:
        top = max(w["solved"] for w in weak) or 1
        html('<div class="topics">' + "".join(
            f'<div class="topic" style="--i:{i}"><div class="row"><span>{escape(w["name"])}</span>'
            f'<span>{w["solved"]} <span class="lvl">· {escape(w["level"])}</span></span></div>'
            f'<div class="bar"><span style="width:{max(w["solved"] / top, 0.04):.0%}"></span></div></div>'
            for i, w in enumerate(weak)) + "</div>")
    else:
        st.caption("Sync to load topic stats.")

snaps = pd.DataFrame([dict(r) for r in db.snapshots(conn, username)])
if len(snaps) > 1:
    st.subheader("Solved over time")
    snaps["day"] = pd.to_datetime(snaps["day"])
    melted = snaps.melt("day", ["easy", "medium", "hard"], var_name="difficulty", value_name="solved")
    st.altair_chart(alt.Chart(melted).mark_area().encode(
        x="day:T", y=alt.Y("solved:Q", stack=True),
        color=alt.Color("difficulty:N", scale=alt.Scale(domain=["easy", "medium", "hard"],
                                                        range=["#22c55e", "#eab308", "#ef4444"]))),
        width="stretch")

st.subheader("Recent accepted submissions")
recent = db.submissions_with_problems(conn, username)[-20:][::-1]
if recent:
    st.dataframe(pd.DataFrame([{
        "day": r["day"], "problem": r["title"], "difficulty": r["difficulty"],
        "link": f"https://leetcode.com/problems/{r['title_slug']}/"} for r in recent]),
        hide_index=True, width="stretch",
        column_config={"link": st.column_config.LinkColumn()})