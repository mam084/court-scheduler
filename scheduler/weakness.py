"""The schedule's weak spots in plain words (Dec 8, 2026), for the Review page.

Each check is one of the club's rules the scheduler had to bend somewhere: it lists every place it
happened, so the scheduling admin sees where the schedule is weakest at a glance instead of digging
through every flag.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from .closures import all_holidays
from .config import week_start

# (key, title, severity, what it means): in the order they show, worst first.
CHECKS = [
    ("short", "Teams short of practices", "High", "A team got fewer practices than it needs that week."),
    ("mlk", "Practices on MLK weekend", "High",
     "A practice on MLK Day or the Sunday before, not just a coach doubling up with a locals program."),
    ("lead_in", "Weekend practice before a tournament weekend", "High",
     "A team with a tournament that weekend should have both practices on weekdays."),
    ("weekend_first", "Weekend practice with no weekday practice that week", "High",
     "A team should have a weekday practice before it goes on the weekend."),
    ("mon_fri_repeat", "Monday + Friday weeks in a row", "High", "A team on Mon/Fri two weeks running."),
    ("paired", "3 teams on 2 courts", "Medium", "Pairing: only when there's no other room."),
    ("holiday", "Practices on holidays", "Medium",
     "A practice on a holiday that isn't a coach doubling up with a locals program."),
    ("mon_fri", "Monday + Friday weeks", "Medium", "A bad week: practice early and late in the week only."),
    ("thu_fri", "Thursday then Friday", "Medium", "Back-to-back days at the end of the week."),
    ("back_to_back", "Other back-to-back days", "Low", "Two days in a row (some the coach asked for)."),
    ("fourteens_late", "14s at 7:20", "Low", "14s can go late, but earlier is better."),
    ("fri_late", "Friday 7:20s", "Low", "Avoided as much as possible."),
    ("weekend", "Weekend practices", "Low", "Weekdays come first."),
]


def weaknesses(assignments: pd.DataFrame, teams=(), tournaments=(), locals_=(), start: date | None = None,
               end: date | None = None, shortfalls: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every weak spot: columns key, title, severity, team, date, detail.
    teams: Team objects (for ages); tournaments: Tournament objects; locals_: LocalProgram objects."""
    cols = ["key", "title", "severity", "team", "date", "detail"]
    a = assignments
    pr = a[a["kind"] == "Practice"] if len(a) else a
    if start is not None and len(pr):
        pr = pr[(pr["date"] >= start) & (pr["date"] <= end)]
    info = {k: (t, s) for k, t, s, _ in CHECKS}
    rows = []

    def add(key, team, d, detail=""):
        rows.append({"key": key, "title": info[key][0], "severity": info[key][1], "team": team, "date": d,
                     "detail": detail})

    if shortfalls is not None and len(shortfalls):
        for r in shortfalls.itertuples():
            add("short", r.team, r.week_of, f"{int(r.scheduled)} of {int(r.target)} the week of {r.week_of:%b %-d}")
    if not len(pr):
        return pd.DataFrame(rows, columns=cols)
    ages = {t.name: t.age for t in teams}
    staff = {t.name: set(t.staff) for t in teams}
    travel = [tn for tn in tournaments if tn.kind == "travel"]

    def doubling(team, d):
        return any(lp.runs_on(d) and set(lp.coaches) & staff.get(team, set()) for lp in locals_)

    hol = {}
    for d in sorted(set(pr["date"])):
        h = all_holidays(d.year).get(d, "")
        if h:
            hol[d] = h
        nxt = d + timedelta(days=1)
        if d.weekday() == 6 and all_holidays(nxt.year).get(nxt, "") and "MLK" in all_holidays(nxt.year)[nxt]:
            hol[d] = "the Sunday before MLK Day"

    for team, g in pr.groupby("name"):
        days = sorted(set(g["date"]))
        dayset = set(days)
        by_week: dict[date, list[date]] = {}
        for d in days:
            by_week.setdefault(week_start(d), []).append(d)
        # tournament weekends coming up for this team
        lead_in = {week_start(tn.start - timedelta(days=1)) for tn in travel if team in tn.teams
                   and tn.start.weekday() in (4, 5, 6)}
        mf_weeks = set()
        for ws, ds in by_week.items():
            wds = {d.weekday() for d in ds}
            if 0 in wds and 4 in wds:
                mf_weeks.add(ws)
                add("mon_fri", team, ws, f"week of {ws:%b %-d}")
            wk_end = [d for d in ds if d.weekday() >= 5]
            if wk_end and not any(d.weekday() < 5 for d in ds):
                for d in wk_end:
                    add("weekend_first", team, d, f"{d:%a %b %-d}")
            if ws in lead_in:
                for d in wk_end:
                    add("lead_in", team, d, f"{d:%a %b %-d}")
        for ws in sorted(mf_weeks):
            if ws + timedelta(days=7) in mf_weeks:
                add("mon_fri_repeat", team, ws, f"weeks of {ws:%b %-d} and {ws + timedelta(days=7):%b %-d}")
        for d in days:
            if d + timedelta(days=1) in dayset:
                add("thu_fri" if d.weekday() == 3 else "back_to_back", team, d,
                    f"{d:%a %b %-d} and {d + timedelta(days=1):%a %b %-d}")
        for r in g.itertuples():
            d, s = r.date, r.slot
            if d in hol and not doubling(team, d):
                add("mlk" if "MLK" in hol[d] else "holiday", team, d, f"{d:%a %b %-d} ({hol[d]}), {s}")
            if s in ("7:20", "7PM") and ages.get(team) == 14:
                add("fourteens_late", team, d, f"{d:%a %b %-d}")
            if s == "7:20" and d.weekday() == 4:
                add("fri_late", team, d, f"{d:%b %-d}")
            if d.weekday() >= 5:
                add("weekend", team, d, f"{d:%a %b %-d} {s}")
            if str(getattr(r, "paired", "") or "").startswith("3 teams"):
                add("paired", team, d, f"{d:%a %b %-d} {s}")
    out = pd.DataFrame(rows, columns=cols)
    return out


def share_345(assignments: pd.DataFrame, teams=()) -> pd.DataFrame:
    """3:45s per young team (12s-14s), most first: is the early slot shared evenly?"""
    pr = assignments[(assignments["kind"] == "Practice")] if len(assignments) else assignments
    young = sorted(t.name for t in teams if t.age <= 14)
    n = pr[pr["slot"] == "3:45"].groupby("name").size() if len(pr) else pd.Series(dtype=int)
    return (pd.DataFrame({"team": young, "at_3_45": [int(n.get(t, 0)) for t in young]})
            .sort_values(["at_3_45", "team"], ascending=[False, True]).reset_index(drop=True))
