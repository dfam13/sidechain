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


def parse_since(value: str) -> str:
    m = re.fullmatch(r"(\d+)\s*([hdw])", value.strip())
    if not m:
        # Python 3.10 reads neither 20261101 nor a final Z.
        text = re.sub(r"^(\d{4})(\d\d)(\d\d)\b", r"\1-\2-\3", value.strip())
        try:
            when = datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", text))
        except ValueError:
            raise argparse.ArgumentTypeError("use 30d, 12h, 2w or a date like 2026-11-01")
        return (when.astimezone(timezone.utc) if when.tzinfo else when).strftime("%Y-%m-%dT%H:%M:%S")
    n, unit = int(m.group(1)), m.group(2)
    try:
        when = datetime.now(timezone.utc) - timedelta(hours=n * {"h": 1, "d": 24, "w": 168}[unit])
    except OverflowError:
        raise argparse.ArgumentTypeError("that is too long ago")
    return when.strftime("%Y-%m-%dT%H:%M:%S")


def parse_window(value: str) -> int:
    m = re.fullmatch(r"(\d+)([kKmM]?)", value.strip())
    n = int(m.group(1)) * {"": 1, "k": 1000, "m": 1_000_000}[m.group(2).lower()] if m else 0
    if n < 100_000:
        raise argparse.ArgumentTypeError("use 100k tokens or more, e.g. 300k")
    return n


def parse_percent(value: str) -> float:
    m = re.fullmatch(r"(\d{1,3})%?", value.strip())
    if not m or not 0 < int(m.group(1)) <= 100:
        raise argparse.ArgumentTypeError("use a percentage from 1 to 100")
    return int(m.group(1)) / 100


def _use_color(no_color: bool) -> bool:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    color = sys.stdout.isatty() and not no_color and not os.environ.get("NO_COLOR")
    if color and os.name == "nt":
        os.system("")
    return color


def _summary(args):
    from .claude_code import default_root, find_logs, only_since, read_session_files
    from .compare import guard_comparison
    from .guard import read_events, read_markers
    from .ledger import price_sessions
    from .limits import plan_limits
    from .mcp import unused_servers
    from .policies import guard_savings, model_switches, replay
    from .pricing import PriceBook
    from .report import summarize
    from .whatif import advice, what_if

    root = Path(args.root).expanduser() if args.root else default_root()
    if not root.exists():
        print(f"no Claude Code logs at {root} (use --root)", file=sys.stderr)
        return None, 2
    try:
        book = PriceBook.from_file(args.pricing)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"can't use the prices in {args.pricing}: {exc!r}", file=sys.stderr)
        return None, 2
    started = time.time()
    files = find_logs(root)
    print(f"reading {len(files)} log files from {root}", file=sys.stderr)
    sessions = list(read_session_files(files).values())
    if args.session:
        sessions = [s for s in sessions if s.session_id.startswith(args.session)]
    if args.project:
        needle = args.project.lower()
        sessions = [s for s in sessions if needle in s.project.lower() or needle in s.title.lower()]
    everything, sessions = sessions, only_since(sessions, args.since)
    if not sessions:
        print("no sessions match", file=sys.stderr)
        return None, 1
    price_sessions(sessions, book)
    policies, combined = replay(sessions, book)
    events = [e for e in read_events() if not args.since or (e.get("ts") or "") >= args.since]
    guard = guard_savings(sessions, events, book)
    total = sum(s.total_cost for s in sessions)
    limits = plan_limits(everything, combined.saved / total if total else 0.0)
    compare = guard_comparison(sessions, read_markers())
    summary = summarize(sessions, book, policies, combined, top=getattr(args, "top", 8),
                        redact=getattr(args, "redact", False), guard=guard, limits=limits, compare=compare,
                        switches=model_switches(sessions, book), mcp=unused_servers(sessions, total))
    cuts = {k: getattr(args, k, None) for k in ("replies", "shell", "tools")}
    summary["what_if"] = what_if(sessions, total, cuts)
    summary["advice"] = advice(summary)
    print(f"done in {time.time() - started:.1f}s", file=sys.stderr)
    return summary, 0


