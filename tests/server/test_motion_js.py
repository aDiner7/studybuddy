"""The dashboard's motion in studybuddy.js (decision 2026-09-29), run in jsdom
with the Web Animations API stubbed so a test decides when each animation
ends, in the browser's order: `finished` settles first, onfinish runs a
task later. Codex's review of the first cut found three paths the browser
checks missed: a fold clicked again while closing closed a second time;
Done left a keyboard user nowhere and said nothing; the notes grew inside a
fold still animating and the page jumped. The in-house pass 2 found the
wait for the fold looping forever once the promise settled before onfinish,
and focus falling to the page while a done line folded away. Skipped without node or jsdom;
`npm install` in tools/jsrunner enables it."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
SCRIPT = ROOT / "src" / "studybuddy_server" / "static" / "studybuddy.js"

HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [html, steps, url] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(html, { url: url || "http://localhost/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window, doc = w.document;
w.matchMedia = () => ({ matches: false });
// Each animate() returns a handle the test finishes by hand.
w.__anims = [];
w.Element.prototype.animate = function (keyframes) {
  const a = { playState: "running", onfinish: null, oncancel: null, el: this, keyframes };
  let done, fail; a.finished = new Promise((r, j) => { done = r; fail = j; }); a.finished.catch(() => {});
  // The browser's order: the promise first, the event a task later.
  a.finish = () => { if (a.playState !== "running") return; a.playState = "finished"; done(a); setTimeout(() => a.onfinish && a.onfinish(), 0); };
  a.cancel = () => { if (a.playState !== "running") return; a.playState = "idle"; fail(new Error("cancel")); setTimeout(() => a.oncancel && a.oncancel(), 0); };
  w.__anims.push(a); return a;
};
// jsdom has no layout: a summary is 20px, an open fold 100, a closed one its
// summary; a test sets __h on a fold for its height mid-animation.
Object.defineProperty(w.HTMLElement.prototype, "offsetHeight", { get() {
  if (this.tagName === "SUMMARY") return 20;
  if (this.tagName === "DETAILS") return this.open ? 100 : 20;
  return 80;
} });
w.HTMLElement.prototype.getBoundingClientRect = function () { return { height: this.__h || this.offsetHeight, width: 10, top: 0, left: 0, bottom: 0 }; };
w.eval(fs.readFileSync(process.argv[2], "utf8"));
(async () => {
  const out = [];
  for (const s of steps) { out.push(await w.eval("(async () => {" + s + "})()")); await new Promise(r => setTimeout(r, 0)); }
  process.stdout.write(JSON.stringify(out));
})();
"""


def run(html: str, *steps: str, url: str = "", script: Path = SCRIPT) -> list:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(script)], input=json.dumps([html, list(steps), url]),
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


MAIL = ("<section id=mail><details class=mfold open><summary><div class=shead><h2>Inbox</h2>"
        "<span>your agent's report · 2 to read</span></div></summary><div class=rows>"
        "<div class=row id=r1><span class=where><form method=post action='/mail/done' class=mdone>"
        "<input type=hidden name=key value=a><button class=ask id=b1>Done</button></form></span></div>"
        "<div class=row id=r2><span class=where><form method=post action='/mail/done' class=mdone>"
        "<input type=hidden name=key value=b><button class=ask id=b2>Done</button></form></span></div>"
        "</div></details></section>")


def test_done_keeps_the_keyboard_on_the_next_line_and_says_so():
    got = run(MAIL,
              "window.fetch = async () => ({ type: 'basic', ok: true });"
              " document.getElementById('b1').focus(); document.getElementById('b1').click();"
              " await new Promise(r => setTimeout(r, 10)); const mid = document.activeElement.id;"
              " await new Promise(r => setTimeout(r, 900)); __anims.forEach(a => a.finish());"
              " await new Promise(r => setTimeout(r, 10));"
              " const s = document.querySelector('[role=status]');"
              " return [mid, document.activeElement.id, s && s.textContent, !!document.getElementById('r1'),"
              "         document.querySelector('#mail .shead span').textContent];")
    # On the next line as soon as the save lands, not on the page while the line folds away.
    assert got == [["b2", "b2", "Marked done.", False, "your agent's report · 1 to read"]]


