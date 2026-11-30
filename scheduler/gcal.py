"""Google Calendar sync: pushes a published schedule to the club's calendars.

Calendars (the Calendars sheet, or the Publish tab):
  - one per team: that team's practices and tournaments
  - one per club side (e.g. SDVBC, Seaside): every practice and tournament
  - one per locals program: its sessions (and a local tournament it runs)

How a sync works
  1. desired_events(): every event the published schedule should have.
  2. plan(): reads what's on each calendar now (only events this app made,
     marked with a private tag) and works out what to create, update and
     delete. Reading changes nothing, so this is the preview.
  3. apply(): makes those changes.

Events anyone made by hand never carry the tag, so a sync never touches them.
Test mode sends everything to one test calendar instead, with the calendar
it would have gone to in front of each title.

Google access is a service account (a robot Google account): share each
calendar with its address ("Make changes to events") and put its key in
the GOOGLE_SERVICE_ACCOUNT secret. See docs/SETUP_CALENDAR.md.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from .config import SLOT_TIMES, SLOTS, court_name, is_boys_club, team_is_boys
from .data import merge_local_tournaments, session_title

# The two club calendars (Nov 2026): boys (Seaside) teams go on the Seaside calendar and girls (SDVBC)
# teams on the SDVBC one, decided by the team's side (its club, or a Black / Green name), not by
# whatever is typed in its club column.
GIRLS_CLUB, BOYS_CLUB = "SDVBC", "Seaside"

TZ = "America/Los_Angeles"
TAG = "court_scheduler"
KINDS = ["Team", "Club", "Program"]


@dataclass
class Event:
    """One event for a Google Calendar, with a stable key so a later sync updates it instead of adding a copy."""
    calendar_id: str
    target: str          # "Team: 16 Black", "Club: SDVBC", "Program: G HS L"
    key: str             # stable identity: target + what + when
    summary: str
    description: str
    start: date | datetime
    end: date | datetime
    all_day: bool = False
    location: str = ""

    @property
    def event_id(self) -> str:
        # Google event ids: lowercase a-v and 0-9. md5 hex fits.
        return "cs" + hashlib.md5(f"{self.calendar_id}|{self.key}".encode()).hexdigest()

    @property
    def fingerprint(self) -> str:
        return hashlib.md5("|".join(map(str, (self.summary, self.description, self.location, self.start,
                                              self.end, self.all_day))).encode()).hexdigest()[:16]

    def body(self) -> dict:
        def when(v):
            return {"date": v.isoformat()} if self.all_day else {"dateTime": v.isoformat(), "timeZone": TZ}
        return {
            "id": self.event_id, "summary": self.summary, "description": self.description,
            "location": self.location, "start": when(self.start), "end": when(self.end),
            "status": "confirmed",
            "extendedProperties": {"private": {TAG: "1", "cs_key": self.key, "cs_hash": self.fingerprint}},
        }


# ------------------------------------------------------------ mapping --

def links_from(df: pd.DataFrame | None) -> dict[tuple[str, str], str]:
    """Calendars sheet -> {(kind, name): calendar id}. Blank ids are skipped."""
    out = {}
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return out
    for _, r in df.fillna("").iterrows():
        kind, name, cid = str(r.get("kind", "")).strip().title(), str(r.get("name", "")).strip(), \
            str(r.get("calendar_id", "")).strip()
        if kind in KINDS and name and cid:
            out[kind, name] = cid
    return out


def with_program_shorthand(links: dict, locals_) -> dict:
    """Links plus each program's full name pointing at the calendar linked to its printout shorthand
    (Nov 2026): programs are linked by shorthand ("BJS"), which stays the same from season to season
    while the full name changes. A link made to a program's full name still wins."""
    out = dict(links)
    for lp in locals_ or []:
        short = str(getattr(lp, "short", "") or "").strip()
        if short and ("Program", short) in links and ("Program", lp.name) not in links:
            out["Program", lp.name] = links["Program", short]
    return out


