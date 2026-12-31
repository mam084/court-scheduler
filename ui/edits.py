"""Making changes to the schedule: hand edits (overrides), coaches' preferences and change requests.

Shared by Edit practices, Requests, Coaches and Privates."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from scheduler import ScheduleInput, mail
from scheduler.data import blank
from scheduler.storage import MAIN_ID, make_payload, period_key, read_payload, read_published
from ui.common import decided, saved_changed, sched_admin_emails, send_mail
from ui.session import open_project
from ui.state import S


def without_pin(ov: pd.DataFrame, team: str, d: date, slot: str) -> pd.DataFrame:
    """The overrides minus any hand 'Add' that placed this team's practice at d/slot, so a hand-placed
    practice can be moved or removed again (instead of the old Add fighting the new change)."""
    if ov.empty:
        return ov
    ds = pd.to_datetime(ov["date"].astype(str), errors="coerce").dt.date
    hit = ((ov["team"] == team) & ov["action"].astype(str).str.strip().str.lower().isin(["add", "extra"])
           & (ds == d) & (ov["time"].astype(str).str.strip() == slot))
    return ov[~hit].reset_index(drop=True)


def _row_date(v) -> date | None:
    try:
        return pd.to_datetime(str(v)).date() if str(v).strip() else None
    except (ValueError, TypeError):
        return None


def apply_overrides(rows: list[dict], message: str, backup: pd.DataFrame | None = None,
                    replace_pin: tuple | None = None, stage: bool = False):
    """Add manual-change rows and rebuild the scheduled dates they land on (the run holding the
    first date now, any other run next); rolled back if the rebuild can't honor them. Dates that
    aren't scheduled yet just keep the change: it goes in when they're built.
    replace_pin=(team, date, slot) first drops the hand 'Add' that put that practice there.
    stage: a scheduling admin's hand edit on the dates being worked on is put straight on the schedule
    without rebuilding (several can be made in a row); Update schedule then rebuilds around them."""
    from ui import dates
    from ui.session import switch_period
    inp = S.inp
    locked = bool(st.session_state.get("locked"))
    if locked and not all(str(x.get("action", "")).strip().lower().startswith(LOCKED_OK) for x in rows):
        # Dec 9, 2026: a makeup or new usual days needs the scheduler to pick the times
        _fail_locked("That change needs the scheduler to pick the times, and the schedule is locked.")
    if locked:
        hours_backup = inp.hours.copy() if len(inp.hours) else inp.hours
    st.session_state.overrides_backup = inp.overrides.copy() if backup is None else backup
    base = without_pin(inp.overrides, *replace_pin) if replace_pin else inp.overrides
    inp.overrides = pd.concat([base, pd.DataFrame(rows)], ignore_index=True)
    # A practice moved or removed loses its own hours (Nov 2026): they were for that date and time.
    from scheduler.hours import without as _hours_without
    for x in rows:
        d_ = _row_date(x.get("date"))
        if d_ and str(x.get("action", "")).strip().lower().startswith(("rem", "can")) and len(inp.hours):
            inp.hours = _hours_without(inp.hours, x["team"], d_, str(x.get("time", "")).strip())
    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
    if locked:
        if _stage(rows, replace_pin, message):
            return  # (reruns)
        inp.overrides = st.session_state.pop("overrides_backup")
        inp.hours = hours_backup
        _fail_locked("That can't go in as it is (no open court then, or those dates aren't the ones open).")
    if stage and _stage(rows, replace_pin, message):
        return  # (reruns)
    st.session_state.holding = {"detail": {"rows": rows, "replace_pin": [replace_pin[0], replace_pin[1].isoformat(),
                                                                         replace_pin[2]] if replace_pin else None}}
    days = [d for d in [_row_date(r.get("date")) for r in rows] + [replace_pin[1] if replace_pin else None] if d]
    keys = []
    for d in days:
        hit = dates.run_at(d)
        if hit and hit[0] not in keys:
            keys.append(hit[0])
    if days and not keys:  # none of its dates are scheduled yet
        st.session_state.pop("overrides_backup", None)
        st.session_state.pop("holding", None)
        appr = st.session_state.pop("approving", None)
        st.session_state.flash = ((decided(appr, "approved", st.session_state.pop("approving_note", ""))
                                   if appr else message) + " It goes in when those dates are scheduled.")
        st.rerun()
    if keys and dates.active_key() not in keys:
        switch_period(keys.pop(0))
    elif keys:
        keys.remove(dates.active_key())
    st.session_state.rebuild_queue = keys
    st.session_state.resolve = True
    st.session_state.flash = message
    st.rerun()


# Dec 9, 2026: the hand edits that can go in as they are while the schedule is locked
LOCKED_OK = ("add", "extra", "rem", "can")


def _fail_locked(why: str):
    """A change that can't be made while the schedule is locked: nothing changes (a request being approved
    stays waiting)."""
    st.session_state.pop("overrides_backup", None)
    req = st.session_state.pop("approving", None)
    st.session_state.pop("approving_note", None)
    st.session_state.flash_warn = (why + " Pick an open court and time, or turn off **Lock schedule** to let the "
                                   "scheduler fit it in." + (" The request is still waiting." if req else ""))
    st.rerun()


def _stage(rows: list[dict], replace_pin: tuple | None, message: str) -> bool:
    """Puts a hand edit on the built schedule as it is (no rebuild): removes the practices it takes
    away and places the ones it adds, each on the court picked or the first open one. Only for the
    dates being worked on, once built; False (rebuild instead) otherwise."""
    from dataclasses import replace

    from scheduler.config import DAYS, SLOTS
    r = st.session_state.get("result")
    start, end = st.session_state.range_start, st.session_state.range_end
    days = [d for d in [_row_date(x.get("date")) for x in rows] + [replace_pin[1] if replace_pin else None] if d]
    if r is None or not r.ok or st.session_state.get("result_period") != (start, end) \
            or not days or not all(start <= d <= end for d in days):
        return False
    a = r.assignments.copy()
    prac = a["kind"] == "Practice"
    template = {}
    for x in rows:  # what's taken away first, so a move within a day frees its court
        act, d = str(x.get("action", "")).strip().lower(), _row_date(x.get("date"))
        t_ = str(x.get("time", "")).strip()
        if act.startswith(("rem", "can")):
            hit = prac & (a["name"] == x["team"]) & (a["date"] == d) & ((a["slot"] == t_) if t_ else True)
            if hit.any():
                template.setdefault(x["team"], a[hit].iloc[0].to_dict())
            a = a[~hit]
            prac = a["kind"] == "Practice"
    st.session_state.result = replace(r, assignments=a.reset_index(drop=True))
    added = []
    for x in rows:
        act, d = str(x.get("action", "")).strip().lower(), _row_date(x.get("date"))
        if not act.startswith(("add", "extra")):
            continue
        team, slot = x["team"], str(x.get("time", "")).strip()
        free = open_courts(d, slot, team) or []
        want = str(x.get("court", "")).strip()
        court = int(want) if want.isdigit() else (free[0] if free else None)
        if court is None or (want.isdigit() and int(want) not in free):
            st.session_state.result = r  # put it back as it was
            return False  # no open court: let a rebuild sort it out
        base = template.get(team)
        if base is None:
            same = r.assignments[(r.assignments["kind"] == "Practice") & (r.assignments["name"] == team)]
            base = same.iloc[0].to_dict() if len(same) else {"name": team, "kind": "Practice"}
        added.append(dict(base, date=d, day=DAYS[d.weekday()], slot=slot, slot_label=SLOTS.get(slot, slot),
                          court=court, on_pattern=False, pinned=True, extra=act.startswith("extra"), paired=""))
        a2 = pd.concat([st.session_state.result.assignments, pd.DataFrame([added[-1]])], ignore_index=True)
        st.session_state.result = replace(st.session_state.result, assignments=a2)
    if st.session_state.get("locked"):
        # Dec 9, 2026: locked: it's in, exactly as made. Nothing rebuilds and nothing is published.
        st.session_state.pop("overrides_backup", None)
        appr = st.session_state.pop("approving", None)
        st.session_state.flash = ((decided(appr, "approved", st.session_state.pop("approving_note", ""))
                                   if appr else message.rstrip(".") + ".")
                                  + " The schedule is locked, so nothing else moved and nothing was published.")
        st.session_state._force_save = True
        st.rerun()
        return True
    staged = st.session_state.setdefault("staged", {"rows": [], "pins": [], "what": []})
    # The inputs from before the first staged edit: if Update schedule can't build, they come back.
    staged.setdefault("backup", st.session_state.pop("overrides_backup", None))
    staged.setdefault("base_result", r)  # the schedule from before the first staged edit
    staged["rows"] += rows
    if replace_pin:
        staged["pins"].append([replace_pin[0], replace_pin[1].isoformat(), replace_pin[2]])
    staged["what"].append(message.rstrip("."))
    st.session_state.flash = message + " Press **Update schedule** when you're done making changes."
    st.rerun()
    return True


def update_schedule():
    """Rebuild around the hand edits made since the last build (Update schedule). Once these dates are
    published, every other practice stays exactly where it is."""
    staged = st.session_state.pop("staged", None) or {"rows": [], "pins": []}
    if staged.get("backup") is not None:
        st.session_state.overrides_backup = staged["backup"]
    if staged.get("base_result") is not None:
        st.session_state.staged_base = staged["base_result"]
    st.session_state.holding = {"detail": {"rows": staged["rows"], "replace_pins": staged["pins"]}}
    st.session_state.resolve = True
    st.session_state.flash = "Updated the schedule."
    st.rerun()


def court_use(d: date, slot: str) -> dict | None:
    """Who has each court at slot on day d: {court: what}; courts the day doesn't open (a block day
    on fewer courts, a closure) read 'not open then'. None when d isn't scheduled yet (nothing to
    check against)."""
    from scheduler.config import COURTS, SLOT_TIMES, WEEKDAY_DAYTIME, WEEKDAY_KEYS, slots_overlap
    from scheduler.hours import slot_span, span_of
    from ui import dates
    if dates.run_at(d) is None:
        return None
    cleaned, closures = S.cleaned, S.closures or {}
    if d in closures:
        return {c: "closed" for c in COURTS}
    if cleaned is not None and d in cleaned.weekends:
        wk = cleaned.weekends[d]
        if slot not in wk.blocks:
            return {c: "not open then" for c in COURTS}
        used = {c: "not open then" for c in COURTS if c not in wk.courts}
    elif d.weekday() >= 5 or slot not in WEEKDAY_KEYS + WEEKDAY_DAYTIME:
        return {c: "not open then" for c in COURTS}
    else:
        used = {}
    r, _ = dates.window(d, d)
    if r is not None and len(r.assignments):
        for x in r.assignments.to_dict("records"):
            if x["date"] != d or pd.isna(x.get("court")):
                continue
            sp, mine = span_of(x), slot_span(slot)
            # a practice with its own hours holds its court for every timeslot they run into (Nov 2026)
            if not (sp[0] < mine[1] and mine[0] < sp[1] if sp and mine else slots_overlap(str(x["slot"]), slot)):
                continue
            used.setdefault(int(x["court"]), str(x["name"]))
    for tn in (cleaned.tournaments if cleaned is not None else []):
        if tn.blocks(d, slot):
            for c in tn.courts:
                used.setdefault(c, tn.name)
    if slot in SLOT_TIMES:
        a_, b_ = (h * 60 + m for h, m in SLOT_TIMES[slot])
        for p_ in S.privs or []:
            if p_["date"] == d and p_["start"] < b_ and a_ < p_["end"]:
                used.setdefault(p_["court"], f"private ({p_['coach']})")
    return used


def open_courts(d: date, slot: str, team: str = "", moving: tuple | None = None) -> list[int] | None:
    """Courts free at slot on day d (team practice courts, best first), None if d isn't scheduled yet.
    moving=(date, slot): that practice of `team` is the one being moved, so its court counts as free."""
    from scheduler.config import COURTS
    used = court_use(d, slot)
    if used is None:
        return None
    mine_ = _team_court(team, *moving) if moving and team and moving[0] == d and moving[1] == slot else None
    if mine_ is not None and used.get(mine_) == team:
        used.pop(mine_)
    return [c for c in court_order(team) if c in COURTS and c not in used]


# Which court "Any open court" gives a practice placed by hand, by age (Nov 15, 2026): 17s/18s get
# Courts 1 and 7, 14s-16s Courts 6 down to 3, 12s/13s the lower courts (3 up to 6); Court 2 only
# when every other court is taken.
COURTS_BY_AGE = [
    (17, [1, 7, 6, 5, 4, 3, 2]),
    (14, [6, 5, 4, 3, 7, 1, 2]),
    (0, [3, 4, 5, 6, 7, 1, 2]),
]


def court_order(team: str = "") -> list[int]:
    """Courts in the order a hand-placed practice of `team` should get them (see COURTS_BY_AGE)."""
    age = _team_age(team)
    for lo, order in COURTS_BY_AGE:
        if age is not None and age >= lo:
            return order
    return [1, 7, 3, 6, 5, 4, 2]  # no age known: the club's court ranks


def _team_age(team: str) -> int | None:
    if not team:
        return None
    cleaned = getattr(S, "cleaned", None)
    for t in (cleaned.teams if cleaned is not None else []):
        if t.name == team:
            return int(t.age)
    inp = getattr(S, "inp", None)
    try:
        hit = inp.teams[inp.teams["team"] == team]["age"]
        return int(hit.iloc[0]) if len(hit) else None
    except (AttributeError, KeyError, ValueError, TypeError):
        return None


def _team_court(team: str, d: date, slot: str) -> int | None:
    from ui import dates
    r, _ = dates.window(d, d, with_preview=False)
    if r is None or not len(r.assignments):
        return None
    a = r.assignments
    hit = a[(a["kind"] == "Practice") & (a["name"] == team) & (a["date"] == d) & (a["slot"] == slot)]
    return int(hit["court"].iloc[0]) if len(hit) else None


def pref_key(r: dict, who_col: str) -> tuple:
    return tuple(str(r.get(c, "") if not blank(r.get(c, "")) else "").strip()
                 for c in (who_col, "type" if who_col == "who" else "choice", "days", "dates", "times", "note"))


def change_prefs(team: str, add_wish: dict | None, add_avoid: dict | None, drop_wish: list, drop_avoid: list,
                 message: str, what: str):
    """Saves a team's preference change. Scheduling admins edit the open
    schedule and rebuild. A coach's change is applied to the latest saved
    copy (so nobody else's edits are overwritten), saved right away, and
    listed for the admins to fit in at the next Auto-schedule."""
    store, ME, VIEWER, CAN, inp = S.store, S.ME, S.VIEWER, S.CAN, S.inp
    def apply(i: ScheduleInput):
        if add_wish:
            i.wishlist = pd.concat([i.wishlist, pd.DataFrame([add_wish])], ignore_index=True)
        if add_avoid:
            i.availability = pd.concat([i.availability, pd.DataFrame([add_avoid])], ignore_index=True)
        for attr, col, keys in (("wishlist", "team", drop_wish), ("availability", "who", drop_avoid)):
            df = getattr(i, attr).fillna("")
            left = list(keys)
            keep = []
            for idx, r in df.iterrows():
                k = pref_key(r.to_dict(), col)
                if k in left:
                    left.remove(k)
                else:
                    keep.append(idx)
            setattr(i, attr, getattr(i, attr).loc[keep].reset_index(drop=True))
    if ME is not None:
        store.log(VIEWER.log_name, "Preference", f"{team}: {what}", st.session_state.project_id)
    if CAN:
        apply(inp)
        st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
        st.session_state.resolve = True
        st.session_state.flash = message + " Schedule rebuilt."
        st.rerun()
    pid = st.session_state.project_id
    rec = store.get(pid)
    if rec is None:
        st.error("This schedule was deleted.")
        return
    i_, s_, e_, settings_, r_ = read_payload(rec["payload"])
    apply(i_)
    settings_["pending_prefs"] = list(settings_.get("pending_prefs") or []) + [
        f"{VIEWER.who.label if VIEWER.who else 'A coach'} · {team}: {what}"]
    store.save(pid, rec["name"], make_payload(i_, s_, e_, settings_, r_, read_published(rec["payload"]),
                                              periods=rec["payload"].get("periods")))
    saved_changed()
    open_project(pid)
    st.session_state.flash = message + " The scheduling admins will fit it in at the next rebuild."
    st.rerun()


def cancel_own_private(was: dict, summary: str, note: str = ""):
    """A coach cancels one of their own privates (Dec 2026): no approval needed, unlike changing or adding one
    (or cancelling one more than 24 hours after it ended, which is a request).
    Taken out of the latest saved copy (so nobody else's edits are overwritten), saved right away, logged,
    and the scheduling admins are emailed so they know."""
    from scheduler import privates as pv
    from scheduler.storage import StaleSave
    store, APP_LINK, VIEWER = S.store, S.APP_LINK, S.VIEWER
    pid = st.session_state.project_id
    for attempt in range(2):  # someone else saved in between: read again and try once more
        rec = store.get(pid)
        if rec is None:
            st.error("This schedule was deleted.")
            return
        i_, s_, e_, settings_, r_ = read_payload(rec["payload"])
        pos = pv.find(i_.privates, was, s_.year)
        if pos is None:
            st.session_state.flash = "That private isn't booked anymore (it was already changed or removed)."
            open_project(pid)
            st.rerun()
        i_.privates = pv.replace(i_.privates, pos, None)
        try:
            store.save(pid, rec["name"], make_payload(i_, s_, e_, settings_, r_, read_published(rec["payload"]),
                                                      periods=rec["payload"].get("periods")),
                       expect=str(rec["updated_at"]))
            break
        except StaleSave:
            if attempt:
                st.error("Couldn't cancel it just now (the schedule was being saved). Please try again.")
                return
    me_ = VIEWER.person
    who = VIEWER.who.label if VIEWER.who else "A coach"
    email = me_.email if me_ else ""
    store.log(VIEWER.log_name, "Private cancelled", summary + (f" ({note})" if note else ""), pid)
    to = sched_admin_emails(exclude=email)
    if to:
        send_mail(to, mail.private_cancelled(who, email, summary, note, APP_LINK), reply_to=email or None)
    saved_changed()
    open_project(pid)
    st.session_state.flash = f"Cancelled: {summary}. The scheduling admins were emailed so they know."
    st.rerun()


def submit_request(kind: str, team: str, summary: str, detail: dict, note: str = ""):
    """A coach asks for a change. Saved for the scheduling admins (Requests tab) and emailed to them."""
    store, APP_LINK, VIEWER, start, end = S.store, S.APP_LINK, S.VIEWER, S.start, S.end
    me_ = VIEWER.person
    who = VIEWER.who.label if VIEWER.who else "A coach"
    email = me_.email if me_ else ""
    rid = store.add_request(email, who, kind, team, period_key(start, end), summary, detail, note)
    store.log(VIEWER.log_name, "Request", summary + (f" ({note})" if note else ""), MAIN_ID)
    req = store.get_request(rid)
    to = sched_admin_emails(exclude=email)
    err = send_mail(to, mail.new_request(req, APP_LINK), reply_to=email or None) if to else "no scheduling admins"
    st.session_state.flash = (f"Sent your request: {summary}. "
                              + ("The scheduling admins were emailed." if not err else
                                 "The scheduling admins will see it on the Requests tab.")
                              + " You'll hear back by email when it's decided.")
    st.rerun()
