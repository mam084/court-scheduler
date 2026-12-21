"""Requests: coaches' change requests for the scheduling admins to approve or decline."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from scheduler import clock
from scheduler import google as gsvc
from scheduler import privates as pv
from scheduler import rooms as rm
from scheduler.config import ALL_COURTS, DAYS, SLOTS, court_name, court_short
from scheduler.data import COLUMNS
from scheduler.solver import week_start
from scheduler.storage import MAIN_ID
from scheduler.views import club_stripes, court_grid_html, week_dates
from ui import dates
from ui.common import decided, g_conn
from ui.edits import apply_overrides, court_use, open_courts
from ui.state import S


def _req_when(r: dict) -> str:
    ts = pd.Timestamp(r["created_at"])
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.tz_convert("America/Los_Angeles").strftime("%b %-d, %-I:%M %p")


def approve(req: dict, note: str):
    """Puts a request's change into the schedule; it's marked approved once the rebuild works."""
    inp = S.inp
    d = req["detail"]
    if req["kind"] in ("private", "private_change", "private_cancel", "room"):
        # Dec 3, 2026: a private request is marked approved (and the coach emailed) only once the
        # private is saved: session.autosave finishes it. If the save is stopped (someone else changed
        # the schedule meanwhile), the request stays waiting and can be approved again.
        busy = st.session_state.get("approving_private")
        now = S.store.get_request(req["id"])
        if (busy and busy[0]["id"] == req["id"]) or not now or now["status"] != "pending":
            st.rerun()  # already being approved (a second click) or already decided: add nothing
        if req["kind"] == "room":  # Dec 20, 2026: a coach's conference room request
            ok_, _ = _room_check(req)
            if not ok_:
                st.session_state.flash = "That room is already reserved then. Decline the request with a note."
                st.rerun()
            rooms_ = getattr(inp, "rooms", None)
            if not isinstance(rooms_, pd.DataFrame):
                rooms_ = pd.DataFrame(columns=COLUMNS["Rooms"])
            inp.rooms = pd.concat([rooms_, pd.DataFrame([d["room"]], columns=COLUMNS["Rooms"])],
                                  ignore_index=True).astype(object)
        elif req["kind"] == "private":
            inp.privates = pd.concat([inp.privates, pd.DataFrame([d["private"]])], ignore_index=True)
        else:  # Nov 20, 2026
            pos = pv.find(inp.privates, d["was"], _year())
            if pos is None:
                st.session_state.flash = ("That private isn't booked anymore (it was changed or removed), so "
                                          "there's nothing to change. Decline the request with a note.")
                st.rerun()
            inp.privates = pv.replace(inp.privates, pos, d["private"] if req["kind"] == "private_change" else None)
        st.session_state.approving_private = (req, note)
        st.session_state._force_save = True
        st.rerun()
    st.session_state.approving = req
    st.session_state.approving_note = note
    rp = d.get("replace_pin")
    apply_overrides(d["rows"], f"Applying: {req['summary']}…",
                    replace_pin=(rp[0], date.fromisoformat(rp[1]), rp[2]) if rp else None)


def _target(req: dict) -> tuple[dict | None, tuple | None]:
    """A move or extra request's new practice (its Add/Extra row) and, for a move, (date, slot) it leaves."""
    rows = (req.get("detail") or {}).get("rows") or []
    row = next((r for r in rows if str(r.get("action", "")).strip().lower() in ("add", "extra")), None)
    rp = (req.get("detail") or {}).get("replace_pin")
    moving = (date.fromisoformat(rp[1]), rp[2]) if rp else None
    return row, moving