def link_rows(teams, clubs, programs, current: pd.DataFrame | None) -> pd.DataFrame:
    """One row per team, club and program (plus any linked before), with
    the calendar id filled in where it's known."""
    known = links_from(current)
    clubs = [GIRLS_CLUB, BOYS_CLUB] + [c for c in clubs if _side(c) is None]
    rows = [("Club", c) for c in clubs] + [("Team", t) for t in teams] + [("Program", p) for p in programs]
    rows += [k for k in known if k not in rows]
    return pd.DataFrame([{"kind": k, "name": n, "calendar_id": known.get((k, n), "")} for k, n in rows],
                        columns=["kind", "name", "calendar_id"])


# ------------------------------------------------------- what to send --

def _side(club: str):
    """True for a boys club name, False for a girls one, None for neither."""
    low = str(club or "").lower()
    if is_boys_club(low):
        return True
    if "sdvbc" in low or "girl" in low:
        return False
    return None


def club_calendar(links: dict, boys: bool) -> str:
    """The linked club calendar for a side: 'Seaside' (or another linked boys club row) for boys,
    'SDVBC' (or another linked girls club row) for girls; the canonical name if none is linked."""
    want = BOYS_CLUB if boys else GIRLS_CLUB
    if ("Club", want) in links:
        return want
    for kind, name in links:
        if kind == "Club" and _side(name) is boys:
            return name
    return want


def _dt(d: date, hm: tuple[int, int]) -> datetime:
    return datetime(d.year, d.month, d.day, hm[0], hm[1])


def cap(text: str) -> str:
    """Every word starts with a capital, the rest left as typed ('14 black' -> '14 Black', 'court TBA'
    -> 'Court TBA', 'SDVBC' stays): event titles on the Google Calendars (Nov 2026). 'of' stays small
    after the first word ('Practice 4 of 5')."""
    return " ".join(w if i and w == "of" else w[:1].upper() + w[1:] for i, w in enumerate(str(text).split(" ")))


def program_sessions(locals_: list, closures, start: date, end: date, names=None) -> pd.DataFrame:
    """Every session of the given programs (all of them if names is None) from start to end, one row
    per court, like the schedule's Local rows: for sending a program over its whole run, not just
    the dates being scheduled (Nov 2026). Closed days and skipped sessions (cancelled ones, the big
    holidays unless it runs on them) are left out. A program with no courts yet gets one row with
    no court ('Courts TBA')."""
    rows = []
    d = start
    while d <= end:
        if d not in (closures or {}):
            for lp in locals_:
                if (names is None or lp.name in names) and lp.on_site and lp.runs_on(d):
                    for c in (lp.courts or [None]):
                        rows.append({"date": d, "slot": lp.slot, "name": lp.name, "court": c,
                                     "coach": "; ".join(lp.coaches), "prow": lp.row})
        d += timedelta(days=1)
    return pd.DataFrame(rows, columns=["date", "slot", "name", "court", "coach", "prow"])


def program_row(r: dict, locals_) -> int:
    """The Locals row a program booking comes from: its 'prow', or (for schedules built before that was
    kept) the row running that program then on that court. -1 if none."""
    v = r.get("prow")
    if v is not None and not (isinstance(v, float) and pd.isna(v)):
        return int(v)
    for lp in locals_ or []:
        if lp.name == r.get("name") and lp.slot == r.get("slot") and lp.runs_on(r["date"]) \
                and (pd.isna(r.get("court")) or r.get("court") in lp.courts):
            return lp.row
    return -1