def test_done_leaves_focus_alone_once_the_student_has_moved_on():
    got = run(MAIL + "<a href=#x id=away>away</a>",
              "window.fetch = async () => ({ type: 'basic', ok: true });"
              " document.getElementById('b1').focus(); document.getElementById('b1').click();"
              " document.getElementById('away').focus();"
              " await new Promise(r => setTimeout(r, 900)); __anims.forEach(a => a.finish());"
              " return document.activeElement.id;")
    assert got == ["away"]


NOTES = ("<details class=rdr id=d><summary><span class=rd>Read notes</span></summary>"
         "<div class=nbody data-src='/chapter/1'><p>Loading the notes…</p></div></details>")


def test_the_notes_arrive_as_soon_as_they_are_fetched():
    """Ari, 2026-09-29: the folds' height animation lagged, so folds snap
    open again and the notes land the moment they come."""
    got = run(NOTES,
              "window.fetch = async () => ({ ok: true, text: async () => '<p>Force</p>' });"
              " document.querySelector('summary').click(); await new Promise(r => setTimeout(r, 20));"
              " return document.querySelector('.nbody').textContent;")
    assert got == ["Force"]


def test_done_on_the_inbox_tab_leaves_todays_count_alone():
    """The Inbox tab (2026-09-29) has its own Done lines; Today's "to read"
    count is another section's and must not drop."""
    inbox = ("<section id=studybuddy><div class=shead><h2>From StudyBuddy</h2></div><div class=rows>"
             "<div class=row id=c1><span class=where><form method=post action='/inbox/done' class=mdone>"
             "<input type=hidden name=id value=x><button class=ask id=cb>Done</button></form></span></div></div></section>")
    got = run(MAIL + inbox,
              "window.fetch = async () => ({ type: 'basic', ok: true });"
              " document.getElementById('cb').focus(); document.getElementById('cb').click();"
              " await new Promise(r => setTimeout(r, 900)); __anims.forEach(a => a.finish());"
              " await new Promise(r => setTimeout(r, 200));"
              " return [document.querySelector('#mail .shead span').textContent, !!document.getElementById('c1'),"
              "         document.querySelector('[role=status]').textContent];")
    assert got == [["your agent's report · 2 to read", False, "Marked done."]]


RAIL = "<nav><label class=pgbtn for=pg-inbox>Inbox<b class=badge aria-label='2 to read'>2</b></label></nav>"
ASKED = MAIL.replace("<span class=where><form method=post action='/mail/done' class=mdone>"
                     "<input type=hidden name=key value=a>",
                     "<span class=where><button type=button class=ask data-task='Add the Zoom link'>Ask Muse</button>"
                     "<form method=post action='/mail/done' class=mdone><input type=hidden name=key value=a>")
DONE = ("window.fetch = async () => ({ type: 'basic', ok: true }); document.getElementById('{b}').click();"
        " await new Promise(r => setTimeout(r, 900)); __anims.forEach(a => a.finish());"
        " await new Promise(r => setTimeout(r, 50)); const b = document.querySelector('.badge');"
        " return b ? [b.textContent, b.getAttribute('aria-label')] : null;")


def test_the_inbox_number_counts_down_when_a_counted_line_is_done():
    """dashboard._inbox_count counts every Inbox line (2026-09-30, one Inbox):
    Done on one takes the rail's number down at once."""
    assert run(RAIL + ASKED, DONE.replace("{b}", "b1")) == [["1", "1 to read"]]


def test_mail_with_nothing_to_do_moves_the_inbox_number_too():
    """One Inbox (2026-09-30): plain mail counts as well, so its Done counts down."""
    assert run(RAIL + MAIL, DONE.replace("{b}", "b1")) == [["1", "1 to read"]]


def test_the_inbox_number_leaves_at_zero():
    one = RAIL.replace("'2 to read'>2", "'1 to read'>1")
    assert run(one + ASKED, DONE.replace("{b}", "b1")) == [None]


def test_one_message_on_two_tabs_is_done_once():
    """Review pass 4: Today and the Inbox tab can both show a message. Done
    on one copy marks the other and takes the rail's number down once."""
    inbox_copy = ("<section id=inboxmail><div class=shead><h2>School mail</h2><span>3 to read</span></div><div class=rows>"
                  "<div class=row id=t1><span class=where><button type=button class=ask data-task='Add the Zoom link'>Ask Muse</button>"
                  "<form method=post action='/mail/done' class=mdone><input type=hidden name=key value=a>"
                  "<input type=hidden name=tab value=inbox><button class=ask id=tb>Done</button></form></span></div></div></section>")
    got = run(RAIL + ASKED + inbox_copy,
              DONE.replace("{b}", "b1"),
              "return [!!document.getElementById('t1'), document.querySelector('#inboxmail .shead span').textContent];")
    assert got == [["1", "1 to read"], [False, "2 to read"]]
