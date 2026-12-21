"""Conference room reservations (Dec 2026).

The club has two conference rooms, a small one and a big one. A reservation is
a room, a date and any start and end time (5-minute steps, any length), who
it's for and a note. They live in the Rooms sheet (data.COLUMNS["Rooms"]) and
touch nothing else: not the schedule, the calendar, the court view or Google
Calendar. Two reservations of the same room can't overlap; back to back is fine.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from .data import blank, parse_clock, to_date

SMALL, BIG = "Small", "Big"
ROOMS = [SMALL, BIG]
ROOM_LABELS = {SMALL: "Small conference room", BIG: "Big conference room"}


def clock(minutes: int) -> str:
    """Minutes after midnight as '3:45 PM'."""
    h, m = divmod(int(minutes), 60)
    return f"{(h - 1) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}"


def span(start: int, end: int) -> str:
    """'6–7:15 PM', '11 AM–1 PM': short, with AM/PM once when both ends share it."""
    a, b = clock(start).replace(":00", ""), clock(end).replace(":00", "")
    if a[-2:] == b[-2:]:
        a = a[:-3]
    return f"{a}–{b}"


def length(minutes: int) -> str:
    """A length as '1 hr 30 min', '45 min', '2 hr'."""
    h, m = divmod(int(minutes), 60)
    return " ".join(p for p in (f"{h} hr" if h else "", f"{m} min" if m else "") if p) or "0 min"


def _room(v) -> str | None:
    s = str(v or "").strip().lower()
    if s.startswith(("small", "s")):
        return SMALL
    if s.startswith(("big", "b", "large", "l")):
        return BIG
    return None


def _minutes(v) -> int | None:
    """'3:45 PM', '15:45', '9 AM' as minutes after midnight (None if unreadable)."""
    if blank(v):
        return None
    try:
        h, m = parse_clock(str(v))
    except (ValueError, TypeError):
        return None
    return h * 60 + m


def reservations(df: pd.DataFrame | None) -> list[dict]:
    """The readable rows of the Rooms sheet, in date and time order. Each keeps its row number."""
    out = []
    if not isinstance(df, pd.DataFrame):
        return out
    for i, r in df.reset_index(drop=True).iterrows():
        room, s, e = _room(r.get("room")), _minutes(r.get("start")), _minutes(r.get("end"))
        try:
            d = to_date(r.get("date"))
        except (ValueError, TypeError):
            d = None
        if room is None or d is None or s is None or e is None or e <= s:
            continue
        out.append({"row": i, "room": room, "date": d, "start": s, "end": e,
                    "who": "" if blank(r.get("who")) else str(r.get("who")).strip(),
                    "note": "" if blank(r.get("note")) else str(r.get("note")).strip()})
    return sorted(out, key=lambda x: (x["date"], x["start"], ROOMS.index(x["room"])))


def clashes(res: list[dict], room: str, day: date, start: int, end: int, skip_row: int | None = None) -> list[dict]:
    """Reservations of `room` on `day` that overlap start-end (touching ends don't count)."""
    return [r for r in res if r["room"] == room and r["date"] == day and r["row"] != skip_row
            and r["start"] < end and start < r["end"]]


def row(room: str, day: date, start: int, end: int, who: str = "", note: str = "") -> dict:
    """A new Rooms sheet row."""
    return {"room": room, "date": f"{day:%m/%d/%Y}", "start": clock(start), "end": clock(end),
            "who": who.strip(), "note": note.strip()}


def describe(r: dict) -> str:
    return (f"{ROOM_LABELS[r['room']]}, {r['date']:%a %b %-d} {clock(r['start'])}–{clock(r['end'])}"
            + (f" ({r['who']})" if r["who"] else ""))
