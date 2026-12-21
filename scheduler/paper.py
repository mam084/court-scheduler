"""Printed weeks in the club's paper layout.

Like the hand-written sheets on the board: each week is two landscape
pages (courts 1-4, then courts 5-7 and the practice court), days Sun-Sat
across, and every court box lists every timeslot of that day as its own
line: filled in where something is booked, a blank line to write on where
it's open. The day's header carries tournaments and closures, and the
second page can end with the day's practice counts and the week's total (SHOW_COUNTS)
against what the teams need.
"""

from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd

from .config import (
    COURTS,
    DAYS,
    PRACTICE_COURT,
    SLOT_TIMES,
    WEEK_ORDER,
    WEEKDAY_KEYS,
    WEEKEND_KEYS,
    is_custom_slot,
    team_is_boys,
    week_start,
)
from .closures import holiday_name
from .hours import clock, short_label, slot_span
from .labels import label_of, with_labels

HALVES = [([1, 2, 3, 4], "Courts 1–4"), ([5, 6, 7, PRACTICE_COURT], "Courts 5–7 & practice court")]
PRINT_ORDER = {c: i for i, c in enumerate(c for cs, _ in HALVES for c in cs)}

# Time labels as the club writes them.
LABEL = {"3:30": "3:30-4:30", "4:30": "4:30-5:30", "3:45": "3:45-5:30", "5:30": "5:30-7:20", "7:20": "7:20-9:10",
         "7:20s": "7:20-8:30",
         "9AM": "9-11", "11AM": "11-1", "1PM": "1-3", "3PM": "3-5", "5PM": "5-7", "7PM": "7-9"}

CSS = """<style>
body { font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif; margin: 24px; color: #1f2329;
       background: #fff; }
h1 { font-size: 20px; margin: 0 0 4px; }
.cs-sub { color: #5b6475; font-size: 13px; margin-bottom: 8px; }
.cs-tip { background: #eef1f6; border-radius: 6px; padding: 8px 12px; font-size: 13px; }
.cs-week { box-sizing: border-box; overflow: hidden; padding-top: 14px; }
.cs-week h2 { font-size: 15px; margin: 0 0 3px; font-weight: 600; letter-spacing: .5px; }
.cs-week h2 span { font-weight: 400; color: #5b6475; font-size: 12px; letter-spacing: 0; }
.pp { border-collapse: collapse; width: 100%; table-layout: fixed; font-size: 13px; }
.pp th, .pp td { border: 1px solid #555; vertical-align: top; }
.pp th { font-weight: 500; font-size: 14px; padding: 1px 4px; background: #fff; }
.pp th.ct { width: 40px; }
.pp td.ct { font-weight: 600; text-align: center; vertical-align: middle; font-size: 14px; }
.pp .dh { text-align: left; height: 34px; }
.pp .dh .num { display: inline-block; border: 1px solid #555; min-width: 20px; padding: 0 3px; font-size: 14px; }
.pp .dh .note { display: block; font-size: 12.5px; font-weight: 600; margin-top: 2px; line-height: 1.2; }
/* The practice times sit at the bottom of each box (7:20 last). Above them on a weekday is
   blank space to write in privates and anything else happening during the day; whatever's already booked
   before the first practice (a private, a local tournament) is printed there. */
.pp td.box { padding: 0 0 2px; text-align: left; vertical-align: bottom; }
.wi { min-height: 50px; display: flex; flex-direction: column; justify-content: flex-start; padding: 2px 4px 1px; }
.wi .sl { background: #fff; border-bottom: none; padding: 0 2px; margin: 0 -2px 2px; }
/* Nov 2026: no line between the write-in space and the first practice time; it just runs on. */
.slots { background: #fff; padding: 0 4px; }
.sl { border-bottom: 1px dotted #9aa0aa; }
.slots .sl:last-child { border-bottom: none; }
/* Nov 18, 2026: bigger, more readable names and times; the boxes' spare space pays for it, so a week
   still prints on its two pages at about the same size. */
.ln { display: flex; gap: 3px; line-height: 18px; min-height: 19px; padding-top: 1px; box-sizing: border-box; }
.ln .t { flex: 0 0 auto; color: #555b66; font-size: 12.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ln .w { flex: 1 1 0; min-width: 0; font-weight: 600; font-size: 17px; letter-spacing: -.1px; text-align: right;
        overflow-wrap: break-word; }
.wk .ln { min-height: 20px; padding-top: 1px; }
.pp td.box.wkb { padding: 4px 5px 2px; }
.ln .w small { font-weight: 400; color: #555; font-size: 12px; }
.pv .ln .w { font-weight: 500; font-style: italic; font-size: 14px; }
/* Nov 2026: a local tournament blocks out the times it takes on each of its courts (like the color
   view), in black and white: an outlined block in place of those times. Nov 30, 2026: only its name
   band is hatched; the rest of the block is blank, with room around it, to write in what happens if it
   ends early. */
/* Dec 8, 2026: not a box any more, just its name where its times would be (and no end time: it
   isn't known ahead), with the blank room below to write in. */
.tnb { margin: 5px 2px 6px; box-sizing: border-box; background: #fff;
       display: flex; flex-direction: column; text-align: center; }
.tnb .tnb-in { padding: 3px 4px; }
.tnb .tnb-wr { flex: 1 1 auto; min-height: 16px; }
.tnb b { display: block; font-size: 14px; line-height: 1.15; overflow-wrap: break-word; background: #fff;
         padding: 0 2px; }
.tnb small { display: block; font-size: 10.5px; letter-spacing: .3px; text-transform: uppercase; color: #333;
             background: #fff; padding: 0 2px; margin: 0 auto 1px; }
/* Circled marks, like on the board: a program's session numbers, LAST, a local tournament's number. */
.last { display: inline-block; border: 1.4px solid #1f2329; border-radius: 999px; padding: 0 4px; margin-left: 3px;
        font-size: 11.5px; font-weight: 700; line-height: 14px; letter-spacing: .4px; vertical-align: 1px; }
.tn .ln .w { letter-spacing: .2px; }
td.off { background: repeating-linear-gradient(45deg,#f4f4f4,#f4f4f4 6px,#e8e8e8 6px,#e8e8e8 12px); color: #666;
         text-align: center; vertical-align: middle; font-style: italic; font-size: 11px; }
td.out { background: #f3f3f3; }
.pp tr.pc td { border-top: 2px solid #222; }
/* Dec 21, 2026: conference rooms, a short row under the practice court (only weeks that have some) */
.pp tr.rooms td { border-top: 2px solid #222; padding: 1px 4px; font-size: 12px; line-height: 15px; }
.pp tr.rooms td.ct { font-size: 11px; letter-spacing: .3px; }
.pp tr.rooms .rm b { font-weight: 600; }
.foot td { border: none !important; font-size: 11px; text-align: center; padding-top: 3px; color: #333; }
.foot td b { font-size: 13px; }
@page { size: landscape; margin: 0.35in; }
@media print {
  body { margin: 0; } h1, .cs-tip, .cs-sub { display: none; }
  .cs-week { break-after: page; break-inside: avoid; padding-top: 0; }
  .cs-week:last-child { break-after: auto; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
</style>"""


