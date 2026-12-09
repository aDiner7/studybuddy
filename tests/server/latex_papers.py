"""A LaTeX mock paper and its key, and the sandbox's answer faked, shared by the tests that hand one in."""
import pymupdf
import pytest

from studybuddy_server import documents

PAPER = r"""\documentclass[11pt]{exam}
\usepackage{amsmath,pgfplots}
\begin{document}
\begin{questions}
\question The price rises from \$20 to \$25. The elasticity is about:
\begin{choices}\choice $0.56$ \choice $1.80$\end{choices}
\question Define producer surplus.
\end{questions}
\end{document}
"""
KEY = PAPER.replace("The price rises from \\$20 to \\$25. The elasticity is about:", "(b) $40\\% \\div 22.2\\% = 1.80$")


def _pdf(*pages: str, mark: bool = True) -> bytes:
    """Pages of text, each with StudyBuddy's mark at its top as a compiled paper has it."""
    doc = pymupdf.open()
    for words in pages:
        page = doc.new_page()
        if mark:
            page.insert_image(pymupdf.Rect(72, 20, 144, 46), stream=documents.MARK)
        page.insert_text((72, 72), words)
    return doc.tobytes()


def _compiled(paper: str, key: str, timeout: int = 120) -> tuple[bytes, str]:
    """The sandbox's answer, without a TeX engine: one page each, merged as StudyBuddy merges them."""
    return documents.merge_paper(_pdf("1. What is elasticity?\n2. Define producer surplus."),
                                 _pdf("1. (b) The midpoint method.\n2. Received minus cost.")), "compiled"


@pytest.fixture
def compiles(monkeypatch):
    calls = []

    def fake(paper, key, timeout=120):
        calls.append((paper, key))
        return _compiled(paper, key)
    monkeypatch.setattr(documents, "compile_paper", fake)
    return calls
