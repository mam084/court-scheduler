"""Programs in numbered sessions (Jump Start, Jump Start Volley Up)."""

from datetime import date

import pandas as pd

from scheduler import clean, gcal, simulate, solve
from scheduler.data import parse_sessions, session_meetings

S, E = date(2026, 11, 1), date(2026, 11, 30)
SESS = "9: 11/02/2026-11/27/2026; 10: 11/30/2026-12/31/2026"


def _inp():
    inp = simulate(4, 2, 2, seed=11, start=S, end=E)
    rows = [
        {"program": "Jump Start", "side": "Both", "days": "Wed", "time": "3:30", "courts": "1, 2",
         "coaches": "", "dates": "", "sessions": SESS, "tag": "A", "short": "JS"},
        {"program": "Jump Start", "side": "Girls", "days": "Wed", "time": "4:30", "courts": "1",
         "coaches": "", "dates": "", "sessions": SESS, "tag": "B-GIRLS", "short": "JS"},
        {"program": "Jump Start", "side": "Boys", "days": "Wed", "time": "4:30", "courts": "2",
         "coaches": "", "dates": "", "sessions": SESS, "tag": "B-BOYS", "short": "JS"},
        {"program": "Jump Start Volley Up", "side": "Both", "days": "Mon", "time": "4:30", "courts": "3",
         "coaches": "", "dates": "", "sessions": SESS, "tag": "", "meeting": "Practice", "short": "JSVU"},
        {"program": "Jump Start Volley Up", "side": "Both", "days": "Fri", "time": "7:20-8:30", "courts": "3",
         "coaches": "", "dates": "", "sessions": SESS, "tag": "", "meeting": "Game", "short": "JSVU"},
    ]
    inp.locals = pd.concat([inp.locals, pd.DataFrame(rows)], ignore_index=True)
    return inp


def test_sessions_parse_and_number_meetings():
    assert parse_sessions(SESS, 2026)[0] == ("9", date(2026, 11, 2), date(2026, 11, 27))
    data = clean(_inp(), S, E)
    js = [lp for lp in data.locals if lp.name == "Jump Start"]
    assert {lp.side for lp in js} == {"Both", "Girls", "Boys"} and {lp.tag for lp in js} == {"A", "B-GIRLS", "B-BOYS"}
    m = session_meetings(data.locals, data.closures)
    a_row = next(lp.row for lp in js if lp.tag == "A")
    # Session 9 Wednesdays: 11/4, 11/11, 11/18, 11/25 (Thanksgiving is Thursday): 4 meetings
    assert m[a_row, date(2026, 11, 4)] == ("9", 1, 4) and m[a_row, date(2026, 11, 25)] == ("9", 4, 4)
    assert m[a_row, date(2026, 12, 2)][0:2] == ("10", 1)
    vu_fri = next(lp for lp in data.locals if lp.name == "Jump Start Volley Up" and lp.day == "Fri")
    assert vu_fri.slot == "7:20s" and vu_fri.meeting == "Game"


def test_calendar_titles_and_paper_marks():
    from scheduler.paper import paper_weeks_html
    inp = _inp()
    r = solve(inp, S, E, time_limit_s=10)
    data = clean(inp, S, E)
    loc = r.assignments[r.assignments["kind"] == "Local"]
    links = {("Program", "Jump Start"): "js", ("Program", "Jump Start Volley Up"): "vu"}
    evs, _ = gcal.desired_events(None, loc, [], data.teams, links, S, E, locals_=data.locals,
                                 closures=data.closures)
    titles = {e.summary for e in evs if e.start.date() == date(2026, 11, 11)}
    assert {"Jump Start Session 9A (Practice 2 of 4)", "Jump Start Session 9B-GIRLS (Practice 2 of 4)",
            "Jump Start Session 9B-BOYS (Practice 2 of 4)"} <= titles
    fri = [e for e in evs if e.start.date() == date(2026, 11, 6)]
    assert [e.summary for e in fri] == ["Jump Start Volley Up Session 9 (Game 1 of 3)"]  # 11/27 is a holiday
    assert fri[0].start.hour == 19 and fri[0].end.hour == 20 and fri[0].end.minute == 30
    assert any(e.summary == "Jump Start Volley Up Session 9 (Practice 1 of 4)" for e in evs)
    from scheduler.labels import set_program_shorts
    set_program_shorts(data.locals)
    page = paper_weeks_html(r.assignments, S, E, data.closures, data.tournaments, locals_=data.locals)
    assert "JS #9" in page and "JSVU #9" in page


