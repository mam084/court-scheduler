"""Page-wide styles (Dec 2026): the draft/published banner, the admins' sidebar menu, and the phone
layout.

The phone layout is CSS only, so the computer layout never changes: a section can put something in
a container keyed "phone_only_<name>" (shown only on narrow screens) next to one keyed
"desktop_only_<name>" (hidden there). Phones are screens under 700 px wide. (The court view and
calendar keep their grids on phones: the club's coaches are used to them, and a list of a busy
week ran five screens long.)
"""

from __future__ import annotations

import streamlit as st

PHONE = 700  # px: narrower than this is a phone

CSS = f"""<style>
.cs-status {{ padding: .55rem .9rem; border-radius: .5rem; margin: .1rem 0 .6rem; font-size: .95rem; }}
.cs-draft {{ background: #FFF4D6; border-left: 6px solid #E0A100; color: #5A4200; }}
.cs-pub {{ background: #E3F4E8; border-left: 6px solid #2E9B57; color: #1B5233; }}

/* the admins' menu: left-aligned, tight; the open section softly highlighted */
.st-key-side_menu {{ gap: .05rem; }}
.st-key-side_menu [data-testid="stCaptionContainer"] {{ margin: .7rem 0 .1rem; letter-spacing: .06em;
  font-size: .72rem; }}
.st-key-side_menu button {{ min-height: 2rem; padding: .2rem .7rem; width: 100%; }}
.st-key-side_menu button > div {{ justify-content: flex-start; width: 100%; }}
.st-key-side_menu button p {{ text-align: left; }}
.st-key-side_menu button[kind="primary"] {{ background: rgba(200, 50, 70, .12); color: inherit;
  border: none; font-weight: 600; }}
.st-key-side_menu button[kind="primary"]:hover {{ background: rgba(200, 50, 70, .2); color: inherit; }}

/* My schedule */
.cs-day {{ margin: .9rem 0 .25rem; font-weight: 700; }}
.cs-day small {{ font-weight: 400; color: #777; }}
.cs-day, .cs-item {{ max-width: 760px; }}
.cs-item {{ display: flex; gap: .6rem; padding: .35rem .6rem; border-left: 5px solid #9AA4B5; background: #F6F7FA;
           border-radius: .35rem; margin: .2rem 0; font-size: .95rem; line-height: 1.3; }}
.cs-item .cs-t {{ min-width: 6.2rem; font-weight: 600; white-space: nowrap; }}
.cs-item .cs-sub {{ color: #666; font-size: .85rem; }}
.cs-item.cs-girls {{ border-left-color: #3B6FD8; }}
.cs-item.cs-boys {{ border-left-color: #2E8B57; }}
.cs-item.cs-prog {{ border-left-color: #C9A227; }}
.cs-item.cs-tourn {{ border-left-color: #C0392B; background: #FDF0EE; }}
.cs-item.cs-priv {{ border-left-color: #888; }}
.cs-item.cs-note {{ border-left-color: #bbb; background: transparent; color: #777; font-style: italic; }}

[class*="st-key-phone_only"] {{ display: none; }}
@media (max-width: {PHONE}px) {{
  [class*="st-key-phone_only"] {{ display: block; }}
  [class*="st-key-desktop_only"] {{ display: none; }}
  [data-testid="stColumn"]:has(> div > [class*="st-key-desktop_only"]) {{ display: none; }}
  /* coaches' sections: compact, wrapping rows */
  .st-key-coach_nav [role="radiogroup"] {{ gap: .15rem .7rem; }}
  .st-key-coach_nav [role="radiogroup"] label {{ margin-right: 0; }}
  .st-key-coach_nav [role="radiogroup"] p {{ font-size: .9rem; }}
  /* week / month picker: the title on top, then ◀ date ▶ Today on one row */
  [class*="st-key-picker_"] [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; flex-direction: row; gap: .4rem; }}
  [class*="st-key-picker_"] [data-testid="stColumn"] {{ min-width: 0 !important; width: auto !important;
    flex: 1 1 0 !important; }}
  [class*="st-key-picker_"] [data-testid="stColumn"]:first-child {{ flex-basis: 100% !important; }}
  [class*="st-key-picker_"] [data-testid="stColumn"]:nth-child(3) {{ flex-grow: 2.4 !important; }}
  [class*="st-key-picker_"] [data-testid="stWidgetLabel"] {{ display: none; }}
  h2 {{ font-size: 1.5rem !important; }}
  .block-container {{ padding-top: 2.5rem; padding-left: .8rem; padding-right: .8rem; }}
}}
</style>"""

DARK = """<style>
.cs-draft { background: #3A3016; color: #F3DFA2; }
.cs-pub { background: #173323; color: #BFE6CC; }
.cs-item { background: #1F2533; color: #E3E7EE; }
.cs-item .cs-sub, .cs-day small { color: #A9B0BE; }
.cs-item.cs-tourn { background: #3A2220; }
</style>"""


def apply(dark: bool):
    st.markdown(CSS + (DARK if dark else ""), unsafe_allow_html=True)
