"""Exam figures: a graph a mock paper describes as JSON in a ```figure fence,
drawn by StudyBuddy as a PNG, and refused with a readable reason when it is wrong."""
import json
import re

import pytest

from studybuddy import mermaid
from studybuddy_server import figures

DEMAND = {"caption": "Figure 1",
          "x": {"label": "Quantity", "max": 20, "ticks": [{"at": 8, "label": "Q₀"}]},
          "y": {"label": "Price", "max": 20, "grid": 2},
          "lines": [{"points": [[0, 20], [18, 2]], "label": "D"},
                    {"points": [[0, 6], [14, 20]], "label": "S + tax", "dashed": True}],
          "areas": [{"points": [[0, 13], [7, 13], [7, 9], [0, 9]], "shade": "light"}],
          "points": [{"at": [9, 11], "label": "E", "guides": True}],
          "labels": [{"at": [3, 11], "text": "B", "bold": True}]}


def fence(spec) -> str:
    return "```figure\n" + (spec if isinstance(spec, str) else json.dumps(spec)) + "\n```"


def test_a_figure_is_drawn_as_a_png():
    png = figures.png_of(json.dumps(DEMAND))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = mermaid.png_size(png)
    assert w > 600 and h > 400


def test_the_drawing_carries_every_label():
    svg = figures.svg(figures.parse(json.dumps(DEMAND)))
    for text in ("Quantity", "Price", "Q₀", "S + tax", ">D<", ">E<", ">B<", "Figure 1"):
        assert text in svg, text


def test_text_is_escaped_in_the_drawing():
    spec = {**DEMAND, "labels": [{"at": [3, 11], "text": "<script>&"}]}
    svg = figures.svg(figures.parse(json.dumps(spec)))
    assert "<script>" not in svg and "&lt;script&gt;&amp;" in svg


@pytest.mark.parametrize("change, said", [
    ({"points": [{"at": [25, 11], "label": "E"}]}, "outside"),
    ({"lines": [{"points": [[0, 20]], "label": "D"}]}, "points"),
    ({"x": {"label": "Quantity", "min": 5, "max": 5}}, "max"),
    ({"colour": "red"}, "colour"),
])
def test_a_wrong_figure_is_refused_with_the_reason(change, said):
    with pytest.raises(ValueError) as exc:
        figures.parse(json.dumps({**DEMAND, **change}))
    assert said in str(exc.value)
    assert figures.png_of(json.dumps({**DEMAND, **change})) is None


def test_problems_name_each_bad_fence_by_number():
    md = f"1. Q\n\n{fence(DEMAND)}\n\n2. Q\n\n{fence('{not json')}\n"
    found = figures.problems(md)
    assert len(found) == 1 and found[0].startswith("figure 2:")
    assert figures.problems(f"{fence(DEMAND)}") == []


def test_dollar_amounts_are_not_latex_but_latex_is_found():
    assert figures.latex("The price rises from $10 to $12.50; $4 tax.") is None
    for bad in ("E = \\frac{1}{2}", "$$x^2$$", "\\(x^{2}\\)", "\\begin{align}"):
        assert figures.latex(f"Q1. {bad}"), bad


def _axes(**x):
    return json.dumps({"x": {"label": "Q", "max": 10, **x}, "y": {"label": "P", "max": 10},
                       "lines": [{"points": [[0, 10], [10, 0]]}]})


@pytest.mark.parametrize("x", [
    {"min": 1e16, "max": 10000000000000002, "grid": 0.1},      # the step is lost in rounding: never advanced
    {"max": 1e-300, "grid": 1e-301},                            # far below the loop's tolerance
    {"min": -1e308, "max": 1e308},                              # the span overflows to inf
])
def test_an_axis_that_cannot_be_drawn_in_bounded_time_is_refused(x):
    # Codex review 2026-11-12, P1 and P3: each passed and hung or drew nan.
    assert figures.problems(fence(_axes(**x))), x


def test_a_grid_is_drawn_in_a_fixed_number_of_steps():
    svg = figures.svg(figures.parse(_axes(grid=0.25)))
    assert svg.count(">10<") == 1 and svg.count("stroke='#d0d0d0'") == 41


def test_a_blank_grid_for_the_student_to_draw_on_is_a_figure():
    # The brief asks for one (MOCK_PAPER); a figure needed a line or an area before (Codex, P2).
    blank = {"x": {"label": "Q", "max": 20, "grid": 2}, "y": {"label": "P", "max": 20, "grid": 2}}
    assert figures.problems(fence(blank)) == [] and figures.png_of(json.dumps(blank))


