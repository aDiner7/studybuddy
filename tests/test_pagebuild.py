"""A reused page must be one a fresh build would have made: the reuse key
moves with the local inputs the build reads (tests/pagebuild.py)."""
import pagebuild


def _roots(tmp_path, monkeypatch):
    monkeypatch.setattr(pagebuild, "ROOT", tmp_path)
    monkeypatch.setattr(pagebuild, "DATA", tmp_path / "data")
    monkeypatch.setattr(pagebuild, "_minute", lambda: "2026-09-14 08:30")     # no minute rollover mid-test
    (tmp_path / "data").mkdir()


def test_a_relative_registry_is_keyed_by_what_it_holds(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    reg = tmp_path / "drafts.json"
    reg.write_text('{"a": "monday"}')
    before = pagebuild._key({"HOMEWORK_DOCS_PATH": "drafts.json"})
    reg.write_text('{"a": "tuesday"}')
    assert pagebuild._key({"HOMEWORK_DOCS_PATH": "drafts.json"}) != before


def test_a_change_under_data_moves_the_key(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    note = tmp_path / "data" / "note.md"
    note.write_text("first")
    before = pagebuild._key({})
    note.write_text("second, longer")
    assert pagebuild._key({}) != before


def test_missing_registries_share_a_key_and_other_values_do_not(tmp_path, monkeypatch):
    _roots(tmp_path, monkeypatch)
    one = pagebuild._key({"HOMEWORK_DOCS_PATH": str(tmp_path / "a" / "none.json")})
    assert one == pagebuild._key({"HOMEWORK_DOCS_PATH": str(tmp_path / "b" / "none.json")})
    assert pagebuild._key({"CLOCK_OFFSET_H": "3"}) != pagebuild._key({"CLOCK_OFFSET_H": "1.5"})
