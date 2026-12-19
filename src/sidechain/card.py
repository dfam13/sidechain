from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path
from typing import List, Optional

from .report import money

WIDTH, HEIGHT = 1200, 630
BG, INK, MUTED, TRACK, PROMISED, REAL = "#0F1420", "#F3F5F9", "#9AA5B8", "#1C2434", "#5B677D", "#4C7DFF"
FONT = "'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MARK = ((36, 0), (26, 0), (14, 0), (56, 1), (14, 0), (26, 0), (36, 0))
BROWSERS = ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge", "microsoft-edge")
BROWSER_PATHS = (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                 r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                 r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                 "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")


def mark(x: float, y: float, size: float = 64, ink: str = INK, accent: str = REAL) -> str:
    bars = "".join(f'<rect x="{2 + i * 9}" y="{32 - h / 2:g}" width="6" height="{h}" rx="3" '
                   f'fill="{accent if hot else ink}"/>' for i, (h, hot) in enumerate(MARK))
    return f'<g transform="translate({x:g} {y:g}) scale({size / 64:g})">{bars}</g>'


def _text(x: float, y: float, size: int, body: str, fill: str = INK, weight: int = 400, anchor: str = "start") -> str:
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}">{escape(body)}</text>')


def _rows(summary: dict) -> List[str]:
    left, width, top, step = 64, 820, 218, 106
    out = []
    for i, w in enumerate(summary["what_if"]):
        y = top + i * step
        out.append(_text(left, y, 23, f"Cut {w['name']} by {w['cut'] * 100:.0f}%", weight=600))
        for dy, value, fill, figure, note in (
                (14, w["cut"], PROMISED, f"{w['cut'] * 100:.0f}%", f"of {w['name']}"),
                (40, w["share"], REAL, f"{w['share'] * 100:.1f}%", "of the bill, at best")):
            bar = max(4.0, width * value)
            real = fill == REAL
            out.append(f'<rect x="{left}" y="{y + dy}" width="{bar:.1f}" height="18" rx="4" fill="{fill}"/>')
            out.append(f'<text x="{left + bar + 12:.1f}" y="{y + dy + 16}" font-size="{21 if real else 18}" '
                       f'font-weight="{700 if real else 400}" fill="{INK if real else MUTED}">'
                       f'{figure} <tspan font-weight="400" fill="{MUTED}">{escape(note)}</tspan></text>')
    return out


def render_card(summary: dict, amounts: bool = True) -> str:
    n = summary["sessions"]
    meta = f"{n} session{'s' if n != 1 else ''} · {summary['range'][0]} to {summary['range'][1]}"
    if amounts:
        total = summary["total"]
        meta = f"{f'${total:,.0f}' if total >= 10 else money(total)} at API prices · {meta}"
    reads = summary["components"].get("reads", 0) / summary["total"] if summary["total"] else 0
    body = [
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BG}"/>',
        mark(60, 44, 52),
        _text(126, 80, 28, "sidechain", weight=600),
        _text(WIDTH - 64, 78, 19, meta, MUTED, anchor="end"),
        _text(64, 164, 34, "What a token saver would really take off my Claude Code bill", weight=700),
        *_rows(summary),
        f'<rect x="64" y="546" width="{WIDTH - 128}" height="1" fill="{TRACK}"/>',
        _text(64, 586, 20, f"{reads * 100:.0f}% of it went on re-reading old context", INK),
        _text(WIDTH - 64, 586, 20, "github.com/dfam13/sidechain", MUTED, anchor="end"),
    ]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" '
            f'height="{HEIGHT}" font-family="{FONT}">' + "\n".join(body) + "</svg>\n")


def find_browser() -> Optional[str]:
    for name in BROWSERS:
        if shutil.which(name):
            return shutil.which(name)
    return next((p for p in map(os.path.expandvars, BROWSER_PATHS) if os.path.exists(p)), None)


def write_card(svg: str, path: Path) -> Path:
    path = path.expanduser().resolve()
    if path.suffix.lower() != ".png":
        path.write_text(svg, encoding="utf-8")
        return path
    browser = find_browser()
    if not browser:
        raise RuntimeError("a .png needs Chrome, Chromium or Edge; use a .svg name instead")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page, shot = Path(tmp) / "card.html", Path(tmp) / "card.png"
        page.write_text(f'<meta charset="utf-8"><style>body{{margin:0}}svg{{display:block}}</style>{svg}',
                        encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}/profile",
                        "--no-first-run", "--force-device-scale-factor=2", f"--window-size={WIDTH},{HEIGHT}",
                        f"--screenshot={shot}", page.as_uri()], capture_output=True, timeout=60)
        if not shot.exists():
            raise RuntimeError(f"{Path(browser).name} made no image; use a .svg name instead")
        shutil.copyfile(shot, path)
    return path
