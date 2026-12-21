"""Rooms: reserve the small or big conference room for any stretch of time (Dec 2026).

Reservations are kept with the club's other tables (the Rooms sheet) but stay off
the schedule, the court view, the calendar and Google Calendar. Scheduling admins book
straight away; coaches send a request (Dec 20, 2026) that an admin approves on Requests.
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pandas as pd
import streamlit as st

from scheduler import clock as today_clock
from scheduler import rooms as rm
from scheduler.data import COLUMNS
from ui.common import plural
from ui.edits import submit_request
from ui.state import S

_STEP = timedelta(minutes=5)


def _mins(t: time) -> int:
    return t.hour * 60 + t.minute


def _table(inp) -> pd.DataFrame:
    df = getattr(inp, "rooms", None)
    return df if isinstance(df, pd.DataFrame) else pd.DataFrame(columns=COLUMNS["Rooms"])


def render():
    """Rooms section."""
    inp, VIEWER, CAN = S.inp, S.VIEWER, S.CAN
    res = rm.reservations(_table(inp))
    if CAN:
        st.markdown("Reserve the **small** or **big conference room** for any length of time. "
                    "Reservations stay here: they don't go on the schedule or any calendar.")
    else:
        st.markdown("Ask for the **small** or **big conference room** for any length of time. A scheduling admin "
                    "approves it, and you'll get an email either way. Below are the times already taken.")
    if st.session_state.pop("rm_clear", False):  # just booked: start the form over
        for k in ("rm_start", "rm_end", "rm_note"):
            st.session_state.pop(k, None)

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.6, 1.2, 1, 1], vertical_alignment="bottom")
        room = c1.radio("Room", rm.ROOMS, format_func=rm.ROOM_LABELS.get, horizontal=True, key="rm_room")
        day = c2.date_input("Date", value=today_clock.today(), format="MM/DD/YYYY", key="rm_date")
        t_start = c3.time_input("Start", value=time(18, 0), step=_STEP, key="rm_start",
                                help="Any time: type it in (like 6:15 PM) or pick from the list.")
        t_end = c4.time_input("End", value=time(19, 0), step=_STEP, key="rm_end",
                              help="Any time after the start, for as long as you need the room.")
        start, end = _mins(t_start), _mins(t_end)
        who_default = VIEWER.who.label if VIEWER and VIEWER.who else ""
        c1, c2 = st.columns(2)
        who = c1.text_input("Reserved for", value=who_default, key="rm_who", placeholder="Who's using the room")
        note = c2.text_input("Note (optional)" if CAN else "What it's for (optional)", key="rm_note",
                             placeholder="e.g. parent meeting")

        problem = None
        if end <= start:
            problem = "The end time has to be after the start time."
        elif day < today_clock.today():
            problem = "That date has already passed."
        clash = [] if problem else rm.clashes(res, room, day, start, end)
        if clash:
            other = rm.BIG if room == rm.SMALL else rm.SMALL
            free = not rm.clashes(res, other, day, start, end)
            problem = ("Already reserved then: " + "; ".join(rm.describe(r) for r in clash) + "."
                       + (f" The {rm.ROOM_LABELS[other].lower()} is free." if free else ""))
        if problem:
            st.error(problem)
        else:
            st.caption(f"{rm.ROOM_LABELS[room]} · {day:%a %b %-d} · {rm.clock(start)}–{rm.clock(end)} "
                       f"({rm.length(end - start)})")
        if CAN and st.button("Reserve", type="primary", key="rm_go", disabled=bool(problem)):
            new = pd.DataFrame([rm.row(room, day, start, end, who, note)], columns=COLUMNS["Rooms"])
            inp.rooms = pd.concat([_table(inp), new], ignore_index=True).astype(object)
            st.session_state.rm_clear = True
            st.session_state.flash = (f"Reserved the {rm.ROOM_LABELS[room].lower()}: {day:%a %b %-d}, "
                                      f"{rm.clock(start)}–{rm.clock(end)}.")
            st.rerun()
        if not CAN and st.button("Send request", type="primary", key="rm_ask", disabled=bool(problem)):
            st.session_state.rm_clear = True
            row = rm.row(room, day, start, end, who, note)
            submit_request("room", "", f"{rm.ROOM_LABELS[room]} on {day:%a %b %-d}, {rm.clock(start)}–"
                           f"{rm.clock(end)}" + (f" for {row['who']}" if row["who"] else ""),
                           {"room": row}, note.strip())

    _day(res, day)
    _list(inp, res, CAN)


def _day(res: list[dict], day: date):
    """Both rooms on the chosen date, side by side."""
    st.subheader(f"{day:%A, %B %-d}")
    cols = st.columns(2)
    for col, room in zip(cols, rm.ROOMS):
        with col.container(border=True):
            st.markdown(f"**{rm.ROOM_LABELS[room]}**")
            todays = [r for r in res if r["room"] == room and r["date"] == day]
            if not todays:
                st.caption("Free all day.")
            for r in todays:
                st.markdown(f"{rm.clock(r['start'])}–{rm.clock(r['end'])}"
                            + (f" · {r['who']}" if r["who"] else "") + (f" · *{r['note']}*" if r["note"] else ""))


def _list(inp, res: list[dict], can: bool = True):
    """Every reservation (upcoming by default), with a way to remove them (admins)."""
    st.subheader("Reservations")
    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
    which = c1.multiselect("Only these rooms", rm.ROOMS, format_func=rm.ROOM_LABELS.get, key="rm_filter")
    past = c2.toggle("Show past ones", key="rm_past")
    now = today_clock.today()
    shown = [r for r in res if (not which or r["room"] in which) and (past or r["date"] >= now)]
    if not shown:
        st.caption("None yet." if not res else "Nothing to show with these filters.")
        return
    st.dataframe(pd.DataFrame([{"Room": rm.ROOM_LABELS[r["room"]], "Date": f"{r['date']:%a %m/%d/%Y}",
                                "Start": rm.clock(r["start"]), "End": rm.clock(r["end"]),
                                "Length": rm.length(r["end"] - r["start"]), "Reserved for": r["who"],
                                "Note": r["note"]} for r in shown]),
                 hide_index=True, width="stretch")
    if not can:
        return
    labels = {rm.describe(r) + (f" · {r['note']}" if r["note"] else "") + f" [#{r['row'] + 1}]": r["row"]
              for r in shown}
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    drop = c1.multiselect("Cancel reservations", list(labels), placeholder="Choose reservations to cancel",
                          key="rm_drop")
    if c2.button("Cancel them", disabled=not drop, width="stretch", key="rm_rm"):
        gone = {labels[d] for d in drop}
        df = _table(inp).reset_index(drop=True)
        inp.rooms = df.iloc[[i for i in range(len(df)) if i not in gone]].reset_index(drop=True)
        st.session_state.flash = f"Cancelled {plural(len(drop), 'reservation')}."
        st.rerun()
