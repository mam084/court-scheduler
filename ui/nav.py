"""The sections (tabs), the order they're listed in, and who sees them."""

from __future__ import annotations

import streamlit as st

# Navigation. Only the chosen section is built on each click (tabs would
# build every section every time), and the choice is remembered, so saving a
# program or removing something keeps you where you were.
#
# Dec 2026: scheduling admins (who work from a computer) get a grouped menu in
# the sidebar. Coaches (mostly on phones, where the sidebar is tucked away)
# keep a row of sections at the top, starting with their own schedule.
ALL_VIEWS = [
    # see the schedule
    "My schedule", "Court view", "Calendar", "Coaches",
    # change it
    "Edit practices", "Privates", "Rooms", "Requests",
    # set up the club
    "Programs", "Tournaments", "Open days", "Pecking order", "Inputs",
    # build, publish and check
    "Build", "Publish", "Review",
    "Access",
]
(TAB_MINE, TAB_COURT, TAB_CAL, TAB_COACH, TAB_EDIT, TAB_PRIV, TAB_ROOMS, TAB_REQ, TAB_PROG, TAB_TOURN, TAB_OPEN,
 TAB_PECK, TAB_INPUTS, TAB_BUILD, TAB_PUB, TAB_REVIEW, TAB_ACCESS) = ALL_VIEWS
# Rooms (conference room reservations, Dec 2026) is admins-only while it's being tried out.
ADMIN_ONLY = {TAB_ROOMS, TAB_PROG, TAB_TOURN, TAB_OPEN, TAB_PECK, TAB_BUILD, TAB_PUB, TAB_REVIEW, TAB_INPUTS}

# The admins' sidebar menu, in groups.
GROUPS = [
    ("Schedule", [TAB_MINE, TAB_COURT, TAB_CAL, TAB_COACH]),
    ("Changes", [TAB_EDIT, TAB_PRIV, TAB_ROOMS, TAB_REQ]),
    ("Club setup", [TAB_PROG, TAB_TOURN, TAB_OPEN, TAB_PECK, TAB_INPUTS]),
    ("Build & publish", [TAB_BUILD, TAB_PUB, TAB_REVIEW]),
    ("Admin", [TAB_ACCESS]),
]

# An icon in front of each section's name in the menu, so it's quicker to find.
ICONS = {
    TAB_MINE: ":material/home:",
    TAB_COURT: ":material/grid_view:", TAB_CAL: ":material/calendar_month:", TAB_COACH: ":material/person:",
    TAB_EDIT: ":material/edit_calendar:", TAB_PRIV: ":material/sports_volleyball:",
    TAB_ROOMS: ":material/meeting_room:", TAB_REQ: ":material/inbox:",
    TAB_PROG: ":material/groups:", TAB_TOURN: ":material/emoji_events:", TAB_OPEN: ":material/event_available:",
    TAB_PECK: ":material/format_list_numbered:", TAB_INPUTS: ":material/table:",
    TAB_BUILD: ":material/auto_mode:",
    TAB_PUB: ":material/send:", TAB_REVIEW: ":material/fact_check:", TAB_ACCESS: ":material/admin_panel_settings:",
}

# What coaches see a section called (Dec 2026: they only ask, so "Edit practices" is "Ask for a change").
COACH_NAMES = {TAB_EDIT: "Ask for a change"}


def name(view: str, coach: bool = False) -> str:
    """A section's name as this viewer sees it."""
    return COACH_NAMES.get(view, view) if coach else view


def label(view: str, coach: bool = False) -> str:
    """The menu label for a section: its icon and name."""
    return f"{ICONS.get(view, '')} {name(view, coach)}".strip()


def views(can_schedule: bool, has_coach: bool, can_access: bool) -> list[str]:
    """The sections this viewer sees, in menu order."""
    out = []
    for v in ALL_VIEWS:
        if v in ADMIN_ONLY and not can_schedule:
            continue
        if v == TAB_ACCESS and not can_access:
            continue
        if v == TAB_MINE and can_schedule and not has_coach:
            continue  # admins who don't coach a team have no schedule of their own
        if v == TAB_COACH and not can_schedule:
            continue  # coaches have My schedule instead (Dec 2026)
        out.append(v)
    return out


def current(views_: list[str], default: str) -> str:
    """The section being looked at (the remembered one, if this viewer has it)."""
    if st.session_state.get("nav") not in views_:
        st.session_state.nav = default if default in views_ else views_[0]
    return st.session_state.nav


def go(view: str):
    """Open a section (a button callback)."""
    st.session_state.nav = view


def sidebar_menu(views_: list[str], counts: dict[str, int] | None = None):
    """The admins' grouped menu in the sidebar; counts adds a number to a section (requests waiting)."""
    now = st.session_state.get("nav")
    counts = counts or {}
    with st.container(key="side_menu"):
        for title, items in GROUPS:
            shown = [v for v in items if v in views_]
            if not shown:
                continue
            st.caption(title.upper())
            for v in shown:
                n = counts.get(v)
                st.button(label(v) + (f" ({n})" if n else ""), key=f"menu_{v}", width="stretch", on_click=go, args=(v,),
                          type="primary" if v == now else "tertiary")
