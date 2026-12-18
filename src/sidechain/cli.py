from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__
from .claude_code import default_root, find_logs, read_session_files
from .ledger import price_sessions
from .policies import replay
from .pricing import PriceBook
from .report import render, summarize


def parse_since(value: str) -> str:
    m = re.fullmatch(r"(\d+)\s*([hdw])", value.strip())
    if not m:
        return value
    n, unit = int(m.group(1)), m.group(2)
    delta = {"h": timedelta(hours=n), "d": timedelta(days=n), "w": timedelta(weeks=n)}[unit]
    return (datetime.now(timezone.utc) - delta).strftime("%Y-%m-%dT%H:%M:%S")


def _use_color(no_color: bool) -> bool:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    color = sys.stdout.isatty() and not no_color and not os.environ.get("NO_COLOR")
    if color and os.name == "nt":
        os.system("")
    return color


def audit(args) -> int:
    root = Path(args.root).expanduser() if args.root else default_root()
    if not root.exists():
        print(f"no Claude Code logs at {root} (use --root)", file=sys.stderr)
        return 2
    started = time.time()
    files = find_logs(root)
    print(f"reading {len(files)} log files from {root}", file=sys.stderr)
    sessions = list(read_session_files(files).values())
    if args.session:
        sessions = [s for s in sessions if s.session_id.startswith(args.session)]
    if args.project:
        needle = args.project.lower()
        sessions = [s for s in sessions if needle in s.project.lower() or needle in s.title.lower()]
    if args.since:
        since = parse_since(args.since)
        sessions = [s for s in sessions if s.last_ts >= since]
    if not sessions:
        print("no sessions match", file=sys.stderr)
        return 1
    book = PriceBook.from_file(args.pricing)
    price_sessions(sessions, book)
    policies, combined = replay(sessions, book)
    summary = summarize(sessions, book, policies, combined, top=args.top, redact=args.redact)
    print(f"done in {time.time() - started:.1f}s", file=sys.stderr)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(render(summary, color=_use_color(args.no_color)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sidechain", description="Cost per verified task for your coding agent.")
    parser.add_argument("--version", action="version", version=f"sidechain {__version__}")
    sub = parser.add_subparsers(dest="command")
    a = sub.add_parser("audit", help="price your Claude Code history and replay what each saver would have saved")
    a.add_argument("--root", help="Claude Code projects folder (default: ~/.claude/projects)")
    a.add_argument("--since", help="only sessions active since 30d, 12h, 2w or a date like 2026-11-01")
    a.add_argument("--project", help="only sessions whose folder or title contains this text")
    a.add_argument("--session", help="only the session whose id starts with this")
    a.add_argument("--top", type=int, default=8, help="how many expensive context items to list")
    a.add_argument("--pricing", help="JSON file with model prices in USD per million tokens")
    a.add_argument("--json", action="store_true", help="print JSON instead of the report")
    a.add_argument("--redact", action="store_true", help="hash commands, paths and titles")
    a.add_argument("--no-color", action="store_true")
    return parser


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
        argv = ["audit"] + argv
    args = parser.parse_args(argv)
    return audit(args)
