"""Club-wide constants and scoring weights.

Everything the club might want to tune lives here so the solver code
stays readable.
"""

COURTS = [1, 2, 3, 4, 5, 6, 7]          # courts team practices can use
# The practice court: programs (locals, privates) can use it, team
# practices never do. Stored as court 8 so everything else stays numeric.
PRACTICE_COURT = 8
ALL_COURTS = COURTS + [PRACTICE_COURT]  # every court a program can book


def court_name(c) -> str:
    """'Court 3', or 'Practice court' for the practice court."""
    try:
        c = int(c)
    except (TypeError, ValueError):
        return str(c)
    return "Practice court" if c == PRACTICE_COURT else f"Court {c}"


def court_short(c) -> str:
    """Compact label: '3' or 'P'."""
    try:
        return "P" if int(c) == PRACTICE_COURT else str(int(c))
    except (TypeError, ValueError):
        return str(c)

# Court quality (Nov 8, 2026), best first: 1, 7, 3, 6, 5, 4, 2. COURT_RANK is that order; COURT_COST
# is what using each court costs when picking days and times (stage 1: Court 2 a last resort within a
# timeslot, though a team at 5:30 on Court 2 still beats using 7:20, "fill_530_first").
COURT_RANK = [1, 7, 3, 6, 5, 4, 2]
COURT_COST = {1: 0, 7: 0, 3: 1, 6: 1, 5: 1, 4: 1, 2: 6}
COURT_RANK_TEXT = "1 → 7 → 3 → 6 → 5 → 4 → 2"
# Picking courts within a timeslot (stage 2), in tiers (Nov 8, 2026): Courts 1 and 7 are locked by
# rank (the top team in the timeslot gets 1, the next 7) and Court 2 goes to the lowest team; Courts
# 3, 6, 5 and 4 are a middle tier where the rank order (3 -> 6 -> 5 -> 4) gives way to a coach
# staying on their court, unless the gap between the teams is big. x the team's pecking weight.
PECKING_COURT_COST = {1: 0, 7: 20, 3: 40, 6: 41, 5: 42, 4: 43, 2: 100}
COURT_TIERS = [[1], [7], [3, 6, 5, 4], [2]]
# Which courts sit next to each other in the gym (Nov 8, 2026): teams of the same side (boys / girls)
# and about the same age go on neighboring courts when the court ranks allow.
COURT_NEIGHBORS = {(1, 7), (1, 5), (7, 6), (6, 5), (5, 4), (4, 3), (3, 2)}


def pecking_key(age: int, rank: int | None, boys: bool = False) -> tuple:
    """Sort key for the club's pecking order, top team first: older age
    groups first, then rank within the age (1 = top), then boys above girls
    at the same rank (14-1 boys above 14-1 girls). A team with no rank sits
    between its age group's 1s and 2s."""
    return (-age, 1.5 if rank is None else rank, 0 if boys else 1)


# Short labels on the printed sheets (scheduler/labels.py): teams whose
# usual label would clash with another team's. Full name -> label.
SHORT_LABEL_OVERRIDES = {
    "14-Cara": "14-Ca",   # 14-Connor is 14-C
}


def team_is_boys(club, name: str = "") -> bool:
    """A boys-side team: by its club (Seaside / Boys), else its name ('14 Black', '16 Green')."""
    import re
    return is_boys_club(club) or bool(re.search(r"\b(black|green)\s*$", str(name).lower()))


def peck_move_of(text) -> tuple[str, str] | None:
    """'above 18-Danielle' -> ('above', '18-Danielle'); anything else -> None."""
    t = str(text or "").strip()
    head, _, rest = t.partition(" ")
    if head.lower() in ("above", "below") and rest.strip():
        return head.lower(), rest.strip()
    return None


def pecking_keys(entries) -> dict[str, tuple]:
    """Each team's sort key in the pecking order, top first. entries: (name, age, rank, boys, move)
    with move like 'above 18-Danielle' (a hand move across age groups, Nov 2026): the team sits
    right above (or below) that team, whatever its own age and rank. A move onto a team that is
    itself moved follows it; a loop, or a team that isn't there, is ignored."""
    import re
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())  # noqa: E731
    base = {n: pecking_key(a, r, b) for n, a, r, b, _ in entries}
    by_norm = {norm(n): n for n in base}
    moves = {}
    for n, *_, mv in entries:
        m = peck_move_of(mv)
        if m and norm(m[1]) in by_norm and by_norm[norm(m[1])] != n:
            moves[n] = (m[0], by_norm[norm(m[1])])
    out = {}

    def key(n, seen=()):
        if n in out:
            return out[n]
        if n not in moves or n in seen:
            return base[n] + (0.0,)
        side, target = moves[n]
        k = key(target, seen + (n,))
        # Just above / below the target, before anything else tied with it.
        out_k = k[:-1] + (k[-1] + (-0.5 if side == "above" else 0.5) / (len(seen) + 2),)
        return out_k

    for n in base:
        out[n] = key(n)
    return out


