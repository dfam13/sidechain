from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import List, Optional

from .guard import ROUTE_TYPES

TIMEOUT = 10


def settings_path(scope: str, cwd: Optional[str] = None) -> Path:
    if scope == "user":
        base = os.environ.get("CLAUDE_CONFIG_DIR")
        return (Path(base) if base else Path.home() / ".claude") / "settings.json"
    folder = Path(cwd or os.getcwd()) / ".claude"
    return folder / ("settings.local.json" if scope == "local" else "settings.json")


def _handler(args: List[str]) -> dict:
    return {"type": "command", "command": sys.executable, "args": ["-m", "sidechain", "hook", *args],
            "timeout": TIMEOUT}


def is_ours(handler: dict) -> bool:
    args = handler.get("args") or []
    return list(args[:3]) == ["-m", "sidechain", "hook"]


def hook_groups(route_to: Optional[str] = None, route_types=ROUTE_TYPES) -> dict:
    groups = {"PostToolUse": [{"matcher": "^(Bash|PowerShell)$", "hooks": [_handler(["post-tool-use"])]}]}
    if route_to:
        args = ["pre-tool-use", "--route", route_to, "--route-types", ",".join(route_types)]
        groups["PreToolUse"] = [{"matcher": "^(Agent|Task)$", "hooks": [_handler(args)]}]
    return groups


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    return json.loads(text) if text else {}


def strip(settings: dict) -> dict:
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for event in list(hooks):
        groups = []
        for group in hooks[event] or []:
            kept = [h for h in group.get("hooks", []) if not is_ours(h)]
            if kept:
                groups.append({**group, "hooks": kept})
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        del settings["hooks"]
    return settings


def merged(settings: dict, groups: dict) -> dict:
    settings = strip(settings)
    hooks = settings.setdefault("hooks", {})
    for event, new in groups.items():
        hooks.setdefault(event, []).extend(new)
    return settings


def _write(path: Path, settings: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".sidechain-backup")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def install(path: Path, route_to: Optional[str] = None, route_types=ROUTE_TYPES, dry_run: bool = False) -> dict:
    settings = merged(_load(path), hook_groups(route_to, route_types))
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
    for event, groups in (settings.get("hooks") or {}).items():
        for group in groups or []:
            for h in group.get("hooks", []):
                if is_ours(h):
                    found.append(f"{event}: {' '.join(h['args'][3:])}")
    return found
