"""Calendar: a month at a time over every date, filterable, with calendar and printable downloads."""

from __future__ import annotations

import re

import streamlit as st

from scheduler.export import calendar_excel, calendar_ics, team_dates_excel
from scheduler.prints import calendar_pretty_html, calendar_print_html, team_dates_print_html
from scheduler.views import month_calendar_html
from ui import dates
from ui.common import is_app_admin, off_preference, people_options, team_coaches, team_order, team_sections
from ui.state import S


def render():
    """Calendar section."""
    closures, MY_COACH, MY_TEAMS = S.closures, S.MY_COACH, S.MY_TEAMS
    first, last = dates.month_picker("cal")
    result, gaps = dates.window(first, last)
    dates.where_note(first, last, gaps)
    if result is None:
        st.caption("Nothing on the calendar this month yet.")
        return
    a = result.assignments
    c1, c2 = st.columns([2, 1])
    hl = set(c1.multiselect("Only show a club, team or coach", people_options(a), key="cal_filter"))
    if MY_COACH and c2.toggle("Show only my practices", key="cal_mine",
                              help="Your teams' practices and the programs you work."):
        hl |= {MY_COACH} | MY_TEAMS
    show_locals = c2.toggle("Include locals programs", value=True)
    with c2.container(key="desktop_only_cal_lc"):  # grid-only: not on a phone
        cal_lc = st.toggle("Show program coaches", key="cal_lc", disabled=not show_locals,
                           help="List the coaches working each locals program.") and show_locals
    show_priv = c2.toggle("Show privates", value=True, key="cal_priv",
                          help="Private lessons booked in the Privates tab.")
    if is_app_admin() and c2.toggle("Highlight practices not at preferred days/times", key="cal_offpref",
                                    help="Only you (app admin) see this. Rings every practice on a no-date or "
                                         "'rather not', or off the team's wishlist; hover one to see why."):
        a = off_preference(a)
    privs = [p for p in (S.privs or []) if first <= p["date"] <= last] if show_priv else []
    if hl:
        privs = [p for p in privs if p["coach"] in hl or (p.get("team") or "") in hl]
    with st.container(key="desktop_only_cal"):
        st.markdown(month_calendar_html(a, first, last, closures,
                                        hl or None, show_locals, result.weekend_dates, result.tournaments, cal_lc,
                                        privates=privs),
                    unsafe_allow_html=True)
    with st.container(key="phone_only_cal"):  # Dec 2026: phones get the month as a list
        from ui import agenda
        _by = agenda.items(a, first, last, hl or None, result.tournaments, privs, show_programs=show_locals)
        st.markdown(agenda.html_list(_by, first, last,
                                     notes={d: f"Closed: {w}" if w else "Closed" for d, w in (closures or {}).items()
                                            if first <= d <= last}),
                    unsafe_allow_html=True)

    with st.expander("Download or print", expanded=False):
        span = dates.season()
        start, end = dates.download_range("cal", (min(first, span[0]), max(last, span[1])) if span
                                          else (first, last))
        st.caption("Downloads what's shown above" + (f" ({', '.join(sorted(hl))})" if hl else " (everyone)")
                   + " for these dates. Dates not scheduled yet have their programs only.")
        who = ("_" + "_".join(sorted(hl))) if hl else ""
        fname = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"calendar{who}_{start:%Y%m%d}-{end:%Y%m%d}")
        title = f"{st.session_state.get('project_name') or 'Practice calendar'}"

        # Gathered now: the file itself is built when the button is clicked, after this page run,
        # when the page's values (S) are gone.
        _w = dates.window(start, end)[0]
        if _w is None:
            st.caption("Nothing on the calendar on those dates.")
            return

        def _win():
            return _w

        d1, d3 = st.columns(2)
        d1.download_button("Export to personal calendar (.ics)",
                           lambda: calendar_ics(_win(), hl or None, show_locals, title), f"{fname}.ics",
                           mime="text/calendar", width="stretch",
                           help="A calendar file for your own calendar. Google Calendar: Settings → Import & "
                                "export → Import. Apple Calendar or Outlook: open the file. Tip: import into a new "
                                "calendar (e.g. 'Club practices') so it's easy to remove and re-import after "
                                "changes.")
        p1, p2 = st.columns(2)
        p1.download_button("Printable calendar · color", type="primary", width="stretch",
                           data=lambda: (lambda r: calendar_pretty_html(
                               r.assignments, start, end, closures, hl or None, show_locals, r.weekend_dates,
                               r.tournaments, title).encode())(_win()),
                           file_name=f"{fname}_color.html", mime="text/html",
                           help="The good-looking one: every practice in its age color with its court and "
                                "coaches written out, tournaments with their teams. One week per landscape "
                                "page. Opens in your browser; print it or save it as a PDF.")
        p2.download_button("Printable calendar · one page a month",
                           lambda: (lambda r: calendar_print_html(
                               r.assignments, start, end, closures, hl or None, show_locals, r.weekend_dates,
                               r.tournaments, title, cal_lc).encode())(_win()),
                           f"{fname}.html", mime="text/html", width="stretch",
                           help="Compact: a whole month on one landscape page, one line per practice. "
                                "Opens in your browser; print it or save it as a PDF.")
        d3.download_button("Calendar (Excel)", lambda: calendar_excel(_win(), closures, hl or None, show_locals),
                           f"{fname}.xlsx", width="stretch",
                           help="The club's calendar layout: a block per week, each day with time · what · courts.")
        # Every team's dates prints: scheduling admins only (coaches don't need them, Nov 2026)
        if S.CAN:
            # Worked out now: the file itself is only built when the button is clicked, after this run.
            order, sections, title_ = team_order(), team_sections(), st.session_state.get("project_name") or ""
            coaches = team_coaches()
            _before = dates.week_before(start)
            e1, e2 = st.columns(2)
            e1.download_button("Every team's dates · print", lambda: team_dates_print_html(
                                   _win(), closures, order, title_, sections, coaches, _before).encode(),
                               f"team_dates_{start:%Y%m%d}-{end:%Y%m%d}.html", mime="text/html", key="team_print_cal",
                               width="stretch",
                               help="Like the handwritten sheet: each team's coaches, then the dates it practices "
                                    "across in date order, tournament days circled. Starts with the week before "
                                    "(greyed) and ends with each team's next tournament. One portrait page.")
            e2.download_button("Every team's dates (Excel)", lambda: team_dates_excel(
                                   _win(), closures, order, title_, sections),
                               f"team_dates_{start:%Y%m%d}-{end:%Y%m%d}.xlsx", key="team_dates_cal", width="stretch",
                               help="One row per team with every practice and tournament date; tournament days are "
                                    "circled.")
