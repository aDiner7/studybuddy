"""A label with parentheses is quoted before drawing (2026-09-29): Mermaid
reads `(` inside `[...]` as shape syntax, fails to parse, and the whole
diagram never draws. Agents write such labels all the time."""
import pytest

from studybuddy import mermaid

ECO = """graph TD
    A[Barriers to entry: resources, regulation, scale] -->|leave one seller| B[Monopoly: sole seller]
    D[Downward-sloping demand: sell more only by cutting price on all units] -->|price effect on earlier units| E[Marginal revenue below price]
    B -->|expands while MR > MC| F[Output where MR = MC]
    E -->|feeds into| F
    F -->|price from demand at that quantity| G[Price above marginal cost]
    G -->|some buyers walk away| H[Deadweight loss: lost trades]
    F -->|TR minus TC| I[Profit = (P - ATC) x Q]
    J[Patents and copyrights expire] -->|barriers fall| K[Generic entry: price falls, quantity rises]
"""


def test_parentheses_in_a_box_or_diamond_are_quoted():
    assert mermaid.quote_labels("graph TD\nA[Profit = (P - ATC) x Q] --> B") == 'graph TD\nA["Profit = (P - ATC) x Q"] --> B'
    assert mermaid.quote_labels("flowchart LR\nC{Is P > MC (short run)?}") == 'flowchart LR\nC{"Is P > MC (short run)?"}'
    assert 'I["Profit = (P - ATC) x Q"]' in mermaid.quote_labels(ECO)


@pytest.mark.parametrize("source", [
    "A[Plain label] -->|edge (with parens)| B[Also plain]",   # an edge label is not a node
    'A["Already (quoted)"] --> B',
    "A[(Database)] --> B[[Subroutine]]",
    "A([Stadium]) --> B[/Parallelogram/] --> C[\\Other\\]",
    "A{{Hexagon (x)}} --> B((Circle))",
    "A{Decision} --> B",
    "classDiagram\nclass Animal{\n  +eat(food) void\n}\nAnimal <|-- Dog",   # a class body, not a label
    "erDiagram\nCUSTOMER{\n string name (full)\n}",
    "graph TD\nA[one line\ntwo (x)] --> B",                          # never across a line break
])
def test_valid_labels_are_left_alone(source):
    if not source.startswith(("classDiagram", "erDiagram", "graph")):
        source = "graph TD\n" + source            # a flowchart, so the quoting really looks at it
    assert mermaid.quote_labels(source) == source


@pytest.mark.skipif(not mermaid.available(), reason="no renderer")
def test_the_eco_diagram_draws():
    assert mermaid.png_of(ECO) is not None


@pytest.mark.skipif(not mermaid.available(), reason="no renderer")
@pytest.mark.parametrize("source", [
    "graph TD\nsubgraph S[Market (short run)]\nA-->B\nend",
    "graph TD\nA[line one<br/>two (x)] --> B",
    "graph TD\nA[P #lt; MC (short)] --> B",
    "flowchart LR\nA-->B[x (y)]",
])
def test_quoted_flowchart_labels_draw(source):
    assert mermaid.quote_labels(source) != source and mermaid.png_of(source) is not None
