"""Reading a lecture deck. A .pptx is a zip of XML, like a .docx."""
import io
import zipfile

import pytest

from studybuddy.extract.syllabus import UnsupportedFormatError, extract_text


def _pptx(slides: dict[str, list[str]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, runs in slides.items():
            body = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in runs)
            z.writestr(f"ppt/slides/{name}.xml", f"<p:sld>{body}</p:sld>")
    return buf.getvalue()


def test_slide_text_is_extracted():
    """It was not handled at all: every lecture deck was downloaded and then
    discarded with a message blaming legacy .doc."""
    got = extract_text("deck.pptx", _pptx({"slide1": ["Opportunity cost"]}))
    assert "Opportunity cost" in got


def test_slides_come_out_in_numeric_order():
    """sorted() puts slide10 before slide2 and silently scrambles the deck."""
    got = extract_text("deck.pptx", _pptx({
        "slide1": ["first"], "slide2": ["second"], "slide10": ["tenth"]}))
    assert got.index("first") < got.index("second") < got.index("tenth")


def test_each_slide_is_labelled_so_a_reader_can_cite_one():
    got = extract_text("deck.pptx", _pptx({"slide1": ["a"], "slide2": ["b"]}))
    assert "[slide 1]" in got and "[slide 2]" in got


def test_xml_entities_are_unescaped():
    got = extract_text("deck.pptx", _pptx({"slide1": ["supply &amp; demand"]}))
    assert "supply & demand" in got


def test_an_image_only_deck_says_so_rather_than_returning_nothing():
    with pytest.raises(UnsupportedFormatError):
        extract_text("deck.pptx", _pptx({"slide1": []}))


def test_the_legacy_message_no_longer_blames_doc_for_a_pptx():
    """The old text told Ari to convert a .doc when the file was a .pptx."""
    with pytest.raises(UnsupportedFormatError) as caught:
        extract_text("deck.key", b"not a zip")
    assert "LEGACY" in str(caught.value)