def _preview(req: dict, row: dict, d: date, slot: str, court, moving: tuple | None):
    """The request drawn on its week's court view: the new practice (and, for a move, where it
    leaves from) standing out, everything else faded."""
    team = row["team"]
    ws = week_start(d)
    r, _ = dates.window(ws, ws + timedelta(days=6))
    if r is None:
        st.caption("Nothing on the calendar that week yet.")
        return
    a = r.assignments.copy()
    mine_ = a[(a["kind"] == "Practice") & (a["name"] == team)]
    info = mine_.iloc[0].to_dict() if len(mine_) else {}
    if not info and S.cleaned is not None:
        t = next((x for x in S.cleaned.teams if x.name == team), None)
        info = {"club": t.club, "age": t.age, "coach": "; ".join(t.staff)} if t else {}
    names = {f"{team} · requested"}
    if moving:
        hit = (a["kind"] == "Practice") & (a["name"] == team) & (a["date"] == moving[0]) & (a["slot"] == moving[1])
        a.loc[hit, "name"] = f"{team} · moving from here"
        names.add(f"{team} · moving from here")
    if court is not None:
        new = {"date": d, "day": DAYS[d.weekday()], "slot": slot, "slot_label": SLOTS.get(slot, slot),
               "court": int(court), "kind": "Practice", "name": f"{team} · requested", "club": info.get("club", ""),
               "age": info.get("age"), "coach": info.get("coach", ""), "on_pattern": True,
               "extra": str(row.get("action", "")).lower() == "extra", "paired": ""}
        a = pd.concat([a, pd.DataFrame([new])], ignore_index=True)
    dd = week_dates(ws, ws, ws + timedelta(days=6), r.weekend_dates)
    st.markdown(court_grid_html(a, dd, S.closures, names, club_stripes(a["club"]), r.tournaments,
                                r.weekend_dates, privates=[p for p in (S.privs or []) if week_start(p["date"]) == ws]),
                unsafe_allow_html=True)


def _review(req: dict) -> tuple[bool, dict | None]:
    """What approving a move or extra would do, checked against the calendar: is the court (or any
    court) open then? Approving never pushes out anything already there. Returns (can approve, the
    request with the court it goes on)."""
    row, moving = _target(req)
    if row is None:
        return True, req
    team, slot = row["team"], str(row["time"]).strip()
    try:
        d = pd.to_datetime(str(row["date"])).date()
    except (ValueError, TypeError):
        return True, req
    want = int(row["court"]) if str(row.get("court", "")).strip().isdigit() else None
    free = open_courts(d, slot, team, moving)
    rid = req["id"]
    court = want
    if free is None:
        st.caption(f"{d:%b %-d} isn't scheduled yet: approving saves it, and it goes in "
                   + (f"on Court {want} " if want else "") + "when those dates are scheduled.")
    else:
        used = court_use(d, slot) or {}
        if want and want in free:
            st.caption(f"✓ Court {want} is open then.")
        elif want:
            st.warning(f"Court {want} is taken then ({used.get(want, 'booked')}).")
        if not free:
            st.error(f"No court is open {d:%a %b %-d} at {slot}. Decline it with a note (e.g. an open time).")
            court = None
        elif not (want and want in free):
            court = st.selectbox("Put it on", free, format_func=lambda c: f"Court {c}", key=f"rq_court_{rid}",
                                 help="Only courts open then are listed, so nothing already there moves.")
    with st.expander("Where it would go", expanded=True):
        _preview(req, row, d, slot, court if court is not None else (want if free is None else None), moving)
    if free is not None and court is None:
        return False, None
    if court is None:
        return True, req
    rows = [dict(r, court=str(court)) if r is row else r for r in req["detail"]["rows"]]
    return True, dict(req, detail=dict(req["detail"], rows=rows))


def _year() -> int:
    return S.start.year if S.start else clock.today().year


def _booked_now(req: dict) -> dict | None:
    """For a change or cancel request: the private it's about, as it's booked now (None once it's gone)."""
    was = (req.get("detail") or {}).get("was") or {}
    pos = pv.find(S.inp.privates, was, _year()) if was else None
    return next((p for p in (S.privs or []) if p["row"] == pos), None) if pos is not None else None


