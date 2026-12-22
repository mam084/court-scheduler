"""Publish: mark versions as sent to coaches, see what changed, email coaches, sync Google Calendars."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from scheduler import access, gcal, mail
from scheduler import google as gsvc
from scheduler.changes import add_version, diff, missing_of, practices_of, published_at, snapshot
from scheduler.data import COLUMNS
from scheduler.storage import MAIN_ID
from scheduler.views import range_label
from ui import dates
from ui.common import g_conn, g_session, plural, report, secret, send_mail
from ui.state import S


def _in_dates(tournaments) -> list:
    """Travel tournaments that overlap the dates being sent (the email lists only those)."""
    start, end = S.start, S.end
    return [t for t in tournaments if t.kind == "travel" and t.start <= end and start <= t.end]


def coach_list(ver: dict | None = None) -> list[str]:
    """Coaches on at least one team, in the order teams are listed. With a published version: only
    the coaches whose teams have travel practices in it (a coach who only works locals programs
    gets no email)."""
    cleaned = S.cleaned
    out = []
    for t in (cleaned.teams if cleaned else []):
        for c in t.staff:
            if c not in out:
                out.append(c)
    if ver is not None and cleaned is not None:
        pr_, short_ = practices_of(ver), {o["team"] for o in missing_of(ver)}
        out = [c for c in out if len(mail.coach_rows(pr_, mail.teams_of(c, cleaned.teams)))
               or short_ & set(mail.teams_of(c, cleaned.teams))]
    return out


def skipped_coaches(ver: dict) -> list[str]:
    """Coaches on a team who get no practices email for this version (no travel practices in it)."""
    keep = set(coach_list(ver))
    return [c for c in coach_list() if c not in keep]


def email_practices(ver: dict, coaches: list[str], only_me: bool, progress=None) -> tuple[int, list[str]]:
    """Emails each coach their teams' practices in a published version (sorted by team, then date).
    only_me: every one of those emails goes to the signed-in admin instead, for testing.
    Returns (emails sent, problems)."""
    store, APP_LINK, VIEWER, start, end, cleaned = S.store, S.APP_LINK, S.VIEWER, S.start, S.end, S.cleaned
    emails = access.coach_emails(store.users(), cleaned.roster if cleaned else {})
    me_ = VIEWER.person.email if VIEWER.person else ""
    pr_, missing_ = practices_of(ver), missing_of(ver)
    if cleaned is not None:  # practices with their own start and end show them (Nov 2026)
        from scheduler.hours import with_hours
        pr_ = with_hours(pr_, cleaned.hours)
    sent, problems = 0, []
    for i, c in enumerate(coaches):
        teams_ = mail.teams_of(c, cleaned.teams)
        if not len(mail.coach_rows(pr_, teams_)) and not any(o["team"] in teams_ for o in missing_):
            continue  # no travel practices in this version (e.g. only works locals programs): no email
        to = me_ if only_me else emails.get(c, "")
        if not to:
            problems.append(f"{c}: no email (add them in Access)")
            continue
        subj, text, html_ = mail.practices_email(c, teams_, pr_, range_label(start, end), ver["label"], APP_LINK,
                                                 _in_dates(cleaned.tournaments), missing_)
        if only_me:
            subj = f"[Test: {c}'s email] {subj}"
        err = send_mail([to], (subj, text, html_))
        if err:
            problems.append(f"{c}: {err}")
            if "connected" in err or "redone" in err:
                break
        else:
            sent += 1
        if progress:
            progress((i + 1) / max(1, len(coaches)))
    store.log(VIEWER.log_name, "Practice emails", f"{ver['label']}: {sent} sent"
              + (" (test, to me)" if only_me else "") + (f", {len(problems)} not sent" if problems else ""), MAIN_ID)
    return sent, problems




def _main():
    """Publishing a version and what changed since."""
    start, end, published, result, cleaned, MY_COACH = S.start, S.end, S.published, S.result, S.cleaned, S.MY_COACH
    st.markdown("Publish to make a new set of dates visible to coaches. Once dates are published, there's no need to "
                "publish them again: hand edits, approved requests and added practices show up for coaches (and on "
                "Google Calendar) right away. This page also lists what changed since a published version.")
    if result is None:
        st.caption("Build the schedule first.")
    else:
        with st.container(border=True):
            c1, c2 = st.columns([1, 2])
            p_label = c1.text_input("Version name", value=f"{range_label(start, end)} · v{len(published) + 1}",
                                    key=f"pub_label_{len(published)}")
            p_note = c2.text_input("Note (optional)", placeholder="e.g. sent to coaches Friday", key="pub_note")
            c1, c2 = st.columns([1, 2])
            p_mail = c1.toggle("Email coaches their practices", key="pub_mail",
                               help="Each coach gets an email listing their teams' practices, by team and date.")
            p_me = c2.radio("Send to", ["Only me (test)", "Every coach"], horizontal=True, key="pub_mail_to",
                            disabled=not p_mail,
                            help="Only me: you get the email your own coach name would get (or the first coach's, if "
                                 "your login isn't linked), so you can check it first.") == "Only me (test)"
            if st.button("Publish this schedule", type="primary"):
                ver_new = snapshot(result, p_label.strip() or "Published", p_note.strip())
                st.session_state.published = add_version(published, ver_new)
                st.session_state.base_version = None
                msg_ = f"Published “{p_label.strip() or 'Published'}”."
                if p_mail and cleaned is not None:
                    who_ = coach_list(ver_new)
                    if p_me:
                        who_ = [MY_COACH] if MY_COACH in who_ else who_[:1]
                    with st.spinner("Emailing coaches…"):
                        n_, probs_ = email_practices(ver_new, who_, p_me)
                    msg_ += (f" Emailed {plural(n_, 'coach', 'coaches')}"
                             + (" (to you, as a test)" if p_me else "") + ".")
                    if probs_:
                        msg_ += " Not sent: " + "; ".join(probs_[:8]) + (" …" if len(probs_) > 8 else "")
                st.session_state.flash = msg_
                st.rerun()
        if not published:
            st.info("Nothing published yet.")
        else:
            labels = {i: f"{v['label']} · {published_at(v):%b %-d, %-I:%M %p}"
                      + (f" · {v['note']}" if v.get("note") else "") for i, v in enumerate(published)}
            order = list(reversed(range(len(published))))
            vi = st.selectbox("Compare the current schedule with", order, format_func=lambda i: labels[i],
                              key="pub_cmp")
            ver_ = published[vi]
            r1, r2 = st.columns([1, 3], vertical_alignment="center")
            if r1.button("Restore this version", key="pub_restore",
                         help="Make this version the current schedule again"):
                st.session_state.restore_version = ver_["id"]
                st.session_state.resolve = True
                st.session_state.flash = (f"Restored “{ver_['label']}”. Anything that can't happen with the "
                                          "current inputs is listed in the notes at the top and on the Review tab.")
                st.rerun()
            r2.caption("Brings back this version's practices exactly, rebuilt around your current inputs. "
                       "The current schedule is replaced, so publish it first if you want to keep it.")
            ch = diff(practices_of(ver_), result.assignments, cleaned, start, end,
                      pinned={(r.name, r.date, r.slot) for r in result.assignments.itertuples()
                              if getattr(r, "pinned", False) == True})  # noqa: E712
            if ch.empty:
                st.success("No changes: the current schedule matches this version.")
            else:
                counts = ch["change"].value_counts()
                c = st.columns(5)
                c[0].metric("Teams affected", ch["team"].nunique())
                for i, k in enumerate(["Moved", "Added", "Removed", "Court"]):
                    c[i + 1].metric({"Court": "Court changes"}.get(k, k), int(counts.get(k, 0)))
                who = st.multiselect("Only show these teams", sorted(ch["team"].unique()), key="pub_teams")
                view = ch[ch["team"].isin(who)] if who else ch
                from scheduler.changes import DAY_COLS
                plain = view.drop(columns=[c for c in DAY_COLS if c in view.columns])
                st.dataframe(plain.assign(week_of=view["week_of"].map(lambda d: f"{d:%b %-d}")).rename(columns={
                    "team": "Team", "week_of": "Week of", "change": "Change", "was": "Was", "now": "Now",
                    "why": "Why"}), hide_index=True, width="stretch")
                # A readable list to print or paste: by day (each day's changes by time) or by week
                # and team, one line per change with its reason.
                from scheduler.changes import changes_day_text, changes_text
                from scheduler.labels import label_map
                from scheduler.prints import changes_print_html
                labs_ = label_map((t.name, t.club) for t in cleaned.teams) if cleaned is not None else {}
                title_ = f"Changes since “{ver_['label']}”"
                sub_ = f"published {published_at(ver_):%b %-d, %-I:%M %p} · {range_label(start, end)}"
                by_day = st.radio("Readable list", ["By day", "By week and team"], horizontal=True,
                                  key="pub_list_by") == "By day"
                html_ = changes_print_html(view, title_, sub_, labs_, by_day=by_day)
                text_ = (changes_day_text if by_day else changes_text)(view, f"{title_} ({sub_})", labs_)
                tag = "by_day" if by_day else "by_team"
                c1, c2, c3 = st.columns(3)
                c1.download_button("🖨 Print changes", html_.encode(), f"changes_{tag}_{ver_['id'][:8]}.html",
                                   mime="text/html", type="primary", width="stretch",
                                   help="Every change, one line each with the reason, laid out the way you picked "
                                        "above. Open it in your browser, then print or save as PDF.")
                c2.download_button("Download changes (CSV)", plain.to_csv(index=False).encode(),
                                   f"changes_since_{ver_['id'][:8]}.csv", mime="text/csv", width="stretch")
                c3.download_button("Download as text", text_.encode(), f"changes_{tag}_{ver_['id'][:8]}.txt",
                                   mime="text/plain", width="stretch")
                with st.expander("Readable list (copy into an email or text)", expanded=True):
                    st.code(text_, language=None)
            with st.expander(f"All published versions ({len(published)})"):
                st.dataframe(pd.DataFrame([{"Version": v["label"],
                                            "Published": f"{published_at(v):%b %-d, %Y %-I:%M %p}",
                                            "Note": v.get("note", ""), "Practices": len(v.get("practices", []))}
                                           for v in reversed(published)]), hide_index=True, width="stretch")
                drop = st.multiselect("Remove versions", order, format_func=lambda i: labels[i], key="pub_drop")
                if st.button("Remove selected", disabled=not drop):
                    st.session_state.published = [v for i, v in enumerate(published) if i not in drop]
                    if any(published[i]["id"] == st.session_state.get("base_version") for i in drop):
                        st.session_state.base_version = None
                    st.rerun()


def _emails():
    """Emailing coaches their practices."""
    store = S.store
    APP_LINK = S.APP_LINK
    VIEWER = S.VIEWER
    start = S.start
    end = S.end
    published = S.published
    cleaned = S.cleaned
    MY_COACH = S.MY_COACH
    st.subheader("Email coaches their practices")
    conn_ = g_conn()
    if not gsvc.can_email(conn_):
        st.info("Connect a Google account in **Access → Google connection** to send emails.")
    st.caption("Each coach gets one email: their teams' practices in a published version, by team and then date, "
               "with their travel tournaments. Test it on yourself first.")
    vlab_ = {i: f"{v['label']} · {published_at(v):%b %-d, %-I:%M %p}" for i, v in enumerate(published)}
    c1, c2 = st.columns([2, 1])
    e_vi = c1.selectbox("Version", list(reversed(range(len(published)))), format_func=vlab_.get, key="em_ver")
    e_me = c2.radio("Send to", ["Only me (test)", "Every coach"], key="em_to") == "Only me (test)"
    all_c = coach_list(published[e_vi])
    skipped_ = skipped_coaches(published[e_vi])
    emails_ = access.coach_emails(store.users(), cleaned.roster)
    if e_me:
        e_who = st.multiselect("Send me the emails these coaches would get", all_c,
                               default=[MY_COACH] if MY_COACH in all_c else all_c[:1], key="em_who")
    else:
        e_who = all_c
        no_mail = [c for c in all_c if c not in emails_]
        st.caption(f"{plural(len(all_c) - len(no_mail), 'coach', 'coaches')} will get an email."
                   + (f" No email for: {', '.join(no_mail)} (add them in **Access**)." if no_mail else "")
                   + (f" Skipped, no travel practices in this version: {', '.join(skipped_)}." if skipped_ else ""))
    with st.expander("Preview"):
        pc_ = st.selectbox("Coach", all_c, index=all_c.index(e_who[0]) if e_who and e_who[0] in all_c else 0,
                           key="em_prev")
        if pc_:
            subj_, _t, html_p = mail.practices_email(pc_, mail.teams_of(pc_, cleaned.teams),
                                                     practices_of(published[e_vi]), range_label(start, end),
                                                     published[e_vi]["label"], APP_LINK,
                                                     _in_dates(cleaned.tournaments), missing_of(published[e_vi]))
            st.caption(f"To: {emails_.get(pc_, '(no email)')} · Subject: {subj_}")
            st.html(html_p)
    sure_ = e_me or st.checkbox(f"Yes, email {plural(len([c for c in e_who if c in emails_]), 'coach', 'coaches')}",
                                key="em_sure")
    me_mail = VIEWER.person.email if VIEWER.person else ""
    if st.button("Send " + (f"{plural(len(e_who), 'test email')} to {me_mail or 'me'}" if e_me else "to every coach"),
                 type="primary", disabled=not (gsvc.can_email(conn_) and e_who and sure_ and (me_mail or not e_me)),
                 key="em_go"):
        bar = st.progress(0.0)
        n_, probs_ = email_practices(published[e_vi], e_who, e_me, bar.progress)
        st.session_state.flash = (f"Sent {plural(n_, 'email')}" + (f" to {me_mail}" if e_me else "") + "."
                                  + (" Not sent: " + "; ".join(probs_[:10]) if probs_ else ""))
        st.rerun()


def _calendars():
    """Syncing to the club's Google Calendars."""
    SECRETS = S.SECRETS
    store = S.store
    VIEWER = S.VIEWER
    inp = S.inp
    start = S.start
    end = S.end
    published = S.published
    cleaned = S.cleaned
    st.markdown("Send a published version to the club's Google Calendars: team calendars get their practices and "
                "tournaments, club calendars everything on their side, program calendars their sessions. Only "
                "events this app made are changed or removed; anything added by hand is left alone.")
    client, g_cals = None, []
    conn_ = g_conn()
    if gsvc.can_calendar(conn_):
        sess_ = g_session()
        if sess_ is not None:
            client = gcal.CalendarClient({"client_email": conn_["email"]}, session=sess_)
            try:
                if "g_cals" not in st.session_state or st.session_state.g_cals[0] != conn_["email"]:
                    st.session_state.g_cals = (conn_["email"], gsvc.calendars(sess_))
                g_cals = st.session_state.g_cals[1]
            except Exception as e:  # noqa: BLE001
                st.warning(f"Couldn't list {conn_['email']}'s calendars: {e}")
    sa = gcal.service_account_info(SECRETS)
    if client is None and sa:  # older setup: a service account key in the secrets
        try:
            client = gcal.CalendarClient(sa)
        except Exception as e:  # noqa: BLE001
            st.error(f"The Google key in the secrets didn't work: {e}")
    if client is None:
        st.info("Google Calendar isn't connected yet. Connect a club Google account in **Access → Google "
                "connection**; you can link calendars below now.")
    else:
        st.caption(f"Syncing as **{client.robot}**: it can change any calendar it owns or that's shared with it "
                   "(\u201cMake changes to events\u201d).")

    with st.expander("Calendar links", expanded=not gcal.links_from(inp.calendars)):
        st.caption("Paste each calendar's ID (Google Calendar → the calendar's ⋮ → Settings and sharing → "
                   "Integrate calendar → Calendar ID). Leave a row blank to skip it.")
        clubs_ = sorted({t.club for t in cleaned.teams if t.club})
        progs_ = sorted({(lp.short or lp.name) for lp in cleaned.locals})  # by printout shorthand when it has one
        rows_ = gcal.link_rows([t.name for t in cleaned.teams], clubs_, progs_, inp.calendars)
        if g_cals:
            st.markdown("**Link from your Google calendars**")
            cal_name = {c["id"]: c["name"] + (" (main calendar)" if c["primary"] else "") for c in g_cals}
            l1, l2, l3 = st.columns([2, 2, 1], vertical_alignment="bottom")
            tgt = l1.selectbox("Calendar for", [f"{k}: {n}" for k, n in zip(rows_["kind"], rows_["name"])],
                               key="cal_pick_t")
            gid = l2.selectbox("Google calendar", list(cal_name), format_func=cal_name.get, key="cal_pick_c")
            if l3.button("Link", width="stretch", key="cal_pick_go"):
                k_, n_ = tgt.split(": ", 1)
                cur_ = gcal.links_from(inp.calendars)
                cur_[k_, n_] = gid
                inp.calendars = pd.DataFrame([{"kind": a, "name": b, "calendar_id": c} for (a, b), c in cur_.items()],
                                             columns=COLUMNS["Calendars"])
                st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
                st.session_state.flash = f"Linked {tgt} to {cal_name[gid]}."
                st.rerun()
            guess = gsvc.match_calendars([(k, n) for k, n, c in zip(rows_["kind"], rows_["name"], rows_["calendar_id"])
                                          if not str(c).strip()], g_cals)
            if guess:
                st.caption("Matched by name: "
                           + "; ".join(f"{n} → {cal_name[c]}" for (_k, n), c in list(guess.items())[:8])
                           + (f" and {len(guess) - 8} more" if len(guess) > 8 else ""))
                if st.button(f"Link {plural(len(guess), 'match', 'matches')}", key="cal_guess"):
                    cur_ = gcal.links_from(inp.calendars)
                    cur_.update(guess)
                    inp.calendars = pd.DataFrame(
                        [{"kind": a, "name": b, "calendar_id": c} for (a, b), c in cur_.items()],
                        columns=COLUMNS["Calendars"])
                    st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
                    st.session_state.flash = f"Linked {plural(len(guess), 'calendar')} by name."
                    st.rerun()
            st.markdown("**All links** (or paste Calendar IDs here)")
        ed_links = st.data_editor(rows_, hide_index=True, width="stretch", disabled=["kind", "name"],
                                  key=f"cal_links_{st.session_state.get('locals_ver', 0)}",
                                  column_config={"kind": "Calendar for", "name": "Name",
                                                 "calendar_id": st.column_config.TextColumn("Calendar ID",
                                                                                            width="large")})
        c1, c2 = st.columns(2)
        if c1.button("Save calendar links", type="primary", width="stretch", key="cal_save"):
            inp.calendars = ed_links[ed_links["calendar_id"].astype(str).str.strip() != ""].reset_index(drop=True)
            st.session_state.locals_ver = st.session_state.get("locals_ver", 0) + 1
            st.session_state.flash = f"Saved {plural(len(inp.calendars), 'calendar link')}."
            st.rerun()
        if c2.button("Check access", width="stretch", disabled=client is None, key="cal_check"):
            checks = []
            for (kind, name), cid in gcal.links_from(ed_links).items():
                try:
                    checks.append({"Calendar for": f"{kind}: {name}", "Google calendar": client.calendar_name(cid),
                                   "OK": "✓"})
                except Exception as e:  # noqa: BLE001
                    checks.append({"Calendar for": f"{kind}: {name}", "Google calendar": str(e), "OK": "✗"})
            st.dataframe(pd.DataFrame(checks), hide_index=True, width="stretch")

    _automatic(client)

    if not published:
        st.caption("Publish the schedule first; only published versions go to Google Calendar.")
    else:
        links = gcal.links_from(inp.calendars)
        c1, c2 = st.columns([2, 1])
        vlabels = {i: f"{v['label']} · {published_at(v):%b %-d, %-I:%M %p}" for i, v in enumerate(published)}
        vi_ = c1.selectbox("Version to send", list(reversed(range(len(published)))), format_func=lambda i: vlabels[i],
                           key="cal_ver")
        test_mode = c2.toggle("Test mode", value=True, key="cal_test",
                              help="Send everything to one test calendar instead, with the calendar it would have "
                                   "gone to in front of each title. Nothing real is touched.")
        test_cal = st.text_input("Test calendar ID", key="cal_test_id",
                                 placeholder="ID of a throwaway calendar shared with the app") if test_mode else ""
        only_ = st.multiselect("Only sync these", [f"{k}: {n}" for k, n in links], key="cal_only",
                               placeholder="All linked calendars",
                               help="Pick one or a few to try a sync on just them (e.g. your own team's), "
                                    "leaving every other calendar alone.")
        d0, d1, add_only, skip_taken, no_delete = _push_options("cal", start, end)
        extras = st.toggle("Include programs and tournaments", value=False, key="cal_extras",
                           help="Off: only team practices are sent; program calendars and programs and tournaments "
                                "already on the calendars stay as they are. On: programs and tournaments are sent too.")
        if not extras:
            links = {k: v for k, v in links.items() if k[0] != "Program"}
        if only_:
            links = {k: v for k, v in links.items() if f"{k[0]}: {k[1]}" in only_}
        ver_ = published[vi_]
        pr_ = practices_of(ver_)
        loc_ = gcal.program_sessions(cleaned.locals, cleaned.closures, d0, d1)  # programs as they are now
        if not extras:
            loc_ = loc_.iloc[0:0]
        side_ = {lp.name: lp.side for lp in cleaned.locals}
        evs, missing = gcal.desired_events(pr_, loc_, cleaned.tournaments if extras else [], cleaned.teams,
                                           gcal.with_program_shorthand(links, cleaned.locals), d0, d1,
                                           test_cal.strip() if test_mode else "", secret("CLUB_ADDRESS") or "",
                                           side_, cleaned.locals, cleaned.closures, cleaned.hours)
        if missing and not only_:
            st.caption(f"No calendar linked (skipped): {', '.join(missing[:12])}"
                       + (f" and {len(missing) - 12} more" if len(missing) > 12 else ""))
        all_cals = sorted({test_cal.strip()} if test_mode and test_cal.strip() else set(links.values()))
        ready = client is not None and (not test_mode or bool(test_cal.strip())) and bool(evs)
        sig_ = (ver_["id"], test_mode, test_cal.strip(), tuple(sorted(links.items())), tuple(only_), extras,
                d0, d1, add_only, skip_taken, no_delete)
        if st.button(f"Preview changes ({plural(len(evs), 'event')})", disabled=not ready, key="cal_preview",
                     help=None if ready else
                     "Connect Google, link calendars (and a test calendar in test mode) first."):
            with st.spinner("Reading the calendars…"):
                st.session_state.cal_plan = (sig_, gcal.plan(evs, client, d0, d1, all_cals,
                                                             leave=() if extras else ("program", "tournament"),
                                                             add_only=add_only, skip_taken=skip_taken,
                                                             no_delete=no_delete))
        held = st.session_state.get("cal_plan")
        if held and held[0] == sig_:
            plan_ = held[1]
            for err in plan_.errors:
                st.error(err)
            _plan_summary(plan_)
            if plan_.n_changes:
                st.dataframe(plan_.table().rename(columns=str.title), hide_index=True, width="stretch",
                             height=min(400, 38 + 35 * plan_.n_changes))
                where = "the test calendar" if test_mode else f"{plural(len(all_cals), 'calendar')}"
                if st.button(f"Sync {plural(plan_.n_changes, 'change')} to {where}", type="primary", key="cal_go"):
                    bar = st.progress(0.0)
                    n, errs = gcal.apply(plan_, client, progress=bar.progress)
                    store.log(VIEWER.log_name, "Google Calendar",
                              f"{'test mode, ' if test_mode else ''}{ver_['label']} ({d0:%b %-d}–{d1:%b %-d}"
                              f"{', add only' if add_only else ', no removals' if no_delete else ''}): "
                              f"{len(plan_.create)} added, "
                              f"{len(plan_.update)} updated, {len(plan_.delete)} removed"
                              + (f", {len(errs)} failed" if errs else ""), st.session_state.project_id)
                    st.session_state.pop("cal_plan", None)
                    if errs:
                        report("Google Calendar sync", "; ".join(errs[:5]))
                        st.error(f"{plural(len(errs), 'change')} failed:\n" + "\n".join(f"- {e}" for e in errs[:10]))
                    st.session_state.flash = f"Synced {plural(n, 'change')} to {where}."
                    if not errs:
                        st.rerun()
            elif not plan_.errors:
                st.success("Google Calendar already matches this version.")
    _program_runs(client)