def _txt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    v = str(v).strip()
    return "" if v.lower() in ("nan", "none") else v


def last_sessions(locals_) -> set[tuple[str, date]]:
    """(program, date) of each locals program's last session: the last day it runs (by its dates,
    skipping cancelled sessions), across all its days and times."""
    last: dict[str, date] = {}
    for lp in locals_ or []:
        if not lp.ranges:
            continue  # no end date: no last session
        d = max(b for _, b in lp.ranges)
        lo = min(a for a, _ in lp.ranges)
        while d >= lo and not lp.runs_on(d):
            d -= timedelta(days=1)
        if d >= lo and (lp.name not in last or d > last[lp.name]):
            last[lp.name] = d
    return set(last.items())


def numbered_by_session(lp) -> bool:
    """Programs the sheet numbers session by session (Jump Start). Dec 14, 2026: Volley Up (JSVU) runs in
    sessions too, but the sheet marks it like any other program: its first two practices and LAST."""
    if not lp.sessions:
        return False
    return not ("volley up" in _name_key(lp.name) or _name_key(lp.short or "") == "jsvu")


def session_marks(locals_, closures=None) -> dict:
    """(Locals row, date) -> what the sheet writes after a session program's name: ' #9' and a circled 1
    on a session's first meeting, then the meeting's number circled (Jump Start, Nov 2026)."""
    from .data import session_meetings
    out = {}
    numbered = [lp for lp in locals_ or [] if numbered_by_session(lp)]
    for key, (num, k, _m) in session_meetings(numbered, closures).items():
        out[key] = (f" #{html.escape(num)}" if k == 1 else "") + _circle(k)
    return out


def _circle(x) -> str:
    return f'<span class="last">{html.escape(str(x))}</span>'


def _name_key(name: str) -> str:
    return " ".join(str(name).lower().split())


def numbers_every_session(name: str) -> bool:
    """Programs whose every session is numbered on the sheet (Open Gym, Nov 2026); other locals programs
    number only their first two."""
    return "open gym" in _name_key(name)


def print_key(lp) -> str:
    """Which program a row is on the paper sheet: its printout shorthand (or its name). Dec 14, 2026: an
    LHS row that takes Volley Up's courts at 8:20 on Fridays is part of the usual Friday LHS."""
    return _name_key(lp.short) if (lp.short or "").strip() else _name_key(lp.name)