def program_span(locals_: list, names, tournaments=None) -> tuple[date, date] | None:
    """First and last day the given programs run, stretched to cover their local tournaments (Nov 19,
    2026: a league's tournaments after its last session were left off). None if none has dates."""
    days = [x for lp in locals_ if lp.name in names for a, b in lp.ranges for x in (a, b)]
    if days:
        days += [x for tn in tournaments or [] if tn.kind == "local" and getattr(tn, "program", "") in names
                 for x in (tn.start, tn.end)]
    return (min(days), max(days)) if days else None


def _courts(courts) -> str:
    nums = sorted({int(c) for c in courts if pd.notna(c)})
    if not nums:
        return "Courts TBA"
    if len(nums) == 1:
        return court_name(nums[0])
    from .views import courts_label
    return "Courts " + courts_label(nums)


def desired_events(practices: pd.DataFrame, local_rows: pd.DataFrame, tournaments: list, teams: list,
                   links: dict, start: date, end: date, test_calendar: str = "", location: str = "",
                   programs_side: dict | None = None, locals_=None,
                   closures=None, hours: dict | None = None) -> tuple[list[Event], list[str]]:
    """Every event the schedule should put on the linked calendars, and a
    note for each team / club / program that has events but no calendar.
    hours: practices with their own start and end (hours.py); their events run then."""
    out: list[Event] = []
    missing: set[str] = set()
    club_of = {t.name: t.club for t in teams}
    programs_side = programs_side or {}

    def club_for(name, club=""):
        return club_calendar(links, team_is_boys(club or club_of.get(name, ""), name))

    g_id, b_id = links.get(("Club", club_calendar(links, False))), links.get(("Club", club_calendar(links, True)))
    if g_id and g_id == b_id:
        missing.add("the SDVBC and Seaside club rows are linked to the same calendar (check Calendar links)")

    def put(kind, name, key, summary, desc, s, e, all_day=False):
        summary = cap(summary)
        cid = links.get((kind, name))
        if not cid:
            missing.add(f"{kind}: {name}")
            return
        target = f"{kind}: {name}"
        if test_calendar:
            cid, summary = test_calendar, f"[{target}] {summary}"
        out.append(Event(cid, target, f"{target}|{key}", summary, desc, s, e, all_day, location))

    # Practices: the team's calendar and its club's calendar.
    if practices is not None and len(practices):
        from .hours import label as hours_label
        from .hours import span_of, with_hours
        if hours:
            practices = with_hours(practices, hours)
        for r in practices.itertuples():
            if not (start <= r.date <= end) or r.slot not in SLOT_TIMES:
                continue
            m0, m1 = span_of(r)  # its own hours, if it has them (Nov 2026)
            (s0, s1) = divmod(m0, 60), divmod(m1, 60)
            ct = court_name(int(r.court)) if pd.notna(r.court) else "Court TBA"
            coaches = ", ".join(c.strip() for c in str(getattr(r, "coach", "") or "").split(";") if c.strip())
            when = hours_label(m0, m1) if (m0, m1) != span_of({"slot": r.slot}) else SLOTS[r.slot]
            desc = f"{when} · {ct}" + (f"\nCoaches: {coaches}" if coaches else "")
            paired = getattr(r, "paired", "")
            if isinstance(paired, str) and paired:
                desc += f"\nShared court: {paired}"
            key = f"practice|{r.date}|{r.slot}|{r.name}"
            put("Team", r.name, key, f"{r.name} · {ct}", desc, _dt(r.date, s0), _dt(r.date, s1))
            put("Club", club_for(r.name, getattr(r, "club", "") or ""), key, f"{r.name} · {ct}", desc,
                _dt(r.date, s0), _dt(r.date, s1))

    # Locals programs: one event per session, listing its courts. A program in numbered sessions (Jump
    # Start) gets one event per row (time and side) titled like 'Jump Start Session 9A (Practice 4 of 5)'.
    if local_rows is not None and len(local_rows):
        from .data import session_meetings
        lr = local_rows[(local_rows["date"] >= start) & (local_rows["date"] <= end)].copy()
        meets = session_meetings(locals_, closures)
        lp_of = {lp.row: lp for lp in locals_ or []}
        rows_ = [program_row(x, locals_) for x in lr.to_dict("records")] if len(lr) else []
        lr["_side"] = [lp_of[r].side if r in lp_of else programs_side.get(n, "") for r, n in zip(rows_, lr["name"])]
        lr["_tagged"] = [r if (r in lp_of and lp_of[r].sessions) else -1 for r in rows_]
        for (d, slot, name, row), g in lr.groupby(["date", "slot", "name", "_tagged"]):
            if slot not in SLOT_TIMES:
                continue
            (s0, s1) = SLOT_TIMES[slot]
            ct = _courts(g["court"])
            coaches = ", ".join(c.strip() for c in str(g["coach"].iloc[0] or "").split(";") if c.strip())
            # No courts on program events (Nov 2026): just the program, its time and coaches.
            title, key = name, f"program|{d}|{slot}|{name}"
            if row != -1 and (row, d) in meets:
                lp = lp_of[row]
                title = session_title(lp, *meets[row, d])
                key += f"|{lp.tag or row}"
            desc = SLOTS[slot] + (f"\nCoaches: {coaches}" if coaches else "")
            put("Program", name, key, title, desc, _dt(d, s0), _dt(d, s1))
            # ...and its side's club calendar (Nov 2026): girls on SDVBC's, boys on Seaside's, both on both.
            # Programs that are neither ("Other") stay on their own calendar only.
            sides = set(g["_side"])
            clubs_ = ({False} if sides & {"Girls", "Both"} else set()) | ({True} if sides & {"Boys", "Both"} else set())
            for boys in sorted(clubs_):
                put("Club", club_calendar(links, boys), key, title, desc, _dt(d, s0), _dt(d, s1))

    # Tournaments: all-day events. Local tournaments with the same name on overlapping days (two programs
    # hosting one event) become one event (Nov 2026), on each of their programs' calendars.
    for tn in merge_local_tournaments(tournaments or []):
        if tn.end < start or tn.start > end:
            continue
        s, e = tn.start, tn.end + timedelta(days=1)   # all-day end is exclusive
        key = f"tournament|{tn.start}|{tn.name}"
        if tn.kind == "travel":
            # Boys tournaments say so, and one with a single team going names it (Nov 30, 2026):
            # "14 Black · Vegas Classic (Boys Travel Tournament)".
            boys = bool(tn.teams) and all(team_is_boys(club_of.get(n, ""), n) for n in tn.teams)
            kind_ = ("Boys " if boys and "boy" not in tn.name.lower() else "") + "Travel Tournament"
            title = (f"{tn.teams[0]} · " if len(tn.teams) == 1 else "") + f"{tn.name} ({kind_})"
            desc = "Teams: " + ", ".join(tn.teams) + "\nNo practice for these teams on tournament days."
            for team in tn.teams:
                put("Team", team, key, title, desc, s, e, True)
            for club in sorted({club_for(n) for n in tn.teams}):
                put("Club", club, key, title, desc, s, e, True)
        else:
            desc = f"Hosted here until {tn.until_label}." + (
                f"\nWorking it: {', '.join(tn.coaches)}" if tn.coaches else "")
            progs = [p_ for p_ in getattr(tn, "programs", None) or [getattr(tn, "program", "")] if p_]
            # its programs' sides (the tournament's own side when a program's isn't known): girls on
            # SDVBC, boys on Seaside, only both when it's both or nobody knows (Nov 19, 2026: an SDVBC one
            # sent with a girls program landed on the Seaside calendar too)
            sides = {programs_side.get(p_) or getattr(tn, "side", "") or "" for p_ in progs} \
                or {getattr(tn, "side", "") or ""}
            boys = sides == {"Boys"} and "boy" not in tn.name.lower()  # says Boys (Nov 30, 2026)
            title = f"{tn.name} ({'Boys ' if boys else ''}Local Tournament, Until {tn.until_label})"
            boys_ = set()
            for side in sides:
                boys_ |= {side == "Boys"} if side in ("Girls", "Boys") else {False, True}
            for boys in sorted(boys_):
                put("Club", club_calendar(links, boys), key, title, desc, s, e, True)
            # Each program's calendar gets the same event, but on that program's own days (Nov 19, 2026):
            # Dave's Invite playing only the first day of the 14s locals' 2-day "SDVBC" gets Saturday,
            # not Saturday-Sunday.
            from .data import _same_name
            for p_ in progs:
                own = [m for m in tournaments if m.kind == "local" and getattr(m, "program", "") == p_
                       and _same_name(m.name, tn.name) and m.start <= tn.end and tn.start <= m.end]
                a_ = min((m.start for m in own), default=tn.start)
                b_ = max((m.end for m in own), default=tn.end)
                put("Program", p_, f"tournament|{a_}|{tn.name}", title, desc, a_, b_ + timedelta(days=1), True)
    return out, sorted(missing)