def _program_runs(client):
    """Programs over their whole run (Nov 2026): a spring league from late December to March goes on its
    calendar in one go, without scheduling those months. The picked programs' own calendars and their
    sides' club calendars (girls SDVBC, boys Seaside, both both) are read and changed, from the program's
    first day to its last; on club calendars only the picked programs' events. Team calendars aren't
    touched."""
    inp, cleaned, store, VIEWER = S.inp, S.cleaned, S.store, S.VIEWER
    links = gcal.with_program_shorthand(gcal.links_from(inp.calendars), cleaned.locals)
    progs = sorted({lp.name for lp in cleaned.locals if ("Program", lp.name) in links
                    or lp.side in ("Girls", "Boys", "Both")})
    st.markdown("**Programs over their whole run**")
    st.caption("Sends a program's sessions from its start to its end date, even past the dates you've "
               "scheduled (a December–March league goes on in one go), to its own calendar and its side's club "
               "calendar. Cancelled sessions, closures and holidays are left off.")
    if not progs:
        st.caption("Link a program's calendar under **Calendar links** first.")
        return
    pick = st.multiselect("Programs", progs, key="cal_prog_pick", placeholder="Pick one or more programs")
    test_mode = st.toggle("Test mode", value=True, key="cal_prog_test",
                          help="Send everything to one test calendar instead. Nothing real is touched.")
    test_cal = st.text_input("Test calendar ID", key="cal_prog_test_id",
                             placeholder="ID of a throwaway calendar shared with the app") if test_mode else ""
    span = gcal.program_span(cleaned.locals, set(pick), cleaned.tournaments) if pick else None
    if pick and span is None:
        st.warning("Those programs don't have start and end dates yet.")
    if not pick or span is None:
        return
    p0, p1, add_only, skip_taken, no_delete = _push_options("cal_prog", *span)
    plinks = {k: v for k, v in links.items() if (k[0] == "Program" and k[1] in pick) or k[0] == "Club"}
    rows = gcal.program_sessions(cleaned.locals, cleaned.closures, p0, p1, set(pick))
    tourns = [tn for tn in cleaned.tournaments if getattr(tn, "program", "") in pick]
    evs, _ = gcal.desired_events(None, rows, tourns, cleaned.teams, plinks, p0, p1,
                                 test_cal.strip() if test_mode else "", secret("CLUB_ADDRESS") or "",
                                 {lp.name: lp.side for lp in cleaned.locals}, cleaned.locals, cleaned.closures)
    # The programs' own calendars, and their sides' club calendars (girls SDVBC, boys Seaside, both both).
    evs = [e for e in evs if e.target.startswith(("Program:", "Club:"))]
    cals = sorted({test_cal.strip()} if test_mode and test_cal.strip() else
                  {v for k, v in plinks.items() if k[0] == "Program"} | {e.calendar_id for e in evs})
    t_names = {tn.name for tn in tourns}

    def keep(key: str) -> bool:
        """Everything else on a club calendar (practices, other programs) stays as it is."""
        parts = key.split("|")
        kind = parts[1] if len(parts) > 1 else ""
        return not ((kind == "program" and len(parts) > 4 and parts[4] in pick)
                    or (kind == "tournament" and len(parts) > 3 and parts[3] in t_names))
    ready = client is not None and (not test_mode or bool(test_cal.strip())) and bool(evs)
    sig_ = ("progs", tuple(pick), test_mode, test_cal.strip(), p0, p1, len(evs), add_only, skip_taken, no_delete)
    if st.button(f"Preview {p0:%b %-d, %Y} – {p1:%b %-d, %Y} ({plural(len(evs), 'event')})", disabled=not ready,
                 key="cal_prog_preview"):
        with st.spinner("Reading the calendars…"):
            st.session_state.cal_prog_plan = (sig_, gcal.plan(evs, client, p0, p1, cals, add_only=add_only, keep=keep,
                                                              skip_taken=skip_taken, no_delete=no_delete))
    held = st.session_state.get("cal_prog_plan")
    if not (held and held[0] == sig_):
        return
    plan_ = held[1]
    for err in plan_.errors:
        st.error(err)
    _plan_summary(plan_)
    if not plan_.n_changes:
        if not plan_.errors:
            st.success("Those program calendars already match.")
        return
    st.dataframe(plan_.table().rename(columns=str.title), hide_index=True, width="stretch",
                 height=min(400, 38 + 35 * plan_.n_changes))
    where = "the test calendar" if test_mode else plural(len(cals), "program calendar")
    if st.button(f"Sync {plural(plan_.n_changes, 'change')} to {where}", type="primary", key="cal_prog_go"):
        bar = st.progress(0.0)
        n, errs = gcal.apply(plan_, client, progress=bar.progress)
        store.log(VIEWER.log_name, "Google Calendar",
                  f"{'test mode, ' if test_mode else ''}programs {', '.join(pick)} ({p0:%b %-d}–{p1:%b %-d}): "
                  f"{len(plan_.create)} added, {len(plan_.update)} updated, {len(plan_.delete)} removed"
                  + (f", {len(errs)} failed" if errs else ""), st.session_state.project_id)
        st.session_state.pop("cal_prog_plan", None)
        if errs:
            st.error(f"{plural(len(errs), 'change')} failed:\n" + "\n".join(f"- {e}" for e in errs[:10]))
        st.session_state.flash = f"Synced {plural(n, 'change')} to {where}."
        if not errs:
            st.rerun()