def _report(args, renderer) -> int:
    summary, code = _summary(args)
    if summary is None:
        return code
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(renderer(summary, color=_use_color(args.no_color)))
    return 0


def check(args) -> int:
    from .report import render_check

    return _report(args, render_check)


def audit(args) -> int:
    from .report import render

    return _report(args, render)


def card_cmd(args) -> int:
    from .card import render_card, write_card
    from .report import price_notes

    summary, code = _summary(args)
    if summary is None:
        return code
    for note in price_notes(summary):
        print("note: " + note, file=sys.stderr)
    try:
        path = write_card(render_card(summary, amounts=not args.no_amounts), Path(args.out))
    except (OSError, RuntimeError) as exc:
        print(f"no card written: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {path}")
    return 0


def guard_cmd(args) -> int:
    from .guard import SAVERS, home, load_config, read_events, read_markers, set_saver
    from .install import install, installed, settings_path, temporary_run, uninstall

    if args.action in ("enable", "disable"):
        if not args.saver:
            print(f"say which saver to {args.action}: {', '.join(SAVERS)}", file=sys.stderr)
            return 2
        project = args.project or os.getcwd()
        set_saver(args.saver, args.action == "enable", project)
        print(f"{args.saver} {args.action}d for {project}")
        if args.saver == "route":
            print("note: per-repo routing applies with --route-via hook; env routing stays on everywhere")
        return 0

    if args.action == "status":
        seen = set()
        for scope in ("user", "project", "local"):
            path = settings_path(scope)
            if path.resolve() in seen:
                continue
            seen.add(path.resolve())
            hooks = installed(path)
            print(f"{scope:8s} {path}: " + ("; ".join(hooks) if hooks else "not installed"))
        for project, switches in sorted((load_config().get("projects") or {}).items()):
            off = [k for k, v in switches.items() if v is False]
            if off:
                print(f"off      {project}: {', '.join(off)}")
        print(f"sessions {len(read_markers())} with the guard on")
        events = read_events()
        filtered = [e for e in events if e.get("action") == "filter"]
        routed = [e for e in events if e.get("action") == "route"]
        cut = sum(e.get("before", 0) - e.get("after", 0) for e in filtered)
        print(f"log      {home() / 'guard.jsonl'}: {len(filtered)} outputs trimmed ({cut:,} chars), "
              f"{len(routed)} subagents routed")
        if (home() / "errors.log").exists():
            print(f"errors   {home() / 'errors.log'}")
        return 0

    session = args.session
    if session == "current":
        session = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not session:
            print("not inside a Claude Code session; pass its id: --session ID", file=sys.stderr)
            return 2
    scope = args.scope or ("local" if session else "user")
    path = settings_path(scope)
    if args.action == "install":
        if temporary_run() and not args.dry_run:
            print(f"the guard needs a permanent install, and {temporary_run()} isn't one. Run:\n"
                  "  pip install sidechain\n  sidechain guard install", file=sys.stderr)
            return 1
        types = tuple(t.strip() for t in args.route_types.split(",") if t.strip())
        try:
            settings = install(path, args.route, types, via=args.route_via, session=session,
                               compact=args.compact, dry_run=args.dry_run)
        except ValueError as exc:
            print(f"not installed: {exc}", file=sys.stderr)
            return 1
        if args.dry_run:
            print(json.dumps({k: settings[k] for k in ("autoCompactWindow", "env", "hooks") if k in settings}, indent=2))
            return 0
        print(f"installed in {path}")
        for line in installed(path):
            print(f"  {line}")
        undo = "sidechain guard uninstall" + (f" --scope {scope}" if scope != "user" else "")
        if session:
            print(f"only session {session} uses it; `{undo}` removes it")
        else:
            print(f"restart Claude Code sessions to pick it up; `{undo}` removes it")
        return 0
    try:
        changed = uninstall(path, dry_run=args.dry_run)
    except ValueError as exc:
        print(f"not removed: {exc}", file=sys.stderr)
        return 1
    print(("removed from " if changed else "nothing to remove in ") + str(path))
    return 0


