from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import List, Optional

from .guard import BROWSER_TOOL, ROUTE_TYPES

TIMEOUT = 10
ENV_KEY = "CLAUDE_CODE_SUBAGENT_MODEL"
COMPACT_KEY = "autoCompactWindow"
OLD_START = ["-m", "sidechain", "hook"]
ENTRY = "from sidechain.cli import main"
START = f"import sys; sys.path.append(sys.argv.pop(1)); import site; site.main(); {ENTRY}; sys.exit(main())"


def settings_path(scope: str, cwd: Optional[str] = None) -> Path:
    if scope == "user":
        base = os.environ.get("CLAUDE_CONFIG_DIR")
        return (Path(base) if base else Path.home() / ".claude") / "settings.json"
    folder = Path(cwd or os.getcwd()) / ".claude"
    return folder / ("settings.local.json" if scope == "local" else "settings.json")


def temporary_run() -> Optional[str]:
    if os.environ.get("SIDECHAIN_PLUGIN"):
        return "the plugin"
    prefix = sys.prefix.replace("\\", "/")
    if "/archive-v0/" in prefix or "/uv/cache/" in prefix:
        return "uvx"
    return "pipx run" if "/pipx/.cache/" in prefix or "/.cache/pipx/" in prefix else None


def _handler(args: List[str]) -> dict:
    folder = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return {"type": "command", "command": sys.executable,
            "args": ["-I", "-S", "-c", START, folder, "hook", *args], "timeout": TIMEOUT}


def _hook_args(handler: dict) -> Optional[List[str]]:
    args = handler.get("args") if isinstance(handler, dict) else None
    if not isinstance(args, list):
        return None
    if args[:3] == OLD_START:
        return args[3:]
    if len(args) > 5 and args[2] == "-c" and ENTRY in str(args[3]) and args[5] == "hook":
        return args[6:]
    return None


def is_ours(handler: dict) -> bool:
    return _hook_args(handler) is not None


def _arg(args: List[str], flag: str) -> Optional[str]:
    if flag in args and args.index(flag) + 1 < len(args):
        return args[args.index(flag) + 1]
    return None


def hook_groups(route_to: Optional[str] = None, route_types=ROUTE_TYPES, via: str = "env",
                session: Optional[str] = None, compact: Optional[int] = None) -> dict:
    extra = ["--route", route_to, "--route-types", ",".join(route_types), "--route-via", via] if route_to else []
    if compact:
        extra += ["--compact", str(compact)]
    if session:
        extra += ["--session", session]
    groups = {"PostToolUse": [{"matcher": m, "hooks": [_handler(["post-tool-use", *extra])]}
                              for m in ("^(Bash|PowerShell)$", BROWSER_TOOL.pattern)],
              "SessionStart": [{"hooks": [_handler(["session-start", *extra])]}],
              "UserPromptSubmit": [{"hooks": [_handler(["user-prompt-submit", *extra])]}]}
    if route_to:
        groups["PreToolUse"] = [{"matcher": "^(Agent|Task)$", "hooks": [_handler(["pre-tool-use", *extra])]}]
    return groups


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8-sig").strip()
    settings = json.loads(text) if text else {}
    if not isinstance(settings, dict):
        raise ValueError(f"{path} doesn't hold a JSON object")
    return settings


def _hooks(group) -> list:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return hooks if isinstance(hooks, list) else []


def strip(settings: dict) -> dict:
    hooks = settings.get("hooks")
    env_routes, compacts = set(), set()
    if isinstance(hooks, dict):
        for event in list(hooks):
            before = hooks[event] if isinstance(hooks[event], list) else []
            groups = []
            for group in before:
                ours = [h for h in _hooks(group) if is_ours(h)]
                for h in ours:
                    compacts.add(_arg(h["args"], "--compact"))
                    if _arg(h["args"], "--route-via") == "env":
                        env_routes.add(_arg(h["args"], "--route"))
                kept = [h for h in _hooks(group) if not is_ours(h)]
                if kept or not ours:
                    groups.append({**group, "hooks": kept} if ours else group)
            if groups:
                hooks[event] = groups
            elif before:
                del hooks[event]
                if not hooks:
                    del settings["hooks"]
    env = settings.get("env")
    if isinstance(env, dict) and env.get(ENV_KEY) in env_routes:
        del env[ENV_KEY]
        if not env:
            del settings["env"]
    if str(settings.get(COMPACT_KEY)) in compacts:
        del settings[COMPACT_KEY]
    return settings


def merged(settings: dict, groups: dict, env_route: Optional[str] = None, compact: Optional[int] = None) -> dict:
    settings = strip(settings)
    for key in ("env", "hooks"):
        if settings.get(key) is None:
            settings.pop(key, None)
        elif not isinstance(settings[key], dict):
            raise ValueError(f'"{key}" in the settings file is not an object; fix that first')
    for event in groups:
        if not isinstance(settings.get("hooks", {}).get(event) or [], list):
            raise ValueError(f'"{event}" in the settings file is not a list; fix that first')
    if compact:
        if settings.get(COMPACT_KEY) not in (None, compact):
            raise ValueError(f"{COMPACT_KEY} is already set to {settings[COMPACT_KEY]!r}; remove it first")
        settings[COMPACT_KEY] = compact
    if env_route:
        env = settings.setdefault("env", {})
        if env.get(ENV_KEY) not in (None, env_route):
            raise ValueError(f"{ENV_KEY} is already set to {env[ENV_KEY]!r}; "
                             "remove it or use --route-via hook")
        env[ENV_KEY] = env_route
    hooks = settings.setdefault("hooks", {})
    for event, new in groups.items():
        hooks[event] = (hooks.get(event) or []) + new
    return settings


def _write(path: Path, settings: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".sidechain-backup")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def install(path: Path, route_to: Optional[str] = None, route_types=ROUTE_TYPES, via: str = "env",
            session: Optional[str] = None, compact: Optional[int] = None, dry_run: bool = False) -> dict:
    env_route = route_to if route_to and via == "env" else None
    if env_route and session:
        raise ValueError("env routing can't be limited to one session; add --route-via hook")
    if compact and session:
        raise ValueError("the compaction window can't be limited to one session; "
                         "`claude --autocompact 300k` sets it for one launch")
    settings = merged(_load(path), hook_groups(route_to, route_types, via, session, compact), env_route, compact)
    if not dry_run:
        _write(path, settings)
    return settings


def uninstall(path: Path, dry_run: bool = False) -> bool:
    if not path.exists():
        return False
    before = _load(path)
    after = strip(json.loads(json.dumps(before)))
    changed = after != before
    if changed and not dry_run:
        _write(path, after)
    return changed


def installed(path: Path) -> List[str]:
    try:
        settings = _load(path)
    except (OSError, ValueError):
        return []
    found = []
    hooks = settings.get("hooks")
    for event, groups in hooks.items() if isinstance(hooks, dict) else ():
        for group in groups if isinstance(groups, list) else []:
            for h in _hooks(group):
                args = _hook_args(h)
                if args is not None:
                    old = " (old command, run guard install again)" if h["args"][:3] == OLD_START else ""
                    found.append(f"{event}: {' '.join(args)}{old}")
    env = settings.get("env")
    if found and isinstance(env, dict) and env.get(ENV_KEY):
        found.append(f"env: {ENV_KEY}={env[ENV_KEY]}")
    if found and settings.get(COMPACT_KEY):
        found.append(f"{COMPACT_KEY}: {settings[COMPACT_KEY]}")
    return found
