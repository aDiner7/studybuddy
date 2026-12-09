"""Per-course NotebookLM ingestion: what still needs uploading.

The diff lives in Python and the upload lives in the scheduled Claude session,
because NotebookLM is reached over MCP and a launchd Python process has no MCP.
So these tests cover the whole decision -- the session only does the I/O.
"""
import json

from studybuddy.notebooks import (
    MAX_SOURCES, Source, collect_sources, digest_of, load_manifest,
    load_registry, pending, save_manifest, write_queue,
)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_same_text_reflowed_is_the_same_source():
    """A re-extract that only changes line wrapping must not re-upload: free
    notebooks cap at 50 sources and a duplicated corpus degrades answers."""
    assert digest_of("alpha beta\ngamma") == digest_of("alpha  beta gamma")


def test_different_text_is_a_different_source():
    assert digest_of("alpha") != digest_of("beta")


def test_the_syllabus_is_ingested_before_the_lectures(tmp_path):
    """The syllabus is what makes the rest interpretable -- it names the
    grading scheme the lectures never restate."""
    syl = _write(tmp_path, "s/COM-1320.txt", "grading: 40% exams")
    lec = _write(tmp_path, "m/week1.txt", "arrays are contiguous")
    note = _write(tmp_path, "n/wk1.md", "notes body")
    sources = collect_sources("COM-1320", [syl], [lec], [note])
    assert [s.title.split(": ")[0] for s in sources] == [
        "COM-1320 syllabus", "COM-1320 lecture", "COM-1320 notes"]


def test_a_duplicate_file_is_collected_once(tmp_path):
    a = _write(tmp_path, "s/COM-1320.txt", "same text")
    b = _write(tmp_path, "s/COM-1320-341.txt", "same text")
    assert len(collect_sources("COM-1320", [a, b], [], [])) == 1


def test_an_empty_file_is_not_a_source(tmp_path):
    empty = _write(tmp_path, "s/COM-1320.txt", "   \n")
    assert collect_sources("COM-1320", [empty], [], []) == []


def test_an_unreadable_file_is_skipped_not_crashed(tmp_path):
    missing = tmp_path / "gone.txt"
    good = _write(tmp_path, "s/ok.txt", "real content")
    assert len(collect_sources("COM-1320", [missing, good], [], [])) == 1


def _source(digest):
    return Source("COM-1320", f"t{digest}", "text", digest)


def test_already_ingested_sources_are_not_queued_again():
    fresh, _ = pending([_source("a"), _source("b")], already=["a"])
    assert [s.digest for s in fresh] == ["b"]


def test_the_source_cap_is_a_hard_stop_and_the_overflow_is_reported():
    """A notebook quietly missing half a course is worse than being told it
    is full."""
    already = [f"old{i}" for i in range(MAX_SOURCES - 1)]
    fresh, refused = pending([_source("x"), _source("y")], already=already)
    assert [s.digest for s in fresh] == ["x"]
    assert [s.digest for s in refused] == ["y"]


def test_a_full_notebook_queues_nothing_rather_than_erroring():
    already = [f"old{i}" for i in range(MAX_SOURCES)]
    fresh, refused = pending([_source("x")], already=already)
    assert fresh == [] and len(refused) == 1


def test_unconfigured_courses_stay_visible_in_the_registry(tmp_path):
    """Filtering empty URLs out made every course vanish, so the caller
    reported 'nothing to do' instead of 'not wired up yet'."""
    path = tmp_path / "notebooks.json"
    uid = "09741fd6-1c9b-403b-9cb3-b0db5b92a44f"
    path.write_text(json.dumps({"notebooks": {
        "A": "", "B": f"https://notebooklm.google.com/notebook/{uid}"}}))
    assert load_registry(path) == {
        "A": "", "B": f"https://notebooklm.google.com/notebook/{uid}"}


def test_a_missing_registry_is_not_an_error(tmp_path):
    assert load_registry(tmp_path / "absent.json") == {}


def test_a_corrupt_registry_is_not_an_error(tmp_path):
    path = tmp_path / "notebooks.json"
    path.write_text("{not json")
    assert load_registry(path) == {}


def test_the_manifest_round_trips(tmp_path):
    path = tmp_path / "manifest.json"
    save_manifest({"COM-1320": ["a", "b"]}, path)
    assert load_manifest(path) == {"COM-1320": ["a", "b"]}


def test_the_queue_carries_the_text_so_the_session_need_not_reread_disk(tmp_path):
    path = tmp_path / "queue.json"
    write_queue([Source("COM-1320", "t", "the body", "d1")], path)
    entry = json.loads(path.read_text())[0]
    assert entry["text"] == "the body" and entry["digest"] == "d1"
    assert entry["course"] == "COM-1320"


def test_the_home_page_url_is_rejected_rather_than_stored():
    """Pasting the NotebookLM home page is an easy mistake -- it carries no
    notebook id, so it must not reach the connector as a mystery failure."""
    from studybuddy.notebooks import normalise_url
    assert normalise_url("https://notebook.google.com/?pli=1") == ""
    assert normalise_url("") == ""
    assert normalise_url("not a url") == ""


def test_the_wrong_host_is_corrected_to_the_documented_one():
    """`notebook.google.com` is a real typo for `notebooklm.google.com`."""
    from studybuddy.notebooks import normalise_url
    uid = "09741fd6-1c9b-403b-9cb3-b0db5b92a44f"
    assert normalise_url(f"https://notebook.google.com/notebook/{uid}") == \
        f"https://notebooklm.google.com/notebook/{uid}"


def test_an_authuser_suffix_and_uppercase_id_normalise():
    from studybuddy.notebooks import normalise_url
    uid = "09741FD6-1C9B-403B-9CB3-B0DB5B92A44F"
    assert normalise_url(f"https://notebooklm.google.com/notebook/{uid}?authuser=3") \
        == f"https://notebooklm.google.com/notebook/{uid.lower()}"


def test_a_notebook_title_must_identify_the_course_before_anything_uploads():
    """A link was once filed under the wrong course -- the notebook was 'The
    Physical Universe' (PHY-1021) and went in under COM-1320. Nothing caught
    it because nothing compared. Sources pushed to the wrong notebook cannot
    be pulled back."""
    from studybuddy.notebooks import title_matches
    assert title_matches("The Physical Universe", "The Physical Universe")
    assert title_matches("PHY 1021 — the physical  universe", "The Physical Universe")
    assert not title_matches("The Physical Universe", "Intro to Computer Science")


def test_an_unknown_title_is_not_a_match():
    """Unknown is not permission."""
    from studybuddy.notebooks import title_matches
    assert not title_matches("", "The Physical Universe")
    assert not title_matches("Untitled notebook", "The Physical Universe")
    assert not title_matches("The Physical Universe", "")


def test_expected_titles_come_from_the_registry(tmp_path):
    import json as _json
    from studybuddy.notebooks import load_expected_titles
    path = tmp_path / "notebooks.json"
    path.write_text(_json.dumps({"expected_title": {
        "PHY-1021": "The Physical Universe", "X": ""}}))
    assert load_expected_titles(path) == {"PHY-1021": "The Physical Universe"}