def pecking_weights(teams) -> dict[str, int]:
    """How much each team 'deserves' the better courts, from the pecking order: one point per place,
    the bottom team 1 and the top team the number of places (at a shared rank, e.g. 16-1, the boys
    team is just above the girls). Every place counts (Nov 9, 2026: rounding to a 2-20 scale gave
    teams next to each other in a ~40-team club the same number, so they counted as tied for
    Courts 1 and 7). The lowest team is the one that ends up on Court 2 when it's needed. Hand
    moves across age groups ('17-James above 18-Danielle') count."""
    key = pecking_keys([(t.name, t.age, t.level, team_is_boys(t.club, t.name), getattr(t, "peck_move", ""))
                        for t in teams])
    keys = sorted(set(key.values()))
    pos = {k: i for i, k in enumerate(keys)}  # 0 = top
    return {t.name: len(keys) - pos[key[t.name]] for t in teams}


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # index = date.weekday()
WEEKDAYS = DAYS[:5]
WEEKEND = DAYS[5:]
# The club's week runs Sunday through Saturday.
WEEK_ORDER = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def week_start(d):
    """Sunday that starts d's week."""
    from datetime import timedelta
    return d - timedelta(days=(d.weekday() + 1) % 7)


def day_in_week(ws, day: str):
    """Date of `day` ('Mon'...) in the week starting Sunday ws."""
    from datetime import timedelta
    return ws + timedelta(days=WEEK_ORDER.index(day))

# Weekday timeslots: short key -> display label (earliest first).
WEEKDAY_SLOTS = {
    "3:45": "3:45–5:30",
    "5:30": "5:30–7:20",
    "7:20": "7:20–9:10",
}
# Weekend 2-hour blocks (9 AM – 9 PM).
WEEKEND_SLOTS = {
    "9AM": "9–11 AM",
    "11AM": "11 AM–1 PM",
    "1PM": "1–3 PM",
    "3PM": "3–5 PM",
    "5PM": "5–7 PM",
    "7PM": "7–9 PM",
}
# ---- Programs at their own hours (Nov 20, 2026) -------------------------------------------------
# A program can run at any start and end, like 1:30-4:30, instead of one of the club's timeslots.
# Its time is a timeslot of its own, keyed by its label ("1:30–4:30 PM", "8:30–11 AM",
# "11:30 AM–1 PM"). It's added to SLOTS / SLOT_TIMES / SLOT_KEYS / PROGRAM_SLOTS the first time
# anything reads that label (a Locals row, a saved schedule), so everything that works by timeslot
# (blocking, the court view, printouts, Google Calendar) just works: it blocks every club timeslot
# its hours overlap (1:30-4:30 takes its courts and coaches from 3:45 practices on a weekday, and
# from the 1-3 and 3-5 blocks on an open day). Team practices never use one.

def _clock(m: int, ampm: bool = True) -> str:
    h, mi = divmod(int(m), 60)
    out = f"{(h - 1) % 12 + 1}" + (f":{mi:02d}" if mi else "")
    return out + (f" {'PM' if h >= 12 else 'AM'}" if ampm else "")


def custom_slot_key(start: int, end: int) -> str:
    """(810, 990) -> '1:30–4:30 PM': a program's own hours (minutes after midnight) as its timeslot key."""
    same = (start >= 720) == (end >= 720)
    return f"{_clock(start, ampm=not same)}–{_clock(end)}"


_CUSTOM_RE = None


def parse_custom_slot(key) -> tuple[int, int] | None:
    """'1:30–4:30 PM' (a custom_slot_key) -> (810, 990); None for anything else."""
    import re
    global _CUSTOM_RE
    if _CUSTOM_RE is None:
        _CUSTOM_RE = re.compile(r"^(\d{1,2})(?::(\d{2}))?(?: (AM|PM))?–(\d{1,2})(?::(\d{2}))? (AM|PM)$")
    m = _CUSTOM_RE.match(str(key))
    if not m:
        return None
    h0, m0, ap0, h1, m1, ap1 = m.groups()

    def mins(h, mi, ap):
        h = int(h) % 12 + (12 if ap == "PM" else 0)
        return h * 60 + int(mi or 0)
    end = mins(h1, m1, ap1)
    start = mins(h0, m0, ap0 or ap1)
    if end <= start or custom_slot_key(start, end) != key:
        return None
    return start, end


