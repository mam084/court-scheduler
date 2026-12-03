"""A day-by-day list of what's on (Dec 2026): coaches' My schedule, and the phone version of the
court view and calendar. Plain HTML lines, one per practice, program, tournament or private, so it
reads on a narrow screen."""

from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd

from scheduler.config import court_short
from scheduler.views import range_label


def _courts(cs) -> str:
    vals = sorted({court_short(c) for c in cs if str(c).strip() not in ("", "nan", "None")},
                  key=lambda x: (x == "P", int(x) if x.isdigit() else 99))
    if not vals:
        return ""
    if vals == ["P"]:
        return "Practice court"
    return ("Court " if len(vals) == 1 else "Courts ") + ", ".join(vals)


def _people(v) -> list[str]:
    return [p.strip() for p in str(v or "").split(";") if p.strip() and p.strip().lower() != "nan"]


def _slot_order(label: str) -> int:
    """Minutes after midnight of a time label's start ('5:30–7:20', '9AM–11AM', '3PM'), for sorting."""
    s = str(label).split("–")[0].strip().upper()
    pm = "PM" in s
    am = "AM" in s
    s = s.replace("AM", "").replace("PM", "").strip()
    try:
        h, m = (s.split(":") + ["0"])[:2]
        h, m = int(h), int(m)
    except ValueError:
        return 0
    if pm and h < 12 or not am and not pm and h < 9:
        h += 12
    return h * 60 + m


def _line(time: str, what: str, sub: str, cls: str) -> str:
    return (f'<div class="cs-item {cls}"><span class="cs-t">{html.escape(time)}</span>'
            f'<span><b>{html.escape(what)}</b>' + (f'<br><span class="cs-sub">{html.escape(sub)}</span>' if sub else "")
            + "</span></div>")


def items(assignments: pd.DataFrame | None, first: date, last: date, only: set | None = None,
          tournaments=(), privates=(), show_programs: bool = True) -> dict[date, list[tuple]]:
    """What's on each day from first to last: {day: [(sort, html, kind, extra)]}. `only` keeps the
    practices of those teams and what those coaches work (None: everything). extra is
    (team, date, slot) for a practice, else None."""
    out: dict[date, list[tuple]] = {}

    def keep(names: list[str]) -> bool:
        return only is None or bool(set(names) & only)

    a = assignments if assignments is not None else pd.DataFrame(columns=["date", "kind"])
    if len(a):
        a = a[a["date"].map(lambda d: first <= d <= last)]
    for (d, slot, kind, name), g in (a.groupby(["date", "slot", "kind", "name"], sort=False) if len(a) else []):
        r = g.iloc[0]
        coaches = _people(r.get("coach"))
        practice = kind == "Practice"
        if not practice and not show_programs:
            continue
        if not keep([name] + coaches):
            continue
        sub = " · ".join(x for x in (_courts(g["court"]), ", ".join(coaches)) if x)
        if practice:
            cls = "cs-girls" if str(r.get("club")) == "Girls" else "cs-boys" if str(r.get("club")) == "Boys" else ""
            extra = (name, d, slot)
            if str(r.get("paired") or "").strip() not in ("", "nan"):
                sub += " · shares courts (3 on 2)"
        else:
            cls = "cs-tourn" if "ourn" in str(kind) else "cs-prog"
            extra = None
        lab = str(r.get("slot_label") or slot)
        out.setdefault(d, []).append((_slot_order(lab), _line(lab, name, sub, cls), kind, extra))

    for t in tournaments or []:
        names = list(getattr(t, "teams", []) or []) + list(getattr(t, "coaches", []) or [])
        if only is not None and not (set(names) & only):
            continue
        d = max(t.start, first)
        while d <= min(t.end, last):
            where = "Travel tournament" if t.kind == "travel" else "Local tournament"
            sub = ", ".join(t.teams) if t.teams else ""
            out.setdefault(d, []).append((-1, _line("All day" if t.kind == "travel" else "Tournament",
                                                    t.name, f"{where}" + (f" · {sub}" if sub else ""), "cs-tourn"),
                                          "Tournament", None))
            d += timedelta(days=1)

    for p in privates or []:
        if not (first <= p["date"] <= last):
            continue
        if only is not None and not ({p.get("coach"), p.get("team")} & only):
            continue
        who = " · ".join(x for x in (p.get("what") or "Private", p.get("player") or "") if x)
        out.setdefault(p["date"], []).append(
            (p["start"], _line(f"{p['time']}–{p['end_label']}", who,
                               " · ".join(x for x in (_courts([p.get("court")]), p.get("coach")) if x), "cs-priv"),
             "Private", None))
    for d in out:
        out[d].sort(key=lambda x: x[0])
    return out


def day_head(d: date, today: date | None = None, note: str = "") -> str:
    when = "Today · " if today and d == today else "Tomorrow · " if today and d == today + timedelta(days=1) else ""
    return (f'<div class="cs-day">{when}{d:%a %b %-d}'
            + (f' <small>· {html.escape(note)}</small>' if note else "") + "</div>")


def html_list(by_day: dict[date, list[tuple]], first: date, last: date, empty_days: bool = False,
              today: date | None = None, notes: dict | None = None) -> str:
    """The whole list as one block of HTML."""
    notes = notes or {}
    parts = []
    d = first
    while d <= last:
        rows = by_day.get(d, [])
        if rows or empty_days or d in notes:
            parts.append(day_head(d, today, notes.get(d, "")))
            parts += [h for _, h, _, _ in rows] or ['<div class="cs-item cs-note">Nothing scheduled</div>']
        d += timedelta(days=1)
    if not parts:
        return f'<div class="cs-item cs-note">Nothing on {range_label(first, last)}.</div>'
    return "".join(parts)
