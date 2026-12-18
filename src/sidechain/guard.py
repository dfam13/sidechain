from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Iterable, List, Optional

from .filters import filter_output, should_filter
from .pricing import normalize_model

MIN_CHARS = 2000
MIN_GAIN = 0.2
SHELL_TOOLS = ("Bash", "PowerShell")
AGENT_TOOLS = ("Agent", "Task")
ROUTE_FROM = ("claude-opus", "claude-fable", "claude-mythos")
ROUTE_TYPES = ("general-purpose",)
KEEP_DAYS = 14
_MODEL = re.compile(r'"model"\s*:\s*"(claude-[^"]+)"')


def home() -> Path:
    return Path(os.environ.get("SIDECHAIN_HOME") or Path.home() / ".sidechain")


def log_event(event: dict) -> None:
    path = home() / "guard.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event) + "\n")


def read_events(path: Optional[Path] = None) -> List[dict]:
    path = path or home() / "guard.jsonl"
    if not path.exists():
        return []
    events = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    return events


def _prune(folder: Path) -> None:
    marker = folder / ".pruned"
    if marker.exists() and time.time() - marker.stat().st_mtime < 86400:
        return
    cutoff = time.time() - KEEP_DAYS * 86400
    for f in folder.glob("*/*.txt"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
    marker.touch()


def _save_full(event: dict, text: str) -> Path:
    folder = home() / "out"
    target = folder / (event.get("session_id") or "unknown")
    target.mkdir(parents=True, exist_ok=True)
    name = event.get("tool_use_id") or str(int(time.time() * 1000))
    path = target / f"{name}.txt"
    path.write_text(text, encoding="utf-8")
    _prune(folder)
    return path


def _note(before: str, path: Path) -> str:
    lines = before.count("\n") + 1
    return (f"\n[sidechain: trimmed {lines} lines to head, tail and error lines. "
            f"Full output: {path}]")


def post_tool_use(event: dict) -> Optional[dict]:
    if event.get("tool_name") not in SHELL_TOOLS:
        return None
    command = str((event.get("tool_input") or {}).get("command") or "")
    if not should_filter(command):
        return None
    resp = event.get("tool_response")
    if isinstance(resp, dict):
        stdout, stderr = resp.get("stdout"), resp.get("stderr") or ""
        if not isinstance(stdout, str) or not isinstance(stderr, str) or resp.get("isImage"):
            return None
        fields = {"stdout": stdout, "stderr": stderr}
    elif isinstance(resp, str):
        fields = {"": resp}
    else:
        return None
    before = sum(len(v) for v in fields.values())
    if before < MIN_CHARS:
        return None
    trimmed = {k: filter_output(v) if v else v for k, v in fields.items()}
    after = sum(len(v) for v in trimmed.values())
    if after > before * (1 - MIN_GAIN):
        return None
    full = "\n".join(f"--- {k} ---\n{v}" if k else v for k, v in fields.items() if v)
    path = _save_full(event, full)
    main = "stdout" if isinstance(resp, dict) else ""
    trimmed[main] += _note(fields[main], path)
    if isinstance(resp, dict):
        output = {**resp, **trimmed}
    else:
        output = trimmed[""]
    log_event({"action": "filter", "session_id": event.get("session_id"), "agent_id": event.get("agent_id"),
               "tool_use_id": event.get("tool_use_id"), "tool": event.get("tool_name"),
               "before": before, "after": sum(len(v) for v in trimmed.values())})
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": output}}


def parent_model(transcript_path: Optional[str]) -> Optional[str]:
    if not transcript_path:
        return None
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 262_144))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    found = _MODEL.findall(tail)
    return found[-1] if found else None


def pre_tool_use(event: dict, route_to: Optional[str], route_types: Iterable[str] = ROUTE_TYPES,
                 via: str = "env") -> Optional[dict]:
    if not route_to or event.get("tool_name") not in AGENT_TOOLS:
        return None
    if via == "hook" and event.get("permission_mode") == "auto":
        return None
    inp = event.get("tool_input")
    if not isinstance(inp, dict) or inp.get("model"):
        return None
    kind = inp.get("subagent_type") or "general-purpose"
    if kind not in set(route_types):
        return None
    parent = parent_model(event.get("transcript_path"))
    if not parent or not normalize_model(parent).startswith(ROUTE_FROM):
        return None
    log_event({"action": "route", "via": via, "session_id": event.get("session_id"), "agent_id": event.get("agent_id"),
               "tool_use_id": event.get("tool_use_id"), "subagent_type": kind, "from": parent, "to": route_to})
    if via != "hook":
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {**inp, "model": route_to}}}


def run_hook(name: str, route_to: Optional[str] = None, route_types: Iterable[str] = ROUTE_TYPES,
             via: str = "env", stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        raw = stdin.buffer.read().decode("utf-8", "replace") if hasattr(stdin, "buffer") else stdin.read()
        event = json.loads(raw)
        if name == "post-tool-use":
            result = post_tool_use(event)
        elif name == "pre-tool-use":
            result = pre_tool_use(event, route_to, route_types, via)
        else:
            result = None
        if result:
            stdout.write(json.dumps(result))
            stdout.flush()
    except Exception:
        try:
            home().mkdir(parents=True, exist_ok=True)
            with open(home() / "errors.log", "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + traceback.format_exc() + "\n")
        except OSError:
            pass
    return 0
