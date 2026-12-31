from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .filters import filter_output, should_filter
from .pricing import normalize_model

MIN_CHARS = 2000
MIN_GAIN = 0.2
SHELL_TOOLS = ("Bash", "PowerShell")
AGENT_TOOLS = ("Agent", "Task")
BROWSER_TOOL = re.compile(r"^mcp__(claude-in-chrome|Claude_Browser)__(computer|browser_batch)$")
FULL_SCALE = 0.95
SHOT_TIP = ("sidechain: that browser screenshot was full size. scale 0.5 costs about a quarter of the tokens, so use it "
            "by default and keep full size or zoom for small text.")
ROUTE_FROM = ("claude-opus", "claude-fable", "claude-mythos")
ROUTE_TYPES = ("general-purpose",)
KEEP_DAYS = 14
_MODEL = re.compile(r'"model"\s*:\s*"(claude-[^"]+)"')
SAVERS = ("filter", "route", "return", "shots")
RETURN_MIN_CARRIED = 40_000
RETURN_MIN_SAVING = 0.30
RETURN_SKIP = re.compile(
    r"^(/[A-Za-z][\w:.-]*(\s|$)|<(command-|local-command|task-notification|system-reminder|agent-message|side-sessions)"
    r"|\[(Request interrupted|Image|Usage limit|Earlier usage)|\(Re-invocation|I hit my usage limit"
    r"|This session is being continued|Another Claude session|Scheduled (start|resume)|(Check-in|Reminder) the user asked)")
TAIL_BYTES = 262_144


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
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    return events


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path))).rstrip("\\/")


def load_config() -> dict:
    try:
        cfg = json.loads((home() / "config.json").read_text(encoding="utf-8"))
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def project_config(cwd: Optional[str], cfg: Optional[dict] = None) -> dict:
    projects = (load_config() if cfg is None else cfg).get("projects") or {}
    if not cwd or not projects:
        return {}
    here, best = _key(cwd), None
    for p in projects:
        k = _key(p)
        if (here == k or here.startswith(k + os.sep)) and (best is None or len(k) > len(_key(best))):
            best = p
    return projects.get(best) or {} if best else {}


def saver_on(name: str, cwd: Optional[str]) -> bool:
    return project_config(cwd).get(name, True) is not False


def set_saver(name: str, on: bool, project: str) -> dict:
    cfg = load_config()
    projects = cfg.setdefault("projects", {})
    key = _key(project)
    entry = projects.setdefault(key, {})
    if on:
        entry.pop(name, None)
    else:
        entry[name] = False
    if not entry:
        del projects[key]
    path = home() / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return cfg


def mark_session(event: dict, savers: Dict[str, object]) -> None:
    sid = event.get("session_id")
    if not sid:
        return
    path = home() / "sessions" / (re.sub(r"[^\w.-]", "_", str(sid)) + ".json")
    have = {}
    if path.exists():
        try:
            have = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            have = {}
        if all(k in (have.get("savers") or {}) for k in savers):
            return
    have.setdefault("session_id", sid)
    have.setdefault("cwd", event.get("cwd"))
    have.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    have["savers"] = {**savers, **(have.get("savers") or {})}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(have), encoding="utf-8")


def read_markers() -> Dict[str, dict]:
    out = {}
    for f in (home() / "sessions").glob("*.json"):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and m.get("session_id"):
            out[str(m["session_id"])] = m
    return out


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


def _note(texts: Iterable[str], path: Path) -> str:
    lines = sum(t.count("\n") + 1 for t in texts if t)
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
    trimmed[main] += _note(fields.values(), path)
    if isinstance(resp, dict):
        output = {**resp, **trimmed}
    else:
        output = trimmed[""]
    log_event({"action": "filter", "session_id": event.get("session_id"), "agent_id": event.get("agent_id"),
               "tool_use_id": event.get("tool_use_id"), "tool": event.get("tool_name"),
               "before": before, "after": sum(len(v) for v in trimmed.values())})
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": output}}


def _shots_state(event: dict) -> Path:
    name = f"{event.get('session_id') or 'unknown'}-{event.get('agent_id') or 'main'}"
    return home() / "shots" / re.sub(r"[^\w.-]", "_", name)


def screenshot_tip(event: dict) -> Optional[dict]:
    if not BROWSER_TOOL.match(str(event.get("tool_name") or "")):
        return None
    inp = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    actions = inp.get("actions") if isinstance(inp.get("actions"), list) else [{"name": "computer", "input": inp}]
    shots = [a["input"] for a in actions if isinstance(a, dict) and str(a.get("name", "")).endswith("computer")
             and isinstance(a.get("input"), dict) and a["input"].get("action") == "screenshot"]
    if not any(s.get("scale") is None or s["scale"] >= FULL_SCALE for s in shots):
        return None
    state = _shots_state(event)
    if state.exists():
        return None
    state.parent.mkdir(parents=True, exist_ok=True)
    state.touch()
    log_event({"action": "shots", "session_id": event.get("session_id"), "agent_id": event.get("agent_id"),
               "tool_use_id": event.get("tool_use_id")})
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": SHOT_TIP}}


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


def _usage_record(line: str) -> Optional[dict]:
    if '"usage"' not in line:
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    msg = rec.get("message") if isinstance(rec, dict) else None
    if isinstance(msg, dict) and rec.get("type") == "assistant" and isinstance(msg.get("usage"), dict) and msg.get("model") not in (None, "<synthetic>") \
            and not rec.get("isSidechain"):
        return rec
    return None