def _push_options(key: str, lo, hi):
    """Which dates to send, and what to change (Nov 2026). Returns (from, to, add_only, skip_taken, no_delete)."""
    c1, c2 = st.columns(2)
    d0 = c1.date_input("From", value=lo, min_value=lo, max_value=hi, format="MM/DD/YYYY", key=f"{key}_from")
    d1 = c2.date_input("To", value=hi, min_value=lo, max_value=hi, format="MM/DD/YYYY", key=f"{key}_to")
    if d1 < d0:
        d0, d1 = d1, d0
    modes = ["Only add what's missing", "Add and fix (never remove)", "Full sync (add, fix and remove)"]
    mode = st.radio("What to change", modes, key=f"{key}_mode", horizontal=True,
                    help="Only add: nothing already on the calendars changes. Add and fix: also updates this app's "
                         "events to match the schedule, but never removes one. Full sync: also removes this app's "
                         "events that are no longer on the schedule. Events added by hand are never touched.")
    add_only, no_delete = mode == modes[0], mode == modes[1]
    skip = st.toggle("Skip times that already have an event added by hand", value=True,
                     disabled=not (add_only or no_delete), key=f"{key}_skip",
                     help="Skips an event where that calendar already has a hand-made one at the same time (or day, "
                          "for all-day events), so nothing is doubled up.")
    return d0, d1, add_only, bool(skip and (add_only or no_delete)), no_delete


