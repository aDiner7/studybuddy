# DESIGN.md — the StudyBuddy dashboard

The visual world of the dashboard, settled 2026-09-13: the hosted one
(`src/studybuddy_server/dashboard.py`, `src/studybuddy_server/static/studybuddy.css`)
and the local build (`scripts/build_dashboard.py`, whose appended skin
block carries the same rules over the older markup). The mocks it was
built from are the "StudyBuddy Dashboard" design canvas
(https://claude.ai/code/artifact/1b6db2f7-36c1-4e94-8f92-d7ae0b7bb4df),
working files under `design/dashboard/` (the seeded canvas page is not tracked).

## The idea

A student opens this page on the way to class. It is read, not operated:
scan for the next thing, see what was written overnight, see what is due.
The page is a well-set document, not a control panel. Structure comes from
spacing, hairlines and two type weights (and 500 for the serif's display lines). Nothing sits in a box.

## Rules

- **No containers.** No cards, no panels, no nested surfaces, no drawn
  borders around groups. A section is a heading on a rule, then rows
  separated by hairlines. The only filled blocks are a class in the week
  grid and a deadline, because those are things that occupy time.
  Since 2026-09-29 the next-class band is rounded (14px) and the current
  sidebar row sits on the wash (the sky-blue blend).
- **Ground.** Warm off-white `#faf9f6` by default; one flat dark `#151514`.
  Never black, never a second dark shade for "surface".
- **Ink and its opacities.** Text is `--ink`, secondary text is `--dim`
  (ink at 64%, 60% in dark: 5.1:1 and 6.1:1 on the ground), tertiary is
  `--faint` (50%, 45% in dark). Grey is never a colour of its own (contrast
  pass, 2026-09-25).
- **`--faint` is below AA: 3.3:1 on the light ground, 4.0:1 on the dark.**
  It is for marks (rules, dots, chevrons, placeholders) and text nobody needs
  to read. A label, a heading or a hint someone reads is `--dim`, the AA
  floor here: the Today card's Due and Do next, the rail's Classes, the
  footer and the flashcard hint moved there on 2026-10-08 (axe, page map
  2026-10-07). On the site skin `--faint` is white at 48%, 4.9:1 on black,
  since the setup footer sits in it.
- **One accent: light blue.** `#1e88d0` (`#7cc4ff` in dark) for links, the
  current tab, today's column and the GPA figures. Ari chose green
  `#1a7a4a` for the marketing page on 2026-09-13 after blue, sea and coral,
  then the same evening replaced it with this sky blue, picked from five
  blues. It is 3.6:1 as text on the cream ground, so since 2026-09-25 every
  word in the accent's colour (links, the Ask button, a heading's link) is
  `--accent-ink` (5.1:1), and the filled buttons are `--accent-ink` under
  ground-coloured text; `--accent` stays for marks: the current tab's edge,
  focus rings, the selection. The grades' clear tone stays green
  (`--clear`): blue means "act", green means "fine". Course tint 1 was
  moved toward indigo so a class block and a link do not share a hue.
- **Red is a deadline.** `--red` on the day and the title of anything due
  in the next two days; brass for the rest of the week. Red appears
  nowhere else except the alarm note.
- **Courses are colour, in their blocks.** Each course has one of eight
  tints (`--c1`..`--c8`, hashed from the code), richer since the colour
  pass of 2026-09-13. A class is a block in its tint (13% wash, 3px edge)
  wherever it occupies time: Today and the week. In lists it is a 7px dot
  before an ink name. The next class's heading takes its course's tint,
  the one large colour moment on the page, as TEXT in `--c<n>-ink`: the
  tint darkened to 4.5:1 on its own band in light (the dark tints already
  pass), because amber, orange, green and cyan fell to 2.1-2.9:1.
- **Life without boxes.** The ground is one flat colour and nothing
  else (Ari, 2026-09-13: no gradient, and no tint from the next class
  either; both were tried and turned down. A picture behind the next
  class was tried on 2026-09-23 and taken away on 2026-09-24, see
  `decisions/2026-09-24-today-drops-the-picture.md`). The accent sits under the current tab and
  on the GPA figures, A and B grades in the clear tone and D and F in
  red, a hover wash on rows, 180ms colour transitions. No shadows, no
  gradients on elements.
- **One band.** The next class is the single filled band on the page:
  its course's tint at 14% with a 4px edge, the name at 2.75rem in the
  tint. It is the thing you came for, so it gets the one loud surface.
  Since the redesign of 2026-09-25 it says "in 40 min" when the class is
  today, and on a desktop its right column is the summary of that class's
  last session with "Read notes". The two counts under it are gone: Needs
  you says the same thing with the titles
  (`decisions/2026-09-25-today-redesign.md`).
- **Pills for state only.** The deadline countdown ("in 2 days") and a
  mail category are filled pills in red, brass or the brass wash. Nothing
  else is a pill. The countdown carries a clock and "Draft ready" a check
  (2026-09-25), so the colour is never the only signal; text on a pill is
  `--ground`, never white, which vanished on dark brass (1.8:1).
- **The nav is a rail** down the left edge of a desktop screen (2026-09-16,
  after Canvas): the brand at its top, each section an outline icon over
  its name, Settings pinned at its foot, a hairline on its right; the
  current one is ink and 600 with the accent on its left edge. On a phone
  the sections are a bottom bar of the same icons and Settings is the gear
  at the top right. The date sits alone on the page's top line, except on
  Today, where the masthead carries it. **Superseded on a desktop
  2026-09-29** (`decisions/2026-09-29-the-dashboard-takes-the-sky-blue-blend.md`):
  the rail is a 232px text sidebar, icon beside name, the current row on
  the wash, and "Classes" under the sections, each opening Notes filtered.
  **Superseded again 2026-09-29** (`decisions/2026-09-29-classes-hold-everything.md`):
  the nav is Today, Assignments (the due list across every class, no tabs,
  since `decisions/2026-09-29-assignments-replaces-all-classes.md`),
  "Classes" and each class, then Status; Feedback and Settings at the foot, and for an admin a link to `/admin` after Settings. A class is its course's dot
  and its name from 1100px, the dot over a short code ("BIO") on the 80px
  rail.
  **The phone bar, 2026-09-29** (`decisions/2026-09-29-one-classes-icon-on-the-phone.md`):
  Today, Assignments, Inbox, Classes (and Status while it is not shelved), no sideways scroll.
  **Earn, 2026-09-30** (`decisions/2026-09-30-earn-is-its-own-tab-and-an-ended-account-is-prompted-on-every-tab.md`):
  the referral page is a tab, above Settings at the rail's foot and in the phone's menu, never in the bar
  (`decisions/2026-10-02-earn-sits-above-settings.md`);
  one sheet under the page's name, a Settings section's sheet and pills. An ended account's prompt (`.ended`) sits
  above every tab in the alarm's colours, the words and one solid button.
  **A floating pill, 2026-09-29** (`decisions/2026-09-29-the-phone-bar-is-a-floating-pill.md`):
  over the page, no blur, icons only, the current one in a pill of its own;
  Classes grows a panel of the classes above the pill.
  **Icons alone, 2026-09-30** (`decisions/2026-09-30-the-phone-bar-is-icons-alone-and-the-page-names-itself.md`):
  no tab is named in the bar; on a phone the page says its own name at its
  top (serif, 2rem): Today's `.phh`, and the headings Assignments, the Inbox
  and Earn already carry. A laptop's rail names the page, so the page does not.
- **Type.** Inter everywhere (self-hosted, SIL OFL; the system sans is the
  fallback). Two weights,
  400 and 600. Sizes: 13, 15, 17, 20, 28, 40px (in rem off `--type`).
  Tabular numerals on the body. Monospace nowhere on the dashboard except
  a run's state and time on Today (2026-09-29). The serif (Source Serif 4,
  self-hosted, SIL OFL; since 2026-09-29 Claude.ai's pairing in free faces,
  replacing New York and SF) sets the display lines: a tab's title line (Today's
  date, "Assignments", "Notes", "Review", Status's GPA sentence,
  2026-09-25), and since 2026-09-29 the brand, section headings and the
  next class's name, at 500: the one weight outside 400 and 600, and
  only in the serif. Body text never.