def _room_check(req: dict) -> tuple[bool, str]:
    """A room request: (still free?, what's there if not)."""
    one = rm.reservations(pd.DataFrame([(req.get("detail") or {}).get("room") or {}], columns=COLUMNS["Rooms"]))
    if not one:
        return False, "Couldn't read this request's room, date or times."
    r = one[0]
    clash = rm.clashes(rm.reservations(getattr(S.inp, "rooms", None)), r["room"], r["date"], r["start"], r["end"])
    return (not clash), "; ".join(rm.describe(c) for c in clash)


def _review_room(req: dict) -> tuple[bool, dict]:
    """A coach's conference room request (Dec 20, 2026): is the room still free then?"""
    ok_, what = _room_check(req)
    if not ok_:
        st.warning(("Already reserved then: " + what + ".") if what and not what.startswith("Couldn't")
                   else what)
    else:
        st.caption("The room is free then. Approving reserves it (Rooms tab).")
    return ok_, req


def _review_private_cancel(req: dict) -> tuple[bool, dict]:
    """A coach asking to cancel a private: is it still booked?"""
    p = _booked_now(req)
    if p is None:
        st.warning("That private isn't booked anymore (it was changed or removed). Decline or remove the request.")
        return False, req
    st.caption(f"Approving takes it off: {p['coach']}, {pv.describe(p)}"
               + (f" ({p['player'] or p['team']})" if p["player"] or p["team"] else "") + ".")
    return True, req


def _review_private(req: dict) -> tuple[bool, dict]:
    """A private request drawn on its week's court view, with what it clashes with (court, coach,
    another private, a closure). A taken court can be swapped for one that's open then. Returns
    (can approve, the request with the court it goes on)."""
    row = dict((req.get("detail") or {}).get("private") or {})
    year = S.start.year if S.start else clock.today().year
    got, bad = pv.rows(pd.DataFrame([row]), year)
    if not got:
        st.caption("Couldn't read this private's date or time" + (f" ({bad[0]})" if bad else "") + ".")
        return True, req
    p = got[0]
    d, rid = p["date"], req["id"]
    day_r = dates.window(d, d)[0]
    a_day = day_r.assignments if day_r is not None else None
    others = list(S.privs or [])
    if req["kind"] == "private_change":  # it moves from where it's booked now, so that doesn't clash
        now = _booked_now(req)
        if now is None:
            st.warning("That private isn't booked anymore (it was changed or removed). Decline or remove the "
                       "request.")
            return False, req
        others = [x for x in others if x["row"] != now["row"]]
        st.caption(f"Now: {pv.describe(now)} → asked for: {pv.describe(p)}")
    free = pv.free_courts(d, p["start"], a_day, others, ALL_COURTS)
    asked = p["court"]
    if free:
        # Dec 21, 2026: the court can always be changed here before approving (not only when the asked-for
        # one is taken), so "moved to Court 2" happens in one step; the coach's email says where it went.
        if asked not in free:
            st.warning(f"{court_name(asked)} is taken then. Pick an open court below.")
        default = asked if asked in free else pv.auto_court(free)
        p["court"] = st.selectbox("Court", free, index=free.index(default), key=f"rq_pv_court_{rid}",
                                  format_func=lambda c: court_name(c) + (" (asked for)" if c == asked else ""),
                                  help="Only courts open then are listed. Change it here, then Approve.")
        if p["court"] != asked:
            row["court"] = court_short(p["court"])
            req = dict(req, summary=str(req["summary"]).replace(court_name(asked), court_name(p["court"])),
                       detail=dict(req["detail"], private=row, court_moved=[court_name(asked), court_name(p["court"])]))
    clash = pv.conflicts(others + [dict(p, row=-1)], a_day, S.closures).get(-1, [])
    taken = pv.court_conflicts(others + [dict(p, row=-1)], a_day).get(-1, [])
    clash = [c for c in clash if c not in taken]
    if taken:  # Dec 15, 2026: never approved onto a taken court
        st.error("No court is open then (" + "; ".join(taken) + "). Decline it, or ask the coach for another time.")
    if clash:
        st.warning("Heads up: " + "; ".join(clash) + ".")
    elif not taken:
        st.caption(f"✓ {court_name(p['court'])} and {p['coach']} are free then.")
    with st.expander("Where it would go", expanded=True):
        ws = week_start(d)
        r, _ = dates.window(ws, ws + timedelta(days=6))
        if r is None:
            st.caption("Nothing on the calendar that week yet.")
        else:
            a = r.assignments
            dd = week_dates(ws, ws, ws + timedelta(days=6), r.weekend_dates)
            week_pv = [x for x in others if week_start(x["date"]) == ws] + [dict(p, requested=True)]
            st.markdown(court_grid_html(a, dd, S.closures, {p["coach"]}, club_stripes(a["club"]), r.tournaments,
                                        r.weekend_dates, privates=week_pv), unsafe_allow_html=True)
            st.caption(f"The dashed private is the request. {p['coach']}'s practices and privates stand out; "
                       "everything else is faded.")
    return not taken, req


