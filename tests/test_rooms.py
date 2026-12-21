"""Conference room reservations (Dec 2026)."""

from datetime import date

import pandas as pd

from scheduler import rooms as rm
from scheduler.data import COLUMNS, ScheduleInput


def _df(*rows):
    return pd.DataFrame([rm.row(*r) for r in rows], columns=COLUMNS["Rooms"])


def test_any_length_and_time_reads_back():
    d = date(2026, 12, 18)
    res = rm.reservations(_df((rm.BIG, d, 18 * 60 + 15, 20 * 60 + 40, "Matthew", "parent meeting"),
                              (rm.SMALL, d, 9 * 60, 9 * 60 + 25)))
    assert [(r["room"], r["start"], r["end"]) for r in res] == [(rm.SMALL, 540, 565), (rm.BIG, 1095, 1240)]
    assert rm.length(1240 - 1095) == "2 hr 25 min" and rm.length(25) == "25 min" and rm.length(120) == "2 hr"
    assert rm.clock(1095) == "6:15 PM" and rm.clock(0) == "12:00 AM" and rm.clock(720) == "12:00 PM"


def test_same_room_overlaps_clash_but_back_to_back_and_other_room_dont():
    d = date(2026, 12, 18)
    res = rm.reservations(_df((rm.SMALL, d, 600, 690)))
    assert rm.clashes(res, rm.SMALL, d, 660, 720)          # overlaps 11:00-11:30
    assert not rm.clashes(res, rm.SMALL, d, 690, 750)      # starts as the other ends
    assert not rm.clashes(res, rm.BIG, d, 600, 690)        # the other room
    assert not rm.clashes(res, rm.SMALL, date(2026, 12, 19), 600, 690)
    assert not rm.clashes(res, rm.SMALL, d, 600, 690, skip_row=0)


def test_bad_rows_skipped_and_saved_with_the_club():
    df = pd.DataFrame([{"room": "Big", "date": "12/18/2026", "start": "7 PM", "end": "6 PM"},
                       {"room": "?", "date": "12/18/2026", "start": "6 PM", "end": "7 PM"},
                       {"room": "small", "date": "12/18/2026", "start": "6:30 PM", "end": "7:45 PM"}])
    assert [(r["room"], r["start"], r["end"]) for r in rm.reservations(df)] == [(rm.SMALL, 1110, 1185)]
    inp = ScheduleInput.from_records({"Rooms": df.to_dict(orient="records")})
    assert len(inp.rooms) == 3
    assert ScheduleInput.from_records({}).rooms.empty     # schedules saved before Rooms existed


def test_private_auto_court_court_2_first_1_and_7_last():
    """Dec 21, 2026: a private with no court picked goes on Court 2 first; Courts 7 and 1 are last."""
    from scheduler import privates as pv
    from scheduler.config import PRACTICE_COURT
    assert pv.auto_court([1, 2, 3, 4, 5, 6, 7, PRACTICE_COURT]) == 2
    assert pv.auto_court([1, 3, 7, PRACTICE_COURT]) == PRACTICE_COURT
    assert pv.auto_court([1, 3, 7]) == 3
    assert pv.auto_court([1, 7]) == 7 and pv.auto_court([1]) == 1
    assert pv.auto_court([]) == 2          # nothing open: Court 2, and the form says it's taken
