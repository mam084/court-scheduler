"""Edit practices: move, add or remove practices, usual days, practices a week, coaches' preferences and requests."""

from __future__ import annotations

import contextlib

import pandas as pd
import streamlit as st

from scheduler.config import (
    COURTS,
    MAX_PRACTICES_PER_WEEK,
    PRACTICES_PER_WEEK,
    SLOT_KEYS,
    SLOTS,
    WEEKDAY_DAYTIME,
    WEEKDAY_KEYS,
    WEEKDAYS,
    WEEKEND_KEYS,
    slots_overlap,
    week_start,
)
from scheduler.data import COLUMNS, parse_breaks
from ui import dates
from ui.common import plural, tournament_note, upcoming_then_past
from ui.edits import apply_overrides, change_prefs, open_courts, pref_key, submit_request
from ui.state import S

TEAM_SLOT_CHOICES = WEEKDAY_KEYS + WEEKEND_KEYS


def team_slot_label(k: str) -> str:
    """A practice time for pickers, marking daytime blocks on a regular weekday."""
    return SLOTS[k]


def _open_day(d):
    """The open day (2-hour blocks) on date d, or None for a regular day."""
    from ui.common import cleaned_inputs
    cleaned = S.cleaned
    if cleaned is None or not (S.start <= d <= S.end):
        try:
            cleaned = cleaned_inputs(S.inp, d, d)
        except ValueError:
            return None
    return cleaned.weekends.get(d) if cleaned is not None else None


def slot_choices(d) -> list[str]:
    """The practice times that exist on date d: an open day's 2-hour blocks (weekends, school breaks),
    or a regular weekday's 3:45 / 5:30 / 7:20 plus the daytime blocks a practice can be added at by
    hand (a day off school). Nov 2026: coaches were picking 5:30 on open days."""
    wk = _open_day(d)
    if wk is not None:
        return [k for k in WEEKEND_KEYS if k in wk.blocks] or list(WEEKEND_KEYS)
    if d.weekday() >= 5:
        return list(WEEKEND_KEYS)
    return WEEKDAY_KEYS + WEEKDAY_DAYTIME


def slot_label_on(d):
    """Labels for slot_choices(d): daytime blocks on a regular weekday say so."""
    regular = _open_day(d) is None and d.weekday() < 5
    return lambda k: SLOTS[k] + (" (daytime, a day off school)" if regular and k in WEEKDAY_DAYTIME else "")


def time_pick(label: str, d, key: str, current: str | None = None) -> str:
    """A practice time for date d, offering only the times that day has, and saying so on an open day."""
    choices = slot_choices(d)
    wk = _open_day(d)
    if wk is not None:
        st.caption(f"**{d:%a %b %-d} is an open day**: practices are in 2-hour blocks "
                   f"({', '.join(SLOTS[k] for k in choices)}), not the usual 3:45 / 5:30 / 7:20.")
    if st.session_state.get(key) not in (None, *choices):
        st.session_state.pop(key)  # a time from the date picked before, which this day doesn't have
    default = current if current in choices else ("5:30" if "5:30" in choices else choices[0])
    return st.selectbox(label, choices, format_func=slot_label_on(d), index=choices.index(default), key=key)






def _from_view(tp: pd.DataFrame) -> int:
    """The practice list opens on the practice picked on My schedule, else the first practice on or
    after the day being looked at."""
    hint = st.session_state.pop("ed_hint", None)
    if hint and len(tp):
        hit = [i for i, (x, s_) in enumerate(zip(tp["date"], tp["slot"])) if (x, s_) == tuple(hint)]
        if hit:
            return hit[0]
    d = dates.view_day()
    after = [i for i, x in enumerate(tp["date"]) if x >= d] if len(tp) else []
    return after[0] if after else max(0, len(tp) - 1)


def court_pick(d, slot: str, key: str, team: str, moving: tuple | None = None, only_open: bool = False):
    """A court for a request or a hand edit: 'Any' or a court number, with which courts are open then.
    only_open (requests): taken courts aren't offered, and None comes back when no court is open."""
    free = open_courts(d, slot, team, moving)
    if only_open and free is not None:
        if not free:
            st.error("No court is open then. Pick another date or time.")
            return None
        opts = ["Any"] + free
    else:
        opts = ["Any"] + COURTS
    lab = {c: ("Any open court" if c == "Any" else f"Court {c}" + ("" if free is None or c in free else " (taken)"))
           for c in opts}
    c = st.selectbox("Court", opts, format_func=lab.get, key=key,
                     help="Pick a court if it matters. Only open courts are listed; nothing already there gets "
                          "pushed out." if only_open else
                          "Pick a court if it matters. On published dates a hand edit only uses open courts, so "
                          "nothing already there gets pushed out.")
    if free is not None and not only_open:
        st.caption("Open then: " + (", ".join(f"Court {x}" for x in sorted(free)) if free else "no courts"))
    return c


def already_on(tp: pd.DataFrame, d, slot: str, skip: tuple | None = None) -> str | None:
    """The team's practice that already overlaps d at slot (not counting `skip`=(date, slot), the one
    being moved), as 'Wed Nov 4 5:30–7:20 on Court 3'; None if it's free then."""
    for r in tp.itertuples():
        if r.date == d and slots_overlap(str(r.slot), slot) and (skip is None or (r.date, r.slot) != skip):
            return f"{r.date:%a %b %-d} {r.slot_label} on Court {r.court}"
    return None