- **No eyebrows.** Nothing small and uppercase sits above a heading. The
  heading carries its own weight; a qualifier goes after it, in dim.
- **Empty states collapse.** "Nothing on today." is one dim line under
  the rule, not a box holding space.
- **Motion** (2026-09-29, `decisions/2026-09-29-no-motion-on-frequent-actions.md`):
  only for one-off moments, opacity and transform, at most 250 ms: Done's
  check and the line's fade, the Inbox number, Saved, the switch, the
  shake, the tooltip, the study-day check, the chevron lean. What is
  clicked often (tabs, Settings, menus, labels, folds) happens at once.
  A running item's mark in Runs turns. All of it only under no-preference.
  **The chosen pill slides, 2026-09-30** (`decisions/2026-09-30-the-chosen-pill-slides.md`):
  where a pill marks one choice of several (`.ibf`, `.seg`, a class's `.ftabs` on a laptop, the phone's `.tabs`)
  its ground, a `.slide` the script places, moves to the new choice in 150 ms,
  transform and width (the one exception to "opacity and transform"); the
  words and the page still change at once, and it never moves on load or resize.
  **Setup hands over through a thinking line, 2026-10-01**
  (`decisions/2026-10-01-setup-hands-over-to-today-through-a-thinking-line.md`):
  once, when the student leaves the wizard for Today, one dim line with a 2 s shimmer (`.t-think`) changes
  twice over five seconds before Today opens; the swap is opacity and transform
  at 150 ms, no blur, and the shimmer's loop is the exception, as Runs' mark is.
  **The classes fold, 2026-10-01** (`decisions/2026-10-01-the-classes-fold-in-the-sidebar.md`):
  in the sidebar from 1100px "Classes" is a head with a chevron and the class rows fold under it, open on load;
  the panel's grid row and the rows' fade take 250 ms and the chevron flips (the second exception, the one
  fold that moves), no blur. The rail and the phone's bar never fold.

