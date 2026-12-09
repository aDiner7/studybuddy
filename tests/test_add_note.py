

def test_a_second_entry_for_one_week_is_refused_by_default(tmp_path):
    """A reworded title would otherwise write a second file silently and the
    dashboard would render the week twice."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    notes = tmp_path / "notes" / "POL-1101"
    notes.mkdir(parents=True)
    (notes / "2026-08-31-first.md").write_text("---\ncourse: POL-1101\n---\n")
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "POL-1101",
         "--week", "2026-08-31", "--title", "Second", "--summary", "s"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 1
    assert "already has an entry" in result.stderr


def test_also_permits_a_second_entry_for_a_twice_weekly_course(tmp_path):
    """POL-1101 meets Monday AND Wednesday, so two lectures in one week is the
    normal case rather than an accident."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    notes = tmp_path / "notes" / "POL-1101"
    notes.mkdir(parents=True)
    (notes / "2026-08-31-first.md").write_text("---\ncourse: POL-1101\n---\n")
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "POL-1101",
         "--week", "2026-08-31", "--title", "Second", "--summary", "s", "--also",
         # --no-publish or this test uploads to Drive for real: add_note now
         # publishes by default, and a unit test of the WRITE path must not
         # reach the network.
         "--no-publish"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 0, result.stderr
    assert (notes / "2026-08-31-second.md").exists()


# ------------------------------------------------ publishing the note's docs

def _add_note_module():
    import importlib.util, pathlib, sys
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "add_note_mod", root / "scripts" / "add_note.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["add_note_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_publishing_builds_the_documents_before_uploading_them():
    """Order is load-bearing: upload_note_docs.py uploads what
    build_note_docs.py produced, so building second would upload the PREVIOUS
    render of the note that was just written."""
    mod = _add_note_module()
    cmds = mod.publish_commands()
    assert [c[-1].split("/")[-1] for c in cmds] == [
        "build_note_docs.py", "upload_note_docs.py"]


def test_a_note_is_written_and_published_by_default(tmp_path):
    """The gap this closes: a note written just after the 3pm sweep waited
    until 8pm for its Google Doc, because the docs stage belongs to the sweep
    and nothing else ran it."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "POL-1101",
         "--week", "2026-08-31", "--title", "Pub", "--summary", "s",
         "--publish-dry-run"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 0, result.stderr
    assert "build_note_docs.py" in result.stdout
    assert "upload_note_docs.py" in result.stdout


def test_no_publish_writes_the_note_and_stops(tmp_path):
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "POL-1101",
         "--week", "2026-08-31", "--title", "Quiet", "--summary", "s",
         "--no-publish"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "notes" / "POL-1101" / "2026-08-31-quiet.md").exists()
    assert "upload_note_docs.py" not in result.stdout


def test_a_failed_upload_does_not_fail_the_note(tmp_path):
    """The note is already on disk and correct. Drive being unreachable is a
    reason to say so, not to report that the note was not written."""
    mod = _add_note_module()
    assert mod.publish(runner=lambda cmd: 1) is False    # reports failure
    assert mod.publish(runner=lambda cmd: 0) is True


def test_a_source_list_spanning_two_chapters_is_refused(tmp_path):
    """Every chapter is its own doc (decisions/2026-09-02). ECO-1010 Chapter 1
    was folded into the Chapter 2 note because nothing stopped it; now the
    script does. Two DIFFERENT chapter numbers among the sources is the tell."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "ECO-1010",
         "--week", "2026-08-31", "--title", "Thinking Like an Economist",
         "--summary", "s", "--no-publish",
         "--source", "E Ch 2 Thinking Like an Economist.pptx + "
                     "Chapter 1 Economics Basic Concepts + Questions PPF"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 2
    assert "one chapter" in result.stderr
    assert "1" in result.stderr and "2" in result.stderr
    assert not (tmp_path / "notes").exists()


def test_one_chapter_with_its_practice_set_is_one_entry(tmp_path):
    """A practice set titled 'Chapters 1- 2' belongs to a chapter; it is not
    a second chapter. Only singular 'Ch N' / 'Chapter N' names count."""
    import subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "scripts/add_note.py", "--course", "ECO-1010",
         "--week", "2026-08-31", "--title", "Economics Basic Concepts",
         "--summary", "s", "--no-publish",
         "--source", "Chapter 1 Economics Basic Concepts + "
                     "Questions for Practice Chapters 1- 2 + "
                     "Questions for Practice- Chapters 14 (Monopoly)"],
        cwd=root, capture_output=True, text=True,
        env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
             "CANVAS_NOTES_DIR": str(tmp_path / "notes")})
    assert result.returncode == 0, result.stderr


def test_a_course_code_at_the_head_of_the_notes_is_dropped():
    """The page must show no DEPT-NNNN. A session opened three FYWR notes
    with "FYWR-1020 Notes: <title>", which rendered as the first line."""
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    from add_note import strip_course_code
    assert strip_course_code('FYWR-1020 Notes: "Consider the Lobster"\n\nBODY', "FYWR-1020") \
        == '"Consider the Lobster"\n\nBODY'
    assert strip_course_code("FYWR-1020: Arguing\n", "FYWR-1020") == "Arguing\n"
    assert strip_course_code("Arguing\n\nFYWR-1020 is", "FYWR-1020") == "Arguing\n\nFYWR-1020 is"
