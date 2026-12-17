"""The whole page, top to bottom, on every click (see the ui package docstring)."""

from __future__ import annotations

import streamlit as st

from ui import build, header, session, setup, sidebar, state
from ui.nav import (
    TAB_ACCESS,
    TAB_BUILD,
    TAB_CAL,
    TAB_COACH,
    TAB_COURT,
    TAB_EDIT,
    TAB_INPUTS,
    TAB_MINE,
    TAB_OPEN,
    TAB_PECK,
    TAB_PRIV,
    TAB_PROG,
    TAB_PUB,
    TAB_REQ,
    TAB_REVIEW,
    TAB_ROOMS,
    TAB_TOURN,
)
from ui.state import S
from ui.tabs import (
    access,
    build_page,
    calendar_view,
    coaches,
    court_view,
    edit,
    inputs,
    my_schedule,
    open_days,
    pecking,
    privates,
    programs,
    publish,
    requests,
    review,
    rooms,
    tournaments,
)

SECTIONS = {
    TAB_MINE: my_schedule, TAB_COURT: court_view, TAB_CAL: calendar_view, TAB_EDIT: edit, TAB_REQ: requests,
    TAB_PROG: programs, TAB_TOURN: tournaments, TAB_OPEN: open_days, TAB_PRIV: privates, TAB_COACH: coaches,
    TAB_ROOMS: rooms, TAB_PECK: pecking, TAB_BUILD: build_page, TAB_PUB: publish, TAB_REVIEW: review,
    TAB_INPUTS: inputs, TAB_ACCESS: access,
}


def run():
    """One page run."""
    state.begin()
    setup.run()
    session.ensure_open()
    session.conflict_banner()
    sidebar.render()
    top = st.container()  # the title, status and warnings go here, above everything below
    pressed = build_page.controls() if S.CAN and S.VIEW == TAB_BUILD else False
    S.update(run_pressed=pressed or bool(st.session_state.pop("build_now", False)))
    build.run()
    with top:
        header.render()
    SECTIONS[S.VIEW].render()
    session.autosave()
