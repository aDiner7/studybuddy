"""Every glass rule in studybuddy.css waits for data-sky (decision 2026-11-04), so none reaches the site's own pages: kept
when glass Today was deleted (2026-11-22-the-dashboard-code-is-deleted), since its rules are still in studybuddy.css."""
import re

from studybuddy_server import assets


def test_every_glass_rule_waits_for_data_sky():
    css = (assets.STATIC / "studybuddy.css").read_text()
    block = css[css.index("/* Today in Claude sits on glass over the studybuddy"):]
    block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", re.sub(r"@media[^{]*\{", "", block))
    assert rules
    for sel in rules:
        for one in re.split(r",(?![^()]*\))", sel):
            if one.strip():
                assert one.strip().startswith("html[data-sky"), f"{one.strip()} would reach the site"
