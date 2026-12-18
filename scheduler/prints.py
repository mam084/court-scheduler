"""Printable pages: the month calendar, the coverage-flag list and every team's dates.

Each is one standalone HTML page (open it, press Print or save as PDF). Pages
are shrunk to fit their sheet of paper, so a busy month or a long team list
never spills onto an extra page.
"""

from __future__ import annotations

import calendar
import html
import re
from datetime import date, timedelta

import pandas as pd

from . import clock
from .closures import holiday_name
from .config import SLOT_KEYS, WEEK_ORDER, court_short, team_is_boys, week_start
from .labels import label_map, label_of, short_label, with_labels
from .views import PRINT_BUTTON, _text, courts_label

GIRLS, BOYS, LOCAL = "#2563EB", "#2E7D32", "#E0B45A"  # programs on neither side: butterscotch
SECTION_NAMES = {"Girls": "SDVBC", "Boys": "Seaside"}

BASE_CSS = """
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; margin: 24px;
       color: #1f2a44; background: #fff; }
.pp-tip { background: #eef1f6; border-radius: 6px; padding: 8px 12px; font-size: 13px; margin: 0 0 14px;
          max-width: 760px; }
.pp-page { overflow: hidden; margin: 0 0 28px; }
.pp-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px;
           border-bottom: 2px solid #1f2a44; padding-bottom: 4px; margin-bottom: 8px; }
.pp-head h1 { font-size: 22px; margin: 0; letter-spacing: .2px; }
.pp-head .pp-sub { font-size: 12px; color: #5b6475; }
@media print {
  body { margin: 0; } .pp-tip { display: none; }
  .pp-page { margin: 0; break-after: page; break-inside: avoid; }
  .pp-page:last-child { break-after: auto; }
}
"""


def _fit_script(page_w_in: float, page_h_in: float) -> str:
    """Shrinks each .pp-page to its sheet (the smaller of US Letter and A4 inside the margins)."""
    return f"""<script>
function fitPages() {{
  var W = {page_w_in} * 96, H = {page_h_in} * 96;
  document.querySelectorAll('.pp-page').forEach(function (s) {{
    s.style.zoom = 1; s.style.width = W + 'px';
    var z = 1;
    for (var k = 0; k < 4; k++) {{  // shrinking makes room across, so re-measure a few times
      s.style.width = (W / z) + 'px';
      z = Math.min(1, H / s.scrollHeight);
    }}
    s.style.width = (W / z) + 'px';
    s.style.zoom = z.toFixed(3);
  }});
}}
window.addEventListener('load', fitPages);
window.addEventListener('beforeprint', fitPages);
if (window.matchMedia) {{
  var mq = window.matchMedia('print');
  (mq.addEventListener ? mq.addEventListener.bind(mq, 'change') : mq.addListener.bind(mq))(function (e) {{
    if (e.matches) fitPages();
  }});
}}
</script>"""