def _pending_card(r: dict, me_email: str):
    """One waiting request: what it is, where it would go, and approve / decline / remove."""
    store, VIEWER = S.store, S.VIEWER
    with st.container(border=True):
        st.markdown(f"**{r['summary']}**  \n{r['email'] or 'no email'} · asked {_req_when(r)}"
                    + (f"  \n_{r['note']}_" if r["note"] else ""))
        own = bool(me_email) and r["email"] == me_email
        if own:
            st.caption("You asked for this, so another scheduling admin has to decide it.")
        ok_, r_go = (_review(r) if r["kind"] in ("move", "extra")
                     else _review_private(r) if r["kind"] in ("private", "private_change")
                     else _review_private_cancel(r) if r["kind"] == "private_cancel"
                     else _review_room(r) if r["kind"] == "room" else (True, r))
        c1, c2, c3, c4 = st.columns([3, 1, 1, 1], vertical_alignment="bottom")
        note_ = c1.text_input("Note to the coach (optional)", key=f"rq_note_{r['id']}",
                              placeholder="e.g. moved to Court 5 instead")
        moved = (r_go.get("detail") or {}).get("court_moved")
        if moved:
            st.caption(f"Goes on **{moved[1]}** instead of {moved[0]}. The coach's email will say so.")
        if c2.button("Approve", type="primary", key=f"rq_ok_{r['id']}", width="stretch",
                     disabled=own or not ok_):
            note_ = note_.strip()
            if moved and moved[1].lower() not in note_.lower():  # Dec 21, 2026: say where it went
                note_ = (f"Moved to {moved[1]} (you asked for {moved[0]})." + (" " + note_ if note_ else ""))
            approve(r_go, note_)
        if c3.button("Decline", key=f"rq_no_{r['id']}", width="stretch", disabled=own):
            st.session_state.flash = decided(r, "denied", note_.strip())
            st.rerun()
        if c4.button("Remove", key=f"rq_rm_{r['id']}", width="stretch",
                     help="Take it off the list without approving or declining it. Nobody is emailed."):
            store.delete_requests([r["id"]])
            store.log(VIEWER.log_name, "Request removed", r["summary"], MAIN_ID)
            st.session_state.flash = f"Removed the request: {r['summary']}."
            st.rerun()


_KIND = {"move": "move", "extra": "extra practice", "cancel": "cancel", "private": "private",
         "private_change": "private change", "private_cancel": "private cancel", "room": "conference room"}


