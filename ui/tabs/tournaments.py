"""Tournaments: add, edit and remove local and travel tournaments."""

from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from scheduler.config import ALL_COURTS, COURTS, court_name
from scheduler.data import COLUMNS, blank, clock_label, parse_clock, parse_courts, parse_list, parse_names, to_date
from ui import dates
from ui.common import plural
from ui.flags import flags_panel
from ui.state import S


def render():
    """Tournaments section."""
    inp, start, cleaned = S.inp, S.start, S.cleaned
    st.markdown("**Local** tournaments take their courts and the coaches working them until 7 PM, or earlier if "
                "they end early (7:20 practices still happen). **Travel** tournaments don't use our courts, but "
                "the teams going don't practice those days or the day after, avoid the day before, and get "
                "priority for their practices that week.")
    team_list = cleaned.teams if cleaned else []
    clubs = sorted({t.club for t in team_list if t.club})
    ages_all = sorted({t.age for t in team_list})
    program_names = sorted({lp.name for lp in cleaned.locals}) if cleaned else []

    # Add a new tournament, or pick one to edit (the form fills in with it).
    _trows = inp.tournaments.fillna("")
    _tlab = [f"{r['name']} · {r['type']} · {r['start_date']}" for _, r in _trows.iterrows()]
    _tlab = [lab if _tlab.count(lab) == 1 else f"{lab} (#{i + 1})" for i, lab in enumerate(_tlab)]
    t_sel = st.selectbox("Tournament", ["__new__"] + list(range(len(_trows))),
                         format_func=lambda o: "➕ New tournament" if o == "__new__" else f"Edit: {_tlab[o]}",
                         key=f"t_sel_{len(_trows)}")
    editing = t_sel != "__new__"
    cur_t = _trows.iloc[t_sel] if editing else None
    # Every field's key carries the version, which goes up with each save, so the form starts fresh after
    # adding one (Nov 19, 2026: a new tournament kept the last one's locals program, courts and coaches, so
    # the next one added was quietly linked to the same program).
    _v = st.session_state.get("locals_ver", 0)
    sfx = f"_{t_sel}_{_v}" if editing else f"_new_{_v}"

    def _tval(col, default=""):
        return str(cur_t.get(col, "")).strip() if editing and not blank(cur_t.get(col, "")) else default

    def _tdate(col, default):
        try:
            return to_date(_tval(col), start.year) if _tval(col) else default
        except (ValueError, TypeError):
            return default

    with st.container(border=True):
        c1, c2 = st.columns([2, 1])
        t_name = c1.text_input("Tournament name", value=_tval("name"), placeholder="e.g. Boys 14 Local Tournament",
                               key=f"t_name{sfx}")
        _kinds = ["Local", "Travel"]
        t_kind = c2.radio("Type", _kinds, horizontal=True, key=f"t_kind{sfx}",
                          index=1 if _tval("type").lower().startswith(("trav", "away")) else 0)
        c1, c2 = st.columns(2)
        t_start = c1.date_input("Start date", value=_tdate("start_date", start), format="MM/DD/YYYY",
                                key=f"t_start{sfx}")
        t_end = c2.date_input("End date", value=_tdate("end_date", t_start), format="MM/DD/YYYY", key=f"t_end{sfx}")
        if t_kind == "Local":
            c1, c2 = st.columns(2)
            _prog_opts = ["(none)"] + program_names + ([_tval("program")] if _tval("program") and
                                                       _tval("program") not in program_names else [])
            t_prog = c1.selectbox("Locals program", _prog_opts, key=f"t_prog{sfx}",
                                  index=_prog_opts.index(_tval("program")) if _tval("program") in _prog_opts else 0,
                                  help="Its coaches are blocked for the day.")
            _c_def = parse_courts(_tval("courts")) if _tval("courts") else list(COURTS)
            t_courts = c2.multiselect("Courts used", ALL_COURTS, default=[c for c in _c_def if c in ALL_COURTS],
                                      key=f"t_courts{sfx}", format_func=court_name)
            prog_coaches = sorted({c for lp in (cleaned.locals if cleaned else []) if lp.name == t_prog
                                   for c in lp.coaches})
            _all_c = cleaned.coaches if cleaned else []
            _c_now = parse_names(_tval("coaches")) if editing else prog_coaches
            t_coaches = st.multiselect("Coaches working it", sorted(set(_all_c) | set(_c_now)),
                                       default=[c for c in _c_now if c in set(_all_c) | set(_c_now)],
                                       key=f"t_coaches_{t_prog}{sfx}",
                                       help="Busy until 7 PM that day. A coach also going to a travel tournament "
                                            "then gets flagged.")
            # Nov 18, 2026: one that wraps up early gives its courts back then (a weekend one ending at 3
            # leaves the 3-5 block open). "7 PM" is the usual.
            _ends_opts = ["7 PM"] + [clock_label((h, m)) for h in range(11, 19) for m in (0, 30)]
            try:
                _ends_now = clock_label(parse_clock(_tval("ends"))) if _tval("ends") else "7 PM"
            except ValueError:
                _ends_now = "7 PM"
            if _ends_now not in _ends_opts:
                _ends_opts.append(_ends_now)
            t_ends = st.selectbox("Gives the courts back at", _ends_opts, index=_ends_opts.index(_ends_now),
                                  key=f"t_ends{sfx}",
                                  help="7 PM normally. If it ends early, pick when: practice times starting then "
                                       "or later stay open on its courts.")
            t_club, t_ages, t_teams = "", [], []
            t_team_local = False
        else:
            c1, c2 = st.columns(2)
            _club_opts = ["Any"] + clubs
            t_club = c1.selectbox("Club", _club_opts, key=f"t_club{sfx}",
                                  index=_club_opts.index(_tval("club")) if _tval("club") in _club_opts else 0)
            _ages_now = [a for a in ages_all if str(a) in re.findall(r"\d+", _tval("ages"))] if editing else []
            t_ages = c2.multiselect("Age groups", ages_all, default=_ages_now, key=f"t_ages{sfx}",
                                    format_func=lambda a: f"{a}s")
            match = [] if (t_club == "Any" and not t_ages) else [
                t.name for t in team_list if (t_club == "Any" or t.club == t_club) and (not t_ages or t.age in t_ages)]
            _names = [t.name for t in team_list]
            _listed = [n for n in parse_list(_tval("teams")) if n in _names] if editing else []
            if editing and not _listed:  # saved by club + ages: the teams that matched
                _listed = next((tn.teams for tn in (cleaned.tournaments if cleaned else [])
                                if tn.name == _tval("name") and tn.kind == "travel"), [])
            t_teams = st.multiselect("Teams going", _names, default=_listed if editing else match,
                                     key=f"t_teams_{t_club}_{'-'.join(map(str, t_ages))}{sfx}",
                                     help="Filled in from the club and ages; remove teams that aren't going.")
            t_prog, t_courts, t_coaches, t_ends = "(none)", [], [], "7 PM"
            # Dec 8, 2026: a local tourney somewhere else that our teams play in
            t_team_local = st.checkbox("It's a local tourney our teams play in", key=f"t_tlocal{sfx}",
                                       value="local" in _tval("type").lower(),
                                       help="Boxed instead of circled on every team's dates sheet, and left off "
                                            "the printed court sheets.")
        if editing:
            c1, c2, c3 = st.columns([2, 2, 1])
            add_t = c1.button("Save changes", type="primary", width="stretch")
            rm_t = c3.button("Delete", width="stretch", key="t_delete")
        else:
            add_t, rm_t = st.button("Add tournament", type="primary"), False

    if rm_t:
        before = inp.tournaments.copy()
        inp.tournaments = inp.tournaments.drop(inp.tournaments.index[t_sel]).reset_index(drop=True)
        st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
        st.session_state.flash = (f"Deleted {_tval('name')}. "
                                  + dates.rebuild_for([(before, inp.tournaments, ("start_date", "end_date"))]))
        st.rerun()
    if add_t:
        problems = []
        if not t_name.strip():
            problems.append("Give the tournament a name.")
        if t_end < t_start:
            problems.append("The end date is before the start date.")
        if t_kind == "Travel" and not t_teams:
            problems.append("Pick at least one team that's going.")
        if t_kind == "Local" and not t_courts:
            problems.append("Pick the courts it uses.")
        if problems:
            st.error(" ".join(problems))
        else:
            row = {"name": t_name.strip(),
                   "type": "Travel (local)" if t_kind == "Travel" and t_team_local else t_kind,
                   "start_date": f"{t_start:%m/%d/%Y}", "end_date": f"{t_end:%m/%d/%Y}",
                   "club": "" if t_club in ("", "Any") else t_club,
                   "ages": ", ".join(map(str, t_ages)), "teams": ", ".join(t_teams),
                   "program": "" if t_prog == "(none)" else t_prog,
                   "courts": ", ".join("P" if c not in COURTS else str(c) for c in sorted(t_courts))
                   if t_kind == "Local" else "", "coaches": "; ".join(t_coaches),
                   "note": _tval("note") if editing else "",
                   "ends": "" if t_kind != "Local" or t_ends == "7 PM" else t_ends}
            span = f"{t_start:%b %-d}" + ("" if t_end == t_start else f"–{t_end:%b %-d}")
            before = inp.tournaments.copy()
            if editing:
                tdf = inp.tournaments.copy().astype(object)
                for k_, v_ in row.items():
                    tdf.at[tdf.index[t_sel], k_] = v_
                inp.tournaments = tdf
                st.session_state.flash = f"Saved {row['name']} ({t_kind.lower()}, {span})."
            else:
                inp.tournaments = pd.concat([inp.tournaments, pd.DataFrame([row])], ignore_index=True)
                st.session_state.flash = f"Added {row['name']} ({t_kind.lower()}, {span})."
            st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
            st.session_state.flash += " " + dates.rebuild_for([(before, inp.tournaments, ("start_date", "end_date"))])
            st.rerun()

    _tough_weeks(clubs, ages_all, [t.name for t in team_list])

    st.subheader("Tournaments")
    flags_panel("tournament", key="flags_tourn")
    if inp.tournaments.empty:
        st.caption("None yet.")
    else:
        tv = inp.tournaments.copy().fillna("")
        _tl = [f"{r['name']} · {r['type']} · {r['start_date']}" for _, r in tv.iterrows()]
        tv.index = [lab if _tl.count(lab) == 1 else f"{lab} (#{i + 1})" for i, lab in enumerate(_tl)]
        _tcols = ["name", "type", "start_date", "end_date", "club", "ages", "teams", "program", "courts", "coaches",
                  "ends"]
        st.dataframe(tv.reindex(columns=_tcols, fill_value="")
                     .rename(columns=lambda c: c.replace("_", " ").title()), hide_index=True, width="stretch")
        c1, c2 = st.columns([3, 1])
        drop_t = c1.multiselect("Remove tournaments", list(tv.index), placeholder="Choose tournaments to remove")
        if c2.button("Remove", disabled=not drop_t, width="stretch", key="rm_tourn"):
            keep = [i for i, lab in enumerate(tv.index) if lab not in drop_t]
            before = inp.tournaments.copy()
            inp.tournaments = inp.tournaments.iloc[keep].reset_index(drop=True)
            st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
            st.session_state.flash = (f"Removed {plural(len(drop_t), 'tournament')}. "
                                      + dates.rebuild_for([(before, inp.tournaments, ("start_date", "end_date"))]))
            st.rerun()