def _page(title: str, body: str, landscape: bool, tip: str) -> str:
    size = "landscape" if landscape else "portrait"
    # Usable area of the smaller of Letter / A4 inside 0.35in margins, less a little to spare.
    w, h = (10.1, 7.25) if landscape else (7.5, 10.4)
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{BASE_CSS}
@page {{ size: {size}; margin: 0.35in; }}
</style></head><body>
{PRINT_BUTTON}
<div class="pp-tip">To print or save as PDF: press <b>Print</b> (or Ctrl/Cmd + P). {tip}</div>
{body}
{_fit_script(w, h)}
</body></html>"""


def _side(r) -> str:
    """'Girls', 'Boys' or '' for a booking."""
    if r.get("kind") == "Local":
        return r.get("side") or ""
    return "Boys" if team_is_boys(r.get("club"), r.get("name")) else "Girls"


def _span_text(days: list[date]) -> str:
    """[5, 6] -> '5, 6'; [11, 12, 13] -> '11–13'."""
    if len(days) >= 3:
        return f"{days[0].day}–{days[-1].day}"
    return ", ".join(str(d.day) for d in days)


# ------------------------------------------------------------ the calendar --

CAL_CSS = """
.pc { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 11px; }
.pc th { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .6px; color: #5b6475;
         padding: 3px 0 4px; border-bottom: 1.5px solid #1f2a44; }
.pc td { border: 1px solid #cfd4dd; vertical-align: top; padding: 3px 4px 4px; }
.pc td.pc-wk { background: #f6f7fa; }
.pc td.pc-out { background: #fff; color: #c3c8d1; }
.pc td.pc-closed { background: repeating-linear-gradient(135deg, #f4f5f8 0 6px, #eceef3 6px 12px); }
.pc .pc-date { font-weight: 800; font-size: 13px; margin-bottom: 2px; }
.pc .pc-closed-why { font-style: italic; color: #5b6475; font-size: 11px; margin-top: 6px; }
.pc col.pc-we { width: 9%; }
.pc .pc-body { columns: 2; column-gap: 6px; }
.pc td.pc-wk .pc-body { columns: 1; }
.pc .pc-grp { break-inside: avoid; margin-bottom: 3px; }
.pc .pc-t { font-weight: 800; font-size: 9.5px; color: #1f2a44; background: #eef1f6; border-radius: 2px;
            padding: 0 3px; margin-bottom: 1px; }
.pc .pc-ln { display: flex; gap: 4px; line-height: 1.32; white-space: nowrap; overflow: hidden; }
.pc .pc-ct { flex: 0 0 auto; min-width: 14px; font-weight: 700; color: #5b6475; text-align: right;
             font-variant-numeric: tabular-nums; }
.pc .pc-nm { overflow: hidden; text-overflow: ellipsis; padding-left: 4px; border-left: 3px solid; }
.pc .pc-loc .pc-nm { color: #5b6475; font-style: italic; }
.pc .pc-hol { font-size: 10px; font-weight: 700; font-style: italic; color: #8A4B00; margin: 0 0 2px; }
.pc .pc-tn { font-size: 10px; font-weight: 700; border-radius: 3px; padding: 1px 4px; margin: 1px 0 3px;
             white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pc .pc-travel { color: #B21E1E; border: 1.5px solid #B21E1E; background: #fff; }
.pc .pc-local { color: #3b4250; background: #e9ecf1; }
.pc-key { display: flex; gap: 16px; font-size: 11px; color: #5b6475; margin-top: 6px; flex-wrap: wrap; }
.pc-key span::before { content: ""; display: inline-block; width: 3px; height: 11px; margin-right: 5px;
                       vertical-align: -1px; background: var(--c); }
"""


def _time(slot: str) -> str:
    """'5:30', or '9 AM' style for the 2-hour weekend blocks (whatever the slot's start is called)."""
    from .config import WEEKEND_SLOTS
    if slot in WEEKEND_SLOTS:  # '9–11', like the board
        return WEEKEND_SLOTS[slot].replace(" AM", "").replace(" PM", "")
    return str(slot)


def _cal_line(r) -> str:
    color = {"Girls": GIRLS, "Boys": BOYS}.get(_side(r), LOCAL) if r["kind"] != "Local" else \
        {"Girls": GIRLS, "Boys": BOYS}.get(r.get("side") or "", LOCAL)
    if r["kind"] == "Local":
        ct = _text(r.get("courts_text")) or court_short(r["court"])
        cls = " pc-loc"
    else:
        ct = court_short(r["court"])
        cls = ""
    return (f'<div class="pc-ln{cls}"><span class="pc-ct">{html.escape(ct)}</span>'
            f'<span class="pc-nm" style="border-color:{color}">{html.escape(label_of(r))}</span></div>')


def _by_date(assignments: pd.DataFrame, include_locals: bool, highlight) -> dict:
    """{date: bookings in time order (practices by court, then programs)}; one row per program
    and time, with its courts in `courts_text`."""
    from .views import _hit
    assignments = with_labels(assignments)  # short team labels (S14-B, 16-E) on the printed sheets
    df = assignments if include_locals else assignments[assignments["kind"] == "Practice"]
    if len(df) and include_locals and (df["kind"] == "Local").any():
        loc = df["kind"] == "Local"
        cts = df[loc].groupby(["date", "slot", "name"])["court"].agg(courts_label).rename("courts_text")
        df = df.merge(cts, left_on=["date", "slot", "name"], right_index=True, how="left")
        df = df.drop_duplicates(subset=["date", "slot", "name"])
    if highlight and len(df):
        df = df[[_hit(r, highlight) for r in df.to_dict("records")]]
    by_date: dict = {}
    if len(df):
        df = df.assign(o=df["slot"].map(SLOT_KEYS.index), loc=df["kind"] == "Local") \
            .sort_values(["date", "o", "loc", "court"], kind="stable")
        for r in df.to_dict("records"):
            by_date.setdefault(r["date"], []).append(r)
    return by_date


def calendar_print_html(assignments: pd.DataFrame, start: date, end: date, closures: dict | None = None,
                        highlight: set[str] | None = None, include_locals: bool = False,
                        weekend_dates: list[date] | None = None, tournaments: list | None = None,
                        title: str = "Practice calendar", local_coaches: bool = False) -> str:
    """The month calendar, one month to a landscape page. Each day lists its practices by start
    time, one per line with the court first; girls marked blue, boys green, programs grey."""
    closures, tournaments = closures or {}, tournaments or []
    weekend_dates = set(weekend_dates or [])
    by_date = _by_date(assignments, include_locals, highlight)

    who = f" · {', '.join(sorted(highlight))}" if highlight else ""
    pages = []
    m = date(start.year, start.month, 1)
    while m <= end:
        last = date(m.year, m.month, calendar.monthrange(m.year, m.month)[1])
        a, b = max(m, start), min(last, end)
        rows = []
        ws = week_start(a)
        while ws <= b:
            cells = []
            for i in range(7):
                d = ws + timedelta(days=i)
                if d < a or d > b:
                    cells.append(f'<td class="pc-out"><div class="pc-date">{d.day}</div></td>')
                    continue
                num = f'<div class="pc-date">{d:%b %-d}</div>' if d.day == 1 or d == a else \
                    f'<div class="pc-date">{d.day}</div>'
                if d in closures:
                    cells.append(f'<td class="pc-closed">{num}<div class="pc-closed-why">'
                                 f'{html.escape(closures[d])}</div></td>')
                    continue
                hol = holiday_name(d)
                tn_html = (f'<div class="pc-hol">{html.escape(hol)}</div>' if hol else "") + "".join(
                    f'<div class="pc-tn pc-{tn.kind}" title="{html.escape(tn.name)}">'
                    f'{html.escape(tn.label())}</div>'
                    for tn in tournaments if tn.covers(d)
                    and (not highlight or tn.kind == "local" or set(tn.teams) & set(highlight)))
                groups: dict = {}
                for r in by_date.get(d, []):
                    groups.setdefault(r["slot"], []).append(_cal_line(r))
                body = "".join(f'<div class="pc-grp"><div class="pc-t">{html.escape(_time(sl))}</div>'
                               f'{"".join(ls)}</div>' for sl, ls in groups.items())
                wk = d.weekday() >= 5 or d in weekend_dates
                cells.append(f'<td{" class=pc-wk" if wk else ""}>{num}{tn_html}'
                             f'{f"<div class=pc-body>{body}</div>" if body else ""}</td>')
            rows.append("<tr>" + "".join(cells) + "</tr>")
            ws += timedelta(days=7)
        head = "".join(f"<th>{wd}</th>" for wd in WEEK_ORDER)
        cols = '<colgroup><col class="pc-we">' + "<col>" * 5 + '<col class="pc-we"></colgroup>'
        pages.append(f'<section class="pp-page"><div class="pp-head"><h1>{m:%B %Y}</h1>'
                     f'<span class="pp-sub">{html.escape(title)}{html.escape(who)}</span></div>'
                     f'<table class="pc">{cols}<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
                     f'<div class="pc-key"><span style="--c:{GIRLS}">Girls (SDVBC)</span>'
                     f'<span style="--c:{BOYS}">Boys (Seaside)</span>'
                     + (f'<span style="--c:{LOCAL}"><i>Programs</i></span>' if include_locals else "")
                     + '<b style="color:#B21E1E">▢ Travel tournament</b>'
                     '<span style="--c:transparent">Number before a team = court</span>'
                     '</div></section>')
        m = last + timedelta(days=1)
    return _page(title, f"<style>{CAL_CSS}</style>" + "".join(pages), landscape=True,
                 tip="Each month prints on its own landscape page.")


# ------------------------------------------------- the pretty calendar --

PRETTY_CSS = """
.pw-head { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 10px; }
.pw-head h1 { font-size: 26px; margin: 0; letter-spacing: -.3px; }
.pw-head h1 small { font-size: 15px; font-weight: 600; color: #5b6475; margin-left: 10px; letter-spacing: 0; }
.pw-head .pp-sub { font-size: 12px; color: #5b6475; text-align: right; }
.pw { display: grid; gap: 6px; }
.pw-day { background: #fff; border: 1px solid #dfe3ea; border-radius: 10px; overflow: hidden;
          display: flex; flex-direction: column; min-height: 100%; }
.pw-day.pw-wk { background: #f7f8fb; }
.pw-day.pw-out { background: #fafbfc; border-style: dashed; }
.pw-dh { display: flex; align-items: baseline; gap: 6px; padding: 6px 8px 5px; border-bottom: 1px solid #eef0f4; }
.pw-dh b { font-size: 20px; line-height: 1; } .pw-dh span { font-size: 11px; font-weight: 700; color: #5b6475;
           text-transform: uppercase; letter-spacing: .6px; }
.pw-dh i { margin-left: auto; font-size: 10px; font-style: normal; color: #8a93a3; }
.pw-in { padding: 5px 6px 7px; display: flex; flex-direction: column; gap: 3px; }
.pw-hol { font-size: 10.5px; font-weight: 700; font-style: italic; color: #8A4B00; margin: 2px 1px; }
.pw-t { font-size: 10px; font-weight: 800; color: #5b6475; letter-spacing: .4px; margin: 4px 1px 0;
        display: flex; align-items: center; gap: 6px; }
.pw-t::after { content: ""; flex: 1; height: 1px; background: #e3e6ec; }
.pw-t:first-child { margin-top: 0; }
.pw-c { border-radius: 6px; padding: 3px 6px 3px 5px; border-left: 4px solid; display: flex; gap: 6px;
        align-items: flex-start; }
.pw-ct { flex: 0 0 auto; background: rgba(255,255,255,.75); border-radius: 4px; font-size: 10px; font-weight: 800;
         padding: 1px 4px; margin-top: 1px; min-width: 18px; text-align: center; }
.pw-nm { min-width: 0; } .pw-nm b { display: block; font-size: 12.5px; line-height: 1.2; }
.pw-nm span { display: block; font-size: 10px; opacity: .8; line-height: 1.2; }
.pw-c.pw-x { outline: 1.5px dashed currentColor; outline-offset: -1.5px; }
.pw-tn { border-radius: 6px; padding: 4px 7px; font-size: 11px; font-weight: 700; line-height: 1.25; }
.pw-tn span { display: block; font-weight: 500; font-size: 10px; }
.pw-tn.pw-travel { border: 2px solid #B21E1E; color: #B21E1E; background: #fff; }
.pw-closed { padding: 14px 8px; color: #5b6475; font-style: italic; font-size: 12px; text-align: center; }
.pw-key { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; margin-top: 10px; font-size: 11px;
          color: #5b6475; }
.pw-key .pw-k { border-radius: 5px; padding: 2px 8px; border-left: 4px solid; font-weight: 600; }
"""


def _pretty_chip(r) -> str:
    from .views import OTHER_STRIPE, SIDE_STRIPES, _colors
    bg, fg = _colors(r)
    side = (r.get("side") or "") if r["kind"] == "Local" else _side(r)
    stripe = SIDE_STRIPES.get(side, OTHER_STRIPE)
    if r["kind"] == "Local":
        ct = _text(r.get("courts_text")) or court_short(r["court"])
        sub = ""
    else:
        ct = court_short(r["court"])
        names = [c.strip() for c in str(r.get("coach") or "").split(";") if c.strip()]
        sub = " · ".join(names)
    tags = []
    if _text(r.get("paired")):
        tags.append("paired · 3 on 2")
    sub = " · ".join([x for x in [sub] + tags if x])
    moved = r["kind"] != "Local" and r.get("on_pattern") is False
    return (f'<div class="pw-c{" pw-x" if moved else ""}" style="background:{bg};color:{fg};border-color:{stripe}">'
            f'<span class="pw-ct">{html.escape(ct)}</span><span class="pw-nm"><b>{html.escape(label_of(r))}</b>'
            + (f"<span>{html.escape(sub)}</span>" if sub else "") + "</span></div>")


def _pretty_tourn(tn) -> str:
    from .views import LOCAL_COLORS, OTHER_STRIPE, SIDE_COLORS, SIDE_STRIPES
    if tn.kind == "travel":
        teams = f"<span>{html.escape(', '.join(short_label(t) for t in tn.teams))}</span>" if tn.teams else ""
        return f'<div class="pw-tn pw-travel">✈ {html.escape(tn.label())}{teams}</div>'
    side = getattr(tn, "side", "") or ""
    bg, fg = SIDE_COLORS.get(side, LOCAL_COLORS)
    stripe = SIDE_STRIPES.get(side, OTHER_STRIPE)
    return (f'<div class="pw-tn" style="background:{bg};color:{fg};border-left:4px solid {stripe}">'
            f'{html.escape(tn.label())}<span>Local tournament · Ct {courts_label(tn.courts)} '
            f'until {tn.until_label}</span></div>')


def calendar_pretty_html(assignments: pd.DataFrame, start: date, end: date, closures: dict | None = None,
                         highlight: set[str] | None = None, include_locals: bool = False,
                         weekend_dates: list[date] | None = None, tournaments: list | None = None,
                         title: str = "Practice calendar") -> str:
    """The calendar in full color, one week to a landscape page: every practice as a chip in its age
    color (girls' stripe blue, boys' green), with its court and coaches written out, under its start
    time; tournaments named with their teams."""
    from .views import AGE_COLORS, CLUB_STRIPES, LOCAL_COLORS, OTHER_STRIPE, SIDE_COLORS
    closures, tournaments = closures or {}, tournaments or []
    weekend_dates = set(weekend_dates or [])
    by_date = _by_date(assignments, include_locals, highlight)
    who = f" · {', '.join(sorted(highlight))}" if highlight else ""
    ages = sorted({int(a) for a in assignments.loc[assignments["kind"] == "Practice", "age"].dropna()}) \
        if len(assignments) else []
    key = "".join(f'<span class="pw-k" style="background:{AGE_COLORS[a][0]};color:{AGE_COLORS[a][1]};'
                  f'border-color:transparent">{a}s</span>' for a in ages if a in AGE_COLORS)
    key += (f'<span class="pw-k" style="background:#fff;border-color:{CLUB_STRIPES[0]}">SDVBC</span>'
            f'<span class="pw-k" style="background:#fff;border-color:{CLUB_STRIPES[1]}">Seaside</span>')
    if include_locals:
        for lab, (bg, fg) in SIDE_COLORS.items():
            st_ = CLUB_STRIPES[0] if lab == "Girls" else CLUB_STRIPES[1]
            key += f'<span class="pw-k" style="background:{bg};color:{fg};border-color:{st_}">{lab} programs</span>'
        key += (f'<span class="pw-k" style="background:{LOCAL_COLORS[0]};color:{LOCAL_COLORS[1]};'
                f'border-color:{OTHER_STRIPE}">Other</span>')
    key += '<span>Number = court · dashed = moved or makeup</span>'

    pages = []
    ws = week_start(start)
    while ws <= end:
        days = [ws + timedelta(days=i) for i in range(7)]
        busy = [d for d in days if start <= d <= end]
        cols = []
        for d in days:
            wk = d.weekday() >= 5
            has = by_date.get(d) or any(tn.covers(d) for tn in tournaments)
            cols.append("1fr" if not wk or (has and start <= d <= end) else "0.55fr")
        cells = []
        for d in days:
            wk = d.weekday() >= 5 or d in weekend_dates
            dh = (f'<div class="pw-dh"><b>{d.day}</b><span>{d:%a}</span>'
                  + (f"<i>{d:%b}</i>" if d.day == 1 or d == start else "") + "</div>")
            if d < start or d > end:
                cells.append(f'<div class="pw-day pw-out" style="opacity:.45">{dh}</div>')
                continue
            if d in closures:
                cells.append(f'<div class="pw-day pw-wk">{dh}<div class="pw-closed">Closed<br>'
                             f'{html.escape(closures[d])}</div></div>')
                continue
            hol = holiday_name(d)
            inner = ([f'<div class="pw-hol">{html.escape(hol)}</div>'] if hol else []) + \
                [_pretty_tourn(tn) for tn in tournaments if tn.covers(d)
                     and (not highlight or tn.kind == "local" or set(tn.teams) & set(highlight))]
            cur = None
            for r in by_date.get(d, []):
                if r["slot"] != cur:
                    cur = r["slot"]
                    inner.append(f'<div class="pw-t">{html.escape(str(r["slot_label"]))}</div>')
                inner.append(_pretty_chip(r))
            cells.append(f'<div class="pw-day{" pw-wk" if wk else ""}">{dh}<div class="pw-in">{"".join(inner)}'
                         "</div></div>")
        lab = f"{busy[0]:%b %-d}" + (f" – {busy[-1]:%b %-d}" if busy[-1] != busy[0] else "")
        pages.append(f'<section class="pp-page"><div class="pw-head"><h1>{busy[0]:%B %Y}<small>Week of {lab}'
                     f'</small></h1><span class="pp-sub">{html.escape(title)}{html.escape(who)}</span></div>'
                     f'<div class="pw" style="grid-template-columns:{" ".join(cols)}">{"".join(cells)}</div>'
                     f'<div class="pw-key">{key}</div></section>')
        ws += timedelta(days=7)
    return _page(title, f"<style>{PRETTY_CSS}</style>" + "".join(pages), landscape=True,
                 tip="Each week prints on its own landscape page.")


# ------------------------------------------------------- coverage flags --

FLAG_CSS = """
.pf { width: 100%; border-collapse: collapse; font-size: 12.5px; }
.pf th { text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: .6px; color: #5b6475;
         border-bottom: 1.5px solid #1f2a44; padding: 4px 6px; }
.pf td { border-bottom: 1px solid #d5d9e1; padding: 7px 6px; vertical-align: top; }
.pf td.pf-when { white-space: nowrap; font-weight: 700; width: 1%; }
.pf td.pf-tag { white-space: nowrap; color: #5b6475; font-size: 11px; width: 1%; }
.pf td.pf-cov { width: 30%; }
.pf td.pf-cov .pf-line { border-bottom: 1px solid #9aa3b2; height: 18px; }
.pf td.pf-box { width: 22px; }
.pf td.pf-box span { display: inline-block; width: 14px; height: 14px; border: 1.5px solid #1f2a44;
                     border-radius: 2px; }
.pf tr.pf-done td { color: #5b6475; }
.pf-h2 { font-size: 15px; margin: 18px 0 4px; }
.pf-none { font-size: 14px; color: #1B5E20; padding: 12px 0; }
"""


def _md_bold(s: str) -> str:
    """The flags' '**name**' as bold, everything else escaped."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(s))


def flags_print_html(flags: list[dict], resolved: dict, start: date, end: date,
                     title: str = "Coverage flags") -> str:
    """Every coverage flag for the scheduling admin: the open ones with a line to write in who
    covers it and a box to tick, then the ones already sorted out with how. Portrait."""
    open_ = [f for f in flags if f["id"] not in resolved]
    done = [f for f in flags if f["id"] in resolved]
    out = [f'<section class="pp-page"><div class="pp-head"><h1>{html.escape(title)}</h1>'
           f'<span class="pp-sub">{start:%b %-d, %Y} – {end:%b %-d, %Y} · printed {clock.today():%-m/%-d/%Y}'
           f'</span></div>']
    if not flags:
        out.append('<div class="pf-none">No coverage flags for these dates.</div>')
    if open_:
        out.append(f'<h2 class="pf-h2">Needs coverage ({len(open_)})</h2><table class="pf"><thead><tr>'
                   '<th>When</th><th>Who / what</th><th>Type</th><th>Covered by</th><th></th></tr></thead><tbody>')
        for f in open_:
            out.append(f'<tr><td class="pf-when">{html.escape(f["when"])}</td><td>{_md_bold(f["text"])}</td>'
                       f'<td class="pf-tag">{html.escape(f["tag"])}</td>'
                       '<td class="pf-cov"><div class="pf-line"></div></td>'
                       '<td class="pf-box"><span></span></td></tr>')
        out.append("</tbody></table>")
    elif flags:
        out.append('<div class="pf-none">✓ Every flag has coverage.</div>')
    if done:
        out.append(f'<h2 class="pf-h2">Already covered ({len(done)})</h2><table class="pf"><thead><tr>'
                   '<th>When</th><th>Who / what</th><th>Type</th><th>Covered by</th></tr></thead><tbody>')
        for f in done:
            r = resolved[f["id"]]
            note = " · ".join(str(v) for v in (r.get("note"), r.get("who"), r.get("at")) if _text(v))
            out.append(f'<tr class="pf-done"><td class="pf-when">{html.escape(f["when"])}</td>'
                       f'<td>{_md_bold(f["text"])}</td><td class="pf-tag">{html.escape(f["tag"])}</td>'
                       f'<td>{html.escape(note) or "—"}</td></tr>')
        out.append("</tbody></table>")
    out.append("</section>")
    return _page(title, f"<style>{FLAG_CSS}</style>" + "".join(out), landscape=False,
                 tip="Prints portrait; write in who covers each one and tick it off.")


# ------------------------------------------------------ every team's dates --

TEAM_CSS = """
.pt { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 11px; }
.pt col.pt-coach { width: 80px; } .pt col.pt-team { width: 54px; } .pt col.pt-n { width: 20px; }
.pt col.pt-next { width: 64px; }
.pt th { font-weight: 700; color: #5b6475; padding: 1px 0; text-align: center; }
.pt thead tr.pt-mon th { font-size: 10px; text-transform: uppercase; letter-spacing: .5px; text-align: left;
                         border-bottom: 1px solid #c3c8d1; padding-left: 2px; color: #1f2a44; }
.pt thead tr.pt-dow th { font-size: 8px; font-weight: 600; }
.pt thead tr.pt-day th { font-size: 10px; color: #1f2a44; border-bottom: 1.5px solid #1f2a44; padding-bottom: 2px; }
.pt th.pt-sun { border-left: 1px solid #c3c8d1; }
.pt td { padding: 0; height: 21px; text-align: center; vertical-align: middle; font-variant-numeric: tabular-nums;
         border-bottom: 1px solid #7d8696; }
.pt td.pt-sun { border-left: 1px solid #e3e6ec; }
.pt th.pt-prev, .pt td.pt-prev { color: #8a93a3; background: #f4f5f8; }
.pt td.pt-prev.pt-tn span { border-color: #c98a8a; color: #b06060; }
.pt th.pt-first, .pt td.pt-first { border-left: 2px solid #1f2a44; }
.pt th.pt-wb, .pt td.pt-wb { text-align: left; padding: 0 3px; white-space: nowrap; line-height: 1.15;
                             font-size: 10px; overflow: hidden; }
.pt thead tr.pt-mon th.pt-wb { font-size: 8.5px; letter-spacing: .3px; }
.pt td.pt-wb .pt-wbt { border: 1.3px solid #c98a8a; color: #b06060; border-radius: 999px; padding: 0 3px;
                       white-space: nowrap; }
.pt th.pt-next, .pt td.pt-next { border-left: 2px solid #1f2a44; }
.pt td.pt-next span { font-size: 9.5px; }
.pt td.pt-coach { text-align: left; font-size: 10px; line-height: 1.12; padding: 2px 4px 2px 0; }
.pt td.pt-coach b { font-size: 11px; } .pt td.pt-coach span { color: #5b6475; }
.pt td.pt-team { text-align: left; font-weight: 800; font-size: 11.5px; white-space: nowrap; }
.pt td.pt-n { color: #5b6475; font-size: 10px; border-left: 1px solid #c3c8d1; }
.pt td.pt-p { font-size: 11px; }
.pt td.pt-tn span { display: inline-block; border: 1.6px solid #B21E1E; color: #B21E1E; font-weight: 700;
                    border-radius: 999px; padding: 0 5px; line-height: 15px; white-space: nowrap; font-size: 10.5px; }
.pt td.pt-tn.pt-tl span { border-radius: 2px; }  /* a team's local tourney: boxed (Dec 8, 2026) */
/* the month's last days: a circle wider than its columns grows left, inside the month's line */
.pt td.pt-tn .pt-end { display: flex; justify-content: flex-end; }
.pt td.pt-tn .pt-end span { padding: 0 2px; letter-spacing: -.3px; }
.pt tr.pt-sec td { text-align: left; font-weight: 800; font-size: 14px; letter-spacing: .4px; padding: 10px 0 3px;
                   border-bottom: 1.5px solid #1f2a44; height: auto; }
.pt tr.pt-closed td.pt-x { background: #eef0f4; }
.pt-key { font-size: 10.5px; color: #5b6475; margin-top: 6px; }
"""


def _week_before_text(practices: set, tourney: set) -> str:
    """A team's week before as a comma list: '23, 25' plus its tournament days circled."""
    parts = [str(d.day) for d in sorted(practices - tourney)]
    run: list = []
    for d in sorted(tourney) + [None]:
        if run and (d is None or d - run[-1] != timedelta(days=1)):
            parts.append(f'<span class="pt-wbt">{_span_text(run)}</span>')
            run = []
        if d is not None:
            run.append(d)
    return ", ".join(parts)


def team_dates_print_html(result, closures: dict | None = None, order: list[str] | None = None,
                          title: str = "", sections: dict[str, str] | None = None,
                          coaches: dict[str, list[str]] | None = None,
                          before: pd.DataFrame | None = None, scheduled_from: date | None = None) -> str:
    """Like the club's handwritten sheet: one line per team (coaches, then team, by its short label)
    with the dates it practices across in date order, tournament days circled, a line under each
    team. One portrait page.

    Nov 2026: the week before the first date comes first, in one greyed column listing each team's
    dates there with commas (`before`: the schedule's bookings
    for that week, so coaches see where they're coming from), and the team's next travel tournament
    after the last date, if it has one, comes last.

    Only dates when some team practices or travels get a column, so the dates line up down the page.
    `sections` (team -> 'Girls'/'Boys') puts the SDVBC and Seaside headings in; `coaches` (team ->
    names, head coach first) overrides the coaches read from the schedule."""
    start, end = result.start, result.end
    closures = closures or {}
    a = result.assignments
    pr = a[a["kind"] == "Practice"] if len(a) else a
    travel = [tn for tn in result.tournaments if tn.kind == "travel"]

    teams = list(order or [])
    for t in (list(result.pattern["team"]) if len(result.pattern) else []) + sorted(set(pr["name"]) if len(pr)
                                                                                    else []):
        if t not in teams:
            teams.append(t)
    who: dict[str, list[str]] = {}
    for src in (result.pattern, pr):
        if len(src):
            for t, c, h in zip(src["team" if "team" in src else "name"], src["coach"], src["head"]):
                if t in who:
                    continue
                names = [x.strip() for x in str(c or "").split(";") if x.strip() and x.strip().lower() != "nan"]
                h = _text(h)
                who[t] = ([h] if h else []) + [x for x in names if x != h]
    who.update(coaches or {})
    clubs = {}
    for src, col in ((result.pattern, "team"), (pr, "name")):
        if len(src) and "club" in src:
            for t, c in zip(src[col], src["club"]):
                clubs.setdefault(t, c)
    labels = label_map((t, clubs.get(t)) for t in teams)

    practice_days = {}
    for t, d in zip(pr["name"], pr["date"]) if len(pr) else []:
        practice_days.setdefault(t, set()).add(d)
    tourn_days, local_days = {}, {}
    for tn in travel:
        for d in pd.date_range(max(tn.start, start), min(tn.end, end)).date:
            for t in tn.teams:
                tourn_days.setdefault(t, set()).add(d)
                if getattr(tn, "team_local", False):  # a local tourney they play in: boxed (Dec 8, 2026)
                    local_days.setdefault(t, set()).add(d)
    used = set().union(*practice_days.values(), *tourn_days.values()) if (practice_days or tourn_days) else set()
    days = sorted(d for d in used if start <= d <= end)

    # The week before (Sunday-Saturday week ahead of the first date's week, up to the first date).
    # Dec 9, 2026: the whole Sunday-Saturday calendar week before the week the scheduling starts in
    # (Dec 27-Jan 2 when it starts Sunday Jan 3), not the week before the month's first day
    _anchor = week_start(scheduled_from or start)
    prev_lo, prev_hi = _anchor - timedelta(days=7), _anchor - timedelta(days=1)
    # Dec 18, 2026 (draft): a day the sheet already shows (Jan 1-2, greyed left of the start line) isn't
    # listed again in the week before, so each day appears once (Dec 27-31 when it starts Sun Jan 3)
    prev_hi = min(prev_hi, start - timedelta(days=1))
    # the sheet's own early days (Jan 1-2) can fall in that week too
    _parts = [x for x in (before, a) if x is not None and len(x)]
    bp = pd.concat(_parts, ignore_index=True).drop_duplicates(["date", "slot", "name"]) if _parts else None
    if bp is not None:
        bp = bp[(bp["kind"] == "Practice") & bp["date"].map(lambda d: prev_lo <= d <= prev_hi)]
    prev_p = {}
    for t, d in (zip(bp["name"], bp["date"]) if bp is not None else []):
        prev_p.setdefault(t, set()).add(d)
        if t not in teams:
            teams.append(t)
    prev_t = {}
    for tn in travel:
        for d in pd.date_range(max(tn.start, prev_lo), min(tn.end, prev_hi)).date:
            for t in tn.teams:
                prev_t.setdefault(t, set()).add(d)
    if bp is not None and "club" in bp:
        for t, c in zip(bp["name"], bp["club"]):
            clubs.setdefault(t, c)
    labels = label_map((t, clubs.get(t)) for t in teams)
    # Nov 2026: the week before is one column with each team's dates as a comma list (it doesn't
    # need its own date columns lined up).
    show_prev = bool(prev_p or prev_t)
    # Nov 2026: each team's week before stays on one line, so the column is as wide as the longest
    # list (the coaches column gave up a little room for it).
    wb_text = {t: _week_before_text(prev_p.get(t, set()), prev_t.get(t, set())) for t in teams} if show_prev else {}

    def _wb_px(s: str) -> int:
        circles = s.count('class="pt-wbt"')
        plain = re.sub(r"<[^>]+>", "", s).replace("&ndash;", "–")
        return int(len(plain) * 5.7 + circles * 9 + 8)
    wb_w = max([60] + [_wb_px(x) for x in wb_text.values()])

    # Each team's next travel tournament after the last date.
    nxt = {}
    for tn in sorted(travel, key=lambda tn: tn.start):
        # Dec 8, 2026: one running past the last date (Jan 30-Feb 1 on a January sheet) starts inside the
        # month and carries on past its line, in the Next column
        if tn.start > end or tn.start <= end < tn.end:
            for t in tn.teams:
                nxt.setdefault(t, tn)
    show_next = any(t in nxt for t in teams)
    # Dec 9, 2026: days of the month before the scheduling starts (Jan 2 when it starts on the 3rd) sit
    # to the left of the start line, greyed like the week before
    early_days = {d for d in days if scheduled_from and d < scheduled_from}
    first_main = next((d for d in days if d not in early_days), None)

    # Header: month, weekday initial, day number. A line before each Sunday marks the weeks.
    sun = {d for i, d in enumerate(days) if i and week_start(d) != week_start(days[i - 1])}

    def cls_of(d, extra=""):
        c = [extra] if extra else []
        if d in early_days:
            c.append("pt-prev")
        if d == first_main and (show_prev or early_days):
            c.append("pt-first")
        elif d in sun:
            c.append("pt-sun")
        return f' class="{" ".join(c)}"' if c else ""

    mon_cells, i = [], 0
    while i < len(days):
        j = i
        while j < len(days) and (days[j].year, days[j].month) == (days[i].year, days[i].month):
            j += 1
        lab = f"{days[i]:%b}"
        mon_cells.append(f'<th colspan="{j - i}"{cls_of(days[i])}>{lab}</th>')
        i = j
    dow = "".join(f'<th{cls_of(d)}>{"SMTWTFS"[(d.weekday() + 1) % 7]}</th>' for d in days)
    dnum = "".join(f'<th{cls_of(d)}>{d.day}</th>' for d in days)
    nx_col = '<col class="pt-next">' if show_next else ""
    nx_th = ('<th class="pt-next"></th>', '<th class="pt-next">Next</th>', '<th class="pt-next">tourn.</th>') \
        if show_next else ("", "", "")
    wb_col = f'<col class="pt-wb" style="width:{wb_w}px">' if show_prev else ""
    wb_th = ('<th class="pt-prev pt-wb">Week before</th>', '<th class="pt-prev pt-wb"></th>',
             f'<th class="pt-prev pt-wb">{prev_lo:%-m/%-d}–{prev_hi:%-m/%-d}</th>') if show_prev else ("", "", "")
    cols = ('<col class="pt-coach"><col class="pt-team">' + wb_col + "<col>" * len(days) + nx_col
            + '<col class="pt-n">')
    head = (f'<thead><tr class="pt-mon"><th></th><th></th>{wb_th[0]}{"".join(mon_cells)}{nx_th[0]}<th></th></tr>'
            f'<tr class="pt-dow"><th></th><th></th>{wb_th[1]}{dow}{nx_th[1]}<th></th></tr>'
            f'<tr class="pt-day"><th></th><th></th>{wb_th[2]}{dnum}{nx_th[2]}<th title="Practices">#</th></tr>'
            '</thead>')

    body, last_sec = [], None
    sections = sections or {}
    for t in teams:
        sec = sections.get(t)
        if sec and sec != last_sec:
            body.append(f'<tr class="pt-sec"><td colspan="{len(days) + 3 + show_next + show_prev}">'
                        f'{html.escape(SECTION_NAMES.get(sec, sec))}</td></tr>')
            last_sec = sec
        names = who.get(t, [])
        coach = (f"<b>{html.escape(names[0])}</b>" if names else "") + \
            "".join(f"<br><span>{html.escape(n)}</span>" for n in names[1:])
        cells, k = [], 0
        if show_prev:
            cells.append(f'<td class="pt-prev pt-wb">{wb_text.get(t, "")}</td>')
        my_p = practice_days.get(t, set())
        my_t = tourn_days.get(t, set())
        while k < len(days):
            d = days[k]
            if d in my_t:  # one circle around the run of tournament days
                run = [d]
                while k + len(run) < len(days) and days[k + len(run)] in my_t \
                        and days[k + len(run)] - run[-1] == timedelta(days=1):
                    run.append(days[k + len(run)])
                boxed = all(x in local_days.get(t, ()) for x in run)
                inner = f'<span>{_span_text(run)}</span>'
                if k + len(run) == len(days):
                    # Dec 8, 2026: the last days of the month (30, 31): a circle wider than its columns grows
                    # to the left, staying inside the month instead of crossing its line into Next.
                    inner = f'<div class="pt-end">{inner}</div>'
                cells.append(f'<td{cls_of(d, "pt-tn pt-tl" if boxed else "pt-tn")} colspan="{len(run)}">'
                             f'{inner}</td>')
                k += len(run)
                continue
            cells.append(f'<td{cls_of(d, "pt-p")}>{d.day if d in my_p else ""}</td>')
            k += 1
        if show_next:
            tn = nxt.get(t)
            if tn:
                when = (f"–{tn.end:%b %-d}" if tn.start <= end else  # the rest of one that started inside
                        f"{tn.start:%b %-d}" if tn.end == tn.start else
                        f"{tn.start:%b %-d}–{tn.end:%-d}" if tn.end.month == tn.start.month else
                        f"{tn.start:%-m/%-d}–{tn.end:%-m/%-d}")
                cells.append(f'<td class="pt-tn pt-next" title="{html.escape(tn.name)}"><span>{when}</span></td>')
            else:
                cells.append('<td class="pt-next"></td>')
        n_main = len({d for d in practice_days.get(t, set()) if d not in early_days})
        body.append(f'<tr><td class="pt-coach">{coach}</td><td class="pt-team" title="{html.escape(str(t))}">'
                    f'{html.escape(labels.get(t, str(t)))}</td>'
                    f'{"".join(cells)}<td class="pt-n">{n_main or ""}</td></tr>')

    span = f"{start:%b %-d} – {end:%b %-d, %Y}" if (start.year, start.month) != (end.year, end.month) \
        else f"{start:%B %Y}" if start.day == 1 and end.day == calendar.monthrange(end.year, end.month)[1] \
        else f"{start:%b %-d}–{end:%-d, %Y}"
    page = (f'<section class="pp-page"><div class="pp-head"><h1>{html.escape(title or "Team practice dates")}</h1>'
            f'<span class="pp-sub">{span}</span></div>'
            f'<table class="pt"><colgroup>{cols}</colgroup>{head}<tbody>{"".join(body)}</tbody></table>'
            '<div class="pt-key">Numbers are practice dates · <b style="color:#B21E1E">circled</b> = tournament · '
            '<b style="color:#B21E1E">boxed</b> = local tourney · '
            + ('week before: its practice dates (circled = tournament) · ' if show_prev else '')
            + ('Next tourn. = the team\'s next tournament · ' if show_next else '')
            + '# = practices in these dates · coaches: head coach first</div></section>')
    return _page(title or "Team practice dates", f"<style>{TEAM_CSS}</style>{page}", landscape=False,
                 tip="Fits on one portrait page.")


# ------------------------------------------------------------- what changed --

CHANGE_CSS = """
.pc-week { font-size: 15px; font-weight: 800; margin: 16px 0 4px; border-bottom: 1.5px solid #1f2a44;
           padding-bottom: 2px; }
.pc-tbl { width: 100%; border-collapse: collapse; font-size: 13px; table-layout: fixed; }
.pc-tbl col.pc-c0 { width: 74px; } .pc-tbl col.pc-c2d { width: 92px; }
.pc-tbl td.pc-time { white-space: nowrap; color: #1f2a44; font-weight: 600; }
.pc-tbl col.pc-c1 { width: 150px; } .pc-tbl col.pc-c2 { width: 72px; } .pc-tbl col.pc-c4 { width: 30%; }
.pc-tbl td { padding: 5px 6px; border-bottom: 1px solid #d5d9e1; vertical-align: top; }
.pc-tbl td.pc-team { font-weight: 800; padding-right: 10px; }
.pc-tbl td.pc-kind { white-space: nowrap; font-size: 11px; font-weight: 700; text-transform: uppercase;
                     letter-spacing: .5px; }
.pc-tbl tr.pc-Removed td.pc-kind { color: #B21E1E; } .pc-tbl tr.pc-Added td.pc-kind { color: #1B5E20; }
.pc-tbl tr.pc-Moved td.pc-kind { color: #1f2a44; } .pc-tbl tr.pc-Court td.pc-kind { color: #8a5a00; }
.pc-tbl td.pc-why { color: #5b6475; font-size: 11.5px; }
.pc-tbl tr.pc-cont td { border-top: 0; }
.pc-sum { font-size: 13px; margin: 2px 0 6px; color: #1f2a44; }
.pc-none { font-size: 14px; color: #1B5E20; padding: 12px 0; }
"""


def changes_print_html(ch: pd.DataFrame, title: str, subtitle: str, labels: dict | None = None,
                       by_day: bool = False) -> str:
    """Everything that changed since a published version, by week and then team (or by_day: one
    section per day, each day's changes by time), one line per change with the reason. Portrait;
    long lists run onto more pages."""
    from html import escape as e

    from .changes import changes_by_day, changes_by_week
    out = [f'<div class="pp-head"><h1>{e(title)}</h1><span class="pp-sub">{e(subtitle)} · printed '
           f'{clock.today():%-m/%-d/%Y}</span></div>']
    if ch is None or ch.empty:
        out.append('<div class="pc-none">No changes.</div>')
    else:
        counts = ch["change"].value_counts()
        parts = [f"{int(counts[k])} {w}" for k, w in (("Moved", "moved"), ("Added", "added"), ("Removed", "removed"),
                                                     ("Court", "court changes")) if counts.get(k)]
        out.append(f'<div class="pc-sum">{ch["team"].nunique()} teams affected: {", ".join(parts)}.</div>')
        if by_day:
            for d, items in changes_by_day(ch, labels):
                out.append(f'<div class="pc-week">{d:%A %b %-d}</div><table class="pc-tbl"><colgroup>'
                           '<col class="pc-c0"><col class="pc-c1"><col class="pc-c2d"><col><col class="pc-c4">'
                           '</colgroup>')
                for tm, nm, kind, what, why in items:
                    cls = {"Moved away": "Removed", "Moved here": "Added"}.get(kind, kind)
                    out.append(f'<tr class="pc-{cls}"><td class="pc-time">{e(tm)}</td>'
                               f'<td class="pc-team">{e(nm)}</td><td class="pc-kind">{e(kind)}</td>'
                               f'<td>{e(what)}</td><td class="pc-why">{e(why)}</td></tr>')
                out.append("</table>")
        for wk, teams in ([] if by_day else changes_by_week(ch, labels)):
            out.append(f'<div class="pc-week">Week of {wk:%a %b %-d}</div><table class="pc-tbl"><colgroup>'
                       '<col class="pc-c1"><col class="pc-c2"><col><col class="pc-c4"></colgroup>')
            for name, items in teams:
                for i, (line, why) in enumerate(items):
                    kind, _, rest = line.partition(" ")
                    if kind not in ("Moved", "Added", "Removed"):
                        kind, rest = "Court", line
                    out.append(f'<tr class="pc-{kind}{" pc-cont" if i else ""}">'
                               f'<td class="pc-team">{e(name) if i == 0 else ""}</td>'
                               f'<td class="pc-kind">{e(kind)}</td><td>{e(rest)}</td>'
                               f'<td class="pc-why">{e(why)}</td></tr>')
            out.append("</table>")
    body = f"<style>{CHANGE_CSS}</style><section>{''.join(out)}</section>"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{BASE_CSS}
@page {{ size: portrait; margin: 0.45in; }}
.pc-tbl tr {{ break-inside: avoid; }} .pc-week {{ break-after: avoid; }}
</style></head><body>
{PRINT_BUTTON}
<div class="pp-tip">To print or save as PDF: press <b>Print</b> (or Ctrl/Cmd + P). Prints portrait; a long list
runs onto more pages.</div>
{body}
</body></html>"""