SETTINGS = ("<div class=cols><input type=radio name=st id=st-home class=stin>"
            "<input type=radio name=st id=st-account class=stin checked><label for=st-account>Account</label>"
            "<section class=stabs data-page=settings>list</section>"
            "<section data-page=settings id=account><div class=shead>"
            "<a href='/?tab=settings' class=stback id=back>&lsaquo; Settings</a><h2>Account</h2></div></section></div>")


def test_settings_way_back_stays_on_the_page():
    """Settings on a phone: the way back is a link for a page without script;
    with it, the list comes back in place. It no longer slides (Ari,
    2026-09-29: motion on what is clicked often read as lag)."""
    got = run(SETTINGS,
              "window.matchMedia = q => ({ matches: /max-width/.test(q) });"
              " document.getElementById('back').click();"
              " return [document.getElementById('st-home').checked, location.pathname + location.search,"
              "         document.activeElement.id];")
    assert got == [[True, "/?tab=settings", "st-account"]]


def test_opening_a_settings_category_by_keyboard_takes_the_focus_to_its_title():
    """Codex, 2026-09-29: on a phone the list, and the radio holding the focus,
    are hidden the moment a category opens, so the keyboard was left nowhere.
    The focus goes to the category's title; on a wide screen the list stays
    and so does the focus."""
    home = SETTINGS.replace(" checked>", ">").replace("id=st-home class=stin>", "id=st-home class=stin checked>")
    got = run(home,
              "window.matchMedia = q => ({ matches: /max-width/.test(q) });"
              " const r = document.getElementById('st-account'); r.focus(); r.click();"
              " const h = document.activeElement; return [h.tagName, h.textContent, h.getAttribute('tabindex')];")
    assert got == [["H2", "Account", "-1"]]
    got = run(home, " const r = document.getElementById('st-account'); r.focus(); r.click();"
                    " return document.activeElement.id;")
    assert got == ["st-account"]


DAY = ("<div class='day h10'><ol class=lane><li id=a title='Physics I 10:00–11:15'><b>Physics I</b></li>"
       "<li id=b title='Lab 13:00–14:00'><b>Lab</b></li></ol></div>")
HOVER = "document.getElementById('{i}').dispatchEvent(new PointerEvent('pointerover', {{ bubbles: true, pointerType: '{t}' }}));"


def test_a_block_shows_its_tooltip_and_carries_it_to_the_next():
    got = run(DAY,
              HOVER.format(i="a", t="mouse") + " await new Promise(r => setTimeout(r, 120));"
              " const t = document.querySelector('.ttip');"
              " return [t.textContent, t.classList.contains('on'), document.getElementById('a').hasAttribute('title'),"
              "         document.getElementById('a').getAttribute('aria-description')];",
              HOVER.format(i="b", t="mouse") +
              " const t = document.querySelector('.ttip'); return [t.textContent, t.classList.contains('glide')];")
    assert got == [["Physics I 10:00–11:15", True, False, "Physics I 10:00–11:15"], ["Lab 13:00–14:00", True]]


def test_a_touch_keeps_the_browsers_own_title():
    got = run(DAY, HOVER.format(i="a", t="touch") + " await new Promise(r => setTimeout(r, 120));"
                   " return [!!document.querySelector('.ttip'), document.getElementById('a').hasAttribute('title')];")
    assert got == [[False, True]]


def test_settings_says_saved_once_and_takes_it_off_the_address():
    """The note reads "Saved" from its first frame, never a blank pill (Ari,
    2026-09-29), stays a second and a half, and a hidden status line says it."""
    got = run("<main></main>",
              "const t = document.querySelector('.toast'); return [t && t.textContent, location.search];",
              "await new Promise(r => setTimeout(r, 450));"
              " return document.querySelector('[role=status]').textContent;",
              "await new Promise(r => setTimeout(r, 700)); return !!document.querySelector('.toast');",
              "await new Promise(r => setTimeout(r, 1000)); return !!document.querySelector('.toast');",
              url="http://localhost/?tab=settings&s=appearance&saved=1")
    assert got == [["Saved", "?tab=settings&s=appearance"], "Saved", True, False]