def hook_cmd(args) -> int:
    from .guard import ROUTE_TYPES, run_hook

    types = tuple(t for t in (args.route_types or "").split(",") if t) or ROUTE_TYPES
    return run_hook(args.event, route_to=args.route, route_types=types, via=args.route_via, session=args.session)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sidechain", description="See what a token saver would really take off your Claude Code bill.")
    parser.add_argument("--version", action="version", version=f"sidechain {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="{check,audit,card,guard}")

    logs = argparse.ArgumentParser(add_help=False)
    logs.add_argument("--root", help="Claude Code projects folder (default: ~/.claude/projects)")
    logs.add_argument("--since", type=parse_since, help="only what you spent since 30d, 12h, 2w or a date like 2026-11-01")
    logs.add_argument("--project", help="only sessions whose folder or title contains this text")
    logs.add_argument("--session", help="only the session whose id starts with this")
    logs.add_argument("--pricing", help="JSON file with model prices in USD per million tokens")
    cuts = argparse.ArgumentParser(add_help=False)
    cuts.add_argument("--replies", type=parse_percent, metavar="PCT", help="how much shorter replies get (default 50)")
    cuts.add_argument("--shell", type=parse_percent, metavar="PCT", help="how much command output is cut (default 90)")
    cuts.add_argument("--tools", type=parse_percent, metavar="PCT", help="how much all tool output is cut (default 85)")
    text = argparse.ArgumentParser(add_help=False)
    text.add_argument("--json", action="store_true", help="print JSON instead of the report")
    text.add_argument("--redact", action="store_true", help="hash commands, paths and titles")
    text.add_argument("--no-color", action="store_true")

    c = sub.add_parser("check", parents=[logs, cuts, text],
                       help="what a token saver would really take off your bill (default)")
    c.set_defaults(func=check)

    a = sub.add_parser("audit", parents=[logs, cuts, text], help="the full report: tasks, context, replay, limits")
    a.add_argument("--top", type=int, default=8, help="how many expensive context items to list")
    a.set_defaults(func=audit)

    d = sub.add_parser("card", parents=[logs, cuts], help="save your result as an image to share")
    d.add_argument("--out", "-o", default="sidechain.svg", help="file to write, .svg or .png (default: sidechain.svg)")
    d.add_argument("--no-amounts", action="store_true", help="leave dollar amounts off the card")
    d.set_defaults(func=card_cmd)

    g = sub.add_parser("guard", help="install hooks that apply the savers live in Claude Code")
    g.add_argument("action", choices=["install", "uninstall", "status", "enable", "disable"])
    g.add_argument("saver", nargs="?", choices=["filter", "route", "return", "shots"], help="for enable and disable")
    g.add_argument("--project", help="repo folder for enable and disable (default: current folder)")
    g.add_argument("--scope", choices=["user", "project", "local"],
                   help="user: ~/.claude/settings.json (default), project: .claude/settings.json, "
                        "local: .claude/settings.local.json (default with --session)")
    g.add_argument("--session", nargs="?", const="current", metavar="ID",
                   help="install for one session only; without an id, the session you run this from")
    g.add_argument("--route", metavar="MODEL", help="route subagents to this model alias, e.g. sonnet")
    g.add_argument("--route-types", default="general-purpose", help="subagent types to route, comma separated")
    g.add_argument("--route-via", choices=["env", "hook"], default="env",
                   help="env: set CLAUDE_CODE_SUBAGENT_MODEL, works in every mode (default); "
                        "hook: change the Agent call, only general-purpose subagents, off in auto mode")
    g.add_argument("--compact", metavar="TOKENS", type=parse_window,
                   help="compact the conversation earlier, e.g. 300k (Claude Code's default is about 400k)")
    g.add_argument("--dry-run", action="store_true", help="print the result without writing")
    g.set_defaults(func=guard_cmd)

    h = sub.add_parser("hook")
    h.add_argument("event", choices=["pre-tool-use", "post-tool-use", "session-start", "user-prompt-submit"])
    h.add_argument("--route")
    h.add_argument("--route-types")
    h.add_argument("--compact")
    h.add_argument("--route-via", choices=["env", "hook"], default="hook")
    h.add_argument("--session")
    h.set_defaults(func=hook_cmd)
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
        argv = ["check"] + argv
    args = build_parser().parse_args(argv)
    return args.func(args)