def program_seasons(locals_, by_print: bool = False) -> list[tuple[str, list]]:
    """Each program's rows (by name, or with by_print by what the sheet calls it), split into seasons the
    way the Programs tab does it: rows whose dates overlap are one season, so a fall and a spring "Boys
    Locals" are counted apart. Rows without dates are one group of their own."""
    by_name: dict[str, list] = {}
    for lp in locals_ or []:
        by_name.setdefault(print_key(lp) if by_print else lp.name, []).append(lp)
    out = []
    for name, lps in by_name.items():
        groups: list[list] = []  # [rows, first day, last day]
        for lp in sorted((x for x in lps if x.ranges), key=lambda x: min(a for a, _ in x.ranges)):
            a, b = min(a for a, _ in lp.ranges), max(b for _, b in lp.ranges)
            if groups and a <= groups[-1][2]:
                groups[-1][0].append(lp)
                groups[-1][2] = max(groups[-1][2], b)
            else:
                groups.append([[lp], a, b])
        out += [(name, g[0]) for g in groups]
        if any(not x.ranges for x in lps):
            out.append((name, [x for x in lps if not x.ranges]))
    return out


def _meetings(lps, closures) -> list[date]:
    """Every day a season of a program meets (cancelled sessions, skipped holidays and closures don't count)."""
    if not all(lp.ranges for lp in lps):
        return []
    d, end = min(a for lp in lps for a, _ in lp.ranges), max(b for lp in lps for _, b in lp.ranges)
    out = []
    while d <= end:
        if d not in closures and any(lp.runs_on(d) for lp in lps):
            out.append(d)
        d += timedelta(days=1)
    return out


def program_marks(locals_, closures=None) -> dict:
    """(Locals row, date) -> the marks the sheet writes after a program's name (Nov 2026):
    - Jump Start and other programs in sessions: ' #9' on a session's first meeting, every meeting's
      number circled;
    - Volley Up (Dec 14, 2026): ' #1' and a circled 1 on each session's first meeting, a circled 2 on its
      second (Monday and Friday counted together), nothing after;
    - Open Gym: every session's number circled, in order;
    - every other program: its first two sessions circled 1 and 2;
    and a circled LAST on the last session of everything not in numbered sessions. A program's days and
    times are counted together, from its first day (not the first day printed)."""
    closures = closures or {}
    out = dict(session_marks(locals_, closures))
    for name, lps in program_seasons(locals_, by_print=True):
        if any(numbered_by_session(lp) for lp in lps):
            continue  # numbered by session above
        days = _meetings(lps, closures)
        sess = next((lp.sessions for lp in lps if lp.sessions), None)
        for k, d in enumerate(days, 1):
            if sess:  # Volley Up: per session, its first two meetings across all its days
                num, a, _b = next(((n, a, b) for n, a, b in sess if a <= d <= b), (None, None, None))
                j = sum(1 for x in days if a is not None and a <= x <= d)
                mark = (f" #{html.escape(num)}" if j == 1 else "") + _circle(j) if num and j <= 2 else ""
            else:
                mark = _circle(k) if (k <= 2 or numbers_every_session(name)) else ""
            if k == len(days):
                mark += _circle("LAST")
            if mark:
                for lp in lps:
                    if lp.runs_on(d):
                        out[lp.row, d] = mark
    return out


def tournament_marks(tourns, locals_=None) -> dict[int, str]:
    """id() of each local tournament -> its circled number in its program (Nov 2026: 1st, 2nd, 3rd of
    the program's tournaments, by date), or a circled 1 and a circled ONLY for a program's one and only
    tournament. A program with seasons (fall and spring) counts each season's apart: a tournament goes
    with the season nearest its date. Tournaments without a program go by name."""
    spans: dict[str, list] = {}
    for name, lps in program_seasons(locals_):
        if all(lp.ranges for lp in lps):
            spans.setdefault(_name_key(name), []).append(
                (min(a for lp in lps for a, _ in lp.ranges), max(b for lp in lps for _, b in lp.ranges)))
    groups: dict[tuple, list] = {}
    for tn in tourns or []:
        if tn.kind != "local":
            continue
        key = _name_key(tn.program or tn.name)
        season = 0
        if len(spans.get(key, [])) > 1:
            ss = spans[key]
            season = min(range(len(ss)), key=lambda i: 0 if ss[i][0] <= tn.start <= ss[i][1]
                         else min(abs((tn.start - ss[i][0]).days), abs((tn.start - ss[i][1]).days)))
        groups.setdefault((key, season), []).append(tn)
    out = {}
    for g in groups.values():
        if len(g) == 1:
            out[id(g[0])] = ONLY_MARK
            continue
        for k, tn in enumerate(sorted(g, key=lambda t: (t.start, t.end)), 1):
            out[id(tn)] = _circle(k)
    return out


_TEAM_LABELS: dict[str, str] = {}  # the print's team labels (name -> S14-B), set by paper_weeks_html