def render():
    """Requests section."""
    store, VIEWER, CAN = S.store, S.VIEWER, S.CAN
    me_email = VIEWER.person.email if VIEWER.person else ""
    if CAN:
        st.markdown("Coaches' requests, grouped by coach. Each one shows where it would go on that week's courts. "
                    "**Approve** puts it on an open court (never pushing anything out) and emails the coach; "
                    "**Decline** emails them your note. Nobody approves their own request.")
        conn_ = g_conn()
        if not gsvc.can_email(conn_):
            st.caption("Email isn't connected yet (Access → Google connection), so nobody gets emailed for now.")
        pend = store.requests("pending")
        if not pend:
            st.success("No requests waiting.")
        # Grouped by coach (Nov 2026): whoever has waited longest comes first, and each coach's
        # requests are in the order they asked.
        by_coach: dict[str, list[dict]] = {}
        for r in sorted(pend, key=lambda r: str(r["created_at"])):
            by_coach.setdefault(r["who"] or r["email"] or "Unknown", []).append(r)
        if len(by_coach) > 1:
            st.caption(f"{len(pend)} requests from {len(by_coach)} coaches, longest waiting first.")
        for who, reqs in by_coach.items():
            kinds = sorted({_KIND.get(r["kind"], r["kind"]) for r in reqs})
            with st.container(border=True):
                st.markdown(f"#### {who}")
                st.caption(f"{len(reqs)} request{'s' if len(reqs) != 1 else ''} · {', '.join(kinds)}")
                for r in reqs:
                    _pending_card(r, me_email)
        done_ = sorted([r for r in store.requests() if r["status"] != "pending"][:50],
                       key=lambda r: (str(r["who"]).lower(), -pd.Timestamp(r["created_at"]).value))
        if done_:
            with st.expander(f"Decided ({len(done_)})"):
                h1, h2 = st.columns([3, 1], vertical_alignment="bottom")
                sure_h = h1.checkbox(f"Yes, clear all {len(done_)} decided requests", key="rq_clear_sure",
                                     help="Removes them from this list for good. The activity log keeps a record.")
                if h2.button("Clear history", disabled=not sure_h, width="stretch", key="rq_clear"):
                    n_ = store.delete_requests(decided=True)
                    store.log(VIEWER.log_name, "Request history cleared", f"{n_} removed", MAIN_ID)
                    st.session_state.flash = f"Cleared {n_} decided request{'s' if n_ != 1 else ''}."
                    st.rerun()
                st.dataframe(pd.DataFrame([{
                    "Who": r["who"], "Asked": _req_when(r), "Request": r["summary"],
                    "Decision": {"approved": "Approved", "denied": "Declined", "withdrawn": "Withdrawn"}.get(
                        r["status"], r["status"]),
                    "By": r["decided_by"], "Note": r["decision_note"]} for r in done_]),
                    hide_index=True, width="stretch")
    else:
        st.markdown("Your requests and what was decided. Ask for practice changes in **Ask for a change**, for "
                    "privates in **Privates**, and for a conference room in **Rooms**.")
        mine_ = store.requests(email=me_email) if me_email else []
        if not mine_:
            st.caption("No requests yet.")
        elif any(r["status"] != "pending" for r in mine_):
            if st.button("Clear my finished requests", key="rq_mine_clear",
                         help="Removes your approved, declined and withdrawn requests from this list."):
                store.delete_requests(decided=True, email=me_email)
                st.session_state.flash = "Cleared your finished requests."
                st.rerun()
        for r in mine_:
            badge = {"pending": "⏳ Waiting", "approved": "✅ Approved", "denied": "✖ Declined",
                     "withdrawn": "Withdrawn"}.get(r["status"], r["status"])
            with st.container(border=True):
                st.markdown(f"**{r['summary']}**  \n{badge} · asked {_req_when(r)}"
                            + (f"  \n{r['decided_by']}: _{r['decision_note']}_" if r["decision_note"] else ""))
                if r["status"] == "pending" and st.button("Withdraw", key=f"rq_wd_{r['id']}"):
                    store.decide_request(r["id"], "withdrawn", me_email)
                    store.log(VIEWER.log_name, "Request withdrawn", r["summary"], MAIN_ID)
                    st.session_state.flash = "Withdrawn."
                    st.rerun()