def test_deep_json_is_refused_by_name_not_raised():
    deep = "[" * 15000 + "]" * 15000
    found = figures.problems(fence(deep))
    assert len(found) == 1 and found[0].startswith("figure 1:")


def test_unclosed_fences_are_read_in_one_pass():
    # Codex review 2026-11-12, P2: a regex rescanned the rest of the paper from every unclosed opener.
    # One pass over the lines, so this returns at once; a rescan would take minutes. No time is asserted.
    md = "```figure\n{}\n" * 100000
    assert figures.problems(md) == [] and figures.sub(md, figures.mention) == md


def test_latex_is_found_in_prose_but_not_in_paths_code_or_dollars():
    for ok in ("1. Read `C:\\text\\exam.txt`.", "Price $10, tax $2.", "Type `\\frac{a}{b}` into the box.",
               "```\nprint('\\\\(x\\\\)')\n```", "The student wrote `\\times` for multiply."):
        assert figures.latex(ok) is None, ok
    for bad in ("\\frac{1}{2}", "\\int_0^1 x", "$$x$$", "\\sqrt{2}", "\\text{if}"):
        assert figures.latex(bad), bad
    # Markdown prints \( as (: what the student sees is "(x)", not LaTeX, so it is not refused.
    assert figures.latex("\\(x\\) and \\[y\\]") is None


GOOD = fence({"caption": "Figure 1", "x": {"max": 10}, "y": {"max": 10}, "lines": [{"points": [[0, 10], [10, 0]]}]})


def test_latex_between_two_figures_or_in_a_caption_is_found():
    # Codex second pass, 2026-11-12: a figure's closing fence was read as a code block's opener.
    assert figures.latex(f"{GOOD}\n\nCompute \\frac{{1}}{{2}}.\n\n{GOOD}\n")
    assert figures.latex(GOOD.replace("Figure 1", "Figure \\\\(x\\\\)"))


def test_a_figure_quoted_in_a_code_block_is_code_not_a_figure():
    quoted = "````python\n" + fence("not JSON") + "\n````\n"
    assert figures.problems(quoted) == [] and figures.sub(quoted, lambda body: "DRAWN") == quoted
    assert figures.problems(f"{quoted}\n{fence('not JSON')}") == ["figure 1: not JSON (Expecting value, line 1)"]


def test_maths_written_as_latex_commands_is_found():
    for bad in ("1. Compute \\alpha \\cdot r^{2} + 2\\pi.", "2 \\times 3", "x_{1} + x_{2}", "a \\leq b"):
        assert figures.latex(bad), bad


def test_a_line_built_to_backtrack_is_read_in_one_step():
    # Codex third pass, 2026-11-12: three backticks, many spaces, one backtick backtracked cubically in a regex.
    # Read by hand now, so this returns at once; the regex took minutes at this length. No time is asserted.
    line = "```" + " " * 20000 + "`"
    assert figures.problems((line + "\n") * 5) == [] and figures.sub((line + "\n") * 5, lambda b: "X")


def test_paths_and_templates_go_in_inline_code_as_the_brief_says():
    # Codex third pass: C:\to\x and file_{name} read as LaTeX in prose. The brief has them written as code.
    assert figures.latex("Read `C:\\to\\input.csv` and `file_{name}.csv`.") is None
    assert figures.latex("Read C:\\to\\input.csv.")


def test_latex_quoted_in_any_inline_code_span_is_code():
    # Codex fourth pass, 2026-11-12: a ``double`` span holding a backtick, and a span across a line break.
    assert figures.latex("Type ``\\alpha ` x`` here.") is None
    assert figures.latex("Type `\\alpha\nvalue` here.") is None
    assert figures.latex("Unclosed ` then \\alpha")


def test_only_a_newline_ends_a_line_as_markdown_reads_it():
    # Codex fourth pass: U+2028 and a vertical tab split a line for Python, not for Markdown.
    for sep in (" ", "\x0b"):
        md = f"Prose{sep}{GOOD}"
        assert figures.problems(md.replace("[[0, 10]", "[[0, 99]")) == [] and figures.sub(md, lambda b: "X") == md