def boys_label(tn) -> str:
    """A tournament's printed label, saying Boys on a boys one (Nov 30, 2026, paper only):
    "B14L Boys Local Tourney"; a travel one all of whose teams are boys teams, "Vegas (boys travel)"."""
    if tn.kind == "local":
        lab = tn.label()
        if (getattr(tn, "side", "") or "") != "Boys" or "boy" in lab.lower():
            return lab
        return lab.replace(" Local Tourney", " Boys Local Tourney") if lab.endswith(" Local Tourney") \
            else f"Boys {lab}"
    boys = bool(tn.teams) and all(team_is_boys(tn.club, n) for n in tn.teams)
    # Dec 8, 2026: no "travel" on it any more; a boys one still says boys.
    lab = f"{tn.name}{' (boys)' if boys and 'boy' not in tn.name.lower() else ''}"
    # Dec 9, 2026: no need to say which teams when the name already does ("12s/13s Event 1"), only who
    # of those ages isn't going
    covered = _named_ages_cover(tn)
    if covered is not None:
        return lab + (f" · no {', '.join(covered)}" if covered else "")
    if len(tn.teams) == 1:  # Dec 2026: one team going, so say which (club-style, like the courts: S14-B)
        from .labels import short_label as _team_short
        n_ = tn.teams[0]
        lab = f"{_TEAM_LABELS.get(n_) or _team_short(n_)} · {lab}"
    elif len(tn.teams) > 1 and _ALL_TEAMS:  # Dec 8, 2026: which of our teams are going, in short
        lab = f"{tn.name} · {teams_summary(tn.teams, _ALL_TEAMS)}"
    return lab


_ALL_TEAMS: list = []  # every club team as (name, club, age), set by paper_weeks_html


def _named_ages_cover(tn):
    """When a travel tournament's name gives the ages of every team going ("15s Event 1", "12s/13s
    Event 1", "14/13 Tournament 2"): the labels of the club's teams of those ages (same side) that
    aren't going, else None."""
    import re
    from .labels import short_label as _team_short
    named = {int(a) for a in re.findall(r"(?<!\d)(1\d)(?:s|u|U)?(?!\d)", tn.name)}
    if not named or not tn.teams:
        return None
    ages = {n: a for n, _, a in _ALL_TEAMS}
    going_ages = {ages.get(n) for n in tn.teams}
    if None in going_ages or not going_ages <= named:
        return None
    sides = {team_is_boys(c, n) for n, c, _ in _ALL_TEAMS if n in tn.teams}
    left = [n for n, c, a in _ALL_TEAMS if a in going_ages and team_is_boys(c, n) in sides and n not in tn.teams]
    return [_TEAM_LABELS.get(n) or _team_short(n) for n in left]


def teams_summary(going, all_teams) -> str:
    """Which of the club's teams go to a tournament, in short (Dec 8, 2026): whole age groups as
    ranges, with the teams left out ("15s–17s, no 16-E") and odd teams by name ("14-A"); the side
    ("girls"/"boys") only where the other side has teams at those ages too.
    all_teams: (name, club, age) for every club team."""
    from .labels import short_label as _team_short
    going = set(going)

    def lab(n):
        return _TEAM_LABELS.get(n) or _team_short(n)
    sides: dict[bool, dict[int, list]] = {}
    for n, club, age in all_teams:
        sides.setdefault(team_is_boys(club, n), {}).setdefault(int(age), []).append(n)
    parts = []
    for boys in (False, True):
        ages = sides.get(boys, {})
        if not any(n in going for ns in ages.values() for n in ns):
            continue
        whole, singles, without = [], [], []
        for age in sorted(ages):
            ns = ages[age]
            g = [n for n in ns if n in going]
            if not g:
                continue
            if len(g) == len(ns) or (len(ns) >= 3 and len(g) * 2 > len(ns)):
                whole.append(age)
                without += [n for n in ns if n not in going]
            else:
                singles += g
        other = sides.get(not boys, {})
        runs, run = [], []
        for a in whole:
            if run and a != run[-1] + 1:
                runs.append(run)
                run = []
            run.append(a)
        if run:
            runs.append(run)
        bits = [lab(n) for n in singles]
        for r in runs:
            txt = f"{r[0]}s" if len(r) == 1 else f"{r[0]}s–{r[-1]}s"
            if boys:  # Dec 9, 2026: a boys one still says boys; girls ones don't say girls
                txt += " boys"
            bits.append(txt)
        bits += [f"no {lab(n)}" for n in without]
        parts.append(", ".join(bits))
    return "; ".join(parts)


def _tourn_names(here: list, tmarks: dict) -> list[str]:
    """Local tournaments' labels ("B14L Local Tourney") with their marks; the same label twice once."""
    names: dict[str, list] = {}
    shown: dict[str, str] = {}
    for tn in here:
        k = _name_key(tn.label())
        shown.setdefault(k, boys_label(tn))
        m = tmarks.get(id(tn), "")
        if m and m not in names.setdefault(k, []):
            names[k].append(m)
        names.setdefault(k, [])
    return [html.escape(shown[k]) + "".join(names[k]) for k in shown]


def only_tournaments(tourns) -> set[int]:
    """id() of each local tournament that is its program's one and only tournament (Nov 2026: the
    paper sheet marks it with a circled 1 and a circled ONLY). Tournaments without a program go by
    name; a multi-day tournament counts once."""
    by_prog: dict[str, list] = {}
    for tn in tourns or []:
        if tn.kind == "local":
            by_prog.setdefault((tn.program or tn.name).strip().lower(), []).append(tn)
    return {id(g[0]) for g in by_prog.values() if len(g) == 1}