- **Today in two columns** (2026-09-29, `decisions/2026-09-29-today-in-two-columns.md`):
  the band centred on the next class, own event or deadline, with a class's
  last-lecture summary under it; Your day vertical on the left; on the right,
  Ready for you and Assignments as bordered cards (1px rule, 14px radius),
  the one exception to "No containers". The Inbox and Agent work cards left
  Today on 2026-09-29 (`decisions/2026-09-29-inbox-and-agent-work-leave-today.md`). Supersedes the band,
  `.day` and the Today order described below where they differ.

- **Settings looks like Claude's settings** (2026-09-29, `decisions/2026-09-29-settings-after-claudes-settings.md`):
  each section a sheet of rows, name left and control right; the theme a segmented control.

- **A class's tabs are soft sheets** (2026-09-29, `decisions/2026-09-29-a-class-is-soft-sheets.md`):
  every tab of a class, and the phone's Classes list, as the Assignments sheets.
  **Dated lists, 2026-09-30** (`decisions/2026-09-30-a-class-is-dated-lists.md`):
  Lecture notes, Week summaries, Quizzes and Mock exams follow Assignments (no
  sheet, the when on the left, one row a thing). Flashcards followed the same
  day (`decisions/2026-09-30-the-flashcards-tab-is-a-dated-list.md`): a deck's
  when is its state, Due today or Not due.
  The class's tabs are a pill bar on a laptop and a dropdown on a phone, and
  Assignments has no status filter.

- **The Inbox is soft sheets** (2026-09-29, `decisions/2026-09-29-the-inbox-is-soft-sheets.md`):
  each section a sheet, rows as on Assignments with their own icons.
  **One sheet, 2026-09-30** (`decisions/2026-09-30-one-inbox.md`): the sections
  merged into one list; each row keeps its source's icon and says in words
  where it is from (From StudyBuddy / From Canvas / From email), then who and when.
  **A dense list, 2026-09-30** (`decisions/2026-09-30-the-inbox-is-a-dense-list.md`):
  supersedes the sheet. Full width, one line per item on a laptop, warnings a
  strip on top, Today / Yesterday / Earlier, and All / StudyBuddy / Canvas / Email
  tabs as a segmented control.

- **Upload** (2026-09-30, `decisions/2026-09-30-upload-is-a-page.md`): a page after Inbox, its icon a plus,
  a fifth icon in the phone's pill. One soft sheet (28px, Today's tokens) is the way in and the page's one
  surface: drop or choose files on the left, paste on the right. After an upload the sheet is "Is this
  right?": a row per file, its kind, class and day as pill controls (`.chip`; the class wears its course's
  dot, brass "Which class?" when StudyBuddy could not tell), one dim line of why. On a phone a row is the name
  and the guess in words, the controls behind its chevron. Uploaded is the Inbox's dense list with one
  Change per lecture. The only solid buttons are Choose files, File and Save.
  Since slice 2 (`decisions/2026-09-30-a-deck-or-a-reading-is-the-students-own-material.md`) a third kind,
  Slides or reading, with a screen for its icon and a Slides tab; it has a class and no day.

- **Careers' tabs** (2026-10-20, `decisions/2026-10-20-careers-has-applications-people-and-companies-tabs.md`): Jobs,
  Applications, People and Companies as a segmented control under the heading (`.ctabs`: the wash, the current tab
  on the ground with a hairline shadow). Each tab is a focus queue. An application's status is a select and Save in
  its record (`.cstatus`), with "You set this." or "From your mail." beside it.