def is_custom_slot(slot) -> bool:
    """A program time at its own hours (not one of the club's timeslots)."""
    return slot not in _BUILT_IN and parse_custom_slot(slot) is not None


def register_custom_slot(start: int, end: int) -> str:
    """Make a program time at its own hours a timeslot (once) and return its key."""
    key = custom_slot_key(start, end)
    if dict.__contains__(SLOT_TIMES, key):
        return key
    t = ((start // 60, start % 60), (end // 60, end % 60))
    dict.__setitem__(SLOT_TIMES, key, t)
    dict.__setitem__(SLOTS, key, key)
    if not list.__contains__(SLOT_KEYS, key):
        list.append(SLOT_KEYS, key)
        SLOT_KEYS.sort(key=lambda k: SLOT_TIMES[k][0])
    return key


def _known(key) -> bool:
    """Registers a custom program time the first time it's looked up; True if it's a timeslot."""
    if isinstance(key, str) and not dict.__contains__(SLOT_TIMES, key):
        span = parse_custom_slot(key)
        if span:
            register_custom_slot(*span)
    return isinstance(key, str) and dict.__contains__(SLOT_TIMES, key)


class _SlotDict(dict):
    """SLOTS / SLOT_TIMES: also knows every program time at its own hours ('1:30–4:30 PM')."""

    def __missing__(self, key):
        if _known(key) and dict.__contains__(self, key):
            return dict.__getitem__(self, key)
        raise KeyError(key)

    def __contains__(self, key):
        return dict.__contains__(self, key) or (_known(key) and dict.__contains__(self, key))

    def get(self, key, default=None):
        return self[key] if key in self else default  # noqa: SIM401 (self.get would call itself)


class _SlotList(list):
    """SLOT_KEYS: every timeslot in time order, custom program times included."""

    def __contains__(self, key):
        return list.__contains__(self, key) or _known(key)

    def index(self, key, *args):
        _known(key)
        return list.index(self, key, *args)


# JumpStart (junior program) runs only in these early hour-long windows.
# They're for programs, not team practices, and they overlap the 3:45 slot:
# a court or coach in JumpStart can't also have a 3:45 practice.
PROGRAM_SLOTS = {
    "3:30": "3:30–4:30",
    "4:30": "4:30–5:30",
    "7:20s": "7:20–8:30",   # Jump Start Volley Up's Friday games (Nov 2026): takes its courts at 7:20
}
# Ways the program-only times can be written (the Locals 'time' column).
PROGRAM_SLOT_ALIASES = {"7:20s": "7:20s", "7:20-8:30": "7:20s", "7:20–8:30": "7:20s", "720-830": "7:20s"}
SLOT_OVERLAPS = {"3:30": {"3:45"}, "4:30": {"3:45"}}


def slots_overlap(a: str, b: str) -> bool:
    """Two timeslots share any time: a 3:30 JumpStart and the 3:45 practice;
    on a break day run in 2-hour blocks, a 5:30 program and the 5-7 PM block."""
    if a == b:
        return True
    if a not in SLOT_TIMES or b not in SLOT_TIMES:
        return b in SLOT_OVERLAPS.get(a, ()) or a in SLOT_OVERLAPS.get(b, ())
    (a0, a1), (b0, b1) = SLOT_TIMES[a], SLOT_TIMES[b]
    return a0 < b1 and b0 < a1


SLOTS = _SlotDict({"3:30": PROGRAM_SLOTS["3:30"], "3:45": WEEKDAY_SLOTS["3:45"], "4:30": PROGRAM_SLOTS["4:30"],
         "5:30": WEEKDAY_SLOTS["5:30"], "7:20": WEEKDAY_SLOTS["7:20"], "7:20s": PROGRAM_SLOTS["7:20s"],
         **WEEKEND_SLOTS})
SLOT_KEYS = _SlotList(SLOTS)  # display order within a day (put in time order below, once SLOT_TIMES exists)
WEEKDAY_KEYS = list(WEEKDAY_SLOTS)        # team practice slots
PROGRAM_KEYS = list(PROGRAM_SLOTS)
WEEKEND_KEYS = list(WEEKEND_SLOTS)
AM_BLOCKS = {"9AM", "11AM"}
# Daytime blocks a practice can be added at by hand on a regular weekday (a day off school, like
# Veterans Day, or 1-3 PM Thanksgiving week), while the day keeps its usual 3:45 / 5:30 / 7:20 times
# for everyone else (Nov 2026). They end by 3 PM, before the weekday times start. The scheduler
# never puts a practice in one on its own: only hand-placed / imported practices go there.
WEEKDAY_DAYTIME = ["9AM", "11AM", "1PM"]
PM_BLOCKS = {"1PM", "3PM", "5PM", "7PM"}

# 24h (start, end) for calendar files.
SLOT_TIMES = _SlotDict({
    "3:30": ((15, 30), (16, 30)),
    "4:30": ((16, 30), (17, 30)),
    "3:45": ((15, 45), (17, 30)),
    "5:30": ((17, 30), (19, 20)),
    "7:20": ((19, 20), (21, 10)),
    "7:20s": ((19, 20), (20, 30)),
    "9AM": ((9, 0), (11, 0)),
    "11AM": ((11, 0), (13, 0)),
    "1PM": ((13, 0), (15, 0)),
    "3PM": ((15, 0), (17, 0)),
    "5PM": ((17, 0), (19, 0)),
    "7PM": ((19, 0), (21, 0)),
})

# Time order, so a day mixing weekday times and 2-hour blocks (a morning camp on a weekday) lists
# them as they happen: 9AM, 11AM, 1PM, 3PM, 3:30, 3:45, 4:30, 5PM, 5:30, 7PM, 7:20.
SLOT_KEYS[:] = sorted(SLOT_KEYS, key=lambda k: SLOT_TIMES[k][0])
_BUILT_IN = frozenset(SLOT_TIMES)  # the club's own timeslots (not programs at their own hours)

PRACTICES_PER_WEEK = 2   # default; a team can ask for more (Teams `practices` column)
MAX_PRACTICES_PER_WEEK = 5

# Local tournaments hosted here run until 7 PM: they take their courts (and
# their coaches) only for timeslots that start before then, so 7:20 practices
# and the 7-9 PM weekend block still happen.
LOCAL_TOURNAMENT_END = (19, 0)


def blocked_by_local_tournament(slot: str, until: tuple = LOCAL_TOURNAMENT_END) -> bool:
    """Does a local tournament (courts taken until 7 PM, or until it ends early) block this timeslot?
    A timeslot that starts before it ends is blocked."""
    return SLOT_TIMES[slot][0] < tuple(until)


def near_back_to_back(a: str, b: str, slack: int = 15) -> bool:
    """One right after the other, either way round, within `slack` minutes (Volley Up ends 8:10,
    a program starts 8:20)."""
    (a0, a1), (b0, b1) = SLOT_TIMES[a], SLOT_TIMES[b]
    ma0, ma1, mb0, mb1 = a0[0] * 60 + a0[1], a1[0] * 60 + a1[1], b0[0] * 60 + b0[1], b1[0] * 60 + b1[1]
    return 0 <= mb0 - ma1 <= slack or 0 <= ma0 - mb1 <= slack


def back_to_back(a: str, b: str) -> bool:
    """Slot b starts right when slot a ends (5:30 -> 7:20, JumpStart 4:30 -> 5:30, 9AM -> 11AM)."""
    return SLOT_TIMES[a][1] == SLOT_TIMES[b][0]


# High school boys (15s-18s): their nets are higher, so a court that has HS
# boys at 5:30 ideally has HS boys at 7:20 too (no net change).
HS_BOYS_MIN_AGE = 15

# Net heights (Nov 2026): 12s (lowest), women's (girls 13+ and 13s-14s boys), men's (HS boys).
# Nov 8, 2026: raising a net from one time to the next (12s / women's -> men's) is fine, lowering one
# shouldn't happen; the same height is nice but the court ranks matter more.
NET_12S, NET_WOMEN, NET_MEN = 0, 1, 2
NET_NAMES = {NET_12S: "12s", NET_WOMEN: "women's", NET_MEN: "men's"}


def net_height(club, age, name: str = "") -> int:
    """Which net a team plays on: NET_12S, NET_WOMEN or NET_MEN."""
    try:
        age = int(age)
    except (TypeError, ValueError):
        return NET_WOMEN
    if age <= 12:
        return NET_12S
    if team_is_boys(club, name) and age >= HS_BOYS_MIN_AGE:
        return NET_MEN
    return NET_WOMEN


def is_boys_club(club) -> bool:
    """A boys-side club name ('Seaside', 'Boys')."""
    low = str(club or "").lower()
    return "boy" in low or "seaside" in low


def is_hs_boys(club, age) -> bool:
    """A high school boys team (15s and up on the boys side)."""
    try:
        return is_boys_club(club) and int(age) >= HS_BOYS_MIN_AGE
    except (TypeError, ValueError):
        return False


# Privates: 1-hour sessions, starting at any time.
PRIVATE_MINUTES = 60

# ---------------------------------------------------------------------------
# Hard age rules
# ---------------------------------------------------------------------------
YOUNG_MAX_AGE = 14            # "14s & under"

# Never one team practicing alone on a weekday either (Nov 2026; weekends always had it). A hard
# rule: a team with nobody to share a time with loses that practice (and is flagged) rather than
# practicing alone. Tests of other rules in tiny one- or two-team setups switch it off.
NEVER_ALONE_WEEKDAYS = True
YOUNG_ONLY_SLOTS = {"3:45"}   # only 14s & under can practice at 3:45
NOT_FOR_YOUNG = {"7:20", "7PM"}  # 14s & under can't practice this late
# ...except 14s, who can (Dec 8, 2026), though they go earlier whenever possible ("fourteens_late").
LATE_OK_AGE = 14


def slot_allowed_for_age(age: int, slot: str, late_ok: bool = False) -> bool:
    """late_ok: a 14s-and-under team that's an exception to the no-7:20 rule."""
    if slot in YOUNG_ONLY_SLOTS and age > YOUNG_MAX_AGE:
        return False
    if slot in NOT_FOR_YOUNG and age < LATE_OK_AGE and not late_ok:
        return False
    return True


def is_late_exception(age: int, slot: str) -> bool:
    """A young team practicing late (allowed only for late_ok teams, at a cost)."""
    return slot in NOT_FOR_YOUNG and age <= YOUNG_MAX_AGE


# ---------------------------------------------------------------------------
# Soft-constraint weights (bigger = the solver tries harder to avoid it)
# ---------------------------------------------------------------------------
WEIGHTS = {
    # The club's rule order, most important first (Oct 2026). Each step costs
    # roughly 2-4x the one below it, so one break of a higher rule outweighs
    # several of the next one down (e.g. two assistant no-dates still cost
    # less than one head coach's). Never one team alone at any time (Nov 2026: any day, not
    # just weekends), head coaches never double-booked,
    # age/timeslot rules, one team per court and 2 practices a week max are
    # hard rules, above all of these.
    #
    # 1. Every team gets its practices. Per missed practice, x team priority;
    #    losing a team's 2nd practice of a week costs 4x more, so shortfalls
    #    get spread.
    # 0. A team's fixed weekly practice ("Always", Dec 2026): every week it can, ahead of everything
    #    soft, so other teams (even one short a practice) move around it. Hard rules still win.
    "always_slot": 1000000,
    "missed_practice": 150000,
    # A team's 3rd (4th...) practice of a week, for teams that asked for more
    # than 2: given whenever there's room without breaking rules 2-6.
    "missed_extra": 3000,
    # (Required weekends are a note for coaches, not a rule.)
    "weekend_required": 0,
    # 2. No practice the day before a travel tournament (the day after is a
    #    hard rule, never broken); a late one the night before costs a bit more. The week leading into a
    #    tournament also weighs missed practices 1.5x.
    "tournament_rest": 60000,
    "tournament_late_eve": 2000,
    # A coach with a tournament the next day (any team they coach is at a travel tournament,
    # or they work a local one): no late practice (7:20 / 7 PM) for any of their teams the
    # night before (Nov 2026). Just below breaking a team's own no-date.
    "coach_late_eve": 25000,
    # 3-5. Breaking a no-date so a team still gets its 2 practices, worst
    #    first: the team's own, then the head coach's (worse when no
    #    assistant is free to run it), then an assistant's.
    "break_team_nodate": 30000,
    "break_head_and_asst": 20000,
    "break_head_nodate": 15000,
    "assistant_nodate": 5000,  # Dec 9, 2026: lowered (was 8000) so teams' weeks come first
    # An assistant away at a travel tournament with another team (Nov 2026): worse than a late
    # practice the night before their tournament ("coach_late_eve"), so the team moves to the
    # night before (Thu 7:20 ahead of a Friday tournament) rather than practice without them.
    # Still a last resort: above everything but missed practices, a team's own no-date, pairing
    # and resting next to the team's own tournament, and enough above "coach_late_eve" to cover the
    # small costs a late practice can carry with it (a back-to-back day, an empty 5:30).
    "assistant_at_tournament": 29000,
    # 6. A coach (head or assistant) who works a locals program then: possible
    #    if they get a sub for the program, and flagged so. Below every
    #    no-date break, so a sub is asked for before a no-date is broken.
    #    An assistant on two teams at once costs the same.
    "locals_sub": 12000,
    "assistant_conflict": 5000,  # Dec 9, 2026: lowered with assistant_nodate
    # Pairing: 3 teams sharing 2 courts, per extra team. The absolute last
    #    option: only when there's no court space left and the alternative is
    #    a team missing one of its 2 practices. Breaking no-dates, practicing
    #    next to a tournament, weekends and subs all come first (this costs
    #    more than all of them together), and it's never used for a 3rd practice.
    "pairing": 120000,
    # Pairing in a tough week where the club allows it (Dec 2026): a fair way to make schedules nicer.
    #    Just under a weekday back-to-back ("consecutive_days"), so it's used to avoid back-to-back days,
    #    Thu/Fri, Fri/Sat and weekend practices, but above every day and time preference put together
    #    (~1,800), so teams aren't paired just to land on a time they like.
    "pairing_allowed": 2000,
    # 7. Weekday before weekend: a weekend practice only when the weekdays
    #    can't take it (two weekday practices, even doubled up, win). More than
    #    every preference below put together (a weekday the team didn't ask
    #    for, at a time it didn't ask for, marked not preferred is ~1,800), so
    #    a weekend never wins over an open weekday just on preferences, even
    #    with a back-to-back day or "fill_530_first" on top (Nov 2026: raised
    #    with them; still below a locals sub).
    # Nov 2026: raised above Thursday/Friday and coach gaps (a team practices Thu/Fri before it
    # takes a weekend practice), so assistants now rank below weekends.
    # Dec 8, 2026: the club wants to use the weekends when it helps (fewer back-to-back days, coaches'
    # preferences, back-to-backs), so a weekend practice is now just a small cost. What stays firm:
    # one weekday practice first ("weekend_without_weekday"), a tournament week all on weekdays
    # ("lead_in_weekend"), and one weekend practice a week ("second_weekend").
    "weekend": 300,
    # 7a. Back-to-back days (Nov 2026): only when unavoidable or when a coach
    #    asked for exactly those two days ("Tue, Wed"). More than every day and
    #    time preference put together and than Friday 7:20 or a 7:20 with 5:30
    #    open, but a weekday back-to-back still beats a weekend.
    "consecutive_days": 2100,
    # 7a'. Thursday then Friday, and Friday then Saturday (Nov 2026), on top of
    #    "consecutive_days": avoided even if an
    #    assistant has to miss (a broken assistant no-date or an assistant on two teams).
    #    Other weekday back-to-backs (Mon/Tue, Tue/Wed, Wed/Thu) stay below assistants.
    "thu_fri": 8000,
    # A coach waiting through an empty timeslot between two sessions the same day (a 3:45
    # team or program, nothing at 5:30, a 7:20 team or program), Nov 2026: avoided even if
    # an assistant has to miss.
    "coach_gap": 10000,
    "assistant_gap": 1500,  # Dec 9, 2026: the same wait for an assistant only
    # 7b. Fill every 5:30 court before using 7:20 (Nov 2026). Per 7:20
    #    practice that could have been in an empty 5:30 court that day.
    #    More than every time preference put together (wishlist time + "rather
    #    not" + age fit, ~600), so a team that asked for 7:20 still moves up to
    #    an empty 5:30 that day (Nov 2026: even off its usual 7:20). Low enough
    #    that it never pushes a team onto a weekend, into a sub, onto a no-date
    #    or onto back-to-back days.
    "fill_530_first": 1500,
    # 7c. Avoid Friday at 7:20 as much as possible (Nov 2026). More than every
    #    preference put together, but a Friday 7:20 still beats a weekend.
    "friday_late": 2000,
    # Dec 8, 2026 rules:
    # - MLK Day and the Sunday before it: avoided by everything short of a missed practice; other
    #   holidays (and the Sunday before a Monday one) whenever possible: above back-to-back days, below an
    #   assistant missing, a weekend practice or a locals sub. The only practice that belongs there is a coach doubling up with a locals
    #   program they already run that day ("holiday_double").
    "holiday_mlk": 40000,
    "holiday": 5000,
    "holiday_double": 2500,
    # - A weekend practice needs at least one weekday practice that week first. Below a broken no-date
    #   or a locals sub, so a team that truly can't do weekdays still gets its weekend practice.
    "weekend_without_weekday": 9000,
    # - A week leading into a tournament weekend: both practices on weekdays, not the weekend, and those
    #   teams get the weekday times first (Dec 8, 2026: above an assistant missing or a locals sub, so
    #   other teams move to the weekend for them).
    "lead_in_weekend": 16000,
    # - A tough week's practice made up in the week before or after (the 3rd that week): Dec 9, 2026, below
    #   a tournament's rest day and a head coach's no-date (was as important as any missed practice).
    "missed_makeup": 14000,
    # - A 3rd practice in a week goes on the weekend when it can (Dec 9, 2026): 3 weekday practices cost.
    "third_on_weekday": 2500,
    # - A team practice on a day the club hosts a local tournament (Dec 9, 2026), even in the hours it leaves
    #   free: avoided above back-to-back days, below a weekday practice before a weekend.
    "local_tourney_day": 6000,
    # - 14s can practice at 7:20, but go earlier whenever possible (above a Friday 7:20 or a
    #   back-to-back day, below a weekend practice).
    "fourteens_late": 2500,
    # - Monday + Friday is a bad week; two of them in a row (or a usual week of Mon/Fri) is worse.
    # Dec 9, 2026: a week at both ends (Mon+Fri, Sun+Fri, Mon+Sat, Sun+Sat) now outranks an assistant's
    # no-date, conflict or wait (was 1500, then 4000)
    "mon_fri": 6000,
    "mon_fri_repeat": 9000,  # stays below a Fri -> Sat back-to-back
    "three_in_a_row": 9000,  # Dec 9, 2026: 3 days in a row for a team
    # - A coach on Sunday and Monday (or Friday and Saturday) with two teams or a team and a program:
    #   rather both on the Sunday (Friday), back to back.
    "coach_split_weekend": 1200,
    # - Weekend practices start at 9 AM: each 2-hour block later costs a little.
    "weekend_later_block": 30,
    # - 3:45 shared evenly among the 12s, 13s and 14s: per pair of a team's 3:45s in the dates.
    "share_345": 25,
    # - Tuesday + Thursday is the best usual week (a small reward; the courts make teams share it).
    "tue_thu": 40,
    # 7d. A coach with a girls team and a boys team (Nov 8, 2026): on a day both practice, the
    #    girls team goes first, where possible (never counted when their ages make it impossible).
    #    Per day the boys team is earlier. Beats one team's time wish or "rather not", but not
    #    both teams' wishes when the coach asked for boys first.
    "girls_first": 400,
    # 8. Preferred days: the wishlist's days and days marked not preferred.
    "wish_day_miss": 600,
    "not_preferred_day": 550,
    # 9. Preferred times: the wishlist's times (a 2nd-choice match costs a
    #    little), times marked not preferred (3:45 a bit more: often a coach
    #    who can't get off work), weekend AM/PM preference. A time someone
    #    marked "rather not" costs more than a time they just didn't pick
    #    (Oct 30, 2026): a stated objection beats silence, even another team's.
    "wish_time_miss": 250,
    "not_preferred": 350,
    # A young team moved to a 3:45 it didn't ask for (its wishlist names other
    # times), on top of the wrong-time cost: worse than an older team moved to
    # a 7:20 it didn't ask for.
    "unasked_345": 60,
    "not_preferred_345": 40,
    "weekend_pref": 220,
    "wish_second": 60,
    # 10. Saturday then Sunday (on top of "consecutive_days"; always flagged).
    #     Nov 2026: raised with back-to-back days, so Sat->Sun stays the worst
    #     back-to-back (more than a day the team didn't pick).
    "sat_sun": 7000,   # Dec 8, 2026: raised again now weekends are cheap: Sat->Sun stays worse than an assistant missing
    # 11. A second weekend practice for a team in the same week.
    "second_weekend": 9000,  # Dec 8, 2026: raised with weekends being used more: one a week
    # (12. Back-to-back days moved up to 7a, Nov 2026.)
    # (Coach gaps moved up next to "thu_fri", Nov 2026.)
    # reward: a coach's two teams in back-to-back slots the same day
    # (e.g. girls at 5:30 then boys at 7:20). Nov 2026: the club wants more of these.
    "double_up": 700,   # Dec 8, 2026: raised (was 200): coaches want their sessions back to back
    # ...and a coach's team practice right before or after a program they run that day (Dec 8, 2026:
    # e.g. Drea's team at 5:30 before her HS Invite at 7:20).
    "double_up_program": 700,
    # 13. Everything else, roughly in this order:
    # age/timeslot fit (multiplier on the slot_cost table below: up to 14)
    "slot_fit": 2,
    # rotating 3:45: a team's second 3:45 in a week (not for teams that
    # asked for 3:45)
    "second_345": 12,
    # a late_ok young team (e.g. 14 Black) at 7:20 / 7 PM
    "late_exception": 11,
    # keeping the same days and times every week: a practice off the
    # team's usual week (and a usual slot it skips costs twice this)
    "off_pattern": 5,
    # the usual week using two different timeslots
    "split_timeslot": 6,
    # stability: reward for keeping a practice where the last published (or
    # last built) schedule had it, and its court
    "keep_previous": 40,
    # A rebuild for hand edits (not Build): each practice left where it was is worth this much, so the
    # edit's knock-ons stay small (Dec 9, 2026; still below a back-to-back day, so real fixes happen)
    "keep_hand_edit": 400,  # Dec 8, 2026: raised (was 15): cheaper weekends left more ties to wander between
    # A new practice on the same day as a hand-placed extra (two in one day).
    "same_day_as_extra": 600,
    # Net heights (12s, women's, men's) on a court from one time to the next (Nov 8, 2026): raising a
    # net (12s or women's -> men's) is fine, lowering one shouldn't happen. Stage 1 (days/times): per
    # net that would have to come down whatever the courts ("net_lower"), and per net change of
    # either kind no court arrangement can avoid ("net_change", a small nudge).
    "net_change": 30,
    "net_lower": 400,
    # Stage 2 (courts), once the days and times are set, in this order (Nov 8, 2026):
    # 1. never lower a net (a court with men's at 5:30 and women's at 7:20),
    # 2. Courts 1 and 7 by rank, Court 2 to the lowest team (PECKING_COURT_COST's big steps:
    #    one team one place in the pecking order costs 20 x 30 = 600 there),
    # 3. a coach with back-to-back sessions stays on the same court: beats the rank order inside
    #    the middle tier (3, 6, 5, 4: one step for teams next to each other in the pecking order
    #    costs 30), loses to it when the gap is big (about 200 worth: three places in the order
    #    three courts apart, or seven places one court apart),
    # 4. the same side (boys / girls) and similar ages on neighboring courts (COURT_NEIGHBORS),
    # 5. the same net height from one time to the next (raising is allowed but not wanted).
    "net_lower_court": 2000000,
    "pecking_court": 30,
    "coach_stay": 200,
    "net_raise_court": 20,
    "near_side": 90,   # per pair of neighboring courts with a boys team next to a girls team
    "near_age": 24,    # per year of age between teams on neighboring courts (up to 4)
    "keep_court": 4,
    # each weekend 2-hour block opened: the club would rather put 4 teams in
    # 9-11 than 2 at 9-11 and 2 at 11-1 when there's room (on a busy weekend
    # there isn't, and a team is never left alone in a block)
    "weekend_block": 18,
    # Boys and girls teams otherwise tied (same age): the boys team gets the
    # later timeslot. A tie-breaker, below a year of age.
    "boys_later": 1,
    # courts: home court (stage 2), any court change
    "home_court": 5,
    "court_change": 2,
    # moving off the usual slot into a 1st-choice wishlist slot: small, so a
    # coach gets an open slot they asked for that week, but not zero, so
    # practices don't bounce around without a gain
    "move_to_wish": 3,
}


def slot_cost(age: int, slot: str) -> int:
    """How undesirable an allowed weekday timeslot is for an age (0 = ideal).
    14s & under: 5:30 ideal, 3:45 as needed. 15+: younger lean 5:30, older 7:20."""
    if slot == "3:45":
        # Still a last resort for everyone; shared evenly among the 12s, 13s and 14s (Dec 8, 2026,
        # was younger first: 12s 5, 13s 6, 14s 7; see "share_345").
        return 6
    if slot == "5:30":
        return 0 if age <= 15 else 1
    if slot == "7:20":
        return max(0, 17 - age)  # 15s: 2, 16s: 1, 17+: 0
    return 0


def default_priority(age: int) -> int:
    """Who wins when not everything fits: older teams first (1 = low, 3 = high)."""
    if age >= 16:
        return 3
    if age >= 14:
        return 2
    return 1