ONLY_MARK = '<span class="last">1</span><span class="last">ONLY</span>'


def _what(r, local_coaches: bool, last: set | frozenset = frozenset()) -> str:
    """One booking as it's written on the sheet; a program's last session gets LAST circled."""
    name = html.escape(label_of(r))
    mark = r.get("pmark") if r["kind"] == "Local" else ""
    if isinstance(mark, str):  # its program's marks: "JS #9 (1)", "GHS (2)", "OG (5)", "(LAST)" (Nov 2026)
        name += mark
    elif r["kind"] == "Local" and (str(r["name"]), r["date"]) in last:  # program row unknown
        name += '<span class="last">LAST</span>'
    bits = []
    if r["kind"] == "Local" and local_coaches:
        who = " · ".join(c.strip() for c in _txt(r.get("coach")).split(";") if c.strip())
        if who:
            bits.append(html.escape(who))
    if _txt(r.get("paired")):
        bits.append("3 on 2")
    return name + (f" <small>({', '.join(bits)})</small>" if bits else "")


def _slot(label: str, what: str = "", cls: str = "", two: bool = True) -> str:
    """One timeslot. two=True: the time on one line and what's booked (or a blank to
    write on) on the next, using the box's full width. two=False: one line, time left."""
    c = f' class="sl {cls}"' if cls else ' class="sl"'
    if two:
        return (f'<div{c}><div class="ln"><span class="t">{label}</span></div>'
                f'<div class="ln"><span class="w">{what}</span></div></div>')
    return f'<div{c}><div class="ln"><span class="t">{label}</span><span class="w">{what}</span></div></div>'


def _slot_start(slot) -> int:
    """Minutes from midnight a slot starts, for club times and programs' own hours alike."""
    try:
        return slot_span(slot)[0] if is_custom_slot(slot) else _start(slot)
    except Exception:  # noqa: BLE001
        return 24 * 60


def _start(slot: str) -> int:
    h, m = SLOT_TIMES[slot][0]
    return h * 60 + m


