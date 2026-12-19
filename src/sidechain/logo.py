from __future__ import annotations

from typing import Tuple

CYAN, MAGENTA = "#19F0FF", "#FF2BD6"
LINK = "M88,8H32L10,30V43L24,57H35L53,39H33L28,34L36,26H70Z"
LETTERS = {
    "s": (34, "M38.5,-40H10L0,-30V-28L8,-20H26L34,-12V-10L24,0H-4.5"),
    "i": (0, "M0,-44.5V4.5"),
    "d": (34, "M34,-64V4.5M34,0H10L0,-10V-30L10,-40H34"),
    "e": (34, "M0,-19H34V-30L24,-40H10L0,-30V-10L10,0H36"),
    "c": (32, "M36,-40H10L0,-30V-10L10,0H36"),
    "h": (34, "M0,-64V4.5M0,-40H24L34,-30V4.5"),
    "a": (34, "M1,-40H24L34,-30V4.5M34,0H9L0,-8V-13L9,-21H34"),
    "n": (34, "M0,4.5V-40H24L34,-30V4.5"),
}


def mark(x: float, y: float, size: float, first: str = MAGENTA, second: str = CYAN) -> str:
    return (f'<g transform="translate({x:g} {y:g}) scale({size / 96:g})"><path d="{LINK}" fill="{first}"/>'
            f'<path d="{LINK}" transform="rotate(180 48 48)" fill="{second}"/></g>')


def wordmark(x: float, y: float, scale: float, ink: str, first: str = MAGENTA,
             second: str = CYAN) -> Tuple[str, float]:
    out, at, dots = [], 4.5, [first, second]
    for c in "sidechain":
        width, path = LETTERS[c]
        out.append(f'<path transform="translate({at:g} 0)" d="{path}"/>')
        if c == "i":
            out.append(f'<path transform="translate({at:g} 0)" d="M0,-64V-54" stroke="{dots.pop(0)}"/>')
        at += width + 17
    return (f'<g transform="translate({x:g} {y:g}) scale({scale:g})" fill="none" stroke="{ink}" stroke-width="9">'
            f'{"".join(out)}</g>', (at - 12.5) * scale)