def _tail_records(path: str) -> List[dict]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            start = max(0, fh.tell() - TAIL_BYTES)
            fh.seek(start)
            lines = fh.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return []
    out, compacted = [], False
    for line in lines[1:] if start else lines:
        rec = _usage_record(line)
        if rec:
            out.append(rec)
            compacted = False
        elif '"compact_boundary"' in line:
            compacted = True
    return [] if compacted else out


def _first_record(path: str, limit: int = 16 * 1024 * 1024) -> Optional[dict]:
    read = 0
    try:
        with open(path, "rb") as fh:
            for raw in fh:
                read += len(raw)
                rec = _usage_record(raw.decode("utf-8", "replace"))
                if rec or read > limit:
                    return rec
    except OSError:
        return None
    return None


def _seconds(ts: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def return_check(event: dict, now: Optional[float] = None) -> Optional[dict]:
    from .claude_code import parse_usage
    from .pricing import PriceBook

    prompt = str(event.get("prompt") or "").lstrip()
    path = event.get("transcript_path")
    if not path or not prompt or RETURN_SKIP.match(prompt):
        return None
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return None
    tail = _tail_records(path)
    if not tail:
        return None
    last = tail[-1]
    then = _seconds(last.get("timestamp") or "")
    if then is None:
        return None
    usages = [parse_usage(r["message"]["usage"]) for r in tail]
    ttl = 3600 if any(u.write_1h for u in usages) else 300
    gap = (now or time.time()) - then
    if gap < ttl + 60:
        return None
    first = _first_record(path)
    if not first:
        return None
    u = usages[-1]
    context = u.prompt + u.output
    head = parse_usage(first["message"]["usage"])
    fresh, shared = head.prompt, head.read
    carried = context - fresh
    price = PriceBook().lookup(last["message"]["model"])
    if price is None or carried < RETURN_MIN_CARRIED:
        return None
    p = price.for_prompt(context)
    rate = (p.write_1h if ttl == 3600 else p.write_5m) / 1e6
    read = p.cache_read / 1e6
    rewrite = (context - shared) * rate + shared * read
    start_fresh = (fresh - shared) * rate + shared * read
    if rewrite - start_fresh < RETURN_MIN_SAVING:
        return None
    return {"gap": gap, "context": context, "fresh": fresh, "carried": carried, "rewrite": rewrite,
            "start_fresh": start_fresh, "last_ts": last.get("timestamp"), "model": last["message"]["model"]}


def _ago(seconds: float) -> str:
    return f"{seconds / 3600:.1f} h" if seconds >= 7200 else f"{seconds / 60:.0f} min"


def user_prompt_submit(event: dict, now: Optional[float] = None) -> Optional[dict]:
    found = return_check(event, now)
    if not found:
        return None
    sid = str(event.get("session_id") or "unknown")
    state = home() / "return" / (re.sub(r"[^\w.-]", "_", sid) + ".json")
    try:
        seen = json.loads(state.read_text(encoding="utf-8")).get("last_ts")
    except (OSError, ValueError, AttributeError):
        seen = None
    if seen == found["last_ts"]:
        log_event({"action": "return_pass", "session_id": sid, "context": found["context"]})
        return None
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"last_ts": found["last_ts"]}), encoding="utf-8")
    log_event({"action": "return", "session_id": sid, "gap_min": round(found["gap"] / 60), "model": found["model"],
               "context": found["context"], "carried": found["carried"], "rewrite": round(found["rewrite"], 4),
               "start_fresh": round(found["start_fresh"], 4)})
    reason = (f"sidechain: {_ago(found['gap'])} since the last reply, so the prompt cache has expired. "
              f"Sending this rewrites {found['context'] / 1000:.0f}k tokens of old context, about "
              f"${found['rewrite']:.2f} at API prices. New task? Run /clear first (about "
              f"${found['start_fresh']:.2f}). Same task? Send it again, or /compact first. "
              "Turn this off with: sidechain guard disable return")
    return {"decision": "block", "reason": reason}


def run_hook(name: str, route_to: Optional[str] = None, route_types: Iterable[str] = ROUTE_TYPES,
             via: str = "env", session: Optional[str] = None, stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        raw = stdin.buffer.read().decode("utf-8", "replace") if hasattr(stdin, "buffer") else stdin.read()
        event = json.loads(raw)
        if session and event.get("session_id") != session:
            return 0
        cwd = event.get("cwd")
        filter_on = saver_on("filter", cwd)
        route = route_to if route_to and (via == "env" or saver_on("route", cwd)) else None
        mark_session(event, {"filter": filter_on, "route": route})
        if name == "session-start":
            _shots_state(event).unlink(missing_ok=True)
        if name == "post-tool-use" and BROWSER_TOOL.match(str(event.get("tool_name") or "")):
            result = screenshot_tip(event) if saver_on("shots", cwd) else None
        elif name == "post-tool-use" and filter_on:
            result = post_tool_use(event)
        elif name == "user-prompt-submit" and saver_on("return", cwd):
            result = user_prompt_submit(event)
        elif name == "pre-tool-use":
            result = pre_tool_use(event, route, route_types, via)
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