def _box(d: date, c: int, book: pd.DataFrame, tourns: list, privs: list, local_coaches: bool,
         block_days: set | frozenset = frozenset(), last: set | frozenset = frozenset(),
         only: dict | None = None) -> str:
    """Every timeslot of the day on court c, booked or blank. Weekends and
    block days (a school break's weekdays) list the 2-hour blocks."""
    weekend = d.weekday() >= 5 or d in block_days
    here = book[(book["date"] == d) & (book["court"] == c)] if len(book) else book
    by_slot: dict[str, list] = {}
    labels = dict(LABEL)
    holds = []  # practices with their own hours: (start, end, who), Nov 2026
    for _, r in (here.iterrows() if len(here) else []):
        by_slot.setdefault(r["slot"], []).append(_what(r, local_coaches, last))
        t0, t1 = r.get("t0"), r.get("t1")
        if t0 is not None and t1 is not None and not (isinstance(t0, float) and pd.isna(t0)):
            labels[r["slot"]] = short_label(int(t0), int(t1))  # its own hours on its line: "9-11:30"
            holds.append((int(t0), int(t1), html.escape(label_of(r)), r["slot"]))
        elif is_custom_slot(r["slot"]):  # a program at its own hours (1:30-4:30, Nov 20, 2026)
            a_, b_ = slot_span(r["slot"])
            labels[r["slot"]] = short_label(a_, b_)
            holds.append((a_, b_, html.escape(label_of(r)), r["slot"]))
    if weekend:
        slots = list(WEEKEND_KEYS)
    else:
        if by_slot.get("3:30") and by_slot.get("3:30") == by_slot.get("4:30"):
            # the same program both JumpStart hours (the usual case): one 3:30-5:30 slot
            by_slot["3:30"] = by_slot.pop("4:30")
            labels["3:30"] = "3:30-5:30"
        early = [s for s in ("3:30", "4:30") if s in by_slot]
        late = "7:20s" if "7:20s" in by_slot and "7:20" not in by_slot else "7:20"  # Volley Up's 7:20-8:30
        slots = (early if early and "3:45" not in by_slot else ["3:45"]) + ["5:30", late]
    slots += [s for s in by_slot if s not in slots]  # anything else booked
    # A club time the programs at their own hours fill end to end (Dec 2026: Volley Up 7:20-8:10, then
    # LHS 8:10-9:10, on the same courts): just those, not an empty 7:20 line as well. A gap of up to 15
    # minutes between them still counts as filled.
    own = sorted((a_, b_) for a_, b_, _w, s_ in holds if is_custom_slot(s_))
    if own:
        def filled(x):
            a_, b_ = slot_span(x)
            at = a_
            for o0, o1 in own:
                if o0 <= at + 15 and o1 > at:
                    at = max(at, o1)
            return at >= b_ - 15 and any(o0 < b_ and a_ < o1 for o0, o1 in own)
        slots = [x for x in slots if x in by_slot or is_custom_slot(x) or x not in SLOT_TIMES or not filled(x)]
    items = []  # (minutes, html)
    only = only or {}
    tn_here = [tn for tn in tourns if tn.kind == "local" and c in tn.courts and tn.covers(d)]
    tn_min = None
    if tn_here:  # a local tournament takes the court until 7 PM (or it ends early): one block in their place
        gone = [x for x in slots if any(tn.takes(x) for tn in tn_here) and x not in by_slot]
        if gone:
            tn_min = min(_start(x) for x in gone)
            # about as tall as the lines it replaces, so the times after it stay where they'd be
            # Dec 2026: plus one more line, to write in what happens if it ends early
            h = len(gone) * (24 if weekend else 39) - 11 + 24  # less its margin
            head = f"Local tournament{'s' if len(tn_here) > 1 else ''}"  # no end time (Dec 8, 2026)
            # its number only on the first of its courts (Nov 18, 2026); the day's header has it too
            firsts = {id(tn) for tn in tn_here
                      if c == min(tn.courts, key=lambda x: PRINT_ORDER.get(x, 99))}
            names = "".join(f"<b>{n}</b>" for n in _tourn_names(
                tn_here, {i: m for i, m in only.items() if i in firsts}))
            items.append((tn_min, f'<div class="tnb" style="min-height:{h}px"><div class="tnb-in"><small>{head}'
                                  f'</small>{names}</div><div class="tnb-wr"></div></div>'))
        slots = [x for x in slots if x not in gone]
    # Programs at their own hours one right after the other (Volley Up 7:20-8:20, then LHS 8:20-9:10 on
    # the same court). Dec 14, 2026: each on its own line, one under the other, with its own hours:
    # "7:20-8:20 JSVU", then "8:20-9:10 LHS" (in the space of one usual slot).
    chain_of, skip = {}, set()
    cust = sorted((x for x in slots if is_custom_slot(x) and x in by_slot), key=lambda x: slot_span(x)[0])
    i = 0
    while i < len(cust):
        run = [cust[i]]
        while i + 1 < len(cust) and 0 <= slot_span(cust[i + 1])[0] - slot_span(run[-1])[1] <= 15:
            i += 1
            run.append(cust[i])
        if len(run) > 1:
            chain_of[run[0]] = "".join(_slot(short_label(*slot_span(x)), " / ".join(by_slot[x]), "wk" if weekend
                                             else "", two=False) for x in run)
            skip.update(run[1:])
        i += 1
    for s in slots:
        if s in skip:
            continue
        if s in chain_of:
            items.append((_start(s), chain_of[s]))
            continue
        what = " / ".join(by_slot.get(s, []))
        if not what and s in SLOT_TIMES:  # a practice running into this time from the one before
            a_, b_ = slot_span(s)
            over = [f"{who} until {clock(e_, False)}" for s0_, e_, who, own in holds
                    if own != s and s0_ < b_ and a_ < e_]
            what = f"<small>{' / '.join(over)}</small>" if over else ""
        items.append((_start(s), _slot(labels.get(s, s), what, "wk" if weekend else "", two=not weekend)))
    for p in privs:
        if p["date"] == d and p["court"] == c:
            who = html.escape(p["coach"] + (f" · {p['team']}" if p.get("team") else ""))
            items.append((p["start"] + 0.5, _slot(html.escape(p["time"].replace(" ", "").lower()),
                                                  f"Private · {who}", "pv", two=False)))
    items.sort(key=lambda x: x[0])
    if weekend:  # the 2-hour blocks already cover the whole day
        return "".join(h for _, h in items)
    first = min([_start(s) for s in slots] + ([tn_min] if tn_min is not None else [])) if (slots or tn_min) \
        else 24 * 60
    early = "".join(h for m, h in items if m < first)
    rest = "".join(h for m, h in items if m >= first)
    return f'<div class="wi">{early}</div><div class="slots">{rest}</div>'


def no_program_days(locals_, short: str = "JS") -> set[date]:
    """Days a program would normally meet (one of its weekdays, between its first and last day) but
    doesn't: a cancelled session, a holiday, a week between sessions. Nov 30, 2026: the sheet says
    "No JS" on them. The program goes by its printout shorthand (or its name: "Jump Start")."""
    key = short.strip().lower()
    lps = [lp for lp in locals_ or [] if (lp.short or "").strip().lower() == key
           or (not lp.short and lp.name.strip().lower() == "jump start" and key == "js")
           or (not lp.short and "volley up" in _name_key(lp.name) and key == "jsvu")]
    spans = [x for lp in lps for a, b in lp.ranges for x in (a, b)]
    if not spans:
        return set()
    usual = [lp for lp in lps if len(lp.ranges) != 1 or lp.ranges[0][0] != lp.ranges[0][1]]
    days = {lp.day for lp in usual}
    out, d = set(), min(spans)
    while d <= max(spans):
        if DAYS[d.weekday()] in days and not any(lp.runs_on(d) for lp in lps):
            out.add(d)
        d += timedelta(days=1)
    return out