def test_volley_up_paper_marks_like_other_programs():
    """Dec 14, 2026: on the paper sheet Volley Up's Monday and Friday rows are one program, marked like
    other programs: each session's first two meetings circled 1 and 2 (the first with its session number),
    nothing on the rest."""
    from scheduler.paper import _circle, no_program_days, program_marks
    data = clean(_inp(), S, E)
    vu = {lp.day: lp.row for lp in data.locals if lp.name == "Jump Start Volley Up"}
    m = program_marks(data.locals, data.closures)
    assert m[vu["Mon"], date(2026, 11, 2)] == " #9" + _circle(1)  # first Monday: session number and 1
    assert m[vu["Fri"], date(2026, 11, 6)] == _circle(2)           # first Friday: 2
    assert (vu["Mon"], date(2026, 11, 9)) not in m                  # nothing after the first two
    assert m[vu["Mon"], date(2026, 11, 30)] == " #10" + _circle(1)  # the next session starts over
    assert m[vu["Fri"], date(2026, 12, 4)] == _circle(2)
    assert date(2026, 11, 27) in no_program_days(data.locals, "JSVU")  # Thanksgiving Friday: No JSVU


def test_volley_up_fridays_take_their_court_at_7_20():
    inp = _inp()
    r = solve(inp, S, E, time_limit_s=10)
    a = r.assignments
    clash = a[(a["kind"] == "Practice") & (a["day"] == "Fri") & (a["slot"] == "7:20") & (a["court"] == 3)]
    assert clash.empty


def test_program_form_sessions_are_shared_by_the_programs_rows():
    from ui.tabs.programs import program_row, share_sessions
    sess = pd.DataFrame([{"session": "9", "first_day": pd.Timestamp("2026-11-02"),
                          "last_day": pd.Timestamp("2026-11-27")},
                         {"session": "#10", "first_day": pd.Timestamp("2026-11-30"),
                          "last_day": pd.Timestamp("2026-12-31")}])
    v = dict(name="Jump Start", short="JS", side="Both", on_site=True, holidays=False, days=["Wed"],
             p_start=None, p_end=None, times=["3:30"], courts=[1], coaches_sel=[], coaches_new="",
             tourns=None, sessions=sess, tag="A", meeting="Practice")
    problems, row = program_row(v)
    assert not problems                                   # the sessions give it its dates
    assert row["side"] == "Both" and row["tag"] == "A" and row["dates"] == "11/02/2026-12/31/2026"
    assert row["sessions"] == "9: 11/02/2026-11/27/2026; 10: 11/30/2026-12/31/2026"
    other = {"program": "Jump Start", "days": "Wed", "time": "4:30", "tag": "B-BOYS", "sessions": "", "dates": ""}
    alone = share_sessions(pd.DataFrame([other, row]), row)          # by default only this time changes
    assert list(alone["sessions"]) == ["", row["sessions"]]
    nl = share_sessions(pd.DataFrame([other, row]), row, share=True)  # "also use for the other times"
    assert set(nl["sessions"]) == {row["sessions"]} and list(nl["tag"]) == ["B-BOYS", "A"]
    new = dict(other, tag="B-GIRLS")
    nl2 = share_sessions(pd.concat([nl, pd.DataFrame([new])], ignore_index=True), new, 2)
    assert nl2.at[2, "sessions"] == row["sessions"]       # a new time of the program takes its sessions


def test_adding_a_program_only_counts_that_program_as_changed():
    """A new column (sessions/tag/meeting) on the added row doesn't make every other program look changed,
    which rebuilt every scheduled run of dates (Nov 16, 2026)."""
    from ui.dates import _changed
    old = pd.DataFrame([{"program": "Girls Locals", "days": "Tue", "time": "5:30", "dates": "11/1/2026-11/30/2026"}])
    new = pd.concat([old, pd.DataFrame([{"program": "Open Gym", "days": "Sun", "time": "1PM",
                                         "dates": "1/4/2027-3/1/2027", "sessions": "", "tag": "", "meeting": ""}])],
                    ignore_index=True)
    assert [r["program"] for r in _changed(old, new)] == ["Open Gym"]


def test_one_session_changed_in_place_keeps_numbering():
    """Nov 30, 2026: one session changed (another day, time or courts) or added stays part of its row,
    so Jump Start's numbering counts it; its usual day is off."""
    from scheduler.data import format_session_changes, parse_session_changes
    inp = _inp()
    txt = "11/11/2026 > 11/12/2026 | 5:30 | 4; 11/18/2026 | 3:30 | 1; added 11/20/2026 | 3:30 | P"
    ch = parse_session_changes(txt, 2026)
    assert format_session_changes(ch) == txt
    inp.locals["changes"] = ""
    i = inp.locals.index[(inp.locals["program"] == "Jump Start") & (inp.locals["tag"] == "A")][0]
    inp.locals.at[i, "changes"] = txt
    data = clean(inp, S, E)
    mine = [lp for lp in data.locals if lp.row == i]
    assert not any(lp.runs_on(date(2026, 11, 11)) for lp in mine)
    moved = [lp for lp in mine if lp.runs_on(date(2026, 11, 12))]
    assert [(lp.slot, lp.courts) for lp in moved] == [("5:30", [4])]
    assert [lp.courts for lp in mine if lp.runs_on(date(2026, 11, 18))] == [[1]]
    m = session_meetings(data.locals, data.closures)
    # Session 9: 11/4, 11/12 (moved), 11/18, 11/20 (added), 11/25 -> 5 meetings
    assert m[i, date(2026, 11, 12)] == ("9", 2, 5) and m[i, date(2026, 11, 20)] == ("9", 4, 5)
    r = solve(inp, S, E, time_limit_s=10)
    a = r.assignments
    on12 = a[(a["date"] == date(2026, 11, 12)) & (a["name"] == "Jump Start")]
    assert set(on12["court"]) == {4} and set(on12["slot"]) == {"5:30"}
    assert not len(a[(a["date"] == date(2026, 11, 12)) & (a["kind"] == "Practice") & (a["court"] == 4)
                     & (a["slot"] == "5:30")])


