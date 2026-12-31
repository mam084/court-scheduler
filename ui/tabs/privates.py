"""Privates: 1-hour private lessons, checked against the schedule."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from scheduler import clock
from scheduler import privates as pv
from scheduler.config import ALL_COURTS, COURTS, DAYS, PRACTICE_COURT, court_name, court_short
from ui import dates
from ui.common import plural
from ui.edits import cancel_own_private, submit_request
from ui.state import S


def render():
    """Privates section."""
    CAN = S.CAN
    inp = S.inp
    start = S.start
    result = S.result
    cleaned = S.cleaned
    closures = S.closures
    privs = S.privs
    priv_problems = S.priv_problems
    MY_COACH = S.MY_COACH
    st.markdown("Book **private lessons** (1 hour each). A court or coach that's already busy then is flagged. "
                "Privates show on the court view.")
    coach_opts = cleaned.coaches if cleaned else sorted({p["coach"] for p in privs})
    _span = dates.season()  # every scheduled date, so a private on any of them is checked
    _all = dates.window(*_span, with_preview=False)[0] if _span else None
    a_now = _all.assignments if _all is not None else (result.assignments if result is not None else None)
    if not CAN and not MY_COACH:
        st.info("Your login isn't linked to a coach name yet, so you can't ask for a private here. Ask an app "
                "admin to link it.")
    if st.session_state.pop("pv_clear", False):  # a coach just sent a request: start the form over (Dec 3, 2026)
        for k in ("pv_date", "pv_hour", "pv_min", "pv_ampm", "pv_type", "pv_court", "pv_team", "pv_player",
                  "pv_note"):
            st.session_state.pop(k, None)
    if CAN or MY_COACH:
        if not CAN:
            st.caption("Ask for a private: the scheduling admins approve it (you'll get an email), then it's booked.")
        with st.container(border=True):
            c1, c2, h1, h2, h3 = st.columns([2.2, 1.3, 0.9, 0.9, 1.2], vertical_alignment="bottom")
            if CAN:
                p_coach = c1.selectbox("Coach", coach_opts + ["Someone else…"], key="pv_coach",
                                       index=None, placeholder="Choose a coach")
            else:
                p_coach = MY_COACH
                c1.text_input("Coach", value=MY_COACH, disabled=True, key="pv_coach_me")
            p_date = c2.date_input("Date", value=dates.view_day(), format="MM/DD/YYYY", key="pv_date")
            p_hr = h1.selectbox("Start hour", list(range(1, 13)), index=3, key="pv_hour",
                                help="Any start time; privates are always 1 hour.")
            p_mn = h2.selectbox("Minutes", list(range(0, 60, 5)), format_func=lambda x: f":{x:02d}", key="pv_min")
            p_ap = h3.radio("AM / PM", ["AM", "PM"], index=1, horizontal=True, key="pv_ampm")
            if p_coach == "Someone else…":
                p_coach = st.text_input("Coach name", key="pv_coach_new").strip() or None
            p_start = (p_hr % 12 + (12 if p_ap == "PM" else 0)) * 60 + p_mn
            p_time = pv.clock(p_start)
            _day = dates.window(p_date, p_date)[0]  # whatever's on the calendar that day
            a_day = _day.assignments if _day is not None else None
            free = pv.free_courts(p_date, p_start, a_day, privs, ALL_COURTS)
            c1, c2, c3 = st.columns([1, 1, 2])
            p_kind = c1.radio("Type", pv.TYPES, format_func=pv.TYPE_LABELS.get, key="pv_type",
                              help="Player private (the default): one or more players. Team private: for one of "
                                   "the club's teams. Coach's personal reps: the coach's own training.")
            p_team_private = p_kind == pv.TEAM
            # Dec 21, 2026: "Any open court" (the default) puts it on Court 2 first, keeping Courts 1 and 7 free
            court_opts = [pv.ANY_COURT, PRACTICE_COURT] + [c for c in COURTS]
            p_pick = c2.selectbox("Court", court_opts, key="pv_court",
                                  format_func=lambda c: (f"Any open court ({court_name(pv.auto_court(free))})"
                                                         if c == pv.ANY_COURT
                                                         else court_name(c) + ("" if c in free else " (taken)")),
                                  help="Any open court: Court 2 first, then the practice court and the middle "
                                       "courts; Courts 7 and 1 last.")
            p_court = pv.auto_court(free) if p_pick == pv.ANY_COURT else p_pick
            my_teams = [t.name for t in cleaned.teams if p_coach in t.staff] if cleaned and p_coach else []
            all_teams = [t.name for t in cleaned.teams] if cleaned else []
            if p_team_private:
                p_team = c3.selectbox("Team", my_teams + [t for t in all_teams if t not in my_teams], key="pv_team")
            else:
                p_team = ""
                c3.caption("The coach's own reps (no players)." if p_kind == pv.REPS
                           else "A private for one or more players (not a whole team).")
            c1, c2 = st.columns(2)
            p_player = "" if p_kind == pv.REPS else c1.text_input("Player(s) (optional)", key="pv_player")
            p_note = c2.text_input("Note (optional)", key="pv_note")
            trial = {"row": -1, "coach": p_coach or "", "date": p_date, "day": DAYS[p_date.weekday()], "start": p_start,
                     "end": p_start + 60, "time": p_time, "end_label": pv.clock(p_start + 60), "court": p_court,
                     "type": p_kind, "team": p_team, "player": p_player,
                     "note": p_note, "what": ""}
            clash = pv.conflicts(privs + [trial], a_day, closures).get(-1, []) if p_coach else []
            taken = pv.court_conflicts(privs + [trial], a_day).get(-1, [])
            clash = [c for c in clash if c not in taken]
            _taken_note(taken, free)
            if clash:
                st.warning("Heads up: " + "; ".join(clash) + ".")
            if not CAN and st.button("Send request", type="primary", key="pv_request", disabled=bool(taken)):
                st.session_state.pv_clear = True
                row = {"coach": p_coach, "date": f"{p_date:%m/%d/%Y}", "time": p_time, "court": court_short(p_court),
                       "type": trial["type"], "team": p_team, "player": p_player.strip(), "note": p_note.strip()}
                submit_request("private", p_team,
                               f"{pv.TYPE_LABELS[p_kind]} for {p_coach}: {p_date:%a %b %-d} {p_time}, "
                               f"{court_name(p_court)}"
                               + (f" ({p_team})" if p_team else ""), {"private": row},
                               ("; ".join(clash) + ". " if clash else "") + p_note.strip())
            if CAN and st.button("Book private", type="primary", disabled=not p_coach or bool(taken)):
                row = {"coach": p_coach, "date": f"{p_date:%m/%d/%Y}", "time": p_time, "court": court_short(p_court),
                       "type": trial["type"], "team": p_team, "player": p_player.strip(), "note": p_note.strip()}
                inp.privates = pd.concat([inp.privates, pd.DataFrame([row])], ignore_index=True)
                st.session_state.flash = (f"Booked {pv.TYPE_LABELS[p_kind].lower()}: {p_coach}, {p_date:%a %b %-d} "
                                          f"{p_time}, {court_name(p_court)}"
                                          + (" (flagged: " + "; ".join(clash) + ")" if clash else "") + ".")
                st.rerun()

    for msg in priv_problems:
        st.error(msg)
    st.subheader("Privates")
    if not privs:
        st.caption("None booked yet.")
    else:
        flags = pv.conflicts(privs, a_now, closures)
        c1, c2, c3 = st.columns([2, 1, 1])
        who = c1.multiselect("Only show these coaches", sorted({p["coach"] for p in privs}), key="pv_filter")
        kind = c2.selectbox("Type", ["All"] + pv.TYPES, key="pv_kind",
                            format_func=lambda k: pv.TYPE_LABELS.get(k, k))
        only_flag = c3.toggle("Only conflicts", key="pv_only_flag", disabled=not flags)
        shown = [p for p in privs if (not who or p["coach"] in who) and (kind == "All" or p["type"] == kind)
                 and (not only_flag or p["row"] in flags)]
        if flags:
            st.warning(f"{plural(len(flags), 'private')} {'clashes' if len(flags) == 1 else 'clash'} with the "
                       "schedule or another private (see the Conflict column).")
        st.dataframe(pd.DataFrame([{
            "Coach": p["coach"], "Date": f"{p['date']:%a %b %-d}", "Time": f"{p['time']}–{p['end_label']}",
            "Court": court_name(p["court"]), "Type": pv.TYPE_LABELS[p["type"]], "Team": p["team"],
            "Player": p["player"],
            "Note": p["note"], "Conflict": "; ".join(flags.get(p["row"], []))} for p in shown]),
            hide_index=True, width="stretch")
        lab = {p["row"]: f"{p['coach']} · {p['date']:%a %b %-d} {p['time']} · {court_name(p['court'])}" for p in shown}
        c1, c2 = st.columns([3, 1])
        drop = c1.multiselect("Remove privates", list(lab), format_func=lambda i: lab[i], key="pv_drop") if CAN else []
        if CAN and c2.button("Remove", disabled=not drop, width="stretch", key="pv_drop_btn"):
            inp.privates = inp.privates.reset_index(drop=True).drop(index=drop).reset_index(drop=True)
            st.session_state.flash = f"Removed {plural(len(drop), 'private')}."
            st.rerun()
        st.caption(f"{plural(len(privs), 'private')} booked · {pv.type_counts(privs)}")
        _change(privs, coach_opts)
    # Download: any dates (Nov 29, 2026). Defaults to every booked private's dates.
    with st.expander("Download privates", expanded=False):
        ds = [p["date"] for p in privs]
        d0, d1 = dates.download_range("pv", (min(ds), max(ds)) if ds else (start, start))
        dl = [p for p in privs if d0 <= p["date"] <= d1]
        st.caption(f"{plural(len(dl), 'private')} from {d0:%b %-d, %Y} to {d1:%b %-d, %Y}.")
        st.download_button("Download every coach's privates (Excel)",
                           lambda: pv.to_excel(dl, coach_opts, pv.conflicts(privs, a_now, closures)),
                           f"privates_{d0:%Y%m%d}-{d1:%Y%m%d}.xlsx", width="stretch",
                           help="A Coaches sheet with every coach and their player / team / coach's reps counts, "
                                "one list of the privates on these dates, and a sheet per coach.")


# ---- Changing or cancelling a booked private (Nov 20, 2026) ---------------------------------------
# Admins change a private straight away. Coaches ask to change one of theirs: the request goes to the
# Requests tab, like their other requests, and approving it changes the booking. A coach cancelling
# one of their own privates needs no approval (Dec 2026): it comes off right away and the admins are emailed.
# Dec 31, 2026: that holds until 24 hours after the private ended; from then on cancelling is a request too.

def _fields(key: str, p0: dict, others: list[dict], coach_opts: list[str], pick_coach: bool):
    """The private's details, filled in from `p0`, checked against the schedule and the `others`.
    Returns (the private as a sheet row, what it clashes with)."""
    c1, c2, h1, h2, h3 = st.columns([2.2, 1.3, 0.9, 0.9, 1.2], vertical_alignment="bottom")
    if pick_coach:
        opts = coach_opts if p0["coach"] in coach_opts else [p0["coach"]] + coach_opts
        coach = c1.selectbox("Coach", opts, index=opts.index(p0["coach"]), key=f"{key}_coach")
    else:
        coach = p0["coach"]
        c1.text_input("Coach", value=coach, disabled=True, key=f"{key}_coach_me")
    p_date = c2.date_input("Date", value=p0["date"], format="MM/DD/YYYY", key=f"{key}_date")
    hr, mn = divmod(p0["start"], 60)
    p_hr = h1.selectbox("Start hour", list(range(1, 13)), index=(hr % 12 or 12) - 1, key=f"{key}_hour")
    mins = list(range(0, 60, 5))
    p_mn = h2.selectbox("Minutes", mins, index=mins.index(mn - mn % 5), format_func=lambda x: f":{x:02d}",
                        key=f"{key}_min")
    p_ap = h3.radio("AM / PM", ["AM", "PM"], index=1 if hr >= 12 else 0, horizontal=True, key=f"{key}_ampm")
    p_start = (p_hr % 12 + (12 if p_ap == "PM" else 0)) * 60 + p_mn
    _day = dates.window(p_date, p_date)[0]
    a_day = _day.assignments if _day is not None else None
    free = pv.free_courts(p_date, p_start, a_day, others, ALL_COURTS)
    c1, c2, c3 = st.columns([1, 1, 2])
    p_kind = c1.radio("Type", pv.TYPES, index=pv.TYPES.index(p0["type"]), format_func=pv.TYPE_LABELS.get,
                      key=f"{key}_type")
    court_opts = [PRACTICE_COURT] + list(COURTS)
    p_court = c2.selectbox("Court", court_opts, index=court_opts.index(p0["court"]) if p0["court"] in court_opts
                           else 0, key=f"{key}_court",
                           format_func=lambda c: court_name(c) + ("" if c in free else " (taken)"))
    cleaned = S.cleaned
    all_teams = [t.name for t in cleaned.teams] if cleaned else []
    if p_kind == pv.TEAM:
        mine_ = [t.name for t in cleaned.teams if coach in t.staff] if cleaned else []
        opts = mine_ + [t for t in all_teams if t not in mine_]
        if p0.get("team") and p0["team"] not in opts:
            opts = [p0["team"]] + opts
        p_team = c3.selectbox("Team", opts, index=opts.index(p0["team"]) if p0.get("team") in opts else 0,
                              key=f"{key}_team")
    else:
        p_team = ""
    c1, c2 = st.columns(2)
    p_player = "" if p_kind == pv.REPS else c1.text_input("Player(s) (optional)", value=p0.get("player", ""),
                                                          key=f"{key}_player")
    p_note = c2.text_input("Note (optional)", value=p0.get("note", ""), key=f"{key}_note")
    row = {"coach": coach, "date": f"{p_date:%m/%d/%Y}", "time": pv.clock(p_start), "court": court_short(p_court),
           "type": p_kind, "team": p_team, "player": p_player.strip(), "note": p_note.strip()}
    trial = dict(p0, row=-1, coach=coach, date=p_date, day=DAYS[p_date.weekday()], start=p_start,
                 end=p_start + 60, time=pv.clock(p_start), end_label=pv.clock(p_start + 60), court=p_court,
                 type=p_kind, team=p_team)
    clash = pv.conflicts(others + [trial], a_day, S.closures).get(-1, [])
    taken = pv.court_conflicts(others + [trial], a_day).get(-1, [])
    clash = [c for c in clash if c not in taken]
    _taken_note(taken, free)
    if clash:
        st.warning("Heads up: " + "; ".join(clash) + ".")
    return row, clash, bool(taken)


def _taken_note(taken: list[str], free: list) -> None:
    """Dec 15, 2026: a court that's taken then can't get the private; say what's there and what's open."""
    if taken:
        open_ = ", ".join(court_name(c) for c in free)
        st.error("That court is taken then: " + "; ".join(taken) + ". "
                 + (f"Open then: {open_}." if open_ else "No court is open then: pick another time."))


def _change(privs: list[dict], coach_opts: list[str]):
    """Admins: change or remove a booked private. Coaches: ask to change one of theirs, or cancel it."""
    CAN, MY_COACH = S.CAN, S.MY_COACH
    if CAN:
        pick = privs
        title = "Change a private"
    elif MY_COACH:
        today = clock.today()
        own = [p for p in privs if p["coach"] == MY_COACH]
        # What's coming up first, then past ones (they can still be cancelled), latest first
        pick = [p for p in own if p["date"] >= today] + [p for p in reversed(own) if p["date"] < today]
        title = "Change or cancel one of my privates"
    else:
        return
    st.markdown(f"**{title}**")
    if st.session_state.pop("_pv_edit_reset", False):  # after a change, start with nothing picked
        st.session_state.pop("pv_edit_pick", None)
    if not pick:
        st.caption("You don't have any privates booked." if not CAN else "None booked yet.")
        return
    lab = {p["row"]: f"{p['coach']} · {pv.describe(p)}" + (f" · {p['player'] or p['team']}"
                                                         if p["player"] or p["team"] else "") for p in pick}
    sel = st.selectbox("Private", list(lab), index=None, format_func=lambda i: lab[i], key="pv_edit_pick",
                       placeholder="Choose a private to change" + ("" if CAN else " or cancel"))
    if sel is None:
        return
    p0 = next(p for p in privs if p["row"] == sel)
    others = [p for p in privs if p["row"] != sel]
    was = pv.sheet_row(p0)
    if not CAN and p0["date"] < clock.today():  # already happened: nothing to change, only to cancel
        with st.container(border=True):
            _cancel(p0, was, st.text_input("Note to the scheduling admins (optional)", key=f"pv_edit_why_{sel}",
                                           placeholder="e.g. the player didn't show up"))
        return
    with st.container(border=True):
        row, clash, taken = _fields(f"pe_{sel}", p0, others, coach_opts, pick_coach=CAN)
        same = row == was
        flag = (" (flagged: " + "; ".join(clash) + ")") if clash else ""
        if CAN:
            c1, c2, _ = st.columns([1, 1, 2])
            if c1.button("Save changes", type="primary", disabled=same or taken, key="pv_edit_save", width="stretch"):
                S.inp.privates = pv.replace(S.inp.privates, sel, row)
                new = pv.rows(pd.DataFrame([row]), S.start.year)[0][0]
                st.session_state["_pv_edit_reset"] = True
                st.session_state.flash = (f"Changed {p0['coach']}'s private: {pv.describe(p0)} → "
                                          f"{pv.describe(new)}{flag}.")
                st.rerun()
            if c2.button("Remove this private", key="pv_edit_rm", width="stretch"):
                S.inp.privates = pv.replace(S.inp.privates, sel, None)
                st.session_state["_pv_edit_reset"] = True
                st.session_state.flash = f"Removed {p0['coach']}'s private ({pv.describe(p0)})."
                st.rerun()
        else:
            st.caption("A change needs a scheduling admin's OK (you'll get an email); until then it stays as it is. "
                       f"Cancelling takes it off right away, up to {pv.CANCEL_HOURS} hours after it ends.")
            why = st.text_input("Note to the scheduling admins (optional)", key=f"pv_edit_why_{sel}",
                                placeholder="e.g. the player can't make 4:00 anymore")
            c1, c2, _ = st.columns([1, 1, 2])
            if c1.button("Ask to change", type="primary", disabled=same or taken, key="pv_edit_ask", width="stretch"):
                new = pv.rows(pd.DataFrame([row]), S.start.year)[0][0]
                st.session_state["_pv_edit_reset"] = True
                submit_request("private_change", row["team"],
                               f"Change {p0['coach']}'s private: {pv.describe(p0)} → {pv.describe(new)}",
                               {"private": row, "was": was},
                               ("; ".join(clash) + ". " if clash else "") + why.strip())
            _cancel(p0, was, why, c2)


def _cancel(p0: dict, was: dict, why: str, where=None):
    """A coach cancelling one of their own privates. No approval needed (Dec 2026) until 24 hours after it
    ended; after that it's a request for the scheduling admins (Dec 31, 2026). `where`: the button's column."""
    sel = p0["row"]
    if pv.cancel_needs_ok(p0, clock.moment()):
        me = S.VIEWER.person
        if any(r["kind"] == "private_cancel" and r["detail"].get("was") == was
               for r in S.store.requests("pending", me.email if me else None)):
            st.info("You've asked to cancel this one. It stays on until a scheduling admin approves it.")
            return
        st.caption(f"This private ended more than {pv.CANCEL_HOURS} hours ago, so cancelling it needs a scheduling "
                   "admin's OK (you'll get an email). It stays on until then.")
        if st.button("Ask to cancel", type="primary", key="pv_cancel_ask"):
            st.session_state["_pv_edit_reset"] = True
            submit_request("private_cancel", p0["team"],
                           f"Cancel {p0['coach']}'s past private: {pv.describe(p0)}", {"was": was}, why.strip())
        return
    if where is None:
        st.caption(f"Cancelling takes it off right away, up to {pv.CANCEL_HOURS} hours after it ends.")
    if (where or st).button("Cancel this private", key="pv_edit_cancel", width="stretch" if where else "content"):
        st.session_state["_pv_cancel_sure"] = sel
    if st.session_state.get("_pv_cancel_sure") == sel:
        st.warning(f"Cancel {pv.describe(p0)}? It comes off the schedule right away.")
        c1, c2, _ = st.columns([1, 1, 2])
        if c1.button("Yes, cancel it", type="primary", key="pv_cancel_yes", width="stretch"):
            st.session_state.pop("_pv_cancel_sure", None)
            st.session_state["_pv_edit_reset"] = True
            cancel_own_private(was, f"{p0['coach']}'s private, {pv.describe(p0)}", why.strip())
        if c2.button("Keep it", key="pv_cancel_no", width="stretch"):
            st.session_state.pop("_pv_cancel_sure", None)
            st.rerun()