def coach_elsewhere(a: pd.DataFrame, team: str, d, slot: str, skip: tuple | None = None) -> list[str]:
    """Dec 20, 2026: what this team's coaches (head or assistant) already have at d/slot with another team or
    program, as ['Coach Ari: 14-Ari on Court 3']. A hand-placed practice can still go there (it's a warning,
    not an error); a request carries it as a note so the scheduling admin sees it before approving."""
    cleaned = S.cleaned
    tm = next((t for t in (cleaned.teams if cleaned else []) if t.name == team), None)
    if tm is None or a is None or not len(a):
        return []
    out = []
    for r in a[(a["date"] == d) & (a["name"] != team)].itertuples():
        if not slots_overlap(str(r.slot), slot) or (skip and (r.date, r.slot, r.name) == skip):
            continue
        on = [x.strip() for x in str(r.coach or "").split(";")]
        for c in tm.staff:
            if c in on:
                what = f"{r.name} on Court {r.court}" if r.kind == "Practice" else f"{r.name} ({r.kind.lower()})"
                line = f"{c}: {what}"
                if line not in out:
                    out.append(line)
    return out


def _elsewhere_note(a, team: str, d, slot: str) -> str:
    """Shows a warning and returns a short note for the request ('' when the coaches are free then)."""
    busy = coach_elsewhere(a, team, d, slot)
    if not busy:
        return ""
    st.warning(f"Already coaching then: {'; '.join(busy)}. You can still ask: the scheduling admin will see this.")
    return f"Note: coach already on another court then ({'; '.join(busy)})"


def _busy_warn(a, team: str, d, slot: str):
    """Admins (Dec 20, 2026): a heads-up, not a block, when the team's coach is already on something then."""
    busy = coach_elsewhere(a, team, d, slot)
    if busy:
        st.warning(f"Already coaching then: {'; '.join(busy)}. It can still go here; it'll show in the warnings.")


def _with(why: str, note: str) -> str:
    return " · ".join(x for x in (why.strip(), note) if x)


def _placed(d, slot: str, court, team: str, moving: tuple | None = None):
    """The court a hand-placed practice goes on. On published dates nobody else moves for it: it
    goes on the court picked if that's open (for 'Any', the best open court for its age: court_order), and stops with a
    message if the court picked is taken or nothing is open. Unpublished dates: as picked."""
    hit = dates.run_at(d)
    if hit is None or not dates.is_published(hit[0]):
        return court
    free = open_courts(d, slot, team, moving) or []
    if court != "Any" and int(court) not in free:
        st.error(f"Court {court} is taken then. These dates are published, so nobody else is moved: pick an "
                 "open court" + (f" ({', '.join(map(str, free))})" if free else "") + " or another time.")
        st.stop()
    if not free:
        st.error(f"No court is open {d:%a %b %-d} at {slot}. These dates are published, so nobody else is moved: "
                 "pick another time.")
        st.stop()
    return free[0] if court == "Any" else court


def _tourney_warn(team: str, d):
    """A warning when a practice put somewhere by hand lands on or next to the team's tournament
    (the scheduler never does that itself, but a hand-placed practice stays where it's put)."""
    why = tournament_note(team, d)
    if why:
        st.warning(f"{d:%a %b %-d} is {why} for {team}. A practice placed by hand stays there anyway.")


def _not_scheduled(d):
    if dates.run_at(d) is None:
        st.caption(f"{d:%b %-d} isn't scheduled yet: this goes in when it is.")


def _import_sheet(cleaned):
    """Add many practices at once from a CSV/Excel list copied off the handwritten court sheets."""
    from scheduler.handwritten import read_rows, to_overrides
    with st.expander("Import practices from a list (CSV or Excel)"):
        st.caption("One practice a row with columns **date, court, start, team** (and an optional **note**). Teams "
                   "can be written the sheet's way (S14-B, 16-E) or in full. Each is added as a hand edit, so it "
                   "stays exactly there.")
        up = st.file_uploader("Practice list", type=["csv", "xlsx"], key="ed_import_file",
                              label_visibility="collapsed")
        if up is None:
            return
        try:
            rows, problems = to_overrides(read_rows(up.getvalue(), up.name), cleaned.teams, S.inp.overrides)
        except Exception as e:  # noqa: BLE001 - a file that won't open at all
            st.error(f"Couldn't read that file: {e}")
            return
        fresh = rows
        if problems:
            st.warning("**Not added:**\n" + "\n".join(f"- {p}" for p in problems))
        if not fresh:
            st.caption("Nothing new to add.")
            return
        n_extra = sum(r["action"] == "Extra" for r in fresh)
        if n_extra:
            st.caption(f"{plural(n_extra, 'practice')} past a team's usual number that week "
                       f"{'goes' if n_extra == 1 else 'go'} in as **extra** practices, on top of the usual ones.")
        st.dataframe(pd.DataFrame(fresh)[["date", "time", "court", "team", "action"]].rename(columns=str.title),
                     hide_index=True, width="stretch", height=min(360, 38 + 35 * len(fresh)))
        weeks = sorted({week_start(pd.to_datetime(r["date"]).date()) for r in fresh})
        st.caption("Only these practices and the locals programs go on "
                   + ("the week of " + ", ".join(f"{w:%b %-d}" for w in weeks)) + ": the scheduler won't add "
                   "any others those weeks.")
        if st.button(f"Add these {plural(len(fresh), 'practice')}", type="primary", width="stretch",
                     key="ed_import_go"):
            _add_imported(fresh, weeks, up.name)