def test_paper_says_no_js_and_holidays():
    """Nov 30, 2026: the printed court view says "No JS" on a Jump Start day without it, and names
    holidays on their days; the court view and calendar name holidays too."""
    from scheduler.closures import holiday_name
    from scheduler.paper import no_program_days, paper_weeks_html
    from scheduler.views import month_calendar_html
    inp = _inp()
    i = inp.locals.index[inp.locals["program"] == "Jump Start"]
    inp.locals["skip"] = inp.locals["skip"].astype(object)
    inp.locals.loc[i, "skip"] = "11/18/2026"
    data = clean(inp, S, E)
    off = no_program_days(data.locals)
    assert date(2026, 11, 18) in off and date(2026, 11, 11) not in off
    assert holiday_name(date(2026, 11, 11)) == "Veterans Day"
    r = solve(inp, S, E, time_limit_s=10)
    h = paper_weeks_html(r.assignments, S, E, data.closures, r.tournaments, locals_=data.locals)
    assert "No JS" in h and "Veterans Day" in h and "Thanksgiving" in h
    cal = month_calendar_html(r.assignments, S, E, data.closures, weekend_dates=r.weekend_dates)
    assert "Veterans Day" in cal


def test_day_notes_and_boys_on_paper():
    """Nov 30, 2026: day notes show on their days; the paper print says Boys on boys tournaments, and
    keeps local tournaments out of the day's header (they're on their courts)."""
    from scheduler.closures import holiday_name, set_day_notes
    from scheduler.data import Tournament, day_notes_map
    from scheduler.paper import boys_label, paper_weeks_html
    df = pd.DataFrame([{"date": "11/16/2026-11/18/2026", "note": "PUSD spring break"},
                       {"date": "11/11/2026", "note": "PUSD no school"}])
    m = day_notes_map(df, 2026)
    assert m[date(2026, 11, 17)] == ["PUSD spring break"] and len(m) == 4
    set_day_notes(m)
    try:
        assert holiday_name(date(2026, 11, 11)) == "Veterans Day · PUSD no school"
        loc = Tournament("Seaside", "local", date(2026, 11, 7), date(2026, 11, 7), [], [1, 2], [], side="Boys",
                         program="B14L")
        trav = Tournament("Vegas", "travel", date(2026, 11, 14), date(2026, 11, 14), ["14 Black"], [], [])
        assert boys_label(loc).endswith("Boys Local Tourney") and boys_label(trav) == "S14-B · Vegas (boys)"
        h = paper_weeks_html(None, S, E, {}, [loc, trav])
        # Dec 8, 2026: no "travel" in the label; one team going says which
        assert "PUSD spring break" in h and "Vegas (boys)" in h
        head = "".join(x.split("</thead>")[0] for x in h.split('<table class="pp">')[1:])
        assert "Local Tourney" not in head
    finally:
        set_day_notes({})


def test_late_lhs_on_volley_up_courts_is_the_usual_lhs():
    """Dec 14, 2026: an LHS that takes Volley Up's courts at 8:20 is part of the usual Friday LHS: no
    circled number of its own."""
    from scheduler.labels import set_program_shorts
    from scheduler.paper import paper_weeks_html
    inp = _inp()
    vu = inp.locals["program"] == "Jump Start Volley Up"
    inp.locals.loc[vu, "time"] = inp.locals.loc[vu, "time"].replace("7:20-8:30", "7:20-8:20")
    inp.locals = pd.concat([inp.locals, pd.DataFrame([
        {"program": "HS Locals", "short": "LHS", "side": "Both", "days": "Fri", "time": "7:20", "courts": "5, 6",
         "dates": "11/02/2026-11/30/2026"},
        {"program": "HS Locals", "short": "LHS", "side": "Both", "days": "Fri", "time": "8:20-9:10",
         "courts": "3", "dates": "11/02/2026-11/30/2026"}])], ignore_index=True)
    r = solve(inp, S, E, time_limit_s=10)
    data = clean(inp, S, E)
    set_program_shorts(data.locals)
    page = paper_weeks_html(r.assignments, S, E, data.closures, data.tournaments, locals_=data.locals)
    assert ">LHS</span>" in page                       # the 8:20 one, plain
    assert 'LHS<span class="last">1</span>' in page    # the usual one on its own courts
    assert page.count('LHS<span class="last">1</span>') == 1
