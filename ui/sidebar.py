"""The sidebar: who's signed in, View as, and (for scheduling admins) the menu of sections.

Dec 2026: Auto-schedule, the spreadsheet import and the solver settings moved to the Build page;
coaches keep their sections at the top of the page (most are on phones, where the sidebar is
tucked away)."""

from __future__ import annotations

import streamlit as st

from scheduler import access
from scheduler.storage import database_url
from ui import dates, nav
from ui.common import coach_names, pending_requests_count, saved_list
from ui.state import S


def render():
    """Draw the sidebar; records the viewer, their permissions and the section being looked at."""
    AUTH_ON, ME = S.AUTH_ON, S.ME
    with st.sidebar:
        st.title("Court Scheduler")
        acting = None
        if ME is not None:
            st.caption(f"Signed in as **{ME.label}** · {', '.join(ME.roles)}"
                       + ("" if ME.coach or ME.sched_admin else " · not linked to a coach name yet"))
            if ME.app_admin:
                _opts = ["Myself", "Scheduling admin", "Coach (not linked)"] + [f"Coach: {c}" for c in coach_names()]
                _va = st.selectbox("View as", _opts, key="view_as",
                                   help="See the app exactly as someone with that role does, to test it. "
                                        "Only you see this.")
                if _va == "Scheduling admin":
                    acting = access.Person(ME.email, ME.name, ME.coach, False, True)
                elif _va == "Coach (not linked)":
                    acting = access.Person(ME.email, ME.name, "", False, False)
                elif _va.startswith("Coach: "):
                    acting = access.Person(ME.email, _va[7:], _va[7:], False, False)
        VIEWER = access.Viewer(ME, acting)
        CAN = VIEWER.can_schedule
        S.update(VIEWER=VIEWER, CAN=CAN)  # switch_period below needs them
        saved = saved_list(database_url(), st.session_state.get("saved_ver", 0))
        names = {p["id"]: p["name"] for p in saved}
        dates.follow()  # work on the dates holding the day being looked at

        views = nav.views(CAN, bool(VIEWER.coach_name),
                          ME is not None and VIEWER.can_manage_access and VIEWER.acting_as is None)
        VIEW = nav.current(views, nav.TAB_COURT if CAN else nav.TAB_MINE)
        st.session_state._nav_views = views  # the sections this viewer has (tests read it)
        if CAN:
            n_req = pending_requests_count() if ME is not None else 0
            nav.sidebar_menu(views, {nav.TAB_REQ: n_req})
        if AUTH_ON:
            st.divider()
            st.button("Sign out", on_click=st.logout, key="signout")
        st.caption("🌙 Dark mode: **⋮** (top right) → **Settings** → theme.")
    S.update(VIEWER=VIEWER, CAN=CAN, saved=saved, names=names, VIEWS=views, VIEW=VIEW)