def _head(d: date, start: date, end: date, closures: dict, tourns: list, wd: str,
          only: dict | None = None, no_js: set | frozenset = frozenset(),
          no_vu: set | frozenset = frozenset()) -> str:
    """The day's name and date, with closures, holidays and day notes, "No JS" and travel tournaments
    under it. Local tournaments are only on their courts (Nov 30, 2026: not in the header)."""
    notes, only = [], only or {}
    if start <= d <= end:
        if d in closures:
            notes.append(html.escape(closures[d] or "Closed"))
        hol = holiday_name(d)
        if hol and hol != closures.get(d):  # holidays on their days (Nov 30, 2026)
            notes.append(f"<i>{html.escape(hol)}</i>")
        if d in no_js and d not in closures:
            notes.append("No JS")
        if d in no_vu and d not in closures:  # Dec 14, 2026: Volley Up's days off too
            notes.append("No JSVU")
        # a team's own local tourney (one it plays in) isn't on the court sheets (Dec 8, 2026)
        notes += [html.escape(boys_label(tn)) for tn in tourns
                  if tn.covers(d) and tn.kind != "local" and not getattr(tn, "team_local", False)]
    note = "".join(f'<span class="note">{n}</span>' for n in notes)
    return f'<th class="dh">{wd} <span class="num">{d.day}</span>{note}</th>'


# The practice counts under each day (and the week's total vs. needed) are off for now, until the
# club decides what they should show. Flip to True to bring them back.
SHOW_COUNTS = False


def _rooms_row(res: list, days: list[date]) -> str:
    """Dec 21, 2026: conference room reservations, one short line each ("6-7:15 Big · Remy"), in a row
    under the practice court. Only printed for a week that has some, so it costs no space otherwise."""
    from .rooms import SMALL
    from .rooms import clock as rclock

    def short(m: int) -> str:
        return rclock(m).replace(":00", "").replace(" AM", "a").replace(" PM", "")

    cells = []
    for d in days:
        here = sorted((r for r in res if r["date"] == d), key=lambda r: (r["start"], r["room"] != SMALL))
        cells.append("<td>" + "".join(
            f'<div class="rm">{short(r["start"])}-{short(r["end"])} <b>{html.escape(r["room"])}</b>'
            + (f' · {html.escape(r["who"])}' if r["who"] else "") + "</div>" for r in here) + "</td>")
    return f'<tr class="rooms"><td class="ct">ROOMS</td>{"".join(cells)}</tr>'


def _footer(book: pd.DataFrame, days: list[date], start: date, end: date, need: int | None,
            block_days: set | frozenset = frozenset()) -> str:
    """Team practices per day (and per weekday time), the week's total vs. what teams need."""
    pr = book[book["kind"] == "Practice"] if len(book) else book
    cells, total = [], 0
    for d in days:
        g = pr[pr["date"] == d] if len(pr) else pr
        n = len(g)
        total += n
        if not (start <= d <= end) or n == 0:
            cells.append("<td></td>")
            continue
        if d.weekday() < 5 and d not in block_days:
            per = " · ".join(str(int((g["slot"] == s).sum())) for s in WEEKDAY_KEYS)
            cells.append(f'<td><b>{n}</b><br><span title="3:45 · 5:30 · 7:20">{per}</span></td>')
        else:
            cells.append(f"<td><b>{n}</b></td>")
    end_cell = f"<b>{total}</b>" + (f" of {need} needed" if need else " practices")
    return f'<tr class="foot"><td>{end_cell}</td>{"".join(cells)}</tr>'