def test_a_code_span_never_crosses_a_paragraph_or_a_question():
    # Codex fifth pass, 2026-11-12: a stray backtick paired with one paragraphs later and hid the LaTeX between.
    assert figures.latex("Prose ` opens.\n\nCompute \\alpha.\n\nLater ` closes.") == "\\alpha"
    assert figures.latex("- (a) ` opens\n- (b) \\alpha\n- (c) ` closes") == "\\alpha"


def test_a_figures_labels_are_checked_as_drawn_not_as_markdown():
    # Codex fifth pass: backticks in a caption are drawn, not code, and must not pair with prose outside it.
    quoted = GOOD.replace("Figure 1", "`\\\\alpha`")
    assert figures.latex(quoted) and figures.latex(f"A ` here.\n\n{GOOD}\n\nCompute \\pi `.")


@pytest.mark.parametrize("paper", [
    "# Title `\nCompute \\alpha `.",                       # a heading ends at its line
    "Title `\n=======\nCompute \\alpha `.",                # and so does a setext one
    "| A ` | B |\n|---|---|\n| \\alpha | C ` |",            # a table's cells are apart
    "Type \\` then \\alpha then `.",                         # an escaped backtick opens nothing
])
def test_latex_is_found_where_markdown_shows_it(paper):
    # Codex sixth pass, 2026-11-12: each hid \alpha from a hand-made reader. The paper is read as rendered now.
    assert figures.latex(paper) == "\\alpha"


def test_a_figures_labels_are_checked_after_the_json_is_decoded():
    assert figures.latex(GOOD.replace("Figure 1", "\\u005calpha"))


def test_a_quoted_code_span_continued_in_a_blockquote_is_code():
    assert figures.latex("> Type `open\n> \\alpha close` here.") is None


@pytest.mark.parametrize("paper", [
    "Compute **\\al**pha.",                                      # bold splits the command, the page joins it
    "Compute [\\al](https://x.example)pha.",                     # so does a link
    "<!-- <code> -->Compute \\alpha.<!-- </code> -->",           # a comment is not code
    "Compute \\sin(x) + \\cos(x).",                             # any command, not a list of them
    "Compute &#92;alpha.",                                        # an entity prints a backslash
])
def test_latex_split_or_hidden_by_markup_is_found_as_printed(paper):
    # Codex seventh pass, 2026-11-12.
    assert figures.latex(paper)


def test_unclosed_code_tags_are_read_in_one_pass():
    # Codex seventh pass: a regex rescanned the page from every unclosed <code>. No time is asserted.
    figures.latex("<code>x " * 8000 + "\n\nCompute \\alpha.")


@pytest.mark.parametrize("paper", [
    "<div>$<div></div>$</div>",                                   # the sanitiser strips the divs: $$ prints
    "<div>x^<div></div>{2}</div>",
    "<noscript><code>\\alpha</noscript>",                         # printed as text, not code
])
def test_latex_is_read_from_the_page_as_sanitised(paper):
    # Codex eighth pass, 2026-11-12: Markdown's HTML was read before nh3, which is what the Doc and PDF show.
    assert figures.latex(paper)


def test_inline_dollar_maths_is_found_but_prices_are_not():
    # Codex eleventh pass, 2026-11-12: $x^2$ and $Q_d = 20 - 2P$ are the ordinary way to write it.
    for bad in ("1. Differentiate $x^2$.", "Demand is $Q_d = 20 - 2P$."):
        assert figures.latex(bad), bad
    for ok in ("It rises from $10 to $12.", "A $3 tax; buyers pay $2 more, sellers $1 less.", "$5 per unit"):
        assert figures.latex(ok) is None, ok


def test_plain_dollar_maths_is_found_in_prose_and_in_a_caption():
    # Codex twelfth pass, 2026-11-12.
    assert figures.latex("**1.** Solve $x + y = 10$ and $x - y = 2$.")
    assert figures.latex(GOOD.replace("Figure 1", "$x^2$"))
    for ok in ("It rises from $10 to $12.", "Costs $5 = $5 of revenue.", "Pay $4.50 - $1 discount."):
        assert figures.latex(ok) is None, ok


def test_dollar_maths_is_read_as_markdown_maths_tools_read_it():
    # Codex thirteenth pass, 2026-11-12: $x$ and $2x$ passed. A $ opens maths with no space after it and closes
    # with no space before it and no digit after it, so prices never pair.
    for bad in ("**1.** Differentiate $2x$.", "Let $x$ denote quantity.", "Solve $x + y = 10$."):
        assert figures.latex(bad), bad
    for ok in ("It rises from $10 to $12.", "Costs $5 = $5 of revenue.", "Pay $4.50 - $1 discount.",
               "Between $5 and $6.", "From $10-$20 a unit.", "Tickets: $5/$6."):
        assert figures.latex(ok) is None, ok