def _add_imported(rows: list[dict], weeks: list, filename: str):
    """Puts imported practices on the calendar with their weeks hand-only (nothing else scheduled
    then). Weeks already scheduled are rebuilt; weeks that aren't are scheduled now."""
    from datetime import timedelta

    from ui.session import schedule_dates
    have = S.inp.overrides.fillna("")
    marked = set()
    for _, r in have.iterrows():
        if str(r.get("action", "")).strip().lower().startswith("hand"):
            with contextlib.suppress(ValueError, TypeError):
                marked.add(week_start(pd.to_datetime(str(r["date"])).date()))
    hand = [{"team": "", "action": "Hand only", "date": f"{w:%m/%d/%Y}", "days": "", "time": "", "court": "",
             "note": f"only the practices from {filename}"} for w in weeks if w not in marked]
    msg = (f"Added {plural(len(rows), 'practice')} from {filename}. The week"
           + ("s" if len(weeks) > 1 else "") + " of " + ", ".join(f"{w:%b %-d}" for w in weeks)
           + " only " + ("have" if len(weeks) > 1 else "has") + " these practices and the locals programs.")
    days = [pd.to_datetime(r["date"]).date() for r in rows]
    if all(dates.run_at(d) for d in days):
        apply_overrides(hand + rows, msg)  # (reruns, rebuilding those dates)
        return
    # Not on the calendar yet: schedule exactly those weeks now (hand-only, so nothing else is added).
    a, b = weeks[0], weeks[-1] + timedelta(days=6)
    backup = S.inp.overrides.copy()
    S.inp.overrides = pd.concat([S.inp.overrides, pd.DataFrame(hand + rows)], ignore_index=True)
    problem = schedule_dates(a, b)
    if problem:
        S.inp.overrides = backup
        st.error(f"Couldn't put those weeks on the calendar: {problem}")
        return
    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
    st.session_state.overrides_backup = backup  # if they can't all fit, the import is undone
    dates.set_day(a)
    st.session_state.build_now = True
    st.session_state.build_note = msg + " "
    st.rerun()


_CLEAR = "_ed_clear_keys"


def _clear_after(keys: list[str]):
    """Empties these form fields on the next run, once the add / request went through (Nov 2026):
    otherwise the form still shows the practice just added and says the team already practices then."""
    st.session_state[_CLEAR] = list(keys)


# Times a practice's own hours can start and end on (Nov 2026): every 15 minutes, 6 AM to 10 PM.
HOUR_STEPS = list(range(6 * 60, 22 * 60 + 1, 15))


def hours_problems(team: str, d, slot: str, court, start: int, end: int) -> tuple[list[str], list[str]]:
    """What's in the way of a practice running from start to end on its court: (problems, warnings).
    Every other timeslot those hours run into needs the court free of team practices, programs and
    tournaments (it's held there); privates only matter where they overlap the hours themselves."""
    from scheduler.config import SLOT_TIMES
    from scheduler.hours import clock, slot_span
    from ui.edits import court_use
    probs, warns = [], []
    own = slot_span(slot)
    if end <= start:
        return ["The end has to be after the start."], []
    if own is None or not (start < own[1] and own[0] < end):
        return [f"Those hours don't overlap its timeslot ({SLOTS.get(slot, slot)}). To move it, use "
                "Move a practice."], []
    if court is None or (isinstance(court, float) and pd.isna(court)):
        return ["It has no court yet."], []
    court = int(court)
    for s in TEAM_SLOT_CHOICES + WEEKDAY_DAYTIME:
        sp = slot_span(s) if s in SLOT_TIMES else None
        if s == slot or sp is None or not (start < sp[1] and sp[0] < end):
            continue
        used = court_use(d, s) or {}
        who = used.get(court)
        if who is None or who == team or str(who).startswith("private ("):
            continue
        if who in ("not open then", "closed"):
            warns.append(f"Court {court} isn't open {SLOTS[s]} that day.")
        else:
            probs.append(f"Court {court} has {who} {SLOTS[s]}.")
    for p_ in S.privs or []:
        if p_["date"] == d and p_["court"] == court and p_["start"] < end and start < p_["end"]:
            probs.append(f"Court {court} has a private then ({p_['coach']}, {clock(p_['start'])}).")
    return list(dict.fromkeys(probs)), list(dict.fromkeys(warns))


def _hours_form(team: str, old) -> None:
    """A scheduling admin gives one practice its own start and end (Nov 2026), like 9-11:30: it holds its
    court from team practices in any other timeslot those hours run into, while privates can still go
    on that court outside the hours. Nothing else is rebuilt or moved."""
    from scheduler import hours as H
    inp, cleaned = S.inp, S.cleaned
    d, slot, court = old["date"], old["slot"], old["court"]
    own = H.slot_span(slot)
    # Dec 9, 2026: read the hours just set straight from the inputs (the cleaned copy isn't rebuilt for
    # an hours change, so "Back to normal hours" could go missing)
    cur = H.from_table(getattr(inp, "hours", None)).get((team, d, slot))
    s0, e0 = (cur.start, cur.end) if cur else own
    opts = sorted(set(HOUR_STEPS) | {s0, e0})
    hk = f"hr_{team}_{d}_{slot}"
    st.caption(f"Normally {SLOTS.get(slot, slot)}." + (f" Now **{H.label(cur.start, cur.end)}**." if cur else "")
               + " Running into the next time keeps other teams off this court then; privates can still use "
                 "it outside these hours.")
    c1, c2 = st.columns(2)
    hs = c1.selectbox("Starts", opts, index=opts.index(s0), format_func=H.clock, key=f"{hk}_s")
    he = c2.selectbox("Ends", opts, index=opts.index(e0), format_func=H.clock, key=f"{hk}_e")
    probs, warns = hours_problems(team, d, slot, court, hs, he)
    for w in warns:
        st.warning(w)
    for p_ in probs:
        st.error(p_)
    normal = (hs, he) == tuple(own)
    b1, b2 = st.columns(2)
    if b1.button("Set hours", type="primary", width="stretch", key=f"{hk}_go",
                 disabled=bool(probs) or normal or (cur is not None and (hs, he) == (cur.start, cur.end))):
        base = H.without(inp.hours, team, d, slot)
        inp.hours = pd.concat([base, pd.DataFrame([H.row(team, d, slot, court, hs, he)])], ignore_index=True)
        st.session_state.flash = f"{team}'s {d:%a %b %-d} practice now runs {H.label(hs, he)} on Court {int(court)}."
        st.rerun()
    if cur is not None and b2.button("Back to normal hours", width="stretch", key=f"{hk}_reset"):
        inp.hours = H.without(inp.hours, team, d, slot)
        st.session_state.flash = f"{team}'s {d:%a %b %-d} practice is back to {SLOTS.get(slot, slot)}."
        st.rerun()


