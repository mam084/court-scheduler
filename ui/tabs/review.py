"""Review: practices per week and everything that differs from the ideal schedule."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from scheduler.changes import burden, practices_of
from scheduler.coach_load import BAD_SCORE, bad_coaches, coach_flags, coach_scores
from scheduler.views import practice_counts_html
from scheduler.weakness import CHECKS, share_345, weaknesses
from ui import dates
from ui.common import mine
from ui.state import S


def render():
    """Review section."""
    dates.run_picker("rev_run")
    published = S.published
    result = S.result
    cleaned = S.cleaned
    COACH_VIEW = S.COACH_VIEW
    MY_COACH = S.MY_COACH
    MY_TEAMS = S.MY_TEAMS
    if result is None:
        st.caption("No schedule yet.")
    else:
        from ui.header import summary_numbers
        summary_numbers()
        _weak_spots(result, cleaned, COACH_VIEW)
        st.subheader("Practices per team, per week")
        st.caption("Red = short of the team's weekly target. Grey = no target that week (cut off by the date "
                   "range, or before the team's season starts).")
        if len(result.practice_counts):
            hl_r = set(st.multiselect("Highlight teams", sorted(result.practice_counts["team"].unique()),
                                      default=sorted(MY_TEAMS & set(result.practice_counts["team"])),
                                      key=f"counts_hl_{MY_COACH}"))
            st.markdown(practice_counts_html(result.practice_counts, hl_r or None), unsafe_allow_html=True)
        else:
            st.caption("Rebuild the schedule to see practice counts.")
        st.subheader("Who gets the less-wanted spots")
        st.caption("Per team: practices on Court 2, at 3:45, on weekends, off the usual schedule and on "
                   "back-to-back days. Older and 1s teams get better courts and times on purpose, so this is a "
                   "check, not a target.")
        scope = st.radio("Count", ["This schedule", "Every published version"], horizontal=True,
                         key="burden_scope", disabled=not published)
        if scope == "This schedule" or not published:
            src = result.assignments
        else:  # each date counted once, from the newest version that has it
            allp = pd.concat([practices_of(v).assign(_v=i) for i, v in enumerate(published)], ignore_index=True)
            allp = allp.sort_values("_v").drop_duplicates(["name", "date", "slot"], keep="last")
            latest_dates = allp.groupby("date")["_v"].transform("max")
            src = allp[allp["_v"] == latest_dates]
        bt = burden(src)
        if len(bt):
            ages = {t.name: t.age for t in cleaned.teams} if cleaned else {}
            bt = bt.assign(age=bt["team"].map(ages)).sort_values(["age", "team"]).drop(columns="age")
            top = {c: max(1, int(bt[c].max())) for c in ["court_2", "at_3_45", "weekend", "off_usual", "back_to_back"]}
            bar = lambda lab, c: st.column_config.ProgressColumn(lab, format="%d", min_value=0, max_value=top[c])  # noqa: E731
            st.dataframe(bt, hide_index=True, width="stretch", column_config={
                "team": "Team", "practices": "Practices", "court_2": bar("Court 2", "court_2"),
                "at_3_45": bar("3:45", "at_3_45"), "weekend": bar("Weekend", "weekend"),
                "off_usual": bar("Off usual", "off_usual"), "back_to_back": bar("Back-to-back", "back_to_back")})
        st.subheader("Coach schedules")
        st.caption("A coach's week is **bad** when its flags add up to "
                   f"{BAD_SCORE}+ (High 3, Medium 2, Low 1). High: two places at once, a late session the night "
                   "before their tournament. Medium: a gap between sessions, 4+ days in a row, Friday 7:20. "
                   "Low: changing courts between back-to-back sessions, 3+ late nights or 5+ days in a week.")
        cf = coach_flags(result.assignments, result.tournaments)
        if COACH_VIEW and MY_COACH:
            cf = cf[cf["coach"] == MY_COACH]
        bc = bad_coaches(cf)
        if not len(cf):
            st.success("No coach has a rough schedule.")
        else:
            if len(bc):
                st.error(f"Bad schedules: {', '.join(f'**{c}**' for c in bc['coach'])}", icon="⚠️")
                st.dataframe(bc, hide_index=True, width="stretch", column_config={
                    "coach": "Coach", "bad_weeks": "Bad weeks",
                    "worst": st.column_config.ProgressColumn("Worst week", format="%d", min_value=0,
                                                             max_value=max(BAD_SCORE * 2, int(bc["worst"].max()))),
                    "total": "Total", "issues": "What"})
            else:
                st.success("No coach has a bad week, just the smaller flags below.")
            with st.expander(f"Every coach flag ({len(cf)})", expanded=False):
                who = st.multiselect("Coaches", sorted(cf["coach"].unique()),
                                     default=list(bc["coach"]) if len(bc) else [], key="coach_flags_who",
                                     placeholder="Everyone")
                show = cf[cf["coach"].isin(who)] if who else cf
                sc = coach_scores(show)
                st.dataframe(sc.assign(week_of=sc["week_of"].map(lambda d: f"{d:%b} {d.day}")), hide_index=True,
                             width="stretch", column_config={
                                 "coach": "Coach", "week_of": "Week of", "score": "Score", "bad": "Bad week",
                                 "high": "High", "medium": "Medium", "low": "Low", "issues": "What"})
                st.dataframe(show.assign(date=show["date"].map(lambda d: f"{d:%a %b} {d.day}"))
                             .drop(columns="week_of"), hide_index=True, width="stretch", column_config={
                                 "coach": "Coach", "date": "Date", "severity": "Severity", "issue": "Issue",
                                 "detail": "Details"})

        st.subheader("Everything to review")
        if result.issues.empty:
            st.success("Nothing to review: every team has its practices on its usual schedule.")
        else:
            st.markdown("Everything that differs from the ideal schedule, most important first.")
            sev = st.multiselect("Severity", ["High", "Medium", "Low"], default=["High", "Medium", "Low"])
            iss = result.issues[result.issues["severity"].isin(sev)]
            if COACH_VIEW:
                st.caption("Showing your teams only.")
                iss = iss[iss["team"].map(mine)]
            st.dataframe(iss.rename(columns={"severity": "Severity", "team": "Team", "week_of": "Week of",
                                             "issue": "Issue", "detail": "Why"}),
                         hide_index=True, width="stretch")


def _weak_spots(result, cleaned, coach_view):
    """Dec 8, 2026: the schedule's weak spots first, one line per rule that had to bend, worst first,
    each opening to where it happened."""
    st.subheader("Weak spots")
    teams = cleaned.teams if cleaned else []
    w = weaknesses(result.assignments, teams, result.tournaments, cleaned.locals if cleaned else [],
                   result.start, result.end, result.shortfalls)
    if coach_view:
        w = w[w["team"].map(mine)]
    if not len(w):
        st.success("No weak spots: every rule held.")
    else:
        hi = w[w["severity"] == "High"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Serious", len(hi))
        c2.metric("Worth a look", int((w["severity"] == "Medium").sum()))
        c3.metric("Minor", int((w["severity"] == "Low").sum()))
        icon = {"High": "🔴", "Medium": "🟠", "Low": "⚪"}
        for key, title, sev, what in CHECKS:
            g = w[w["key"] == key]
            if not len(g):
                continue
            teams_hit = g["team"].nunique()
            label = f"{icon[sev]} **{title}**: {len(g)} ({teams_hit} team{'s' if teams_hit != 1 else ''})"
            with st.expander(label, expanded=False):
                st.caption(what)
                per = (g.groupby("team")["detail"].apply(lambda x: "; ".join(x)).reset_index()
                       .rename(columns={"team": "Team or coach", "detail": "When"}))
                st.dataframe(per, hide_index=True, width="stretch")
    if not coach_view and teams:
        sh = share_345(result.assignments, teams)
        if len(sh) and sh["at_3_45"].sum():
            spread = int(sh["at_3_45"].max() - sh["at_3_45"].min())
            with st.expander(f"3:45 share among the 12s–14s: {'even' if spread <= 2 else f'uneven (spread {spread})'}",
                             expanded=False):
                st.dataframe(sh, hide_index=True, width="stretch",
                             column_config={"team": "Team", "at_3_45": st.column_config.ProgressColumn(
                                 "3:45s", format="%d", min_value=0, max_value=max(1, int(sh["at_3_45"].max())))})