# ------------------------------------------------------- Google access --

def service_account_info(secrets) -> dict | None:
    """The service account key from secrets: a [GOOGLE_SERVICE_ACCOUNT]
    table (the key file's fields) or the key file's JSON as a string."""
    try:
        raw = secrets.get("GOOGLE_SERVICE_ACCOUNT")
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return {k: raw[k] for k in raw}


class CalendarClient:
    """Minimal Google Calendar API client (REST, as the service account)."""
    BASE = "https://www.googleapis.com/calendar/v3"

    def __init__(self, info: dict, session=None):
        if session is None:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account
            creds = service_account.Credentials.from_service_account_info(
                info, scopes=["https://www.googleapis.com/auth/calendar"])
            session = AuthorizedSession(creds)
        self.s = session
        self.robot = info.get("client_email", "")

    def _url(self, cid: str, *parts: str) -> str:
        return "/".join([self.BASE, "calendars", urllib.parse.quote(cid, safe="")] + list(parts))

    def _call(self, method: str, url: str, **kw):
        for attempt in range(5):
            r = self.s.request(method, url, timeout=30, **kw)
            if r.status_code in (429, 500, 503) or (r.status_code == 403 and "ateLimit" in r.text):
                time.sleep(1.5 * (attempt + 1))   # Google asks to slow down: back off and retry
                continue
            return r
        return r

    def calendar_name(self, cid: str) -> str:
        r = self._call("GET", self._url(cid))
        if r.status_code == 404:
            raise LookupError("not found, or not shared with the app yet")
        if r.status_code == 403:
            raise PermissionError("shared, but without permission to make changes")
        r.raise_for_status()
        return r.json().get("summary", cid)

    def app_events(self, cid: str, start: date, end: date) -> list[dict]:
        """Events this app made on a calendar, overlapping start..end."""
        out, token = [], None
        from zoneinfo import ZoneInfo
        z = ZoneInfo(TZ)
        params = {"privateExtendedProperty": f"{TAG}=1", "singleEvents": "true", "maxResults": 2500,
                  "timeMin": datetime(start.year, start.month, start.day, tzinfo=z).isoformat(),
                  "timeMax": (datetime(end.year, end.month, end.day, tzinfo=z) + timedelta(days=1)).isoformat()}
        while True:
            if token:
                params["pageToken"] = token
            r = self._call("GET", self._url(cid, "events"), params=params)
            if r.status_code in (403, 404):
                raise PermissionError(f"can't read calendar {cid} (is it shared with {self.robot}?)")
            r.raise_for_status()
            data = r.json()
            out += [e for e in data.get("items", []) if e.get("status") != "cancelled"]
            token = data.get("nextPageToken")
            if not token:
                return out

    def other_events(self, cid: str, start: date, end: date) -> list[dict]:
        """Events on a calendar this app didn't make (added by hand), overlapping start..end."""
        out, token = [], None
        from zoneinfo import ZoneInfo
        z = ZoneInfo(TZ)
        params = {"singleEvents": "true", "maxResults": 2500,
                  "timeMin": datetime(start.year, start.month, start.day, tzinfo=z).isoformat(),
                  "timeMax": (datetime(end.year, end.month, end.day, tzinfo=z) + timedelta(days=1)).isoformat()}
        while True:
            if token:
                params["pageToken"] = token
            r = self._call("GET", self._url(cid, "events"), params=params)
            if r.status_code in (403, 404):
                raise PermissionError(f"can't read calendar {cid} (is it shared with {self.robot}?)")
            r.raise_for_status()
            data = r.json()
            out += [e for e in data.get("items", []) if e.get("status") != "cancelled"
                    and e.get("extendedProperties", {}).get("private", {}).get(TAG) != "1"]
            token = data.get("nextPageToken")
            if not token:
                return out

    def create(self, cid: str, body: dict):
        r = self._call("POST", self._url(cid, "events"), json=body)
        if r.status_code == 409:   # the id was used before (an event since deleted): bring it back
            r = self._call("PUT", self._url(cid, "events", body["id"]), json=body)
        r.raise_for_status()

    def update(self, cid: str, event_id: str, body: dict):
        r = self._call("PUT", self._url(cid, "events", event_id), json=body)
        r.raise_for_status()

    def delete(self, cid: str, event_id: str):
        r = self._call("DELETE", self._url(cid, "events", event_id))
        if r.status_code not in (200, 204, 404, 410):
            r.raise_for_status()