- **Careers is a focus queue** (2026-10-20, `decisions/2026-10-20-careers-is-a-focus-queue.md`): the one page that
  breaks the no-boxes rule. Under the head a pipeline bar: a count per group over a 3px rule in the group's colour
  (brass Needs you, `--c7` Finn is working, the accent Worth a look, the clear tone Sent). On a laptop `#careers` fills
  the window below the date line; the queue (`.csplit`) scrolls on its own and the record (`.cpane`, sticky, at most
  the queue's height) scrolls beside it, its step bar (`.cact`) sticky at its foot. A row is the company's mark
  (`.cmk`, its initial in `--ground` on one of the eight tints, hashed from the name), the name in 600, the role and
  place in `--dim`, the state after a dot in its colour. A record opens on `.csteps`: six labels on 3px rules, done in
  the clear tone, the waiting one in the accent. The rows' grid is `grid-auto-rows:max-content`, since the pane spans
  them all.
- **Careers is a list and a reading pane** (2026-10-02, `decisions/2026-10-02-careers-is-a-list-and-a-reading-pane.md`):
  a page of its own address in the dashboard's frame (`dashboard.shell`, the rail as links). The jobs are the
  Inbox's rows (`a.cj`), grouped by what the student does next, each with its state in a few words: green for
  Ready to send, brass for Check this, never a pill. Everything about a job is a pane beside the list (`.cpane`,
  Today's sheet, sticky), shown for the job the address's fragment names (`.cjob:target`); under 1100px the list
  is alone and a picked job takes the screen. It is the one exception to "a thing opens in place": a job is
  compared and acted on over days, so its list stays in view. The set-up is one line above the jobs
  (`details.cline`) that opens on a sheet of four folds (`.csetup`, `.cset`), each a round icon, a heading over
  a line of where it stands, and what waits on the student in brass (`.cflag`); a fold's form is Settings'
  rows, a choice of a few is pills
  (`decisions/2026-10-02-careers-set-up-opens-above-the-jobs.md`, which moved it from under the jobs). The
  only solid buttons are a pane's next step (Open Claude with it), a fold's Save, Add under Paste a
  posting, and a verdict once it is given.

- **A piece of work reads in the dashboard's frame** (2026-10-07, PR 148): a draft, a chapter's notes, a mock
  paper and the editor (`/work/<id>`, `/exam/<id>`, `/work/<id>/edit`) open in `dashboard.shell`, the rail as
  links with the work's class the current row. The title once in the serif (`.pagehead`), the class and kind in
  dim under it; the body through the Classes reader (`dashboard.work_body`): diagrams as pictures, a chapter's
  quiz as the self-test, a mock paper's answer key under it, an undrawn diagram in a draft or paper as its
  source. A mock paper's questions are hairline rows (`.marks`). The rules sit under `.work` in studybuddy.css.

- **The admin pages are plain, in groups** (2026-10-02, `decisions/2026-10-02-the-admin-pages-are-redrawn.md`):
  outside the dashboard's frame, no sheet and no rail (`.adm`, `admin.py`). Every page opens on one row of links
  (`.admnav`), the current one on the wash. The counts are figures over their names (`.admfig`), never tiles; the
  funnel is one dim line. The accounts are a table drawn as the Inbox's dense list (`table.admlist`), its filters the
  Inbox's pill bar as links (`.admshow`), why an account needs a look in brass under its email (`.why`); under
  1100px the counts and the last sign-in drop away, and under 700px a row is the email and the plan. One message box under the list, the second button quiet. An account's
  facts and its actions are three columns each (`.admcols`), and Delete sits alone under a rule (`.admdel`), its
  button the page's one red word.

- **Assignments are soft sheets** (2026-09-29, `decisions/2026-09-29-assignments-are-soft-sheets.md`):
  the Assignments list takes Today's sheets, one per group, rows as on Today.
  **A dated list, 2026-09-30** (`decisions/2026-09-30-assignments-as-a-dated-list.md`):
  supersedes the sheets. Full width, one line per deadline, the date and its
  countdown on the left in the deadline colour, the draft's state as a short
  label, and All / Draft ready / Staged / Not staged tabs.

- **Today leads with what to do** (2026-09-30, `decisions/2026-09-30-today-leads-with-what-to-do.md`):
  two cards on top (whatever comes next on the calendar, then Do next), the
  day's timeline down the left, and one sheet on the right holding Needs you,
  Study today and Last night as short lists in the Inbox's manner. No date
  headline or greeting. Supersedes the band, Ready for you and the
  Assignments box described below.
  **What the agent did, 2026-10-02** (`decisions/2026-10-02-what-the-agent-did-is-a-fold-on-today.md`):
  Last night is a fold named for the student's agent (`details.tdid`), closed on its count and when; open, the
  agent's sentence and Needs you's rows, one button each. The chevron turns at once.

- **Your day as the mockup drew it** (2026-09-29, `decisions/2026-09-29-your-day-as-the-mockup-drew-it.md`):
  the date in a small ink circle, weekday beside it; soft tinted blocks with a
  coloured left edge; a red now-line; the hour grid on a phone too.
  Supersedes "Your day's header" below and the Google Calendar blocks.

- **Today's blocks are soft sheets** (2026-09-29, `decisions/2026-09-29-todays-blocks-are-soft-sheets.md`):
  each block on Today is a 28px sheet a shade off the ground with a hairline,
  a lit top edge and a soft shadow, the band lit by its own tint; rows take a
  round icon and a hover wash, buttons are pills, the first solid ink. On
  Today only, this overrides "No shadows, no gradients" and the 1px-rule
  cards above.

- **Your day's header** (2026-09-29, `decisions/2026-09-29-your-day-looks-like-google-calendar.md`):
  the day's short name, small and uppercase, over its date in a filled
  circle at weight 500 in the sans, as Google Calendar draws it. It is the
  one exception to "No eyebrows" and to 500 being the serif's alone.

## Components

- `.rail`: the brand, the `.tabs` box of section buttons (`.pgbtn`, icon
  over name), Settings last. `.top`: the date line.
- `.shead`: section heading with a dim note or link at the right, on a rule.
- `.hello`: Today's masthead (2026-09-25): `.mastdate`, the date at 44px
  in the serif (the title line; see Type); `.hi`, "Welcome back, <first
  name>. <term>." in dim under it. The top line's date hides on Today.
- `.lead`: Today's heading block. `h1` is the next class; `.nextmeta` is
  "Next class · when · hours · room · in 40 min / in n days"; `.lastcls`
  is the summary of its last session, the band's right column on a
  desktop and under the class on a phone.
- `.day`: Your day on a desktop (2026-09-25): an hour label per hour, then an
  `ol.lane` of the day's classes and the student's own events as tinted
  blocks and an `ol.dls` of deadline marks, on a grid of quarter hours
  from 08:00 (earlier if the day is) to 21:00, or later to the hour a class
  ends in (rounded up) or that holds a deadline's quarter, at most midnight. The CSP allows no inline style, so
  the window's length is a class, `.h<hours>` (13 to 24), and each item is
  placed by class: `.s<n>` its first quarter, `.d<n>` its span. A deadline
  A deadline sits at its due time, not the midnight its all-day event
  starts at, and never opens the window early; a block's name wraps between
  words to two lines. Since 2026-09-29 the day runs down the page: an event
  under an hour is `.blk.pin`, its name and time on one line; deadlines
  sharing a quarter share one `.dl` tag; overlapping events share the lane
  (`.lw<n> .lx<i>`). `.nowat` is the now dot and its line, drawn behind the
  blocks. The grid shows at every width; the `#today` rows are hidden.
- `.need`: a row of Needs you (2026-09-25): when in words with a clock
  (red within two days, brass this week), the title, the course with its
  dot and the points, the draft's state (a check and "Draft ready", or
  why not), and two links at most: the draft and the Canvas page. The
  three soonest things owed in seven days; Assignments has the rest.
- `#ready` (2026-09-29): Ready for you, one `.row.rdy` per thing only the
  student can finish (a draft not handed in, one row per exam's newest
  mock paper), its title, course, kind and when, and one Open.
  `.examcd` is the next exam within its paper's lead time, under the band.
  (`#runs`, Agent work, was deleted on 2026-09-29.)
- `.rcl` (2026-09-29, classes hold everything): a class in the nav,
  `label.pgbtn.rcl.k<k>` for the class page's radio with
  `data-rail='clf-assignments cl-<k>'`; `.cdot` its dot, `.cn` the short
  code, `.cfull` the name. The class picked is ink and 600, with the
  accent edge on the rail and the wash in the sidebar.
- `section[data-page=classes]` (2026-09-29): the class page. `.pagehead`
  has an `h1` of `.ph` spans (Assignments across every class, each class) and a `.fl` line
  per tab, the picked ones shown. `.folders` holds the six tab labels,
  each with a `.fcount` per class, and the order control. Then `#cl` holds
  `#due` (Assignments), `#nt` (Lecture notes, Week summaries) and `#rv`
  (Flashcards, Quizzes, Mock exams). The radios `clf-*`, `cl-*` and
  `cl-sort` sit before the nav.
- `form.chat`: the chat box under the band, one field and a button named
  for the student's agent (2026-09-16). The script hands the text to that
  agent: a Claude or ChatGPT chat opened with it (Muse retired 2026-10-03).
  Until an agent holds a grant the section is one dim line to the setup
  step instead of a form.
- `.crow`: when · what · where. `.drow` is the deadline variant (red).
- `.row`: course (dot) · what · links. Assignments adds the date column
  and `.cd`, the spelled countdown.
- `.wk .wkgrid`: hours column plus seven `.dayrow`s, each a subgrid of
  `.dname`, `.dlane` (deadlines, `.chip`) and `.dcol` (13px quarter-hour
  rows from 08:00 to 21:00; `.blk.s<n>.d<k>` places a class). Under 900px
  the same markup is a list of days.
- `.course`, `.srow`, `.settings label`: two-column hairline rows.
- `.pagehead` (2026-09-25): a tab's title, `h1` in the serif, and one dim
  line of where things stand ("7 open. 3 due in the next 7 days, 1 draft
  ready."). Assignments has it; Status's `.gpa h1` is the same type.
- `.railed .grp` (2026-09-25): a list in groups under an `h2.grph` with
  a dim note. Lecture notes, Week summaries and Quizzes group by week ("This week",
  "Week of 14 Sep", then "Week 4 · 3 chapters"), each row dated by the day
  it was written, a new one marked "New"; a past week is `.older` and
  Lecture notes hides its excerpts. The class radios filter inside the groups and hide
  an empty one; the order control flips the weeks and their rows, the
  heading staying on top. On Mock exams the next exam ahead is `.wk.next`:
  its title larger in its course's ink, a countdown pill under its date.
- `#due .grp` (2026-09-25): Assignments in two groups, "Next 7 days" (the
  countdown's window) and "Later", each an `h2.grph` with its count. Later
  rows are `.row.later`: compact, no state line. The class radios reach
  rows inside the groups, and a group with nothing for the class picked
  hides.
- `.srow` on Status (2026-09-25): the letter large over the score
  (`.g b`, `.g span`); `.gbar`, the score on 50 columns from 50% to 100%,
  a quiet line at the letter's floor and the next letter named at its
  floor, grey when the class is not counted; the attendance word with a
  check or a warning, and `.dots`, one per absence the syllabus allows,
  the estimate used filled, `+n` past it. Bar and dots are `aria-hidden`:
  the words carry the same facts. No forecast, no "what would move it".

## What is deliberately absent

Cards, section-number chips, gradient fills, glow lines, coloured left
borders wider than 3px on anything but a block, grain, backdrop blur,
segmented controls, stat tiles.
Where a dated rule above or below makes an exception, it wins: Today's and the
wizard's soft sheets, Settings' segmented theme, the chosen pill, and the site's
sky, grain and glass (The sign-up flow on the site, below).

## The setup page

The dashboard's shape, since the redesign of 2026-09-13 (late): the brand
line on top with the account and its state at the right where the
dashboard keeps the date; "Set up StudyBuddy" as a heading on a rule with
"Step n of N" at its right. One step per page (decision 2026-09-28): the
page is the first step the account has not passed (Canvas, the free week
when billing is on, the calendar feed, an agent), a hairline row with a
24px mark and its heading at 28px with its action under it. Only the
second page carries a done row above it, Canvas with the classes it
found behind a filled check. Once Canvas is linked a quiet "Open your
dashboard" link sits under the step. The options (Google, recordings, the
plan) are Settings rows, not setup. Every URL and prompt sits in a copy
field with a Copy button (studybuddy.js); the long prompts and the three rules
fold behind a plus. The dashboard's footer closes the page: Privacy,
Terms, Sign out.
The code lives in `onboarding.py`, the rules under `.setup` in studybuddy.css.

**Since then** (newest last; each supersedes the text above where they differ):
- **The wizard** (2026-09-30): one centred soft sheet (Today's `--sheet` tokens) per step, the
  steps as a progress line across the top, headings in the serif, buttons pills with the main one
  in solid ink, choices as tiles (`.wizard` in studybuddy.css). Settings' rows reuse the blocks inside
  `.setup` and keep their own look.
- **On the agent path** (2026-10-02) the steps are Canvas, Add StudyBuddy, Your agent (Meet Finn). Added
  from the site, Add StudyBuddy stays in the count, ticked, once the agent calls (2026-10-08), so the
  count never shrinks; set up from inside Claude it is Canvas and Your agent.
- **Meet Finn asks for the Instagram follow first** (2026-10-06, 2026-10-08): "Follow StudyBuddy on
  Instagram", the Follow button, a labelled handle field marked red when refused, and "If you don't
  follow @<handle>, or unfollow later, you lose access to StudyBuddy." No Skip while no handle is given or
  stored.
- **Replay setup** (2026-10-08) shows every step at once with its title and the page's heading, a
  done step's Continue still a filled button (`.wizard.replay`).
- **On the site the flow wears the landing page** (2026-10-08): see The sign-up flow on the site.
  Inside Claude the wizard keeps this look and the student's theme.

## The connector pages

The consent screen an agent opens when the student adds StudyBuddy, the
handoff back, and the refusal (`connect.py`, the rules under `.connect`).
The brand alone on its top line, one 30rem column, the question as the
headline at 40px, the lede in dim, then what the agent reads, writes and
never sees as three hairline rows with the verb in ink. One filled accent
button named for the agent, Cancel as text beside it, the account in
faint under them, Privacy and Terms at the foot. Nothing else: no card,
no logo lockup, no permission checkboxes.
Since 2026-10-08 these pages wear the site's look (below): the one button is
the white pill, not the accent.

## The sign-up flow on the site (2026-10-08)

`decisions/2026-10-08-the-sign-up-flow-wears-the-landing-page.md`, chosen as
option E of the "StudyBuddy Unified Style" canvas. Every page a student meets on
the site between the landing page and Claude wears the landing page: sign up,
the setup wizard and its handover, the connector consent screen, its hand-back
and refusal, the signed-in page and /open.

- **Always black**, whatever the student's saved theme (the root is
  `data-theme=dark`); the text size is kept.
- **The landing page's sky** behind the top 760px, `site.css` `.sky` stop for
  stop (a test holds them equal), its grain at 18% in overlay, and the
  landing page's fade into black from 580px.
- **Type**: Inter throughout; headings at 400, 2.5rem, tracking -.03em. No
  serif in the flow.
- **The sheet** is the landing page's screenshot frame: dark glass
  (`rgba(20,20,22,.7)`), a 14% white edge, 20px radius, an 8px backdrop blur.
- **Buttons**: the page's main one a white pill with black words, the rest
  outlined pills; fields are pills on the glass.
- **"Step n of N"** is the landing page's tag, centred above the sheet.
- **The Instagram follow** on Meet Finn is drawn as the member card: the
  navy gradient, a 28% sky edge.
- **The signed-in page**: one white "Open your StudyBuddy page", then the account
  as rows on hairlines: Download, Sign out, Delete my account in red.

The code: `static/skin.css`, every rule under `html[data-skin=site]`, which
`_page(skin=True)` and `_handoff` set in app.py; setup sets it unless the
request carries the in-Claude header. The page's content is unchanged; only
the signed-in page's markup moved to rows.

## The tabs, ported from the local build (2026-09-13, evening)

Ari: "the web app's dashboard doesn't match the artifact's in design and
some core functionality". So the hosted tabs took the local build's
structure, tab by tab, keeping what the hosted one does better (Written
overnight, Due this week, Settings, the draft links, the flashcards):

- **The class rail** (`_rail`): All, then every course with its dot and
  count, 250px on Assignments, Review and Classes. Radio buttons
  the stylesheet reads by slot (`k1` to `k8`), so it filters without a
  script under the strict CSP. Under 900px it is one button naming the
  class chosen ("All classes · 12") with the same labels as a menu
  behind it; a pick or a tap outside closes the menu (2026-09-14).
- **There is no Week tab** (2026-09-14). The week is the student's
  calendar, through the feed or the Google mirror; Today's schedule heading
  links to Google Calendar's week view.
- **Assignments**: countdown pill under the date, the title in the tier's
  tone, the draft's state in a line (ready, staged for the night, nothing
  to hand in, not staged yet), the course, then due time, points and three
  links only: the Doc, "on Canvas", and "start with <agent>" by the
  student's Settings choice (a Claude or ChatGPT chat prefilled to use the
  connector). Since 2026-09-25 under a serif title and in two groups, "Next 7
  days" and "Later" (see `#due .grp`).