_HOW = {"after": "Made up the week after", "before": "Made up the week before",
        "either": "Made up the week before or after, whichever fits"}


def _span(weeks: list) -> pd.DataFrame:
    """The dates a tough week touches, for rebuilding: the week before through the week after."""
    return pd.DataFrame([{"week": f"{w - pd.Timedelta(days=7):%m/%d/%Y}-{w + pd.Timedelta(days=13):%m/%d/%Y}"}
                         for w in weeks])


def _tough_weeks(clubs: list, ages_all: list, team_names: list):
    """Tough weeks (Dec 2026): a week right after a big tournament, say. The teams picked get one less
    practice that week, made up next to it, and/or 3 teams can share 2 courts that week."""
    inp = S.inp
    st.subheader("Tough weeks")
    st.caption("For a hard week, like the one right after a big tournament. Pick the teams, then allow **one "
               "less practice** (made up the week before or after) and/or **3 teams on 2 courts**, which is then "
               "used to avoid back-to-back days and weekends, not just as a last resort. The dates rebuild "
               "with it.")
    tw = getattr(inp, "tough_weeks", None)
    tw = tw.dropna(how="all") if isinstance(tw, pd.DataFrame) else pd.DataFrame(columns=COLUMNS["ToughWeeks"])
    _v = st.session_state.get("locals_ver", 0)
    with st.container(border=True):
        c1, c2, c3 = st.columns([1, 1, 1])
        wk = c1.date_input("Week of", value=S.start, format="MM/DD/YYYY", key=f"tw_wk_{_v}",
                           help="Any day in the week (Sunday-Saturday).")
        club = c2.selectbox("Club", ["Any"] + clubs, key=f"tw_club_{_v}")
        ages = c3.multiselect("Ages", ages_all, key=f"tw_ages_{_v}", placeholder="Any age")
        teams = st.multiselect("Or pick teams", team_names, key=f"tw_teams_{_v}",
                               help="Overrides club and ages when any are picked.")
        lighter = st.checkbox("One less practice that week", key=f"tw_light_{_v}")
        how = st.radio("Make it up", list(_HOW), format_func=_HOW.get, index=2, key=f"tw_how_{_v}",
                       horizontal=True, disabled=not lighter)
        pairing = st.checkbox("Allow 3 teams on 2 courts that week", key=f"tw_pair_{_v}",
                              help="For every team that week. Pairs teams to avoid back-to-back days or weekend "
                                   "practices; it's never used just to land on a preferred time.")
        ws = wk - pd.Timedelta(days=(wk.weekday() + 1) % 7)
        if st.button("Add tough week", type="primary", width="stretch", key=f"tw_go_{_v}",
                     disabled=not (lighter or pairing)):
            age_txt = ""
            if ages:
                a_ = sorted(ages)
                age_txt = (f"{a_[0]}-{a_[-1]}" if a_ == list(range(a_[0], a_[-1] + 1)) and len(a_) > 1
                           else ", ".join(map(str, a_)))
            row = {"week": f"{ws:%m/%d/%Y}", "club": "" if club == "Any" or teams else club,
                   "ages": "" if teams else age_txt, "teams": "; ".join(teams),
                   "lighter": how if lighter else "", "pairing": "Yes" if pairing else "", "note": ""}
            before = tw.copy()
            inp.tough_weeks = pd.concat([tw, pd.DataFrame([row], columns=COLUMNS["ToughWeeks"])],
                                        ignore_index=True).astype(object)
            st.session_state.locals_ver = _v + 1
            span = _span([ws])
            st.session_state.flash = (f"Added the tough week of {ws:%b %-d}. "
                                      + dates.rebuild_for([(span.iloc[:0], span, ("week",))]))
            st.rerun()
    if not tw.empty:
        view = tw.fillna("").astype(str).copy()

        def _who(r):
            return r["teams"] or (" ".join(x for x in (r["club"], r["ages"] and f"{r['ages']}s") if x) or "Everyone")
        view["Teams"] = [_who(r) for _, r in view.iterrows()]
        view["One less practice"] = [_HOW.get(x, "") for x in view["lighter"]]
        view["3 on 2 courts"] = ["Yes" if str(x).lower().startswith("y") else "" for x in view["pairing"]]
        labs = [f"Week of {r['week']} · {_who(r)}" for _, r in view.iterrows()]
        labs = [lab if labs.count(lab) == 1 else f"{lab} (#{i + 1})" for i, lab in enumerate(labs)]
        st.dataframe(view.rename(columns={"week": "Week of"})[["Week of", "Teams", "One less practice",
                                                               "3 on 2 courts"]],
                     hide_index=True, width="stretch")
        c1, c2 = st.columns([3, 1])
        drop = c1.multiselect("Remove tough weeks", labs, placeholder="Choose ones to remove", key=f"tw_drop_{_v}")
        if c2.button("Remove", disabled=not drop, width="stretch", key=f"tw_rm_{_v}"):
            before = tw.copy()
            inp.tough_weeks = tw.iloc[[i for i, lab in enumerate(labs) if lab not in drop]].reset_index(drop=True)
            st.session_state.locals_ver = _v + 1
            gone = before.iloc[[i for i, lab in enumerate(labs) if lab in drop]]
            span = _span([to_date(w_, S.start.year) for w_ in gone["week"]])
            st.session_state.flash = (f"Removed {plural(len(drop), 'tough week')}. "
                                      + dates.rebuild_for([(span.iloc[:0], span, ("week",))]))
            st.rerun()