# ----------------------------------------------------------- the sync --

@dataclass
class Plan:
    """What a sync would do: events to create, update and delete, and how many are already right."""
    create: list = field(default_factory=list)    # [Event]
    update: list = field(default_factory=list)    # [Event]
    delete: list = field(default_factory=list)    # [(calendar_id, event id, summary, start)]
    unchanged: int = 0
    errors: list = field(default_factory=list)    # [str]: calendars that couldn't be read
    skipped: list = field(default_factory=list)   # [Event]: not added, the calendar has an event then already
    kept: int = 0                                 # add-only: app events left as they are though they differ

    @property
    def n_changes(self) -> int:
        return len(self.create) + len(self.update) + len(self.delete)

    def table(self, names: dict | None = None) -> pd.DataFrame:
        names = names or {}
        rows = []
        for what, evs in (("Add", self.create), ("Update", self.update)):
            for e in evs:
                rows.append({"change": what, "calendar": names.get(e.calendar_id, e.target),
                             "when": _when(e.start, e.all_day), "event": e.summary})
        for cid, _id, summary, when in self.delete:
            rows.append({"change": "Remove", "calendar": names.get(cid, cid), "when": when, "event": summary})
        return pd.DataFrame(rows, columns=["change", "calendar", "when", "event"])


def _start_of(ev: dict) -> str:
    """A calendar event's start as 'YYYY-MM-DD' (all-day) or 'YYYY-MM-DDTHH:MM' in the club's time zone."""
    st_ = ev.get("start", {})
    if st_.get("date"):
        return st_["date"]
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(str(st_.get("dateTime"))).astimezone(ZoneInfo(TZ)).strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return ""


