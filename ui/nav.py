"""The sections (tabs), the order they're listed in, and who sees them."""

from __future__ import annotations

# Navigation. Only the chosen section is built on each click (tabs would
# build every section every time), and the choice is remembered, so saving a
# program or removing something keeps you where you were.
#
# Listed in the order people work: look at the schedule, change it, set up
# the club, then publish and check. A coach only sees the sections without
# a lock (ADMIN_ONLY), so their menu is the first group plus Coaches/Privates.
ALL_VIEWS = [
    # see the schedule
    "Court view", "Calendar", "Coaches",
    # change it
    "Edit practices", "Privates", "Requests",
    # set up the club
    "Programs", "Tournaments", "Open days", "Pecking order", "Inputs",
    # publish and check
    "Publish", "Review",
    "Access",
]
(TAB_COURT, TAB_CAL, TAB_COACH, TAB_EDIT, TAB_PRIV, TAB_REQ, TAB_PROG, TAB_TOURN, TAB_OPEN, TAB_PECK, TAB_INPUTS,
 TAB_PUB, TAB_REVIEW, TAB_ACCESS) = ALL_VIEWS
ADMIN_ONLY = {TAB_PROG, TAB_TOURN, TAB_OPEN, TAB_PECK, TAB_PUB, TAB_REVIEW, TAB_INPUTS}

# An icon in front of each section's name in the menu, so it's quicker to find.
ICONS = {
    TAB_COURT: ":material/grid_view:", TAB_CAL: ":material/calendar_month:", TAB_COACH: ":material/person:",
    TAB_EDIT: ":material/edit_calendar:", TAB_PRIV: ":material/sports_volleyball:", TAB_REQ: ":material/inbox:",
    TAB_PROG: ":material/groups:", TAB_TOURN: ":material/emoji_events:", TAB_OPEN: ":material/event_available:",
    TAB_PECK: ":material/format_list_numbered:", TAB_INPUTS: ":material/table:",
    TAB_PUB: ":material/send:", TAB_REVIEW: ":material/fact_check:", TAB_ACCESS: ":material/admin_panel_settings:",
}


def label(view: str) -> str:
    """The menu label for a section: its icon and name."""
    return f"{ICONS.get(view, '')} {view}".strip()
