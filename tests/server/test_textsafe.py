"""NUL bytes from outside never reach a Postgres text or jsonb value."""
from studybuddy_server.textsafe import clean_json, clean_text


def test_clean_text_and_json_drop_every_nul_and_nothing_else():
    assert clean_text("a\x00b\x00") == "ab"
    assert clean_json({"k\x00": ["x\x00y", {"n": 1, "s": "\x00"}], "t": ("z",)}) == {"k": ["xy", {"n": 1, "s": ""}], "t": ("z",)}


def test_a_key_that_cleans_onto_an_existing_key_never_overrides_it():
    """Codex pass G: {"id": 123, "id\\x00": 456} keeps 123, in either order."""
    assert clean_json({"id": 123, "id\x00": 456}) == {"id": 123}
    assert clean_json({"id\x00": 456, "id": 123}) == {"id": 123}
    assert clean_json({"id\x00": 456}) == {"id": 456}
