from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from .model import Item, Request, Session, Thread, ToolCall, Usage

WANTED = {"user", "assistant", "system", "attachment", "custom-title", "cost-state"}
TEXT_FIELDS = {"sessionId", "agentId", "timestamp", "cwd", "customTitle", "requestId", "uuid"}
IMAGE_CHARS = 6000
KEEP_TEXT_TOOLS = {"Bash", "PowerShell"}
KEEP_TEXT_MIN = 1500
NOT_HUMAN = ("<local-command", "<command-name>", "<command-message>", "[Request interrupted",
             "<system-reminder>", "[Image", "<task-notification", "[Usage limit", "[Earlier usage",
             "I hit my usage limit while you were working")
LIMIT_HIT = "[Usage limit reached"
LIMIT_RESET = "I hit my usage limit while you were working"
CONNECTOR = re.compile(r'connector is named "([^"]+)"')


def default_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def find_logs(root: Path) -> List[Path]:
    return sorted(p for p in root.rglob("*.jsonl") if p.is_file())


def iter_records(path: Path) -> Iterator[dict]:
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"skipped {path}: {exc.strerror}", file=sys.stderr)
        return
    with fh:
        for line in fh:
            if line.startswith('{"type":"'):
                end = line.find('"', 9)
                if line[9:end] not in WANTED:
                    continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict) and isinstance(rec.get("type"), str) and rec["type"] in WANTED:
                yield {k: v for k, v in rec.items() if k not in TEXT_FIELDS or isinstance(v, str)}


def _int(d, key) -> int:
    n = d.get(key) if isinstance(d, dict) else 0
    return int(n) if isinstance(n, (int, float)) and 0 < n < float("inf") else 0


def parse_usage(u: dict) -> Usage:
    cc = u.get("cache_creation")
    w5, w1 = _int(cc, "ephemeral_5m_input_tokens"), _int(cc, "ephemeral_1h_input_tokens")
    w5 += max(0, _int(u, "cache_creation_input_tokens") - w5 - w1)
    return Usage(input=_int(u, "input_tokens"), write_5m=w5, write_1h=w1,
                 read=_int(u, "cache_read_input_tokens"), output=_int(u, "output_tokens"),
                 thinking=_int(u.get("output_tokens_details"), "thinking_tokens"),
                 web_searches=_int(u.get("server_tool_use"), "web_search_requests"))


def parse_model_usage(mu: dict) -> Usage:
    w5, w1 = _int(mu, "cacheCreationEphemeral5mInputTokens"), _int(mu, "cacheCreationEphemeral1hInputTokens")
    w5 += max(0, _int(mu, "cacheCreationInputTokens") - w5 - w1)
    return Usage(input=_int(mu, "inputTokens"), write_5m=w5, write_1h=w1,
                 read=_int(mu, "cacheReadInputTokens"), output=_int(mu, "outputTokens"),
                 thinking=_int(mu, "thinkingTokens"), web_searches=_int(mu, "webSearchRequests"))