def paper_weeks_html(assignments: pd.DataFrame, start: date, end: date, closures: dict | None = None,
                     tournaments: list | None = None, title: str = "Court schedule", privates: list | None = None,
                     practice_counts: pd.DataFrame | None = None, local_coaches: bool = False,
                     block_days=None, locals_=None, all_teams=None, rooms: list | None = None) -> str:
    """Every week in the paper layout, ready to print (two landscape pages a week).
    block_days: weekdays run in 2-hour blocks (a school break). locals_: the locals programs, so each
    one's sessions get their circled numbers and LAST (program_marks), and local tournaments their
    number in the program (tournament_marks). rooms (Dec 21, 2026): conference room reservations
    (rooms.reservations); a week with any gets a short row under the practice court on its second page."""
    last = last_sessions(locals_)
    _ALL_TEAMS[:] = list(all_teams or [])  # (name, club, age): which teams go to a big tournament
    only = tournament_marks(tournaments, locals_)
    marks = program_marks(locals_, closures)
    no_js = no_program_days(locals_)
    no_vu = no_program_days(locals_, "JSVU")
    block_days = set(block_days or ())
    from .views import FIT_SCRIPT, PRINT_BUTTON
    closures = closures or {}
    tourns = list(tournaments or [])
    a = assignments if assignments is not None else pd.DataFrame(columns=["date", "court", "slot", "kind", "name"])
    if len(a):  # one row per local per court is how locals are stored already; practices are one row each
        a = a.drop_duplicates(subset=["date", "slot", "court", "name"])
    a = with_labels(a)  # short team labels (S14-B, 16-E), as on the club's handwritten sheets
    if len(a) and "label" in a.columns:  # the same labels for a travel tournament's one team (Dec 2026)
        pr_ = a[a["kind"] == "Practice"]
        _TEAM_LABELS.clear()
        _TEAM_LABELS.update(dict(zip(pr_["name"].astype(str), pr_["label"].astype(str))))
    if marks and len(a):
        from .gcal import program_row
        a = a.copy()
        rows_ = [program_row(r, locals_) if r["kind"] == "Local" else -1 for r in a.to_dict("records")]
        # None: the program row isn't known (falls back to LAST by name); "" for no marks
        a["pmark"] = [marks.get((w, r["date"]), "") if w >= 0 else None
                      for w, r in zip(rows_, a.to_dict("records"))]
    if len(a) and "pmark" in a:
        # Nov 18, 2026: a program's marks go only where it first appears that day (its first court in
        # print order: courts 1-4, then 5-7 and the practice court), not on every court it takes.
        # Dec 14, 2026: a program counts by what the sheet calls it (an 8:20 LHS on Volley Up's courts is
        # the usual Friday LHS), and its marks go on the court where it starts earliest that day (then print
        # order), on all its times there, so the 8:20 one on another court gets none.
        pkey = [_name_key(label_of(r)) for r in a.to_dict("records")]
        first: dict = {}
        for k, key, d, s_, c in zip(a["kind"], pkey, a["date"], a["slot"], a["court"]):
            o = (_slot_start(s_), PRINT_ORDER.get(c, 99))
            if k == "Local" and ((key, d) not in first or o < first[key, d]):
                first[key, d] = o
        keep = [k != "Local" or PRINT_ORDER.get(c, 99) == first.get((key, d), (0, None))[1]
                for k, key, d, c in zip(a["kind"], pkey, a["date"], a["court"])]
        a["pmark"] = [m if ok else "" for m, ok in zip(a["pmark"], keep)]
    need_by_week = {}
    if practice_counts is not None and len(practice_counts):
        need_by_week = practice_counts.groupby("week_of")["target"].sum().to_dict()
    parts = []
    ws = week_start(start)
    while ws <= end:
        days = [ws + timedelta(days=i) for i in range(7)]
        book = a[a["date"].map(week_start) == ws] if len(a) else a
        pv = [p for p in (privates or []) if week_start(p["date"]) == ws]
        month = f"{days[0]:%b %Y}" if days[0].month == days[-1].month else f"{days[0]:%b} – {days[-1]:%b %Y}"
        for i, (courts, label) in enumerate(HALVES):
            rows = ['<table class="pp"><thead><tr><th class="ct"></th>'
                    # tournaments go on the first page only (the second has room for the courts)
                    + "".join(_head(d, start, end, closures, tourns if i == 0 else [], wd, only, no_js, no_vu)
                              for d, wd in zip(days, WEEK_ORDER))
                    + "</tr></thead><tbody>"]
            for c in courts:
                cls = ' class="pc"' if c not in COURTS else ""
                cname = "PR CT" if c == PRACTICE_COURT else f"CT {c}"
                cells = []
                for d in days:
                    if not (start <= d <= end):
                        cells.append('<td class="out"></td>')
                    elif d in closures:
                        cells.append(f'<td class="off">{html.escape(closures[d] or "Closed")}</td>')
                    else:
                        kind = "wkb" if d.weekday() >= 5 or d in block_days else "day"
                        cells.append(f'<td class="box {kind}">'
                                     f'{_box(d, c, book, tourns, pv, local_coaches, block_days, last, only)}</td>')
                rows.append(f'<tr{cls}><td class="ct">{cname}</td>{"".join(cells)}</tr>')
            wk_rooms = [r for r in (rooms or []) if r["date"] in days and start <= r["date"] <= end]
            if i == len(HALVES) - 1 and wk_rooms:
                rows.append(_rooms_row(wk_rooms, days))
            if SHOW_COUNTS and i == len(HALVES) - 1:
                rows.append(_footer(book, days, start, end, need_by_week.get(ws), block_days))
            rows.append("</tbody></table>")
            parts.append(f'<section class="cs-week"><h2>{month} <span>· week of {ws:%b %-d} · {label} · '
                         f'{html.escape(title)}</span></h2>{"".join(rows)}</section>')
        ws += timedelta(days=7)
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>{CSS}</head><body>
{PRINT_BUTTON}
<h1>{html.escape(title)}</h1>
<div class="cs-sub">{start:%b %-d, %Y} – {end:%b %-d, %Y}</div>
<div class="cs-tip">To print or save as PDF: press <b>Print</b> (or Ctrl/Cmd + P).
Each week prints on two landscape pages
(courts 1–4, then courts 5–7 and the practice court). Every open time is a blank line to write in, and
the blank space above each weekday's practices is for privates and anything else during the day.</div>
{''.join(parts)}
{FIT_SCRIPT}
</body></html>"""
