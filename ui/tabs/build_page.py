"""Build: Auto-schedule some dates, import the coaches' spreadsheet, solver settings, and taking
dates off the calendar. Admins only.

Dec 2026: these used to sit in the sidebar on every page. Auto-schedule has to be decided before
the schedule is built on a page run, so `controls()` runs early (main.run calls it before
build.run) and `render()` draws the rest of the page after the build."""

from __future__ import annotations

from datetime import timedelta

import streamlit as st

from scheduler import ScheduleInput
from scheduler.data import merge_import
from scheduler.solver import week_start
from scheduler.storage import MAIN_ID
from scheduler.views import range_label
from ui import dates
from ui.common import blank_template, bound
from ui.session import schedule_dates
from ui.state import S


def controls() -> bool:
    """Pick dates and Auto-schedule them; the dates being looked at are filled in. Returns whether
    Auto-schedule was pressed (and the dates are ready for it)."""
    d = dates.view_day()
    hit = dates.run_at(d)
    with st.container(border=True):
        st.markdown("#### Auto-schedule")
        if hit:
            k, a0, b0 = hit
            st.caption(f"Looking at {d:%b %-d}: scheduled with **{range_label(a0, b0)}**"
                       + ("" if dates.is_published(k) else " (not published)") + ".")
        else:
            # Not scheduled yet: two weeks from that week's Sunday, up to the next scheduled dates.
            rs = dates.runs()
            a0 = max([week_start(d)] + [e_ + timedelta(days=1) for _, _, e_ in rs if e_ < d])
            b0 = min([a0 + timedelta(days=13)] + [s_ - timedelta(days=1) for _, s_, _ in rs if s_ > a0])
            st.caption(f"Looking at {d:%b %-d}: not scheduled yet.")
        c1, c2, c3 = st.columns([2, 2, 3], vertical_alignment="bottom")
        a = c1.date_input("From", value=a0, format="MM/DD/YYYY", key=f"as_from_{a0}_{b0}")
        b = c2.date_input("To", value=b0, format="MM/DD/YYYY", key=f"as_to_{a0}_{b0}")
        rebuild = hit is not None and (a, b) == (hit[1], hit[2])
        pressed = c3.button("Rebuild these dates" if rebuild else "Auto-schedule these dates", type="primary",
                            width="stretch", key="as_go",
                            help="Builds practices for these dates around the programs, tournaments and open days, "
                                 "moving practices only when something has to. Weeks of only open days (school breaks) "
                                 "get none.")
        if pressed and hit is not None and dates.is_published(hit[0]) and a <= hit[2] and b >= hit[1] \
                and not st.session_state.get("_replan_ok"):
            st.session_state._replan_ask = True
            pressed = False
        if st.session_state.get("_replan_ask"):
            st.warning("These dates are published, so they're locked: practices only change by hand. Rebuilding "
                       "re-plans them and can move practices coaches already have.")
            r1, r2 = st.columns(2)
            if r1.button("Re-plan published dates anyway", key="as_replan", width="stretch"):
                st.session_state._replan_ok = True
                st.session_state.pop("_replan_ask", None)
                pressed = True
            elif r2.button("Cancel", key="as_replan_no", width="stretch"):
                st.session_state.pop("_replan_ask", None)
                st.rerun()
    if pressed:
        st.session_state.pop("_replan_ok", None)
        problem = schedule_dates(a, b)
        if problem:
            st.error(problem)
            return False
        dates.set_day(a if not (a <= d <= b) else d)
        return True
    return False


def render():
    """The rest of the Build page: this build's numbers, then import, settings and removing dates."""
    store, ME, VIEWER = S.store, S.ME, S.VIEWER
    from ui.header import summary_numbers
    summary_numbers()

    _no_teams = st.session_state.inp.teams.dropna(how="all").empty
    with st.expander("Import coaches' spreadsheet", expanded=_no_teams, icon=":material/upload_file:"):
        st.caption("Replaces everyone's no-dates and wishlists with the file's and adds any new teams, coaches, "
                   "programs and tournaments. Names it can't match are listed.")
        rep = st.file_uploader("Club spreadsheet (.xlsx)", type=["xlsx"], key="replace_main")
        use_file = st.checkbox("Also replace programs and tournaments", key="replace_kept_main",
                               help="Off: the Programs and Tournaments tabs stay as they are. On: use the "
                                    "spreadsheet's, where it has any (an empty or missing sheet never "
                                    "wipes them).")
        if rep is not None and st.button("Import", key="import_go"):
            try:
                new_inp = ScheduleInput.from_excel(rep)
                notes = merge_import(new_inp, st.session_state.inp, st.session_state.range_start,
                                     use_file_programs=use_file)
                st.session_state.inp = new_inp
                st.session_state.inp_sig = ("project", MAIN_ID, rep.name, rep.size)
                st.session_state.pending_prefs = []   # those coaches' changes are in the file now
                st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
                st.session_state.resolve = True
                st.session_state.flash = f"Imported {rep.name}" + (f": {'; '.join(notes)}" if notes else "") + "."
                if ME is not None:
                    store.log(VIEWER.log_name, "Import", rep.name + (f" ({'; '.join(notes)})" if notes else ""),
                              MAIN_ID)
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Couldn't read that file: {e}")
        # (dates read now: a download's data is made after the page run, where the session can't be read)
        _rs, _re = st.session_state.range_start, st.session_state.range_end
        st.download_button("Download blank template", lambda: blank_template(_rs, _re),
                           "court_scheduler_template.xlsx",
                           help="Sheets: Teams, Availability, Wishlist, Locals, Weekends, Closures, "
                                "Tournaments. Example rows show the format.")

    with st.expander("Solver settings", expanded=False, icon=":material/tune:"):
        bound(st.slider, "Time limit (seconds)", "time_limit", min_value=5, max_value=300,
              help="Longer lets it find bigger chains of swaps (Dec 2026: up to 5 minutes).")
        bound(st.checkbox, "Make up practices lost to closures", "makeup",
              help="A team whose usual day is a closure gets a makeup that week (another weekday or an open "
                   "weekend).")
        bound(st.checkbox, "Keep practices where they are when rebuilding", "keep_prev",
              help="Rebuilding moves only the practices that have to move. Turn off to start fresh.")

    hit = dates.run_at(dates.view_day())
    if hit:
        with st.expander(f"Take {range_label(hit[1], hit[2])} off the calendar", icon=":material/delete:"):
            st.caption("Removes these dates' practices and published versions. Programs, tournaments and "
                       "everything else stay.")
            sure = st.checkbox("Yes, remove them", key=f"del_{hit[0]}")
            if st.button("Remove these dates", disabled=not sure, key="as_del"):
                _unschedule(hit[0])

    if not store.permanent:
        st.caption("⚠️ Saved on the app server only: it survives refreshes but can be cleared when the app "
                   "restarts. Connect a database (see README) to keep schedules permanently.")


def _unschedule(key: str):
    """Takes a run of dates off the calendar."""
    from ui.dates import active_key
    if key == active_key():
        st.session_state.update(result=None, result_period=None, published=[], base_version=None)
        st.session_state.periods_deleted.add(key)
    else:
        st.session_state.periods.pop(key, None)
        st.session_state.periods_dirty.discard(key)
        st.session_state.periods_deleted.add(key)
    st.session_state._force_save = True
    st.session_state.flash = "Removed those dates from the calendar."
    st.rerun()