def _when(v, all_day=False) -> str:
    return f"{v:%a %b %-d}" if all_day or not isinstance(v, datetime) else f"{v:%a %b %-d, %-I:%M %p}"


def plan(events: list[Event], client: CalendarClient, start: date, end: date,
         calendars: list[str] | None = None, leave: tuple[str, ...] = (),
         add_only: bool = False, skip_taken: bool = False, keep=None, no_delete: bool = False) -> Plan:
    """What a sync would change. Only reads the calendars.
    calendars: every calendar the sync covers (so a calendar whose events
    all went away gets them removed), defaulting to those with events.
    leave: kinds of the app's own events this sync leaves alone, e.g. ("program", "tournament")
    when those aren't being sent (they're never removed then).
    add_only: only add events that aren't there yet; nothing already on a calendar is changed or removed.
    skip_taken (with add_only): don't add an event where the calendar already has one, made by hand,
    starting at the same time (same day for all-day events), so nothing gets doubled up.
    no_delete: add and update the app's events, but never remove one (skip_taken works here too).
    keep(key) -> True: an app event (by its key) that's left alone even if it isn't wanted any more,
    e.g. other programs' events on a club calendar when sending a few programs."""
    p = Plan()
    if add_only or no_delete:
        p0 = plan(events, client, start, end, calendars, leave, keep=keep)
        p.errors = p0.errors
        if add_only:
            p.unchanged, p.kept = p0.unchanged + len(p0.update), len(p0.update) + len(p0.delete)
        else:
            p.unchanged, p.update, p.kept = p0.unchanged, p0.update, len(p0.delete)
        taken: dict[str, set] = {}
        for e in p0.create:
            if skip_taken and e.calendar_id not in taken:
                try:
                    taken[e.calendar_id] = {_start_of(ev) for ev in client.other_events(e.calendar_id, start, end)}
                except Exception as ex:  # noqa: BLE001
                    p.errors.append(f"{e.calendar_id}: {ex}")
                    taken[e.calendar_id] = set()
            if isinstance(e.start, datetime) and not e.all_day:
                when = e.start.strftime("%Y-%m-%dT%H:%M")
            else:
                when = (e.start.date() if isinstance(e.start, datetime) else e.start).isoformat()
            if skip_taken and when in taken.get(e.calendar_id, set()):
                p.skipped.append(e)
            else:
                p.create.append(e)
        return p
    by_cal = defaultdict(list)
    for e in events:
        by_cal[e.calendar_id].append(e)
    for cid in sorted(set(by_cal) | set(calendars or [])):
        try:
            have = {ev["id"]: ev for ev in client.app_events(cid, start, end)}
        except Exception as ex:  # noqa: BLE001
            p.errors.append(f"{cid}: {ex}")
            continue
        want = {e.event_id: e for e in by_cal[cid]}
        for eid, e in want.items():
            if eid not in have:
                p.create.append(e)
            elif have[eid].get("extendedProperties", {}).get("private", {}).get("cs_hash") != e.fingerprint:
                p.update.append(e)
            else:
                p.unchanged += 1
        for eid, ev in have.items():
            key = ev.get("extendedProperties", {}).get("private", {}).get("cs_key", "")
            kind = key.split("|")[1] if key.count("|") >= 1 else ""  # 'Team: 16 Black|practice|...'
            if eid not in want and not (leave and kind in leave) and not (keep and keep(key)):
                st_ = ev.get("start", {})
                p.delete.append((cid, eid, ev.get("summary", ""),
                                 st_.get("date") or str(st_.get("dateTime", ""))[:16].replace("T", " ")))
    return p


def apply(p: Plan, client: CalendarClient, progress=None) -> tuple[int, list[str]]:
    """Makes the planned changes. Returns (changes made, errors)."""
    done, errors = 0, []
    total = max(1, p.n_changes)
    steps = [("create", e) for e in p.create] + [("update", e) for e in p.update] + [("delete", d) for d in p.delete]
    for i, (what, item) in enumerate(steps):
        try:
            if what == "create":
                client.create(item.calendar_id, item.body())
            elif what == "update":
                client.update(item.calendar_id, item.event_id, item.body())
            else:
                client.delete(item[0], item[1])
            done += 1
        except Exception as ex:  # noqa: BLE001
            label = item.summary if what != "delete" else item[2]
            errors.append(f"{what} {label}: {ex}")
        if progress:
            progress((i + 1) / total)
    return done, errors