def _plan_summary(plan_):
    """The numbers at the top of a preview."""
    c = st.columns(5)
    c[0].metric("Add", len(plan_.create))
    c[1].metric("Update", len(plan_.update))
    c[2].metric("Remove", len(plan_.delete))
    c[3].metric("Already right", plan_.unchanged)
    c[4].metric("Skipped (event there already)", len(plan_.skipped))
    if plan_.kept:
        one = plan_.kept == 1
        st.caption(f"Left alone: {plural(plan_.kept, 'event')} this app added before that "
                   f"{'differs' if one else 'differ'} from the schedule now (pick another option above to change "
                   f"{'it' if one else 'them'}).")
    if plan_.skipped:
        with st.expander(f"Skipped: {plural(len(plan_.skipped), 'event')} where the calendar has one already"):
            st.dataframe(pd.DataFrame([{"Calendar": e.target, "When": gcal._when(e.start, e.all_day),
                                        "Event": e.summary} for e in plan_.skipped]),
                         hide_index=True, width="stretch")


def _automatic(client):
    """Automatic updates: every evening, and right after a request is approved."""
    from scheduler import autosync
    store, VIEWER, SECRETS = S.store, S.VIEWER, S.SECRETS
    opts = autosync.settings(store)
    with st.container(border=True):
        st.markdown("**Automatic updates**")
        st.caption("Keeps the linked calendars matching **published** dates, hand edits and approved requests "
                   "included: every evening around 5 PM, and right after a coach's request is approved. "
                   "Unpublished dates are never sent, and only this app's events change. Try a manual sync below "
                   "(test mode first) before turning this on.")
        c1, c2 = st.columns(2)
        on = c1.toggle("Update Google Calendar automatically", value=opts["on"], key="auto_cal_on")
        extras = c2.toggle("Include programs and tournaments", value=opts["extras"], key="auto_cal_extras",
                           help="Off: only team practices go to team and club calendars.")
        if (on, extras) != (opts["on"], opts["extras"]):
            autosync.save_settings(store, on, extras)
            store.log(VIEWER.log_name, "Google Calendar",
                      f"automatic updates {'on' if on else 'off'}" + (" (with programs and tournaments)"
                                                                      if on and extras else ""))
            st.session_state.flash = f"Automatic Google Calendar updates are {'on' if on else 'off'}."
            st.rerun()
        first = autosync.sync_from(store)
        c3, c4 = st.columns([1, 2])
        new_first = c3.date_input("Only send dates from", value=first, format="MM/DD/YYYY", key="auto_cal_from",
                                  help="Automatic updates and \u201cUpdate every calendar now\u201d leave every "
                                       "date before this "
                                       "alone. Use it for weeks already put on the calendars by hand. Clear it "
                                       "to send every published date.")
        c4.caption("Earlier published dates stay in the app but never go to Google Calendar. "
                   + (f"Now sending from **{first:%a %b %-d}**." if first else "Now sending every published date."))
        if new_first != first:
            autosync.save_sync_from(store, new_first)
            store.log(VIEWER.log_name, "Google Calendar",
                      f"automatic updates send dates from {new_first:%b %-d, %Y}" if new_first
                      else "automatic updates send every published date")
            st.session_state.flash = ("Google Calendar updates now start " + f"{new_first:%a %b %-d}."
                                      if new_first else "Google Calendar updates send every published date again.")
            st.rerun()
        # Dec 21, 2026: say so when the evening update isn't running (it went unnoticed for weeks: its
        # GitHub secrets weren't set, so every run stopped before reaching the schedule)
        seen = autosync.evening_seen(store)
        if opts["on"] and (seen is None or pd.Timestamp(seen) < pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=2)):
            st.warning("The evening update isn't running" + (
                f" (last reached the schedule {pd.Timestamp(seen).tz_convert('America/Los_Angeles'):%a %b %-d})"
                if seen else "") + ". Changes still go to Google Calendar right away when they're saved, but the "
                "nightly catch-up doesn't happen. Its GitHub secrets need setting up: see docs/SETUP_AUTOSYNC.md "
                "(DATABASE_URL is the one missing).")
        last = autosync.last_run(store)
        if last:
            when = pd.Timestamp(last["at"]).tz_convert("America/Los_Angeles").strftime("%a %b %-d, %-I:%M %p")
            for_ = f" for {', '.join(last['teams'])}" if last.get("teams") else ""
            st.caption(f"Last update: {when} ({last.get('who', '')}{for_}): {last.get('summary', '')}.")
            for err in last.get("errors") or []:
                st.caption(f"⚠️ {err}")
        else:
            st.caption("No automatic update has run yet. The evening update runs from GitHub "
                       "(setup: docs/SETUP_AUTOSYNC.md).")
        if st.button("Update every calendar now", disabled=client is None, key="auto_cal_now",
                     help="Sends the schedule on all published dates to every linked calendar, now, "
                          "whether or not automatic updates are on."):
            try:
                with st.spinner("Updating the calendars…"):
                    out = autosync.sync(store, SECRETS, who=VIEWER.log_name, force=True)
                st.session_state.flash = f"Google Calendar: {out.summary()}."
                if out.errors:
                    report("Updating Google Calendar (Update now)", "; ".join(out.errors[:5]))
            except Exception as e:  # noqa: BLE001
                report("Updating Google Calendar (Update now)", e)
                st.session_state.flash = f"Google Calendar wasn't updated: {e}"
            st.rerun()
        _remove_dates(client)


