"""Careers (redesign 2026-10-26): a link that names a job, on load or later, opens its row in place, in studybuddy.js, run in
jsdom. Skipped without node or jsdom; `npm install` in tools/jsrunner enables it."""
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
const job = id => `<div class=cjob id="${id}"><details class=cjd><summary>${id}</summary><div class=cpane></div></details></div>`;
const html = '<footer class="foot"><input name="csrf" value="t"></footer><section id=careers>'
  + '<div class=cxl>' + job("j-a") + job("j-b") + '</div>'
  + '<details class=carhid id=g-hid><summary>Skipped</summary><div class=cxl>' + job("j-hid") + '</div></details></section>';
const dom = new JSDOM(html, { url: "http://localhost/careers#j-b", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window, doc = w.document;
w.Element.prototype.scrollIntoView = function () {};
w.fetch = () => Promise.resolve({});
w.eval(fs.readFileSync(process.argv[2], "utf8"));
const open = id => doc.querySelector(`#${id} > details`).open;
const seen = [open("j-a"), open("j-b")];
w.location.hash = "#j-hid";
w.dispatchEvent(new w.HashChangeEvent("hashchange"));
seen.push(open("j-hid"), doc.getElementById("g-hid").open);
process.stdout.write(JSON.stringify(seen));
"""


def test_a_link_to_a_job_opens_its_row_and_the_fold_it_sits_in():
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(SCRIPT)],
                         capture_output=True, text=True, timeout=30, check=True)
    assert json.loads(out.stdout) == [False, True, True, True]