def test_no_saved_note_without_a_save():
    assert run("<main></main>", "await new Promise(r => setTimeout(r, 80)); return !!document.querySelector('.toast');",
               url="http://localhost/?tab=settings") == [False]


def test_a_study_day_is_marked_picked_only_when_the_student_picks_it():
    got = run("<div class=days><label id=l><input type=checkbox id=c checked> Mon</label></div>",
              "const l = document.getElementById('l'); const before = l.classList.contains('picked');"
              " document.getElementById('c').click(); const off = l.classList.contains('picked');"
              " document.getElementById('c').click(); return [before, off, l.classList.contains('picked')];")
    assert got == [[False, False, True]]


@pytest.mark.parametrize("path, left", [("/?tab=earn&saved=1", "/?tab=earn"),
                                        ("/?tab=upload&up=moved&saved=1", "/?tab=upload&up=moved"),
                                        ("/work/abc/edit?saved=1", "/work/abc/edit")])
def test_every_save_says_saved(path, left):
    """Every Save button gets the note Settings has (Ari, 2026-10-01): the
    server's saved=1 is the whole signal, on a tab or on a page with none."""
    got = run("<main></main>",
              "const t = document.querySelector('.toast'); return [t && t.textContent, location.pathname + location.search];",
              url="http://localhost" + path)
    assert got == [["Saved", left]]


def test_the_earn_page_says_saved_too():
    """/earn loads earn.js, not studybuddy.js (it wears the marketing site's look), and its Save comes back to
    /earn?saved=1: the same note, once, off the address, heard by a screen reader, gone after its hold."""
    earn = SCRIPT.with_name("earn.js")
    got = run("<main></main>",
              "const t = document.querySelector('.toast'); return [t && t.textContent, location.pathname + location.search];",
              "await new Promise(r => setTimeout(r, 450)); return document.querySelector('[role=status]').textContent;",
              "await new Promise(r => setTimeout(r, 700)); return !!document.querySelector('.toast');",
              "await new Promise(r => setTimeout(r, 1000)); return !!document.querySelector('.toast');",
              url="http://localhost/earn?saved=1", script=earn)
    assert got == [["Saved", "/earn"], "Saved", True, False]
    assert run("<main></main>", "return !!document.querySelector('.toast');", url="http://localhost/earn", script=earn) == [False]
    css = SCRIPT.with_name("earn.css").read_text()
    assert ".toast{" in css and ".mstatus{" in css and "prefers-reduced-motion" in css


def test_done_on_routine_mail_counts_down_the_inbox_tabs_too():
    """Ari, 2026-09-30: the All tab's number is the rail's, folded routine
    mail included, so Done there takes the fold's line, All and Email down."""
    inbox = ("<section data-page=inbox id=inboxlist><div class=shead><h2>Inbox</h2><div class=ibf>"
             "<label for=ibf-all>All <b>2</b></label><label for=ibf-email>Email <b>1</b></label></div></div>"
             "<div class=rows><div class=row><span class=where>x</span></div></div>"
             "<details class=mrest open><summary>1 other message(s)</summary><div class=rows>"
             "<div class=row id=o1 data-src=email><span class=where><form method=post action='/mail/done' class=mdone>"
             "<input type=hidden name=key value=z><input type=hidden name=tab value=inbox>"
             "<button class=ask id=ob>Done</button></form></span></div></div></details></section>")
    got = run(RAIL + inbox, DONE.replace("{b}", "ob"),
              "return [document.querySelector('details.mrest>summary').textContent,"
              " document.querySelector('[for=ibf-all] b').textContent, document.querySelector('[for=ibf-email] b').textContent];")
    assert got == [["1", "1 to read"], ["0 other message(s)", "1", "0"]]


def test_done_in_the_inbox_leaves_the_assignments_badge_alone():
    """Assignments carries a count of its own on the rail (Ari, 2026-09-30):
    Done on an Inbox line counts down the Inbox's number only."""
    rail = RAIL.replace("</nav>", "<label class='pgbtn rcl kall' for=pg-classes>Assignments<b class=badge id=ab>4</b></label></nav>")
    got = run(rail + ASKED, DONE.replace("{b}", "b1"), "return document.getElementById('ab').textContent;")
    assert got == [["1", "1 to read"], "4"]
