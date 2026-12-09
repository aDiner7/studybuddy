"""Finn drawn as a dolphin (Ari, 2026-10-14: the dolphin ChatGPT drew for him, three-quarters with the
head turned out, a flipper raised and the tail curled; redrawn here as vector parts).

One inline SVG for every page that shows the agent: Today's card, the Ask
window, Meet Finn and How it works. Its parts (body, eye, brow, mouth,
flippers, tail) move separately, by the page's CSS on a `data-finn` state an
ancestor carries (ChatGPT's plan, 2026-10-14): resting blinks and breathes,
listening tilts and lifts the brow, working acts out the job (writes with a
pencil, or reads an envelope while the mail is read, as Muse's Jolly types on
a keyboard), done celebrates for two seconds and settles, input tilts and waves. Reduced motion keeps every pose still. Rive was
proposed; it needs an animation file drawn in its editor, so this is the same
five states in SVG and CSS, and a .riv could replace it behind the same
states. Decorative: the agent's name is always written beside it, so it is
hidden from screen readers.
"""
from __future__ import annotations

_PARTS = (
    "<g class=whole>"
    # Behind the body: the dorsal fin, the tail and the raised flipper.
    "<path class=fin d='M86 26C94 21 104 22 112 28C108 30 104 36 98 46Z'/>"
    "<g class=tail><path class=fin d='M86 92C94 96 100 92 106 88C110 87 113 88 114 90C110 93 106 96 106 100"
    "C107 104 108 106 108 108C102 108 96 106 90 104Z'/></g>"
    "<g class=wave><path class=fin d='M39 67C31 63 22 64 20 70C19 77 28 85 42 86Z'/>"
    "<ellipse class=gloss cx=27 cy=70 rx=2.4 ry=1.4 transform='rotate(-30 27 70)'/></g>"
    "<path class=body d='M17 48C18 44 23 41 29 42C29 27 44 16 62 16C82 16 96 32 96 52C97 66 94 80 90 92"
    "C86 104 76 108 66 108C54 108 46 100 43 90C41 80 40 72 36 66C30 60 22 56 19 53C16 51 16 49 17 48Z'/>"
    "<path class=shade d='M81 22C92 30 97 46 96 62C95 76 91 86 87 92C90 78 92 62 90 48C88 36 85 28 81 22Z'/>"
    "<path class=belly d='M20 52C30 55 44 55 54 50C62 52 70 56 72 60C64 66 60 78 62 92C63 100 65 105 66 108"
    "C54 108 46 100 43 90C41 80 40 72 36 66C30 60 23 56 20 52Z'/>"
    "<g class=paddle><path class=fin d='M68 68C64 76 66 88 74 96C78 92 84 88 84 84C80 78 76 72 68 68Z'/></g>"
    "<ellipse class=gloss cx=42 cy=28 rx=4.5 ry=2.6 transform='rotate(-35 42 28)'/>"
    "<ellipse class=gloss cx=50 cy=23.5 rx=2.2 ry=1.2 transform='rotate(-25 50 23.5)'/>"
    "<ellipse class=cheek cx=73 cy=54 rx=4.2 ry=2.8 />"
    "<path class=brow d='M61 33Q68 29 73 37'/>"
    "<g class=eye><circle class=iris cx=64 cy=44 r=5.6 /><circle class=gloss cx=65.6 cy=41.6 r=1.7 />"
    "<circle class=gloss cx=67.6 cy=46.6 r=1 /></g>"
    "<path class=mouth d='M38 50Q46 54.5 54 49'/>"
    "<path class=happy d='M58 46Q64 38 70 46'/>"
    # Props, shown only by a state (Muse's Jolly types on a keyboard while it works; Ari, 2026-10-14):
    # paper and a pencil while Finn writes, an envelope while it reads the mail, bubbles when a run is filed.
    "<g class=paper><path class=sheet d='M10 90L34 88L36 106L12 108Z'/><path class=lines d='M15 95L29 94M15 99L31 98M16 103L26 102'/></g>"
    "<g class=pencil><path class=wood d='M36 72L41 75L27 96L23 95Z'/><path class=tip d='M23 95L27 96L23 101Z'/></g>"
    "<g class=envelope><path class=sheet d='M8 84L34 80L37 100L11 104Z'/><path class=lines d='M8 84L23 94L34 80'/></g>"
    "<g class=bubbles><circle cx=100 cy=36 r=3 /><circle cx=108 cy=24 r=2.2 /><circle cx=94 cy=20 r=1.6 /></g>"
    "</g>"
)


def avatar(size: str = "") -> str:
    """The dolphin, sized by its class: '' for a line of text, 'big' for Meet Finn."""
    return (f"<svg class='finn{' ' + size if size else ''}' viewBox='4 10 116 104' aria-hidden=true "
            f"focusable=false>{_PARTS}</svg>")


# The water Finn rises out of the first time a student meets it (Ari, 2026-10-14: surface and wave).
_SEA = ("<svg class=finnsea viewBox='0 0 120 12' aria-hidden=true focusable=false>"
        "<path d='M-20 6q7.5-5 15 0t15 0t15 0t15 0t15 0t15 0t15 0t15 0t15 0t15 0'/></svg>")


def meet() -> str:
    """Meet Finn's dolphin: it surfaces through a line of water and waves hello, then rests,
    and hops when the student gives it a name (studybuddy.js)."""
    return f"<div class=finnmeet>{avatar('big')}{_SEA}</div>"
