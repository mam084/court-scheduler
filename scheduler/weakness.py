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
    ("mon_fri_repeat", "Weeks at both ends, twice in a row", "High",
     "A team practicing only at the two ends of the week (like Mon + Fri) two weeks running."),
    ("weekend_next_to_weekday", "Weekend next to a weekday", "High",
     "Sunday then Monday, or Friday then Saturday, for the same team."),
    ("paired", "3 teams on 2 courts", "Medium", "Pairing: only when there's no other room."),
    ("holiday", "Practices on holidays", "Medium",
     "A practice on a holiday that isn't a coach doubling up with a locals program."),
    ("mon_fri", "Weeks at both ends", "Medium",
     "A bad week: practice only at the two ends (Mon + Fri, Sun + Fri, Mon + Sat, Sun + Sat)."),
    ("missed_b2b", "Coaches not back to back", "Medium",
     "A coach with sessions (their teams or programs they run) on different days of a week, none of them "
     "right before or after another one: they could have been back to back on one day."),
    ("thu_fri", "Thursday then Friday", "Medium", "Back-to-back days at the end of the week."),
    ("local_day", "Practices on a local tournament day", "Medium",
     "A team practice on a day the club hosts a local tournament, even in the free hours."),
    ("back_to_back", "Other back-to-back days", "Low",
     "Two days in a row (some the coach asked for). Not counted in a week with 3+ practices, unless it's "
     "3 days in a row."),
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
            if wds & {6, 0} and wds & {4, 5} and not wds & {1, 2, 3} and len(ds) == 2:
                mf_weeks.add(ws)
                add("mon_fri", team, ws, f"week of {ws:%b %-d}: " + " + ".join(f"{d:%a}" for d in sorted(ds)))
            wk_end = [d for d in ds if d.weekday() >= 5]
            n_weekday = sum(d.weekday() < 5 for d in ds)
            if wk_end and not n_weekday:
                for d in wk_end:
                    add("weekend_first", team, d, f"{d:%a %b %-d}")
            if ws in lead_in and n_weekday < 2:  # Dec 9, 2026: fine on top of two weekday practices
                for d in wk_end:
                    add("lead_in", team, d, f"{d:%a %b %-d}")
        for ws in sorted(mf_weeks):
            if ws + timedelta(days=7) in mf_weeks:
                add("mon_fri_repeat", team, ws, f"weeks of {ws:%b %-d} and {ws + timedelta(days=7):%b %-d}")
        for d in days:
            nxt = d + timedelta(days=1)
            if nxt not in dayset:
                continue
            three = nxt + timedelta(days=1) in dayset or d - timedelta(days=1) in dayset
            if d.weekday() in (4, 6):  # Fri -> Sat, Sun -> Mon
                # Dec 9, 2026: Sun -> Mon is fine in a 3-practice week, unless it's 3 days in a row
                if d.weekday() == 6 and len(by_week.get(week_start(d), [])) >= 3 and not three:
                    continue
                add("weekend_next_to_weekday", team, d, f"{d:%a %b %-d} and {nxt:%a %b %-d}"
                    + (" (3 days in a row)" if three else ""))
                continue
            if not three and len(by_week.get(week_start(d), [])) >= 3 and week_start(d) == week_start(nxt):
                continue  # Dec 9, 2026: a 3-practice week can have two days in a row
            add("thu_fri" if d.weekday() == 3 else "back_to_back", team, d,
                f"{d:%a %b %-d} and {nxt:%a %b %-d}" + (" (3 days in a row)" if three else ""))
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
            if any(tn.kind == "local" and tn.start <= d <= tn.end for tn in tournaments):
                add("local_day", team, d, f"{d:%a %b %-d} {s}")
            if str(getattr(r, "paired", "") or "").startswith("3 teams"):
                add("paired", team, d, f"{d:%a %b %-d} {s}")
    for coach, ws, txt in missed_back_to_backs(a, start, end):
        add("missed_b2b", coach, ws, txt)
    out = pd.DataFrame(rows, columns=cols)
    return out


def missed_back_to_backs(assignments: pd.DataFrame, start: date | None = None, end: date | None = None):
    """(coach, week, what) for each coach-week with 2+ sessions on different days and none of them back
    to back with another of that coach's sessions (Dec 8, 2026). Sessions are the coach's team practices
    and the programs they run."""
    from .config import SLOT_TIMES, near_back_to_back
    a = assignments
    if not len(a) or "coach" not in a.columns:
        return []
    if start is not None:
        a = a[(a["date"] >= start) & (a["date"] <= end)]
    a = a.drop_duplicates(subset=["date", "slot", "name"])
    sess: dict[str, set] = {}
    for r in a.itertuples():
        if r.slot not in SLOT_TIMES:
            continue
        for c in str(r.coach or "").split(";"):
            c = c.strip()
            if c and c.lower() != "nan":
                sess.setdefault(c, set()).add((r.date, r.slot, str(r.name)))
    out = []
    for c, ss in sess.items():
        by_week: dict[date, list] = {}
        for x in ss:
            by_week.setdefault(week_start(x[0]), []).append(x)
        for ws, xs in sorted(by_week.items()):
            if len({x[0] for x in xs}) < 2 or len({x[2] for x in xs}) < 2:
                continue  # one day, or just one team's own practices (never on the same day anyway)
            # only two different things (teams or programs) on different days could have been paired
            if not any(x[2] != y_[2] and x[0] != y_[0] for x in xs for y_ in xs):
                continue
            paired = any(x[0] == y_[0] and x != y_ and near_back_to_back(x[1], y_[1]) for x in xs for y_ in xs)
            if paired:
                continue
            txt = ", ".join(f"{n} {d:%a %-m/%-d} {s}" for d, s, n in sorted(xs))
            out.append((c, ws, f"week of {ws:%b %-d}: {txt}"))
    return out


def share_345(assignments: pd.DataFrame, teams=()) -> pd.DataFrame:
    """3:45s per young team (12s-14s), most first: is the early slot shared evenly?"""
    pr = assignments[(assignments["kind"] == "Practice")] if len(assignments) else assignments
    young = sorted(t.name for t in teams if t.age <= 14)
    n = pr[pr["slot"] == "3:45"].groupby("name").size() if len(pr) else pd.Series(dtype=int)
    return (pd.DataFrame({"team": young, "at_3_45": [int(n.get(t, 0)) for t in young]})
            .sort_values(["at_3_45", "team"], ascending=[False, True]).reset_index(drop=True))