def render():
    """Edit practices section."""
    VIEWER, CAN, inp, result, cleaned = S.VIEWER, S.CAN, S.inp, S.result, S.cleaned
    for k in st.session_state.pop(_CLEAR, None) or []:
        st.session_state.pop(k, None)
    span = dates.season()
    if span is None or cleaned is None:
        st.caption("Nothing's scheduled yet.")
    else:
        everything = dates.window(*span, with_preview=False)[0]
        start = dates.view_day()
        if CAN:
            st.markdown("Change practices by hand. The scheduler **keeps these changes every time it rebuilds**, "
                        "and fits everything else around them.")
            team_names = [t.name for t in cleaned.teams]
        else:
            st.markdown("Ask to move, add or cancel a practice. A scheduling admin approves it, and you'll get "
                        "an email either way.")
            st.caption("For your usual days and times, or your no-dates, talk to a scheduling admin.")
            team_names = VIEWER.my_teams(cleaned.teams)
            if not team_names:
                st.info("Your login isn't linked to a team yet. Ask an app admin to link it to your coach name."
                        if not VIEWER.coach_name else f"{VIEWER.coach_name} isn't on any team in this schedule.")
                st.stop()
        e_team = st.selectbox("Team", team_names, key="ed_team")
        e_per_week = next((t.per_week for t in cleaned.teams if t.name == e_team), PRACTICES_PER_WEEK)
        a = everything.assignments
        tp = a[(a["kind"] == "Practice") & (a["name"] == e_team)].copy()
        if len(tp):
            tp["o"] = tp["slot"].map(SLOT_KEYS.index)
            tp = tp.sort_values(["date", "o"])
        pat = result.pattern if result is not None else pd.DataFrame(columns=["team", "day", "slot", "court"])
        usual_rows = pat[pat["team"] == e_team] if len(pat) else pat
        usual_txt = ", ".join(f"{r.day} {r.slot}" for r in usual_rows.itertuples()) or "none"
        st.caption(f"Usual days: **{usual_txt}** · **{plural(e_per_week, 'practice')} a week**")

        if CAN:
            c_left, c_right = st.columns([3, 2])
        else:  # coaches (Dec 2026): the request first, their practices tucked underneath
            c_right = st.container(border=True)
            c_left = st.expander(f"All of {e_team}'s practices", expanded=False)
        with c_left:
            if CAN:
                st.markdown("**Practices**")
            if len(tp):
                # Dec 20, 2026: upcoming first (soonest at the top), past ones behind a toggle
                upcoming_then_past(tp, lambda rows: pd.DataFrame({
                    "Date": rows["date"].map(lambda d: f"{d:%a %b %-d}"), "Time": rows["slot_label"],
                    "Court": rows["court"],
                    "Paired": (rows["paired"] if "paired" in rows else pd.Series("", index=rows.index)).fillna(""),
                }), key=f"ed_past_{e_team}")
            else:
                st.caption("No practices in this schedule.")

        with c_right:
            # One-off changes to a single practice first, then the team's standing ones.
            mode = st.radio("What do you want to do?" if CAN else "I'd like to…",
                            ["Move a practice", "Add a practice", "Remove a practice",
                                                        "Makeup practice", "Change a practice's hours",
                                                        "Suggest a preference", "Set usual days",
                                                        "Practices per week", "Season break"]
                            if CAN else ["Ask to move a practice", "Ask for an extra practice",
                                         "Ask to cancel a practice"],
                            key="ed_mode", horizontal=not CAN,
                            format_func=(lambda m: m) if CAN else (lambda m: {  # coaches: short words
                                "Ask to move a practice": "Move", "Ask for an extra practice": "Add one",
                                "Ask to cancel a practice": "Cancel"}.get(m, m)),
                            help=("A preference is weighed against everyone else's and kept when possible. "
                                  "The other options pin a practice exactly where you put it.") if CAN else None)
            # the timeslot's usual label, not a practice's own hours (Dec 9, 2026: changing a practice's hours
            # changed its label, so the picker jumped to another practice and "Back to normal hours" was gone)
            labels = [f"{r.date:%a %b %-d} · {SLOTS.get(r.slot, r.slot_label)} · Court {r.court}" for r in tp.itertuples()]
            if mode in ("Move a practice", "Remove a practice"):
                if not labels:
                    st.caption("No practices to change.")
                else:
                    # Dec 9, 2026: after a move, stay on the moved practice (its label changed with it)
                    fol = st.session_state.pop("ed_follow", None)
                    if fol and fol[0] == e_team:
                        hit = [lb for lb, r in zip(labels, tp.itertuples()) if (r.date, r.slot) == fol[1:]]
                        if hit:
                            st.session_state[f"ed_pick_{e_team}"] = hit[0]
                    lab_i = st.selectbox("Practice", labels, key=f"ed_pick_{e_team}", index=_from_view(tp))
                    old = tp.iloc[labels.index(lab_i) if lab_i in labels else 0]
                    if mode == "Move a practice":
                        pk = f"{e_team}_{old['date']}_{old['slot']}"  # fields reset to the chosen practice
                        nd = st.date_input("New date", value=old["date"], format="MM/DD/YYYY", key=f"ed_nd_{pk}")
                        _not_scheduled(nd)
                        _tourney_warn(e_team, nd)
                        ns = time_pick("New time", nd, f"ed_ns_{pk}", old["slot"])
                        nc = court_pick(nd, ns, f"ed_nc_{pk}", e_team, (old["date"], old["slot"]))
                        _busy_warn(a, e_team, nd, ns)
                        same = nd == old["date"] and ns == old["slot"]
                        same_court = same and (nc == "Any" or str(nc) == str(old["court"]))
                        if st.button("Move it", type="primary", width="stretch", disabled=same_court,
                                     help="Pick a different date, time or court first." if same_court else None):
                            nc = _placed(nd, ns, nc, e_team, (old["date"], old["slot"]))
                            where = f" at {ns}" + ("" if nc == "Any" else f", Court {nc}")
                            st.session_state.ed_follow = (e_team, nd, ns)
                            apply_overrides([
                                {"team": e_team, "action": "Remove", "date": f"{old['date']:%m/%d/%Y}", "days": "",
                                 "time": old["slot"], "court": "", "note": f"moved to {nd:%a %-m/%-d} {ns}"},
                                {"team": e_team, "action": "Add", "date": f"{nd:%m/%d/%Y}", "days": "", "time": ns,
                                 "court": "" if nc == "Any" else str(nc),
                                 "note": f"moved from {old['date']:%a %-m/%-d}"},
                            ], f"Moved {e_team} from {old['date']:%a %b %-d} {old['slot']} to {nd:%a %b %-d}{where}.",
                                replace_pin=(e_team, old["date"], old["slot"]), stage=True)
                    else:
                        how = st.radio("Then", ["Find a makeup that week if possible", "Cancel it (no makeup)"],
                                       key="ed_how")
                        if st.button("Remove it", type="primary", width="stretch"):
                            act = "Remove" if how.startswith("Find") else "Cancel"
                            apply_overrides([{"team": e_team, "action": act, "date": f"{old['date']:%m/%d/%Y}",
                                              "days": "", "time": old["slot"], "court": "", "note": "removed by hand"}],
                                            f"{'Removed' if act == 'Remove' else 'Cancelled'} {e_team}'s "
                                            f"{old['date']:%a %b %-d} practice.",
                                            replace_pin=(e_team, old["date"], old["slot"]), stage=True)
            elif mode == "Change a practice's hours":
                if not labels:
                    st.caption("No practices to change.")
                else:
                    lab_i = st.selectbox("Practice", labels, key=f"hr_pick_{e_team}", index=_from_view(tp))
                    _hours_form(e_team, tp.iloc[labels.index(lab_i) if lab_i in labels else 0])
            elif mode.startswith("Ask to move") or mode.startswith("Ask to cancel"):
                if not labels:
                    st.caption("No practices to change.")
                else:
                    lab_i = st.selectbox("Practice", labels, key=f"rq_pick_{e_team}", index=_from_view(tp))
                    old = tp.iloc[labels.index(lab_i) if lab_i in labels else 0]
                    od = old["date"]
                    rk = f"rq_{e_team}_{od}_{old['slot']}"
                    if mode.startswith("Ask to move"):
                        nd = st.date_input("New date", value=od, format="MM/DD/YYYY", key=f"{rk}_nd")
                        ns = time_pick("New time", nd, f"{rk}_ns", old["slot"])
                        _tourney_warn(e_team, nd)
                        dup = already_on(tp, nd, ns, skip=(od, old["slot"]))
                        if dup:
                            st.error(f"{e_team} already practices then ({dup}). Pick another date or time.")
                        nc = court_pick(nd, ns, f"{rk}_nc", e_team, (od, old["slot"]), only_open=True)
                        busy_note = _elsewhere_note(a, e_team, nd, ns)
                        why = st.text_input("Why (helps the admins decide)", key=f"{rk}_why",
                                            placeholder="e.g. gym conflict at school")
                        same = nd == od and ns == old["slot"] and (nc == "Any" or str(nc) == str(old["court"]))
                        if same:
                            st.caption("That's where it is now. Pick a different date, time or court.")
                        where = "" if nc in ("Any", None) else f", Court {nc}"
                        if st.button("Send request", type="primary", width="stretch", key=f"{rk}_go",
                                     disabled=same or bool(dup) or nc is None):
                            submit_request("move", e_team,
                                           f"Move {e_team} from {od:%a %b %-d} {old['slot']} to "
                                           f"{nd:%a %b %-d} {ns}{where}",
                                           {"rows": [
                                               {"team": e_team, "action": "Remove", "date": f"{od:%m/%d/%Y}",
                                                "days": "", "time": old["slot"], "court": "",
                                                "note": f"moved to {nd:%a %-m/%-d} {ns} (request)"},
                                               {"team": e_team, "action": "Add", "date": f"{nd:%m/%d/%Y}", "days": "",
                                                "time": ns, "court": "" if nc == "Any" else str(nc),
                                                "note": f"moved from {od:%a %-m/%-d} (request)"}],
                                            "replace_pin": [e_team, od.isoformat(), old["slot"]]},
                                           _with(why, busy_note))
                    else:
                        how = st.radio("Then", ["Make it up another day that week if possible", "No makeup needed"],
                                       key=f"{rk}_how")
                        why = st.text_input("Why", key=f"{rk}_why", placeholder="e.g. team is at a school event")
                        if st.button("Send request", type="primary", width="stretch", key=f"{rk}_go"):
                            act = "Remove" if how.startswith("Make") else "Cancel"
                            submit_request("cancel", e_team,
                                           f"Cancel {e_team}'s {od:%a %b %-d} {old['slot']} practice"
                                           + (" (with a makeup)" if act == "Remove" else " (no makeup)"),
                                           {"rows": [{"team": e_team, "action": act, "date": f"{od:%m/%d/%Y}",
                                                      "days": "", "time": old["slot"], "court": "",
                                                      "note": "cancelled (request)"}],
                                            "replace_pin": [e_team, od.isoformat(), old["slot"]]}, why)
            elif mode.startswith("Ask for an extra"):
                ad = st.date_input("Date", value=start, format="MM/DD/YYYY", key=f"rq_x_d_{e_team}")
                as_ = time_pick("Time", ad, f"rq_x_t_{e_team}")
                _tourney_warn(e_team, ad)
                dup = already_on(tp, ad, as_)
                if dup:
                    st.error(f"{e_team} already practices then ({dup}). Pick another date or time.")
                xc = court_pick(ad, as_, f"rq_x_c_{e_team}", e_team, only_open=True)
                busy_note = _elsewhere_note(a, e_team, ad, as_)
                why = st.text_input("Why", key=f"rq_x_why_{e_team}",
                                    placeholder="e.g. extra practice before a tournament")
                where = "" if xc in ("Any", None) else f", Court {xc}"
                if st.button("Send request", type="primary", width="stretch", key=f"rq_x_go_{e_team}",
                             disabled=bool(dup) or xc is None):
                    _clear_after([f"rq_x_d_{e_team}", f"rq_x_t_{e_team}", f"rq_x_c_{e_team}", f"rq_x_why_{e_team}"])
                    submit_request("extra", e_team, f"Extra practice for {e_team} on {ad:%a %b %-d} at {as_}{where}",
                                   {"rows": [{"team": e_team, "action": "Extra", "date": f"{ad:%m/%d/%Y}", "days": "",
                                              "time": as_, "court": "" if xc == "Any" else str(xc),
                                              "note": "extra practice (request)"}]}, _with(why, busy_note))
            elif mode == "Suggest a preference":
                st.caption("Tell the scheduler what this team would rather have. It's weighed against every other "
                           "team's requests, so it's kept when it fits, not forced.")
                pk = f"pref_{e_team}"
                p_days = st.multiselect("Would rather practice on", WEEKDAYS, key=f"{pk}_pd",
                                        placeholder="Any day")
                p_times = st.multiselect("at", WEEKDAY_KEYS, format_func=lambda k: SLOTS[k], key=f"{pk}_pt",
                                         placeholder="Any time")
                p_rank = st.radio("How much", ["1st choice", "2nd choice"], horizontal=True, key=f"{pk}_pr")
                a_days = st.multiselect("Would rather not practice on", WEEKDAYS, key=f"{pk}_ad",
                                        placeholder="Any day")
                a_times = st.multiselect("at ", WEEKDAY_KEYS, format_func=lambda k: SLOTS[k], key=f"{pk}_at",
                                         placeholder="Any time")
                p_note = st.text_input("Note (optional)", key=f"{pk}_note", placeholder="e.g. coach works until 4")
                want = bool(p_days or p_times)
                avoid = bool(a_days or a_times)
                if st.button("Save preference", type="primary", width="stretch", disabled=not (want or avoid)):
                    bits, wrow, arow = [], None, None
                    if want:
                        wrow = {c: "" for c in COLUMNS["Wishlist"]}
                        wrow.update({"team": e_team, "choice": 1 if p_rank.startswith("1") else 2,
                                     "days": ", ".join(p_days), "times": ", ".join(p_times), "note": p_note})
                        bits.append(f"prefers {' / '.join(p_days) or 'any day'} {', '.join(p_times)}".strip())
                    if avoid:
                        arow = {c: "" for c in COLUMNS["Availability"]}
                        arow.update({"who": e_team, "type": "Not preferred", "days": ", ".join(a_days),
                                     "times": ", ".join(a_times), "note": p_note})
                        bits.append(f"would rather not have {' / '.join(a_days) or 'any day'} "
                                    f"{', '.join(a_times)}".strip())
                    change_prefs(e_team, wrow, arow, [], [], f"Saved: {e_team} " + " and ".join(bits) + ".",
                                 " and ".join(bits))

                # This team's current preferences, removable here.
                wl = inp.wishlist.fillna("")
                wl = wl[wl["team"] == e_team]
                av = inp.availability.fillna("")
                av = av[(av["who"] == e_team) & av["type"].astype(str).str.lower().str.startswith("not")]
                prefs = {("w", i): f"Prefers ({'1st' if str(r['choice']).startswith('1') else '2nd'}): "
                                   f"{r['days'] or 'any day'} {r['times'] or 'any time'}" for i, r in wl.iterrows()}
                prefs.update({("a", i): f"Rather not: {r['days'] or 'any day'} {r['times'] or 'any time'}"
                              for i, r in av.iterrows()})
                if prefs:
                    st.markdown("**Current preferences**")
                    for lab in prefs.values():
                        st.caption("• " + lab)
                    drop = st.multiselect("Remove", list(prefs), format_func=lambda k: prefs[k], key=f"{pk}_drop")
                    if st.button("Remove selected", disabled=not drop, key=f"{pk}_dropbtn"):
                        change_prefs(e_team, None, None,
                                     [pref_key(wl.loc[i].to_dict(), "team") for k, i in drop if k == "w"],
                                     [pref_key(av.loc[i].to_dict(), "who") for k, i in drop if k == "a"],
                                     f"Removed {plural(len(drop), 'preference')} for {e_team}.",
                                     "removed " + "; ".join(prefs[k] for k in drop))
            elif mode == "Add a practice":
                ad = st.date_input("Date", value=start, format="MM/DD/YYYY", key="ed_ad")
                _not_scheduled(ad)
                _tourney_warn(e_team, ad)
                as_ = time_pick("Time", ad, "ed_as")
                dup_a = already_on(tp, ad, as_)
                if dup_a:
                    st.error(f"{e_team} already practices then ({dup_a}). Pick another date or time.")
                ac = court_pick(ad, as_, "ed_ac", e_team)
                _busy_warn(a, e_team, ad, as_)
                how_add = st.radio("This practice is", [f"Extra (on top of the week's {e_per_week})",
                                                        "Instead of one of the week's practices"], key="ed_add_how",
                                   help="Extra: the team keeps its usual practices and gets this one too. "
                                        "Instead: the scheduler drops another practice that week to make room.")
                extra = how_add.startswith("Extra")
                if st.button("Add it", type="primary", width="stretch", disabled=bool(dup_a)):
                    ac = _placed(ad, as_, ac, e_team)
                    _clear_after(["ed_ad", "ed_as", "ed_ac", "ed_add_how"])
                    apply_overrides([{"team": e_team, "action": "Extra" if extra else "Add", "date": f"{ad:%m/%d/%Y}",
                                      "days": "", "time": as_, "court": "" if ac == "Any" else str(ac),
                                      "note": "extra practice" if extra else "added by hand"}],
                                    f"Added {'an extra' if extra else 'a'} practice for {e_team} "
                                    f"on {ad:%a %b %-d} at {as_}.", stage=True)
                    st.session_state.pop(_CLEAR, None)   # still here: it didn't go through, keep the form
            elif mode == "Makeup practice":
                st.caption("Extra practices for a single week (say, a team that was short one last time). The "
                           "scheduler picks when, around no-dates and tournaments, like any other practice.")
                mk_d = st.date_input("Week of (any day that week)", value=start, format="MM/DD/YYYY",
                                     key=f"ed_mk_d_{e_team}")
                ws_ = mk_d - pd.Timedelta(days=(mk_d.weekday() + 1) % 7)
                mk_n = st.number_input("Extra practices that week", 1, 3, value=1, key=f"ed_mk_n_{e_team}")
                mk_why = st.text_input("Note", key=f"ed_mk_why_{e_team}", placeholder="e.g. short a practice Nov 22")
                st.caption(f"Week of {ws_:%a %b %-d}: {e_team} gets {e_per_week + int(mk_n)} practices.")
                _not_scheduled(mk_d)
                if st.button("Add makeup", type="primary", width="stretch", key=f"ed_mk_go_{e_team}"):
                    apply_overrides([{"team": e_team, "action": "Makeup", "date": f"{mk_d:%m/%d/%Y}", "days": "",
                                      "time": "", "court": "", "note": mk_why.strip() or "makeup"}] * int(mk_n),
                                    f"{e_team} gets {plural(int(mk_n), 'makeup practice')} the week of "
                                    f"{ws_:%b %-d}.")
            elif mode == "Season break":
                _season_break(e_team, team_names, start)
            elif mode == "Practices per week":
                st.caption("For a team that wants more (or fewer) practices every week. A 3rd or more goes wherever "
                           "there's room without breaking no-dates. For one extra practice, use **Add a practice**.")
                n_pw = st.number_input("Practices a week", 1, MAX_PRACTICES_PER_WEEK, value=e_per_week,
                                       key=f"ed_pw_{e_team}")
                if st.button("Save", type="primary", width="stretch", disabled=n_pw == e_per_week):
                    t = inp.teams.copy()
                    t["practices"] = t["practices"].astype(object) if "practices" in t.columns else ""
                    t.loc[t["team"].astype(str).str.strip() == e_team, "practices"] = (
                        "" if n_pw == PRACTICES_PER_WEEK else str(int(n_pw)))
                    inp.teams = t
                    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
                    st.session_state.resolve = True
                    st.session_state.flash = (f"{e_team} now has {plural(int(n_pw), 'practice')} a week. "
                                              "Schedule rebuilt.")
                    st.rerun()
            else:
                n_ud = min(e_per_week, len(WEEKDAYS))
                ud = st.multiselect(f"Days (pick {n_ud})", WEEKDAYS, max_selections=n_ud, key=f"ed_ud_{e_team}",
                                    default=[r.day for r in usual_rows.itertuples()][:n_ud])
                us = st.selectbox("Time", WEEKDAY_KEYS, format_func=lambda k: SLOTS[k], key=f"ed_us_{e_team}",
                                  index=WEEKDAY_KEYS.index(usual_rows["slot"].iloc[0])
                                  if len(usual_rows) and usual_rows["slot"].iloc[0] in WEEKDAY_KEYS else 1)
                was_always = any(str(r_["team"]) == e_team and str(r_["action"]).strip().lower().startswith("always")
                                 for _, r_ in inp.overrides.iterrows())
                every = st.checkbox("Every week, no matter what", value=was_always, key=f"ed_always_{e_team}",
                                    help="For a team that must have this day and time (say 14-Ari, Thursdays at "
                                         "5:30). Pick just "
                                         "that day; the scheduler fills in the rest of the week and moves other "
                                         "teams around it. Only hard rules (a tournament, a closure, a girls head "
                                         "coach's no-date) can stop it, and those weeks are flagged.")
                if st.button("Set usual days", type="primary", width="stretch", disabled=not ud):
                    acts = inp.overrides["action"].astype(str).str.lower()
                    keep = inp.overrides[~((inp.overrides["team"] == e_team) &
                                           (acts.str.startswith("usual") | acts.str.startswith("always")))]
                    original = inp.overrides.copy()
                    inp.overrides = keep.reset_index(drop=True)
                    apply_overrides([{"team": e_team, "action": "Always" if every else "Usual", "date": "",
                                      "days": ", ".join(ud), "time": us, "court": "",
                                      "note": "every week" if every else "set by hand"}],   # no home court (Nov 2026)
                                    f"{e_team} now practices {' & '.join(ud)} at {us}"
                                    + (", every week." if every else "."), backup=original)

        if CAN:
            _import_sheet(cleaned)
            st.subheader("Manual changes")
        ov = inp.overrides.fillna("")
        if not CAN:
            pass
        elif ov.empty:
            st.caption("None yet.")
        else:
            show_all = st.toggle("Show all teams", value=False, key="ed_all")
            view = ov if show_all else ov[ov["team"] == e_team]
            if view.empty:
                st.caption(f"No manual changes for {e_team}.")
            else:
                lab = {i: f"{r['team']} · {r['action']} · " + " ".join(x for x in (r["date"], r["days"], r["time"],
                       f"Court {r['court']}" if str(r["court"]).strip() else "") if str(x).strip())
                       for i, r in view.iterrows()}
                st.dataframe(view.rename(columns=str.title), hide_index=True, width="stretch")
                undo = st.multiselect("Undo changes", list(lab), format_func=lambda i: lab[i], key="ed_undo")
                if st.button("Undo selected", disabled=not undo):
                    # Like any hand edit on published dates: every other practice stays exactly where
                    # it is. An undone Add/Extra takes its practice away; an undone Usual frees that team.
                    held_rows = []
                    for i in undo:
                        r_ = inp.overrides.loc[i]
                        act_ = str(r_.get("action", "")).strip().lower()
                        if act_ in ("add", "extra"):
                            held_rows.append({"team": r_["team"], "action": "Remove", "date": r_["date"],
                                              "time": r_["time"]})
                        elif act_.startswith("usual") or act_.startswith("always"):
                            held_rows.append({"team": r_["team"], "action": r_["action"]})
                    st.session_state.holding = {"detail": {"rows": held_rows}}
                    inp.overrides = inp.overrides.drop(index=undo).reset_index(drop=True)
                    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
                    st.session_state.resolve = True
                    st.session_state.flash = f"Undid {plural(len(undo), 'change')}. Schedule rebuilt."
                    st.rerun()