- **Folders** (`_folders`, 2026-09-17): Notes and Review each open on a
  row of folder labels under the heading, the open one underlined in ink
  with its count beside it. Radio buttons before the railed block, each
  folder its own `.list`, the stylesheet shows one; the class rail is
  shared and every count in it is rendered once per folder (`.fn`), the
  open folder's shown. Under 900px the row scrolls sideways.
- **Review** is three folders: *Exams*, the mock papers dated; *Quizzes*,
  every chapter's quiz by week with the week in the left column and the
  quiz behind "Show quiz · n", this week's first and nothing cleared on
  Monday; *Flashcards*, every lecture's deck, the ones with cards due first
  ("12 cards · 3 due", "Review now" and "All 12"; a deck with none due
  keeps its row with "Go through", 2026-09-30), and the Anki export
  beneath. "Review now" opens `/review`, one card as
  one soft sheet (`.fc`, 2026-09-30,
  `decisions/2026-09-30-a-flashcard-is-one-soft-sheet.md`): `.fctop` the
  way back and the place, `.fcbar` a progress line, `.fcsheet` with
  `.fcfrom`, the question `.fcq` in the serif (`.long` as text), choices
  `.fccs`, and the answer `.fca` under a rule once `.fcd` is open; then
  the grades `.fcg`, each naming when the card returns, and `.fcno`,
  "Can't answer this". Nothing fades: Show answer is pressed every card. Quizzes opens unless a paper's exam is
  within seven days, then Exams.
