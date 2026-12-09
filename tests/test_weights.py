"""Automatic grade-weight extraction, without touching the API."""
from studybuddy.extract.syllabus import GradeComponent
from studybuddy.extract.weights import GradeWeights, check, extract_weights, text_hash


class _Parsed:
    def __init__(self, out): self.parsed_output = out


class _Messages:
    def __init__(self, out, log): self.out, self.log = out, log
    def parse(self, **kw): self.log.append(kw); return _Parsed(self.out)


class _Client:
    def __init__(self, out):
        self.log = []
        self.messages = _Messages(out, self.log)


def _weights(*pairs, stated=True):
    return GradeWeights(components=[GradeComponent(name=n, weight_pct=w) for n, w in pairs],
                        source_quote="Exams 60%, homework 40%", stated=stated)


def test_a_syllabus_is_read_once_per_version(tmp_path):
    client = _Client(_weights(("Exams", 60), ("Homework", 40)))
    text = "Grading: Exams 60%, homework 40%"
    first = extract_weights(text, client, tmp_path)
    second = extract_weights(text, client, tmp_path)
    assert first == second
    assert len(client.log) == 1                       # second call hit the cache
    assert (tmp_path / f"{text_hash(text)}.json").exists()
    assert client.log[0]["model"] == "claude-opus-5"
    assert client.log[0]["output_format"] is GradeWeights


def test_a_changed_syllabus_is_read_again(tmp_path):
    client = _Client(_weights(("Exams", 60), ("Homework", 40)))
    extract_weights("v1", client, tmp_path)
    extract_weights("v2", client, tmp_path)
    assert len(client.log) == 2


def test_weights_that_do_not_sum_to_100_are_refused_with_the_reason():
    assert check(_weights(("Exams", 60), ("Homework", 30))) == "weights sum to 90, not 100 -- not written"
    assert check(_weights(("Exams", 60), ("Homework", 40))) == ""
    assert check(_weights(("Exams", 60.5), ("Homework", 40))) == ""   # within a point


def test_a_syllabus_with_no_percentages_writes_nothing():
    assert check(_weights(stated=False)) == "the syllabus states no percentage breakdown"
    assert check(_weights(("Total", 100), stated=False)) == "the syllabus states no percentage breakdown"


def test_a_points_added_up_syllabus_is_accepted_with_no_components():
    """POL-1101: 'all your points will be added up' -- no weights to write,
    and not a failure either."""
    assert check(GradeWeights(stated=False, scheme="points")) == ""


def test_the_syllabus_beats_a_reading_that_merely_mentions_grades(tmp_path, monkeypatch):
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
    import extract_weights as mod
    folder = tmp_path / "POL-1101-231"; folder.mkdir()
    (folder / "Caro.Senate.txt").write_text("a long reading about how graduates of the Senate...")
    (folder / "POLI1101.Reyes.txt").write_text("Course syllabus. Grading: all points added up.")
    monkeypatch.setattr(mod, "MATERIAL", tmp_path)
    assert mod.material_syllabus("POL-1101").name == "POLI1101.Reyes.txt"
    assert mod.material_syllabus("ECO-1010") is None
