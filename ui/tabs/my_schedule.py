"""My schedule (Dec 2026): where a coach lands. Their teams' practices, the programs they work,
their tournaments and privates for the next few weeks, a quick way to ask for a change, and where
their requests stand. Built to read well on a phone."""

from __future__ import annotations

import re
from datetime import timedelta

import streamlit as st

from scheduler import clock
from scheduler.export import calendar_ics
from scheduler.views import range_label
from ui import agenda, dates, nav
from ui.state import S

WEEKS = 4  # how far ahead the list goes

_STATUS = {"pending": "⏳ Waiting", "approved": "✅ Approved", "denied": "❌ Declined", "withdrawn": "Withdrawn"}


def _ask(team: str, d, slot: str, mode: str):
    """Open Ask for a change on this practice (a button callback)."""
    st.session_state.ed_team = team
    st.session_state.ed_mode = mode
    st.session_state.ed_hint = (d, slot)
    for k in [k for k in st.session_state if str(k).startswith(("rq_pick_", "ed_pick_"))]:
        st.session_state.pop(k, None)
    dates.set_day(d)
    st.session_state.nav = nav.TAB_EDIT


def render():
    VIEWER, CAN = S.VIEWER, S.CAN
    coach, teams = S.MY_COACH, set(S.MY_TEAMS or ())
    if not coach:
        st.info("Your login isn't linked to a coach name yet. Ask an app admin to link it. Meanwhile, the whole "
                "club's schedule is in **Court view** and **Calendar**.")
        return

    today = clock.today()
    first, last = today, today + timedelta(days=7 * WEEKS - 1)
    st.markdown(f"### {coach}'s schedule")
    st.caption(("Teams: **" + ", ".join(sorted(teams)) + "**") if teams else "Not on a team this season.")

    result, gaps = dates.window(first, last)
    only = {coach} | teams
    by_day = agenda.items(result.assignments if result is not None else None, first, last, only,
                          result.tournaments if result is not None else [], S.privs or [])
    notes = {d: f"Closed: {why}" if why else "Closed" for d, why in (S.closures or {}).items()
             if first <= d <= last}

    # Practices that can be asked about, soonest first.
    mine = [x for d in sorted(by_day) for x in by_day[d] if x[3] is not None and x[3][0] in teams]

    acts = st.container(horizontal=True)  # stays one row on a phone
    acts.button("Ask for a change" if not CAN else "Edit practices", icon=":material/edit_calendar:",
              on_click=nav.go, args=(nav.TAB_EDIT,), key="my_go_edit")
    acts.button("Privates", icon=":material/sports_volleyball:", on_click=nav.go,
              args=(nav.TAB_PRIV,), key="my_go_priv")
    acts.button("Calendar", icon=":material/calendar_month:", on_click=nav.go,
              args=(nav.TAB_CAL,), key="my_go_cal")

    if gaps:
        lo, hi = min(gaps), max(gaps)
        st.caption(f"**{range_label(lo, hi)}** isn't published yet: programs and tournaments only there for now.")

    this_end = today + timedelta(days=(5 - today.weekday()) % 7)  # through Saturday
    with st.container(border=True):
        st.markdown("**This week**")
        st.markdown(agenda.html_list(by_day, first, this_end, empty_days=False, today=today, notes=notes),
                    unsafe_allow_html=True)
    if this_end < last:
        with st.expander(f"Coming up · through {last:%a %b %-d}", expanded=True):
            st.markdown(agenda.html_list(by_day, this_end + timedelta(days=1), last, today=today, notes=notes),
                        unsafe_allow_html=True)

    if mine:
        with st.container(border=True):
            st.markdown("**Need to change a practice?**")
            labels = {i: f"{x[3][1]:%a %b %-d} · {x[3][2]} · {x[3][0]}" for i, x in enumerate(mine)}
            pick = st.selectbox("Practice", list(labels), format_func=labels.get, key="my_pick",
                                label_visibility="collapsed")
            team, d, slot = mine[pick][3]
            b1, b2 = st.columns(2)
            b1.button("Ask to move it" if not CAN else "Move it", width="stretch", key="my_move",
                      on_click=_ask, args=(team, d, slot, "Ask to move a practice" if not CAN else "Move a practice"))
            b2.button("Ask to cancel it" if not CAN else "Remove it", width="stretch", key="my_cancel",
                      on_click=_ask, args=(team, d, slot,
                                           "Ask to cancel a practice" if not CAN else "Remove a practice"))

    _requests(VIEWER)
    _no_dates(coach, teams)

    if result is not None:
        title = st.session_state.get("project_name") or "Practices"
        fname = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{coach}_{first:%Y%m%d}-{last:%Y%m%d}")
        st.download_button("Export these to my calendar (.ics)",
                           lambda: calendar_ics(result, only, True, title), f"{fname}.ics", mime="text/calendar",
                           icon=":material/event:", key="my_ics",
                           help="A file for your own calendar app (Google: Settings → Import & export). "
                                "Re-import after changes.")


def _requests(VIEWER):
    """The coach's own requests: waiting ones first, then the last few decided."""
    email = VIEWER.person.email if VIEWER.person else ""
    if not email:
        return
    try:
        reqs = S.store.requests(email=email, limit=30)
    except Exception:  # noqa: BLE001 - the list is a convenience
        return
    if not reqs:
        return
    waiting = [r for r in reqs if r["status"] == "pending"]
    done = [r for r in reqs if r["status"] != "pending"][:3]
    with st.container(border=True):
        st.markdown("**My requests**" + (f" · {len(waiting)} waiting" if waiting else ""))
        for r in waiting + done:
            note = f" · _{r['decision_note']}_" if r.get("decision_note") else ""
            st.markdown(f"{_STATUS.get(r['status'], r['status'])} · {r['summary']}{note}")
        st.button("See all my requests", key="my_go_req", on_click=nav.go, args=(nav.TAB_REQ,), type="tertiary")


def _no_dates(coach: str, teams: set):
    """The coach's and their teams' no-dates and "rather not" times, read-only (Dec 2026: these were on
    the Coaches tab, which coaches no longer have). Scheduling admins change them."""
    cleaned = S.cleaned
    if cleaned is None:
        return
    rules = [r for r in cleaned.rules if r.who in ({coach} | teams)]
    with st.expander(f"My no-dates and times ({len(rules)})", expanded=False):
        if rules:
            st.markdown("\n".join(f"- **{r.who}**: {'no' if r.kind == 'no' else 'rather not'} {r.describe()}"
                                   for r in rules))
        else:
            st.caption("None.")
        st.caption("Can't make a day or time? Tell a scheduling admin and they'll add it.")