- **Notes** is two folders. *Lecture notes* is the library: every chapter
  newest first with its
  week, its excerpt, the accent Transcribed tag after its title when it was written
  from the student's recording (2026-10-01), and three links only: its Doc, its quiz Doc, and the
  notes readable in place behind "Read notes" (the diagram first, then the
  prose, then the quiz as a self-test; a diagram is fetched from
  `/diagram/<hash>.png` when the reader opens, never inlined). A control
  flips the order, and a course's tab offers every chapter as one
  document (`/course/<code>.pdf`, and the Google Doc the mirror keeps
  under `course_docs` when the student connected Google). *Week
  summaries* is the lectures of each week as one document per course,
  newest first, one "Read the week" control that opens the week in place
  as a chapter's "Read notes" does (2026-10-01; it was a link to a page of
  its own, which wore the machine's palette; the PDF and DOCX routes stay).
  The syllabus facts moved under Settings and the extraction's flags left
  the page.
- **Weekend review** on Today is a pointer: one row per course with the
  week's chapters and a question count and a "review" link that opens
  the Review tab on its Quizzes folder and that course. The questions
  are never listed on Today (2026-09-13: 204 of them were), and the
  flashcard count is Review's folder, not Today's.
- **School mail** sits on Today under Runs since 2026-09-29; before that, in the aside under Written overnight
  (2026-09-25): the agent's report, labelled as such, sender and date, subject and
  the agent's line, Open and "Ask <agent>", which hands the proposed task
  to the student's agent.