def test_a_long_y_axis_label_is_drawn_whole():
    # Codex thirteenth pass: the label was set to end left of the axis, so a long one ran off the canvas.
    svg = figures.svg(figures.parse(_axes().replace('"label": "P"', '"label": "Marginal cost (dollars)"')))
    x = float(re.search(r"<text x='([\d.]+)'[^>]*>Marginal cost", svg).group(1))
    assert "text-anchor='start'" in re.search(r"<text[^>]*>Marginal cost", svg).group(0) and x > figures.LEFT


def _edges_blank(png: bytes) -> bool:
    import pymupdf
    pix = pymupdf.Pixmap(png)
    for x in (0, 1, pix.width - 2, pix.width - 1):
        if any(pix.pixel(x, y)[:3] != (255, 255, 255) for y in range(pix.height)):
            return False
    return True


@pytest.mark.parametrize("change", [
    {"lines": [{"points": [[0, 0], [10, 10]], "label": "Supply after tax"}]},             # a label at the right edge
    {"caption": "Fig. 1: WORLDWIDE MANUFACTURING AND WHOLESALE MARKET WELFARE"},          # the longest caption allowed
])
def test_text_at_the_edge_is_drawn_whole(change):
    # Codex fourteenth pass, 2026-11-12: both were cut off at the canvas edge.
    spec = {"x": {"label": "Q", "max": 10}, "y": {"label": "P", "max": 10},
            "lines": [{"points": [[0, 10], [10, 0]]}], **change}
    assert _edges_blank(figures.png_of(json.dumps(spec)))


def _ink_inside(png: bytes) -> bool:
    """No ink in the outer two pixels of any edge."""
    import pymupdf
    pix = pymupdf.Pixmap(png)
    edge = [(x, y) for x in (0, 1, pix.width - 2, pix.width - 1) for y in range(pix.height)]
    edge += [(x, y) for y in (0, 1, pix.height - 2, pix.height - 1) for x in range(pix.width)]
    return all(pix.pixel(x, y)[:3] == (255, 255, 255) for x, y in edge)


@pytest.mark.parametrize("change", [
    {"lines": [{"points": [[0, 4], [1.5, 5]], "label": "W" * 30}]},                       # flipped, still too long
    {"y": {"label": "P", "max": 10, "ticks": [{"at": 5, "label": "Marginal cost in dollars"}]}},
    {"x": {"label": "Q", "max": 10, "ticks": [{"at": 10, "label": "W" * 24}]}},
    {"points": [{"at": [10, 5], "label": "Equilibrium after tax"}]},
    {"labels": [{"at": [10, 5], "text": "WORLDWIDE MANUFACTURING WHOLESALE MARKET"}]},
    {"lines": [{"points": [[1, 8], [3, 10.5]], "label": "Supply after tax"}]},             # ends above the top
    {"points": [{"at": [5, 10.5], "label": "Top"}]},
    {"caption": "Ǆ" * 60},
    {"caption": "W" * 60},
])
def test_every_piece_of_text_is_drawn_inside_the_figure(change):
    # Codex fifteenth pass, 2026-11-12: tick, point, free and top-edge labels, and wide captions, ran off it.
    spec = {"x": {"label": "Q", "max": 10}, "y": {"label": "P", "max": 10},
            "lines": [{"points": [[0, 10], [10, 0]]}], **change}
    assert _ink_inside(figures.png_of(json.dumps(spec)))


def test_latex_is_still_found_in_a_draft_too_complex_to_render(monkeypatch):
    # A draft stopped at the render cap is shown as written, so its LaTeX is still read (2026-11-12).
    from studybuddy_server import documents
    monkeypatch.setattr(documents, "RENDER_SECONDS", 1.0)
    assert figures.latex("` a " * 50000 + "\n\nso \\frac{1}{2} of it") == "\\frac"


def test_a_paper_with_more_figures_than_the_cap_is_refused_by_name():
    fence = '```figure\n{"x": {"min": 0, "max": 4}, "y": {"min": 0, "max": 4}}\n```\n\n'
    assert figures.problems(fence * (figures.MOST + 1)) == [f"figure {figures.MOST + 1}: a paper draws at most "
                                                             f"{figures.MOST} figures"]