def _remove_dates(client):
    """Take every event the app made off some dates, on every linked calendar (events added by hand stay)."""
    from scheduler import autosync
    store, VIEWER, SECRETS = S.store, S.VIEWER, S.SECRETS
    with st.expander("Take the app's events off some dates"):
        st.caption("Removes every event this app put on the linked calendars that starts on these dates. Events "
                   "added by hand are never touched. To keep them from coming back, set **Only send dates from** "
                   "above to the day after.")
        c1, c2 = st.columns(2)
        d0 = c1.date_input("From", key="rm_from", format="MM/DD/YYYY")
        d1 = c2.date_input("Through", key="rm_to", format="MM/DD/YYYY")
        if d1 < d0:
            st.warning("\u201cThrough\u201d is before \u201cFrom\u201d.")
            return
        if st.button("Preview", disabled=client is None, key="rm_preview"):
            with st.spinner("Reading the calendars…"):
                st.session_state.rm_plan = (d0, d1, autosync.removal_plan(store, SECRETS, d0, d1, client))
        got = st.session_state.get("rm_plan")
        if not got or got[:2] != (d0, d1):
            return
        plan_ = got[2]
        for err in plan_.errors:
            st.caption(f"⚠️ {err}")
        if not plan_.delete:
            st.info(f"The app has no events on {d0:%b %-d}–{d1:%b %-d}.")
            return
        names = {c["id"]: c["name"] for c in (st.session_state.get("g_cals") or ("", []))[1]}
        st.dataframe(plan_.table(names), hide_index=True, width="stretch")
        if st.button(f"Remove these {len(plan_.delete)} events", type="primary", key="rm_go"):
            bar = st.progress(0.0)
            n, errs = gcal.apply(plan_, client, progress=bar.progress)
            store.log(VIEWER.log_name, "Google Calendar",
                      f"removed {n} of the app's events, {d0:%b %-d}–{d1:%b %-d}"
                      + (f"; {len(errs)} failed" if errs else ""))
            if errs:
                report("Removing the app's Google Calendar events", "; ".join(errs[:5]))
            st.session_state.pop("rm_plan", None)
            st.session_state.flash = (f"Removed {n} events from {d0:%b %-d}–{d1:%b %-d}."
                                      + (f" {len(errs)} couldn't be removed." if errs else ""))
            st.rerun()


def render():
    """Publish section."""
    dates.run_picker("pub_run")
    t_pub, t_cal = st.tabs(["Publish & changes", "Google Calendar"], key="pub_tabs")
    with t_pub:
        _main()
        if S.result is not None and S.cleaned is not None and S.published:
            _emails()
    with t_cal:
        if S.result is not None and S.cleaned is not None:
            _calendars()
        else:
            st.caption("Build the schedule first; only published versions go to Google Calendar.")
