# Court Scheduler

Auto-schedules a volleyball club's team practices across 7 courts for any date range (say Nov 3 – Dec 4), shows the result in the club's own court layout, and saves each schedule so the club can come back to it.

Each team practices twice a week (or as many times as it asks for) on one of courts 1–7 (the club's practice court is for programs and privates only, never team practices): weekdays in one of three timeslots (3:45–5:30, 5:30–7:20, 7:20–9:10), or on open weekend days in 2-hour blocks (9 AM–9 PM). Locals programs are blocked off first, no-dates are respected, coaches running two teams get them back-to-back, and the schedule stays the same week to week wherever possible. It handles a girls side and a boys side sharing the same courts and coaches, local and travel tournaments, and a court quality ranking.

![Court view](docs/court_view.png)

## Printed sheets

The print views (paper court sheets, the printable calendars, every team's dates) use the club's short labels: boys teams get an S (`14 Black` → **S14-B**, `16 Green` → **S16-G**), girls teams the head coach's initial (`16-Edgar` → **16-E**). Clashes are set in `SHORT_LABEL_OVERRIDES` in [`scheduler/config.py`](scheduler/config.py) (`14-Cara` → **14-Ca**, so `14-Connor` stays **14-C**). The online calendar keeps full names.

**Every team's dates · print** (the club's handwritten all-practices sheet) starts with **the week before** the first date, greyed, so coaches see where each team is coming from, and ends with **each team's next travel tournament** (circled) if it has one. Each team has a line under it.

## How it works

This is a **constraint-optimization** problem, not a machine-learning one, so it needs no training data: the club spreadsheet is the input, and the tool works the day it exists. Until then, a built-in simulator generates a realistic club (teams, coaches, locals, no-dates) to test against.

The solver ([Google OR-Tools CP-SAT](https://developers.google.com/optimization/cp)) runs in two stages:

1. **Days and times.** It decides when each team practices and gives every team a recurring weekday pattern (the weekly template). Practices stay on that pattern except where a no-date, a closure or the team's season start forces a change. A one-off block (a single no-date, a tournament) never moves the pattern itself, so the usual week is the one the team actually plays most weeks.
2. **Courts.** It gives each team a home court and keeps the team there as much as possible.

**Hard rules (never broken)**

- On-site locals block their courts; off-site programs block only their coaches
- One team per court per timeslot, except pairing (3 teams on 2 courts), which is a last resort (below)
- A head coach is never on two teams at once, or on a team during a local tournament they work
- **A coach at a travel tournament with one team can't coach another team those days** (Nov 2026): each tournament day counts as that coach's no-date (never broken for a head coach; an assistant's is flagged and the head coach runs practice). Nov 2026: an assistant missing practice for a tournament is worse than a late practice the night before it, so the team moves to that night (Thu 7:20 ahead of a Friday tournament) as a last resort, after every other open time and a weekend. A hand-placed practice that breaks this is refused
- **A head coach's no-dates/times are never broken** (Nov 2026), even when an assistant could run practice. That slot stays empty, the team is flagged as missing a practice, and the coach's email lists open times they could add one
- Nothing on closure days, before a team's season start, or where a practice was removed by hand
- At most the team's weekly number of practices (2 unless it asked for more), plus any extra practices added by hand
- Only 14s and under practice at 3:45, and 14s and under never practice at 7:20 (unless the team is marked `late_ok`, and then only when needed)
- Weekends: only open dates and blocks, only a team's allowed weekend options
- **Never one team practicing alone**, at any time on any day (weekdays too). A locals program or local tournament in the gym at the same time counts as company. This outranks assistant coaches' no-dates
- Local tournaments take their courts (all by default) until 7 PM, plus the coaches working them (listed, and their locals program's). 7:20 practices and the 7–9 PM weekend block still happen
- Teams at a travel tournament don't practice on tournament days, **or the day after** (Nov 2026: a no-date for them that's never broken)
- At most one practice per team per day (weeks run Sunday–Saturday)
- JumpStart programs (3:30–4:30, 4:30–5:30) block 3:45 practices on their courts and for their coaches
- A program can run at its own hours (Nov 2026), like 1:30–4:30 or 9–11:30 AM: it blocks its courts and coaches in every club timeslot those hours overlap (1:30–4:30 takes 3:45 on a weekday, the 1–3 and 3–5 blocks on an open day)
- The weekly template obeys the same rules, so it can be read as a real week

**The club's rule order** (weights in [`scheduler/config.py`](scheduler/config.py); each rule outweighs several breaks of the one below it)

1. **Every team gets its 2 practices a week.** Older teams win if courts run out, and shortfalls are spread so teams keep at least 1. A team that asked for more (Teams `practices` column, or **Practices per week** in Edit practices) gets its 3rd+ wherever there's room without breaking rules 2–6.
2. **No practice the day before a travel tournament** (a late one the night before is worse). The day after is a hard rule, above. The week leading in gets priority for 2 practices.
   - **No late practices for a coach the night before their tournament** (Nov 2026): if any team a coach is on is at a travel tournament the next day, or they work a local one, none of their teams practices at 7:20 / 7 PM that night (just below breaking a team's own no-date).
3. **The team's own no-dates.**
4. *(The head coach's no-dates/times are now a hard rule, above.)*
5. **An assistant's no-dates/times** (the head coach runs practice). Nov 2026: moved down, below weekends, coach gaps and Thursday/Friday (rule 7), but still above other back-to-backs. Put the assistant's own name in the Availability `who` column; a team row whose note names an assistant gets a reminder.
6. **A coach who works a locals program then** (head or assistant): the practice can still happen, flagged *Needs a sub: possible if Matthew gets a sub for B 14 L*, so a sub is asked for before any no-date is broken. An assistant on two teams at once costs the same.
   - **Pairing** (3 teams sharing 2 courts) is the absolute last option: only when there's no court space left and the alternative is a team missing one of its 2 practices. Breaking no-dates, practicing next to a tournament, weekends and subs all come first, and it's never used for a 3rd practice. Paired practices are flagged at the top of the page and in Review, and tagged *Paired · 3 on 2* on the court view.
7. **Weekdays before weekends.** Two weekday practices, even doubled up, beat a weekend plus a weekday.
   - **No Thursday then Friday (or Friday then Saturday)** and **no coach gaps** (a coach with a 3:45 team or program, nothing at 5:30, then a 7:20 team or program) (Nov 2026): avoided even if an assistant has to miss practice, but a weekday still beats a weekend and a locals sub still comes first. Assistants' no-dates now rank below these and below weekends.
   - **Other back-to-back days** (Mon/Tue, Tue/Wed, Wed/Thu: more tolerable, still avoided) unless unavoidable or the coach asked for exactly those two days ("Tue, Wed"; a list like Mon, Tue, Wed, Thu is options, not a request). Nov 2026: above every day/time preference, Friday 7:20 and the 5:30 rule; a weekday back-to-back still beats a weekend. The usual week avoids them too.
   - **Avoid Friday at 7:20** (Nov 2026): more than every preference below put together, but still better than a weekend.
   - **Fill every 5:30 court before using 7:20** (Nov 2026), even moving a team off its usual 7:20 on a quiet night. Outranks every day/time preference below; never pushes a team onto a weekend, into a sub, onto a no-date or onto back-to-back days. A coach's second session of a back-to-back night (their other team at 5:30) doesn't count.
   - **A coach's girls team before their boys team** (Nov 8, 2026): on a day both practice, the girls team takes the earlier time where possible. Beats one team's time wish, not both teams' wishes when the coach asked for boys first; not counted when the ages make it impossible (18s girls and 13s boys).
8. **Preferred days** (wishlist days, days marked not preferred).
9. **Preferred times** (wishlist times, times marked not preferred, 3:45 a bit more; weekend AM/PM).
    - **Coach double-ups** (a coach's two teams back-to-back the same day, girls at 5:30 then boys at 7:20) are rewarded about as much as a time preference, in the usual week too (Nov 2026: the club wants more of them).
    - **No break between a coach's locals program and their team** the same day (a program at 3:45, then the team at 5:30 rather than 7:20).
10. **No Saturday then Sunday** (always flagged). Worse than any other back-to-back, but one Sat→Sun beats a back-to-back every week.
11. **One weekend practice per team per week.**
12. **Everything else:** age/timeslot fit and sharing 3:45 around, the 14s 7:20 exception, the same weekly schedule, keeping the published schedule, weekend teams sharing blocks (4 teams at 9–11 rather than 2 at 9–11 and 2 at 11–1 when there's room; on a busy weekend there isn't, and nobody is left alone in a block), and a tie-breaker: **boys and girls teams otherwise tied, the boys team takes the later timeslot**.

**Courts** (Nov 8, 2026) are picked once the day is set, in tiers, best first **1 → 7 → 3 → 6 → 5 → 4 → 2**: (1) **a net never comes down** from one time to the next (men's → women's → 12s; 12s, women's = girls 13s+ and 13s–14s boys, men's = HS boys); raising one is fine; (2) **Courts 1 and 7 are locked by rank** (the top team in the timeslot on Court 1, the next on Court 7) and **Court 2 goes to the lowest team**; (3) in the **middle tier (Courts 3, 6, 5, 4)** the rank order gives way to **a coach with back-to-back sessions staying on the same court**, unless the gap between the teams is big (a 16s 1s team won't drop courts for a 14s coach); (4) **the same side (boys / girls) and similar ages on neighboring courts** (1 is next to 7 and 5, 7–6, 6–5, 5–4, 4–3, 3–2); (5) **the same net height** from one time to the next. Pairing (3 teams on 2 courts) stays the absolute last option.

Every broken no-date, needed sub, pairing and Sat→Sun is flagged at the top of the page and in the Review tab, and so is any coach booked to work a local tournament while coaching a team at a travel tournament. Required weekends on the Weekends sheet are a note for coaches, not a rule.

| Detail | Notes |
|---|---|
| Keep the published schedule | Rebuilds leave practices (and courts) where the last published version had them, unless something needs them to move |
| Same weekly schedule | Makeups are flagged in the Review tab. Consistency never beats a coach's request: when a slot the team asked for is open in a given week and its usual slot isn't one it asked for (or is marked not preferred), the practice moves there that week. These show as "Moved to a requested time" in Review |
| Ranked wishlists | 1st choice, then 2nd choice day/time combos. The weekly template follows them too, so a team starting late in the range still gets the usual week it asked for, and a team that barely plays this period doesn't crowd out one playing all month. Every team whose usual week misses its 1st choice is listed in the Review tab with what got in the way (a full court, the coach's other team, a local) |
| Coach double-ups | A coach's two teams back-to-back on the same day (girls at 5:30, boys at 7:20), in the usual week and every week |
| Travel tournament rest | No practice the day before or after (especially no late practice the night before). This outranks no-dates: a no-date is broken before a team practices next to a tournament. The week leading in gets priority for 2 practices |
| Court quality | Best first: 1 → 7 → 3 → 6 → 5 → 4 → 2 (Nov 8, 2026); Courts 1 and 7 locked by rank, Courts 3–6 a middle tier where coaches stay put. Teams spread across times instead of piling onto bad courts (Court 2 is a last resort), and within a timeslot (after never lowering a net) the better courts go by the club's **pecking order** (older age groups first, then rank within the age: `16-1` before `16-2`; at the same rank the boys team is just above the girls; **Move a team across age groups** on the Pecking order tab puts a team right above or below any other, like 17-James above 18-Danielle). When Court 2 is needed, the lowest-ranked team gets it |
| 3:45 shared around | 3:45 is a last resort, and the youngest teams take it first (12s, then 13s, then 14s). When it's needed, it rotates: a team gets at most one 3:45 a week before another young team gets none. A team that asks for 3:45 on its wishlist gets it; a team marked "Not preferred" at 3:45 is kept off it when possible |
| Not-preferred days, weekend AM/PM preferences | |
| A day apart | Back-to-back days are avoided (rule 12), and not at all when the team asked for both days (e.g. Tue/Wed). Saturday then Sunday is avoided more (rule 10) and always flagged |
| Same slot both days, home court | |

The big family holidays (New Year's Day, July 4, Thanksgiving and the day after, Christmas Eve and Day, New Year's Eve) are **open days** (Nov 8, 2026): 2-hour blocks on every court, used only when the weekdays can't fit a practice, with **no locals programs**. Close one on the **Open days** tab when the club does close. Minor holidays like Labor Day are ordinary days.

## App

| The usual week (template) | Calendar | Fairness check |
|---|---|---|
| ![Weekly template](docs/court_week.png) | ![Calendar](docs/calendar.png) | ![Review](docs/review.png) |


- **Finding your way** (Nov 26, 2026): the section menu sits right under the title on every page, with an icon for each section, in the order people work: see the schedule (Court view, Calendar, Coaches), change it (Edit practices, Privates, Requests), set up the club (Programs, Tournaments, Open days, Pecking order, Inputs), then publish and check (Publish, Review). The admins' summary numbers (Practices, Missed, Wishlist 1st choice…) show on Court view, Review and Publish only. **Programs** is split into tabs (Current programs first, then Edit, Add or cancel one session, Add), **Publish** into *Publish & changes* and *Google Calendar*, and **Inputs** has a tab per sheet.
- **One schedule, one calendar:** the club has one schedule, and the court view and calendar move through every date with ◀ ▶, a date to jump to and **Today** (no picking which dates to look at). Practices are built a run of dates at a time: on the **Build** page, pick the dates (it fills in the ones being looked at) and press **Auto-schedule these dates** (**Rebuild these dates** for dates already scheduled). Nothing is scheduled until that's pressed. Scheduling over dates that are already scheduled takes them out of their old run (the rest of it stays) and starts from the practices already there. Dates not scheduled yet show their programs, tournaments and open days. Each run keeps its own published versions; Publish and Review pick which one. Everything saves automatically.
- **Getting new dates ready:** set up the locals in **Programs**, tournaments, and any weekends or break days in **Open days**, then **Import coaches' spreadsheet** and pick the dates under **Auto-schedule**.

- **Court view:** courts as rows and days as columns (Sunday–Saturday), with each practice, its time and its coaches in the box, privates, and a dashed **Open** box for every free court time. **Printable weeks · paper style** prints the club's board layout: each court box lists every timeslot of the day as a line, filled in where something's booked and blank where it's open (room to write privates and changes in), with tournaments and closures under each date. Every printable page has a **Print** button at the top. **Printable weeks · color** downloads every week on one page (with *Show open court times* on, each open court time prints with a line to write a name in); each week prints on two landscape pages (courts 1–4, then courts 5–7 and the practice court). Colors show age group, and a stripe shows the club. It shows one week at a time (the weekly template view was removed in Nov 2026), including open weekends, makeups and closures. You can also highlight a club, team or coach; a signed-in coach has a **Highlight my practices** toggle for their teams and the programs they work, and **Show program coaches** lists who's working each program (also on the Calendar). Tournaments are listed under their day's name, and a weekend day with a local tournament is shown even when it isn't open for practices.
- **Suggest a preference** (scheduling admins): in Edit practices, tell the scheduler what a team would rather have ("Tue 7:20, 1st choice") or rather not have ("not Tue 3:45"). It's added to the Wishlist or as a "Not preferred" row and weighed against everyone else's requests, so it's kept when it fits. Each team's preferences are listed there and can be removed.
- **Edit practices:** move, remove or add a single practice (an added one can be an **extra**, on top of the week's practices; it can go on a day that already has a practice, at another time), set a team's usual days, or change how many practices a week it gets. Removing one can find a makeup or cancel it outright. Hand-set practices are kept on every rebuild, with everything else fitted around them. If changes can't all happen (court taken, coach double-booked), the app says why and undoes the change. The full list is in the **Overrides** sheet and can be undone there.
- **Import practices from a list:** in Edit practices, upload a CSV or Excel list copied off the handwritten court sheets (`date`, `court`, `start`, `team`, optional `note`; teams written the sheet's way, S14-B / 16-E / 14-Ca, or by full name). Each practice is added as a hand edit on its court and time; one past a team's weekly number goes in as an **extra**. The weeks in the list become **hand-only**: the scheduler adds nothing else then, so those weeks have just the list's practices and the locals programs. Weeks not on the calendar yet are put on it right away. Anything it can't read (unknown team, bad time or court, repeats) is listed and skipped.
- **Calendar:** a month view, filterable by club, team or coach. Programs list the courts they use (*G HS L · Ct 1-4*). Download what's shown as a **Google Calendar file** (.ics, for one team, coach, club or everyone), a **printable calendar** (one month per landscape page; print or save as PDF), or an **Excel calendar** in the club's own layout (a block per week, each day with time · what · courts, courts kept as text so `5-7` never turns into a date). The full Excel export includes the calendar too.
- **Coverage flags:** a coach working a local tournament while coaching at a travel one, coaching at two travel tournaments the same weekend, or on two programs at once is a one-line flag in a collapsible list at the top (and on the Tournaments and Programs tabs). **Resolve** marks it sorted out, with a note of how it's covered; resolved flags are tucked under *Show resolved* and can be reopened, and a flag comes back if its dates or teams change.
- **Changes rebuild the dates they touch:** adding or changing a program, tournament or open day rebuilds every scheduled run of dates it falls in (not just the one being looked at); dates not scheduled yet just show it. A day opened after its dates were built is flagged until they're rebuilt.
- **Open weeks (school breaks):** a week whose weekdays are all open days gets no practices automatically; coaches add the ones they want (in 2-hour blocks), even a team on its own.
- **Tournaments:** pick one to edit or delete it, or add a local tournament (dates, courts, locals program, coaches working it; it runs until 7 PM) or a travel tournament (dates, club, age groups, then trim the list of teams going). It shows on the court view, calendar and Excel export, and the schedule is rebuilt around it.
- **Programs:** add or edit a program (name, Girls/Boys side, days, start and end dates (every program needs both), any times on any days (5:30, 9–11 AM for a morning camp, JumpStart 3:30–4:30 and 4:30–5:30), courts, coaches, on/off-site) and its **local tournament dates** (as many as needed, several on one day is fine; each blocks its courts and the program's coaches until 7 PM). Editing lets you drop a single court when sign-ups are low, and **Add or cancel one session** adds a single extra session or cancels one date (and brings it back) without touching the rest of the program. It's blocked off on the courts and calendar right away, with the practice schedule rebuilt around it. Girls programs show in blue, boys programs in green. A coach listed on two programs that run at the same time is flagged at the top of the page and on this tab.
- **Pecking order:** the club's team ranking (`16-3` = third 16s team; boys and girls can share a rank, with the boys team just above), shown top to bottom and editable in place. **Import** it from any spreadsheet with a Rank and a Team column: teams are matched by name (`18-Black` = `18 Black`) or by age + head coach (`16-D&D` → `16-Danielle & Darci`), ranks Excel turned into dates (`12-1` → Dec 1) are read back, mismatches can be fixed in a dropdown, and the sheet's assistant coaches can update the app's (TBA = nobody). Downloadable as Excel.
- **Privates:** book 1-hour private lessons (coach, date, any start time on a 12-hour clock with AM/PM, court: the practice court by default), toggled **Team** (for one of the club's teams) or **Personal**. Each is checked against the schedule, so a court or coach that's busy then is flagged before and after booking. Privates show on the weekly court view. **Download every coach's privates** gives a spreadsheet with every coach and their team / personal counts, one list of all privates, and a sheet per coach. Coaches ask to change one of their privates (a scheduling admin approves it on Requests), but can **cancel** one of their own right away with no approval (Dec 2026): it comes off after an "are you sure", and the scheduling admins get an email. From 24 hours after the private ended, cancelling it is a request a scheduling admin has to approve (Dec 31, 2026). With no court picked (**Any open court**, the default; Dec 21, 2026) a private goes on Court 2 first, then the practice court, Courts 4, 5, 6, 3, and Courts 7 and 1 last. On **Requests**, a private request's court can be changed to any open one before approving; the coach's email says where it went.
- **Rooms** (Dec 2026): scheduling admins reserve the **small** or **big conference room** for any stretch of time (start and end in 5-minute steps, any length), who it's for and a note. A reservation that overlaps another in the same room is refused (and says if the other room is free); back to back is fine. The chosen day shows both rooms side by side, and the list below shows upcoming (or past) reservations, which can be cancelled. They show in a **Conference rooms** row under the practice court on the court view, and on the paper sheets' second page in weeks that have any (Dec 21, 2026). Reservations live in the **Rooms** sheet and stay off the schedule, court view, calendar and Google Calendar. Coaches (Dec 20, 2026) see the taken times and **send a request** instead; it goes to **Requests**, where approving it reserves the room (a request for a time that's since been taken can't be approved).
- **Coaches:** each coach's head and assistant teams, locals, no-dates, privates and full schedule, plus an `.ics` download for Google Calendar. A signed-in coach lands on their own page; their no-dates and times (every week, or specific dates; "can't" or "rather not") are added by a scheduling admin (Nov 2026). Coaches who aren't on a team yet (e.g. ones who only work programs) can be added to the roster here.
- **Importing the coaches' spreadsheet** adds what's new without overwriting what the club has: teams and coaches already here stay exactly as they are (names, coaches, ranks) and new ones are added. Everyone in the file gets the file's no-dates and wishlists, replacing their standing ones and anything from before these dates (a dated no-date from these dates on that a coach added in the app is kept); everyone else keeps theirs minus the old dates. Open days, closures and hand edits are combined; programs, tournaments and privates stay unless you tick *Also replace programs and tournaments* (an empty or missing sheet never wipes them).
- **Weekends, open days and school breaks:** weekends are open 9 AM–9 PM on every court and used only when the weekdays can't fit a practice (they cost more than every preference put together); the big family holidays (Thanksgiving and the day after, Christmas Eve and Day, New Year's Eve and Day, July 4th) are open days too, with no locals programs. The **Open days** tab changes a weekend's hours or courts, opens weekdays in 2-hour blocks for a school break (an all-open-days week gets no automatic practices), and **closes** any other day. Weekend days and times on a team's wishlist ("Sunday mornings") count on weekends.
- **Google Calendar** (Publish tab): push a published version to each team's, club's and program's Google Calendar. Preview shows every add, update and removal before anything is written; test mode sends it all to one throwaway calendar; events added by hand are never touched. Setup: [`docs/SETUP_CALENDAR.md`](docs/SETUP_CALENDAR.md).
- **Automatic calendar updates**: once turned on, the calendars follow the schedule on published dates every evening around 5 PM (a GitHub Actions job) and right after a request is approved. Setup: [`docs/SETUP_AUTOSYNC.md`](docs/SETUP_AUTOSYNC.md).
- **Problem reports**: crashes, failed saves and failed calendar syncs are logged under Access → Activity as Errors and emailed to the app admins (at most once an hour per problem).
- **Publish:** mark the schedule as sent to coaches. Rebuilds then keep practices where they were, and this page lists every practice that moved, appeared, disappeared or changed court since a published version, with the reason (a new no-date, a program on the court, a tournament…). **Print changes** gives a readable list **by day** (each day's changes by time; a practice moved to another day shows on both) or by week and team, one line per change with its reason (also as plain text to paste into an email, or CSV). **Restore this version** makes an older version the current schedule again, rebuilt around the current inputs: anything that can't happen any more is left out with a note, and restored practices that now break a rule are flagged on Review.
- **Two days in a row** (Nov 2026): every time a team practices on consecutive days is flagged, including ones placed by hand: in the warning box at the top, in Review (Medium; Low with a note when the team asked for both days, e.g. Tue/Wed), and with a red **2 days in a row** tag on both practices in the court view.
- **Coach schedules** (Nov 2026): every coach's sessions (their teams, as head or assistant, and the programs they work) are checked for what makes a week rough on them. High: two places at once, a late session the night before their tournament. Medium: a break between two sessions the same day, 4+ days in a row, a team practice Friday at 7:20. Low: changing courts between back-to-back sessions, 3+ late nights or 5+ days in a week. A week scoring 4+ (High 3, Medium 2, Low 1) is a **bad schedule**: the coach is listed in red at the top of Review → Coach schedules (worst first, with every flag underneath), and their page on the Coaches tab says so above their schedule. Thresholds are at the top of [`scheduler/coach_load.py`](scheduler/coach_load.py).
- **Review** (admins only): the practices-per-week grid (its title row stays put while you scroll), everything that differs from the ideal schedule, with the reason, plus a per-team count of the less-wanted spots (Court 2, 3:45, weekends, makeups, back-to-back days) for this schedule or every published version.
- **Inputs:** edit any table in place and re-run.
- **Exports:** an Excel workbook in the club's grid layout (template, one sheet per week, all bookings, review), and **Every team's dates** (scheduling admins only, Nov 2026): one row per team, girls then boys, each in pecking order, with every practice (time and court) and tournament date, tournament days circled (drawn circles in Excel; red-outlined cells in Google Sheets, which drops shapes), plus a sortable list.

Warnings (short practices, broken no-dates, double-booked coaches...) sit in one box at the top that can be collapsed. **Dark mode:** ⋮ (top right) → Settings → choose Dark; the court view, calendar and counts follow it (printouts stay light).

## Sign-in and roles

With Google sign-in set up (steps in [`docs/SETUP_LOGINS.md`](docs/SETUP_LOGINS.md)), only club accounts get in, and each person's role decides what they can change:

- **Coaches** see the whole schedule (with only the warnings about their own teams) and ask for changes: moves, extra practices, cancellations and privates, which a scheduling admin approves. Since Nov 2026 they don't set their own teams' preferences or no-dates; they tell a scheduling admin, who adds them. They can't see or change the Access tab.
- **Scheduling admins** edit everything on the schedule, rebuild and publish (and, next, approve coaches' change requests).
- **App admins** manage the **Access** tab (roles, linking logins to coach names, the activity log) and can **View as** any role to test it (while viewing as someone else, the Access tab is hidden just as it is for them; switch back to *Myself* to manage access).

Every role change and coach preference change is logged in the Access tab. Without sign-in configured, the app works as before: anyone with the link can do everything.

## Saving schedules permanently

Saved schedules go to a database when `DATABASE_URL` is set, and to a local SQLite file (`storage/`, git-ignored) otherwise. The local file is fine on your own computer, but on Streamlit Community Cloud it's wiped whenever the app restarts or redeploys. To keep schedules for good, connect a free Postgres database:

1. Create a free project at [supabase.com](https://supabase.com) (or [neon.tech](https://neon.tech)).
2. Copy its connection string. In Supabase: **Connect** → **Session pooler** → URI, with your database password filled in.
3. In Streamlit Community Cloud, go to your app's **Settings → Secrets** and add:

   ```toml
   DATABASE_URL = "postgresql://postgres.xxxx:YOUR-PASSWORD@aws-0-us-west-1.pooler.supabase.com:5432/postgres"
   APP_PASSWORD = "something-the-coaches-know"   # optional: asks for a password before showing anything
   ```

The table (`court_scheduler_projects`) is created automatically on first run, with row-level security turned on so Supabase's public API can't read it; only the app, connecting with the database password, can. Since saved schedules contain real coach data, also set `APP_PASSWORD` or make the Streamlit app private.

## Input spreadsheet

One `.xlsx` with these sheets. Download a blank template from the app's **Build** page, or see [`data/sample_input.xlsx`](data/sample_input.xlsx).

| Sheet | Columns |
|---|---|
| Teams | `team`, `club`, `age`, `head_coach` (girls teams can leave it blank: `18-Jordan` means Jordan), `assistants`, `start_date`, `priority` (optional 1–3), `weekend_only` (hard: `11/1 AM; 11/8 3PM`), `weekend_pref` (soft: `AM`, `Sat AM; Sun PM`), `late_ok` (`Yes` lets a 14s-and-under team practice at 7:20 when needed), `rank` (pecking order within the age group: `16-3` or `3`; blank = from the name, "Black" 1 and "Green" 2; files using the older `level` column still work), `practices` (a week; blank = 2) |
| Availability | one row per rule: `who` (team or coach), `type` (`No` or `Not preferred`), `days` (`Mon`, `Weekdays`), `dates` (`11/10-11/16`), `times` (`5:30`, `3:45`), `note` |
| Wishlist | `team`, `choice` (1 or 2), `days` (`Tue, Thu`; blank = any), `times` (`5:30, 7:20`) |
| Locals | `program`, `side` (`Girls` / `Boys`; blank = guessed from a name like "G HS L"), `days` (`Tue, Thu`), `time` (`5:30`, `3:45-7:20`, JumpStart `3:30` / `4:30`, weekend or break camp `9AM-11AM`, or its own hours like `1:30-4:30`), `courts` (`1-4`, `P` = practice court; blank until known), `coaches`, `on_site` (`No` for programs elsewhere), `dates` (optional, e.g. `11/02/2026-12/18/2026`), `skip` (single dates it doesn't run, e.g. `11/12; 11/26`). A one-off extra session is its own row with one date |
| Coaches | `coach`, `email`, `phone`, `note`: roster for coaches who aren't on a team yet |
| Weekends | open days in 2-hour blocks: `date` (a day or a range like `12/21-1/2`; a weekday listed here runs in blocks, for school breaks), `open` (`9AM-9PM`), `courts`, `group` + `required` (days in a required group: at least one gets used) |
| Closures | `date`, `reason` |
| Overrides | hand edits: `team`, `action` (`Add`, `Extra`, `Remove`, `Cancel`, `Usual`, `Hand only`), `date`, `days` (Usual: `Tue, Thu`), `time`, `court` (optional). `Hand only` (no team) makes that date's week hand-only: no practices but the ones placed by hand |
| Tournaments | `name`, `type` (`Local` or `Travel`), `start_date`, `end_date`, `club`, `ages` (`15-16`, `14U`), `teams` (optional: overrides club + ages), `program` (local: its coaches are busy), `courts` (local; blank = all), `coaches` (local: who's working it) |
| Privates | `coach`, `date`, `time` (any start, e.g. `4:15 PM`; 1-hour sessions), `court` (`P` = practice court, the default, or 1–7), `type` (`Team` / `Personal`), `team`, `player`, `note` |

Every field is forgiving: `Tuesdays and Thursdays`, `Tue/Thu`, `530pm` and `Nov 15-16` all work.

Coach names are matched exactly, so write each coach the same way everywhere. Two coaches who share a first name need different names: `Tyler` and `Tyler Lyons` are two different people. To add a last name later, change it in every place it appears (Teams, Availability, Locals).

> **Privacy:** real coach and team data should never be committed. `.gitignore` excludes everything in `data/` except the simulated sample.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
pytest              # checks every hard rule on solved schedules
```

## Project layout

```
app.py                  page setup; runs ui.main
ui/                     the Streamlit app (its __init__ docstring walks through a page run)
  main.py               one page run, top to bottom
  state.py              S: what this page run knows (inputs, dates, result, who's looking), per visitor
  setup.py              password / Google sign-in, the database, the club's Google account
  session.py            the club's one schedule and its runs of dates; autosave
  sidebar.py            who's signed in, View as, the admins' grouped menu
  nav.py                the sections, their order and who sees them
  style.py              the draft/published banner, menu and phone-only styles
  agenda.py             day-by-day lists (My schedule)
  build.py              these dates' inputs and settings; runs the solver when asked
  header.py             title, the coaches' section menu, draft/published banner, warnings
  flags.py              coverage flags (resolvable)
  dates.py              which dates the court view and calendar show (every date, preview)
  edits.py              hand edits, coaches' preferences, change requests (shared by several tabs)
  common.py             small shared helpers (wording, pickers, email)
  tabs/                 one module per section, each with render(): my_schedule, court_view,
                        calendar_view, edit, requests, programs, tournaments, open_days, privates,
                        coaches, pecking, build_page, publish, review, inputs, access
scheduler/              the scheduling engine, usable without Streamlit
  data.py               input tables, parsing, validation (clean), spreadsheet import/merge
  solver.py             two-stage CP-SAT scheduler (solve)
  config.py             courts, timeslots, 2-hour blocks, age rules, rule weights
  closures.py           the big family holidays (open days, no locals)
  simulate.py           a made-up club for demos and tests
  views.py              court grid, month calendar and printable pages (HTML)
  paper.py              the board-style printable court sheets
  export.py             Excel workbooks (full schedule, calendar, team dates) and .ics files
  storage.py            the club's schedule and its runs of dates, users, activity log, requests
                        (SQLite locally, Postgres via DATABASE_URL)
  access.py             roles: who can sign in and what they can change
  changes.py            published versions, what changed, per-team burden counts
  gcal.py               Google Calendar sync: events to send, preview, apply
  google.py             the club's Google connection (sign-in, tokens)
  mail.py               emails to coaches and admins
  pecking.py            read a pecking-order sheet and match it to the teams
  privates.py           private lessons: reading, conflict checks, per-coach spreadsheet
tests/                  hard rules, parsing, app flows (Streamlit AppTest), Google
docs/                   setup guides (sign-in, Google, calendars, automatic updates), the scheduling rules
                        (SCHEDULING_RULES.md) and screenshots
pyproject.toml          pytest and ruff (linter) settings
```

To change a section, open its file in `ui/tabs/`. Each tab's `render()` starts by
picking up the values it uses from `S` (e.g. `inp = S.inp`), so its dependencies are
listed at the top.

Checks before pushing: `pytest` and `ruff check .`

## Roadmap

- [x] Auto-schedule with locals, no-dates, holidays and preferences
- [x] Weekends, season start dates, assistants, ranked wishlists, coach double-ups
- [x] Court view, calendar view, coach view
- [x] Excel export, per-coach calendar files
- [x] Any date range; saved schedules that survive refreshes (Postgres via `DATABASE_URL`)
- [x] Google sign-in with coach / scheduling admin / app admin roles, View as, activity log
- [x] Coaches request changes (moves, extra practices, cancellations, privates) and a scheduling admin approves them, with the solver checking each change; nobody approves their own
- [x] Each private request is drawn on its week's court view for the admin (dashed), with any court or coach clash, and a taken court can be swapped for an open one
- [x] Requests can't ask for a time the team already practices or a court that's taken; admins can remove a pending request without emailing anyone and clear the decided history
- [x] Requests can ask for a court; the Requests tab draws each move or extra practice on its week's court view, and approving puts it on an open court without moving anything already there
- [x] Email notifications for new requests and decisions (connected Google account, `docs/SETUP_GOOGLE.md`)
- [x] Google Calendar sync of published schedules (team, club and program calendars; test mode and preview)
- [ ] Monthly prompt for coaches to submit next month's no-dates
- [x] Local and travel tournaments, court quality ranking
- [x] Published versions, stable rebuilds, a "what changed" list and restoring an older version
