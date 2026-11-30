"""Club closure days.

The club practices on minor holidays (Labor Day, Memorial Day, MLK Day...)
but closes for big family holidays. This builds that default list; the
club can add or remove dates in the app or the spreadsheet.
"""

from datetime import date, timedelta


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th occurrence (1-based) of a weekday (Mon=0) in a month."""
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + timedelta(days=offset + 7 * (n - 1))


def major_holidays(year: int) -> dict[date, str]:
    """The family holidays the club is closed for in `year`, by date."""
    thanksgiving = _nth_weekday(year, 11, 3, 4)  # 4th Thursday of November
    return {
        date(year, 1, 1): "New Year's Day",
        date(year, 7, 4): "Independence Day",
        thanksgiving: "Thanksgiving",
        thanksgiving + timedelta(days=1): "Day after Thanksgiving",
        date(year, 12, 24): "Christmas Eve",
        date(year, 12, 25): "Christmas Day",
        date(year, 12, 31): "New Year's Eve",
    }


def default_closures(start: date, end: date) -> list[tuple[date, str]]:
    """Closures between start and end (inclusive), weekends included."""
    out = []
    for year in range(start.year, end.year + 1):
        for d, name in major_holidays(year).items():
            if start <= d <= end:
                out.append((d, name))
    return sorted(out)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _easter(year: int) -> date:
    """Western Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def all_holidays(year: int) -> dict[date, str]:
    """Every holiday worth writing on the calendar (Nov 30, 2026): the big family ones the programs
    skip, plus the ones the club practices on (MLK Day, Presidents' Day, Memorial Day...). Display only:
    which days are open or closed doesn't change."""
    out = {
        _nth_weekday(year, 1, 0, 3): "MLK Day",
        _nth_weekday(year, 2, 0, 3): "Presidents' Day",
        _easter(year): "Easter",
        _last_weekday(year, 5, 0): "Memorial Day",
        date(year, 6, 19): "Juneteenth",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 10, 0, 2): "Indigenous Peoples' Day",
        date(year, 11, 11): "Veterans Day",
    }
    out.update(major_holidays(year))
    return out


# Notes written on days (the DayNotes table, Nov 30, 2026), set each page run like the programs'
# shorthand: {day: [notes]}.
DAY_NOTES: dict[date, list[str]] = {}


def set_day_notes(notes: dict) -> None:
    DAY_NOTES.clear()
    DAY_NOTES.update(notes or {})


def holiday_name(d: date) -> str:
    """What's written on day d: its holiday and any day notes ('Veterans Day · PUSD no school'), or ''."""
    return " · ".join([x for x in [all_holidays(d.year).get(d, "")] + DAY_NOTES.get(d, []) if x])