def _season_break(e_team: str, team_names: list, start) -> None:
    """Breaks (Dec 2026): teams taking time off (boys 15s-18s after a January tournament until about
    May). No practices then, and the weeks don't count as missed. Saved in the Teams table's breaks."""
    inp = S.inp
    t = inp.teams.copy()
    if "breaks" not in t.columns:
        t["breaks"] = ""
    t["breaks"] = t["breaks"].astype(object).fillna("")
    name_of = t["team"].astype(str).str.strip()
    cur = str(t.loc[name_of == e_team, "breaks"].iloc[0]).strip() if (name_of == e_team).any() else ""
    st.caption("Days a team isn't practicing (a break, or the end of its season). Those weeks get no practices "
               "and don't count as missed. Published dates stay as they are."
               + (f" {e_team} now: **{cur}**." if cur else f" {e_team} has no breaks."))
    who = st.multiselect("Teams", team_names, default=[e_team], key=f"br_who_{e_team}",
                         help="Pick every team taking the same break (say all the boys 15s-18s).")
    b_from = st.date_input("First day off", value=start, format="MM/DD/YYYY", key=f"br_from_{e_team}")
    open_end = st.checkbox("Until further notice", value=True, key=f"br_open_{e_team}",
                           help="Leave on when the return date isn't set yet; add it later.")
    b_to = None if open_end else st.date_input("Last day off", value=b_from, min_value=b_from,
                                               format="MM/DD/YYYY", key=f"br_to_{e_team}")
    token = f"from {b_from:%m/%d/%Y}" if b_to is None else f"{b_from:%m/%d/%Y}-{b_to:%m/%d/%Y}"
    c1, c2 = st.columns(2)
    add = c1.button("Add break", type="primary", width="stretch", disabled=not who, key=f"br_add_{e_team}")
    clear = c2.button("Clear breaks", width="stretch", disabled=not who, key=f"br_clr_{e_team}",
                      help="Removes every break for the teams picked (they're back to practicing).")
    if not (add or clear):
        return
    for n in who:
        rows = name_of == n
        if add:
            old = str(t.loc[rows, "breaks"].iloc[0]).strip() if rows.any() else ""
            year = b_from.year
            # A new open-ended break replaces an old open-ended one (the return date was still unknown).
            kept = [] if not old else [x.strip() for x in old.split(";") if x.strip()
                                       and not (b_to is None and any(e is None for _, e in parse_breaks(x, year)))]
            t.loc[rows, "breaks"] = "; ".join(kept + [token])
        else:
            t.loc[rows, "breaks"] = ""
    inp.teams = t
    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
    st.session_state.resolve = True
    when = f"from {b_from:%b %-d}" + (f" to {b_to:%b %-d}" if b_to else " until further notice")
    st.session_state.flash = ((f"{plural(len(who), 'team')} on a break {when}." if add
                               else f"Breaks cleared for {plural(len(who), 'team')}.") + " Schedule rebuilt.")
    st.rerun()