def _text_of(content) -> Tuple[str, int]:
    if isinstance(content, str):
        return content, 0
    parts, extra = [], 0
    for b in content if isinstance(content, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            parts.append(b.get("text") or "")
        elif b.get("type") == "image":
            extra += IMAGE_CHARS
        else:
            parts.append(json.dumps(b, ensure_ascii=False)[:4000])
    return "\n".join(parts), extra


def _oneline(s: str, n: int) -> str:
    return " ".join(s.split())[:n]


def _detail(inp: dict) -> str:
    if not isinstance(inp, dict):
        return ""
    for key in ("command", "file_path", "notebook_path", "path", "pattern", "url", "query", "description", "prompt"):
        v = inp.get(key)
        if isinstance(v, str) and v:
            return _oneline(v, 160)
    return ""


def tool_label(name: str) -> str:
    if name.startswith("mcp__"):
        parts = name.split("__")
        return f"mcp:{parts[1]}" if len(parts) > 2 else name
    return name


def server_key(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def _servers(att: dict) -> Tuple[Dict[str, int], Dict[str, str]]:
    sizes: Dict[str, int] = {}
    names: Dict[str, str] = {}
    if att.get("type") == "mcp_instructions_delta":
        for name, block in zip(att.get("addedNames") or [], att.get("addedBlocks") or []):
            key = server_key(str(name))
            sizes[key] = sizes.get(key, 0) + len(str(block))
            m = CONNECTOR.search(str(block))
            names[key] = m.group(1) if m else str(name)
    elif att.get("type") == "deferred_tools_delta":
        for name, line in zip(att.get("addedNames") or [], att.get("addedLines") or []):
            parts = str(name).split("__")
            if len(parts) > 2 and parts[0] == "mcp":
                key = server_key(parts[1])
                sizes[key] = sizes.get(key, 0) + len(str(line)) + 1
    return sizes, names


class _Builder:
    def __init__(self, session_id: str, agent_id: Optional[str], path: Path):
        self.t = Thread(session_id=session_id, agent_id=agent_id, path=str(path))
        self.by_msg: Dict[str, Request] = {}
        self.pending: List[Item] = []
        self.calls: Dict[str, ToolCall] = {}
        self.compact_next = False
        self.limit_open = False

    def assistant(self, rec: dict) -> None:
        msg = rec.get("message") or {}
        usage, model = msg.get("usage"), str(msg.get("model") or "")
        if not usage or model == "<synthetic>":
            return
        mid = msg.get("id") or rec.get("requestId") or rec.get("uuid") or ""
        t, req = self.t, self.by_msg.get(mid)
        if req is None:
            idx = len(t.requests)
            req = Request(index=idx, msg_id=mid, model=model, timestamp=rec.get("timestamp") or "",
                          usage=parse_usage(usage), fast=usage.get("speed") == "fast",
                          us_only=usage.get("inference_geo") == "us", forked=bool(rec.get("forkedFrom")))
            if idx == 0 or self.compact_next:
                t.segment_starts.append(idx)
                self.compact_next = False
            else:
                prev = t.requests[-1]
                self.pending.insert(0, Item(kind="assistant", label="assistant replies",
                                            est_tokens=prev.usage.output, src_req=prev.index))
            for it in self.pending:
                it.born = idx
                t.items.append(it)
            self.pending = []
            t.requests.append(req)
            self.by_msg[mid] = req
        else:
            u = parse_usage(usage)
            if u.output >= req.usage.output:
                req.usage = u
        for b in msg.get("content") or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text":
                req.text_chars += len(b.get("text") or "")
            elif b.get("type") == "tool_use":
                cid = b.get("id") or ""
                if cid in self.calls:
                    continue
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                call = ToolCall(id=cid, name=str(b.get("name") or "?"), input=inp, req=req.index,
                                payload_chars=len(json.dumps(inp, ensure_ascii=False)))
                self.calls[cid] = call
                req.tool_calls.append(call)

    def user(self, rec: dict) -> None:
        content = (rec.get("message") or {}).get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        origin = rec.get("origin")
        kind = origin.get("kind") if isinstance(origin, dict) else None
        tur = rec.get("toolUseResult")
        for b in blocks:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "tool_result":
                self._tool_result(b, tur)
            elif bt == "text":
                text = b.get("text") or ""
                self._limit(text, rec.get("timestamp") or "")
                human = kind == "human" or (kind is None and not rec.get("isMeta") and not rec.get("isSidechain")
                                            and not text.lstrip().startswith(NOT_HUMAN))
                if human:
                    self.t.prompts.append((len(self.t.requests), text[:300]))
                    self.pending.append(Item(kind="prompt", label="your prompts", chars=len(text)))
                else:
                    self.pending.append(Item(kind="injected", label="injected context", chars=len(text),
                                             detail=_oneline(text, 80)))
            elif bt == "image":
                self.pending.append(Item(kind="prompt" if kind == "human" else "injected",
                                         label="images", chars=IMAGE_CHARS))

    def _limit(self, text: str, ts: str) -> None:
        head = text.lstrip()
        if head.startswith(LIMIT_HIT) and ts:
            self.t.limit_hits.append(ts)
            self.limit_open = True
        elif head.startswith(LIMIT_RESET):
            if ts:
                self.t.limit_resets.append(ts)
            if not self.limit_open and self.t.requests and self.t.requests[-1].timestamp:
                self.t.limit_hits.append(self.t.requests[-1].timestamp)
            self.limit_open = False

    def _tool_result(self, b: dict, tur) -> None:
        call = self.calls.get(b.get("tool_use_id") or "")
        name = call.name if call else "?"
        text, extra = _text_of(b.get("content"))
        is_err = bool(b.get("is_error"))
        if call is not None:
            call.is_error = is_err
            if isinstance(tur, dict) and tur.get("agentId"):
                call.agent_id = str(tur["agentId"])
        detail = _detail(call.input if call else {})
        if name.startswith("mcp__"):
            detail = f"{name.split('__')[-1]} {detail}".strip()
        item = Item(kind="tool_result", label=tool_label(name), detail=detail,
                    chars=len(text) + extra, tool=name, call=call, is_error=is_err,
                    content_hash=hashlib.sha1(text.encode("utf-8", "replace")).hexdigest())
        if name in KEEP_TEXT_TOOLS and len(text) >= KEEP_TEXT_MIN:
            item.text = text
        self.pending.append(item)

    def attachment(self, rec: dict) -> None:
        rendered = rec.get("rendered")
        if not rendered:
            return
        text, extra = _text_of(rendered)
        if text or extra:
            att = rec.get("attachment")
            kind = att.get("type", "") if isinstance(att, dict) else ""
            servers, names = _servers(att) if isinstance(att, dict) else ({}, {})
            self.t.mcp_names.update(names)
            self.pending.append(Item(kind="attachment", label="injected context", chars=len(text) + extra,
                                     detail=kind, servers=servers or None))

    def system(self, rec: dict) -> None:
        if rec.get("subtype") == "compact_boundary":
            self.compact_next = True
            self.pending = []


def count_copies_once(sessions: Iterable[Session]) -> None:
    """A forked session repeats the requests of the original in its own log, but they were billed once."""
    found = [(q.forked, t.is_subagent, q) for s in sessions for t in s.threads for q in t.requests if q.msg_id]
    seen = set()
    for _, _, q in sorted(found, key=lambda x: x[:2]):
        q.copy = q.msg_id in seen
        q.counted = not q.copy
        seen.add(q.msg_id)


def only_since(sessions: Iterable[Session], since: Optional[str] = None) -> List[Session]:
    """Count only requests made since then. Sessions left with none are dropped."""
    kept = []
    for s in sessions:
        requests = [q for t in s.threads for q in t.requests]
        for q in requests:
            q.counted = not q.copy and (not since or q.timestamp >= since)
        if any(q.counted for q in requests):
            kept.append(s)
    return kept


def read_session_files(paths: Iterable[Path]) -> Dict[str, Session]:
    sessions: Dict[str, Session] = {}
    for path in paths:
        builders: Dict[Tuple[str, Optional[str]], _Builder] = {}
        title, cost_state, cwd = None, None, None
        first_ts = last_ts = ""
        file_agent = path.stem[len("agent-"):] if path.stem.startswith("agent-") else None
        for rec in iter_records(path):
            rtype = rec.get("type")
            if rtype == "custom-title":
                title = rec.get("customTitle") or title
                continue
            if rtype == "cost-state":
                if isinstance(rec.get("totalCostUSD"), (int, float)) and rec["totalCostUSD"] > 0:
                    cost_state = rec
                continue
            sid = rec.get("sessionId") or path.stem
            agent = (rec.get("agentId") or file_agent or "sidechain") if rec.get("isSidechain") else None
            b = builders.get((sid, agent))
            if b is None:
                b = builders[(sid, agent)] = _Builder(sid, agent, path)
            cwd = cwd or rec.get("cwd")
            ts = rec.get("timestamp") or ""
            if ts:
                first_ts = first_ts or ts
                last_ts = ts
            handler = getattr(b, rtype, None)
            if handler:
                try:
                    handler(rec)
                except (AttributeError, TypeError, ValueError):
                    continue  # An entry in an unknown shape. The rest of the log still counts.
        for (sid, agent), b in builders.items():
            if not b.t.requests:
                continue
            s = sessions.get(sid)
            if s is None:
                s = sessions[sid] = Session(session_id=sid, project=cwd or path.parent.name)
            s.threads.append(b.t)
            if not agent:
                s.title = title or s.title
                if cost_state:
                    s.reported_cost = float(cost_state["totalCostUSD"])
                    mu = cost_state.get("modelUsage")
                    s.reported_usage = {m: parse_model_usage(v) for m, v in mu.items()
                                        if isinstance(v, dict)} if isinstance(mu, dict) else {}
            if first_ts and (not s.first_ts or first_ts < s.first_ts):
                s.first_ts = first_ts
            s.last_ts = max(s.last_ts, last_ts)
    count_copies_once(sessions.values())
    return sessions