- **Status** names the professor under each class, linked to the address
  when the syllabus gives exactly one on a campus domain for a Canvas
  teacher: the connector's own gate (`tools.get_courses`), so the page
  never shows an address the agent may not.
- **Settings** is the rail's last button, pinned at its foot on a desktop
  and the gear at the top right on a phone (2026-09-16). It sat behind a
  three-line menu button from 2026-09-14 until then; Status went into
  that menu the same afternoon and came back out the same day.
- **The theme** is chosen on Settings alone, System / Light / Dark; the
  select applies at once and the form's save keeps it. The header switch
  of 2026-09-13 was removed the next day.
- **Today** (redesign 2026-09-25): the masthead, the band (the next class
  and its last session), the notes and offers, Your day, then Needs you
  beside Written overnight and School mail; Weekend review last. Since
  2026-09-29 one column: Needs you, Runs, School mail.
- **One document, switched in the browser** (2026-09-13, "why does it
  take so long to navigate"): every tab is rendered into the page and a
  radio button the stylesheet reads shows one; the nav and the "open",
  "All assignments" and "Quiz" links are labels for those radios. A tab
  change costs nothing; `?tab=` still deep-links and the script keeps the
  address and aria-current in step. The load itself fetches the calendar,
  the assignment snapshot and the notes once and shares them.

## Today in Claude on glass (2026-11-04)

`decisions/2026-11-04-today-in-claude-sits-on-glass-over-the-coast.md`. Inside Claude only, the page sits on one of four
coastline pictures picked by the viewer's clock (`static/sky/`), under always-dark glass after the Swift panel: black
under a 30 px blur, a lit top edge, 28 px corners. On a laptop the rail is a centred pill at the top and the page is
centred under it, up to 1180 wide; the classes and the menu drop down from the pill. Every rule starts `html[data-sky`.

## StudyBuddy for Mac (2026-11-02, shelved 2026-11-04)

`decisions/2026-11-02-coast-for-mac-is-a-panel-a-window-and-explain.md`. One StudyBuddy at three sizes.

- **The panel** sits on the left edge, always dark glass, 380 wide, with the rail of sections, classes and foot on its
  outer side. Expand and Collapse change over at once: a morph between panel and window was tried and turned down
  (2026-11-02). Today is drawn
  natively: the next thing as a band in its course's tint, Explain my screen as the one solid pill, then Needs you,
  Do next and What Finn did as hairline rows. Red and brass mean what they mean on the web.
- **The middle size** (2026-11-03) is the panel grown to 980 wide: the rail, then one glass pane holding the page
  condensed to its width on solid ground, with Expand and Close above it. A row or the rail opens it.
- **The window** is glass on the sidebar only. Pages sit on `--ground`, in the Mac's light or dark, and drop their rail.
- **Explain** is a glass card beside the ring, on the side with room, and nothing else of StudyBuddy is on screen.
- **Type** is the Mac's own in native views: SF, and New York where the web uses the serif.

## StudyBuddy for Canvas, the extension (2026-10-13)

The popup is a glance, never a step (`extensions/canvas/popup.*`, mock-up approved 2026-10-13). It wears the
dashboard's tokens, copied into `popup.css` because an extension cannot load StudyBuddy's stylesheet: the ground,
ink and its opacities, hairline rows, Inter bundled beside it, the system's light or dark. A state line with
a dot (green up to date, brass waiting, blue sending, faint not connected), one dim sentence, the Canvas
address and the next or last send as two hairline rows, and at most one button: filled only when the
student must act (Connect to StudyBuddy, Open Canvas), outlined for Send now. The toolbar icon is the favicon's
ring. Connect Chrome to StudyBuddy? and the page after it are connector pages (`connect.py`), in the sign-up
flow's skin like every other page of that flow.

## The referral welcome page (2026-11-17)

`/r/<code>` opens an invitation instead of bouncing to sign-up (`welcome.py`, `static/welcome.html`). It wears the
landing page itself, nothing of its own: the landing nav, a `gh st-hero` with the landing tag "An invitation", the
headline "<first name> invited you to StudyBuddy." (the referrer's first word only, `referrer_first_name()`; "A friend"
when there is none) with StudyBuddy in the hero's blue, a lede and one Accept the invite pill; then the pricing section's
card listing what Muse does with StudyBuddy, the same pill and the free rule; then the landing footer. All of it is
`landing.css`. Never indexed.
