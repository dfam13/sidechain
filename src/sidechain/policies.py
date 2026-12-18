from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Tuple

from .filters import filter_output, should_filter
from .guard import MIN_CHARS, MIN_GAIN, ROUTE_FROM, ROUTE_TYPES
from .ledger import CHARS_PER_TOKEN, EDIT_TOOLS
from .model import Item, Session, Thread
from .pricing import PriceBook, cost_parts, normalize_model

STUB_TOKENS = 30
MIN_REPEAT_TOKENS = 60
TERSE_CUT = 0.5
ROUTE_TO = "claude-sonnet-5-5"


@dataclass
class PolicyResult:
    key: str
    name: str
    kind: str
    saved: float = 0.0
    tokens: float = 0.0
    count: int = 0
    examples: List[Tuple[float, str, str]] = field(default_factory=list)

    def add(self, saved: float, tokens: float, label: str = "", detail: str = "") -> None:
        if saved <= 0:
            return
        self.saved += saved
        self.tokens += tokens
        self.count += 1
        self.examples.append((saved, label, detail))
        if len(self.examples) > 50:
            self.trim(10)

    def trim(self, k: int = 3) -> None:
        self.examples = sorted(self.examples, reverse=True)[:k]


def _canon(inp: dict) -> str:
    try:
        return json.dumps(inp, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return repr(inp)


def _assistant_items(thread: Thread) -> Dict[int, Item]:
    return {it.src_req: it for it in thread.items if it.kind == "assistant" and it.src_req is not None}


def _subagent_types(session: Session) -> Dict[str, str]:
    return {c.agent_id: c.input.get("subagent_type") or "general-purpose"
            for t in session.threads for q in t.requests for c in q.tool_calls if c.agent_id}


def _route(thread: Thread, kind: str, book: PriceBook, result: PolicyResult) -> None:
    target = book.lookup(ROUTE_TO)
    if target is None or not thread.is_subagent or kind not in ROUTE_TYPES:
        return
    for q in thread.requests:
        if normalize_model(q.model).startswith(ROUTE_FROM):
            saved = q.cost - sum(cost_parts(target, q.usage).values())
            result.add(saved, 0.0, "subagent", thread.agent_id or "")


def replay(sessions: Iterable[Session], book: PriceBook = None) -> Tuple[List[PolicyResult], PolicyResult]:
    reread = PolicyResult("reread", "Stub re-reads of unchanged files", "exact")
    repeat = PolicyResult("repeat", "Stub repeated identical tool calls", "exact")
    noisy = PolicyResult("noisy", "Filter test, build and install output", "exact")
    failed = PolicyResult("failed", "Auto-repair failed edits", "upper bound")
    terse = PolicyResult("terse", f"Terse prose, {int(TERSE_CUT * 100)}% shorter", "estimate")
    route = PolicyResult("route", "Run general-purpose subagents on Sonnet", "estimate")
    combined = PolicyResult("all", "Combined", "")

    for s in sessions:
        kinds = _subagent_types(s)
        for t in s.threads:
            if book is not None:
                _route(t, kinds.get(t.agent_id, ""), book, route)
            asst = _assistant_items(t)
            seen: Dict[tuple, Item] = {}
            cut: Dict[int, Tuple[Item, float]] = {}
            for it in t.items:
                if it.kind != "tool_result" or it.rate_sum <= 0:
                    continue
                key = (it.segment, it.tool, _canon(it.call.input) if it.call else "", it.content_hash)
                if key in seen and it.tokens >= MIN_REPEAT_TOKENS and not it.is_error:
                    d = it.tokens - STUB_TOKENS
                    (reread if it.tool == "Read" else repeat).add(d * it.rate_sum, d, it.label, it.detail)
                    cut[id(it)] = (it, d)
                    continue
                seen.setdefault(key, it)
                if it.text and len(it.text) >= MIN_CHARS and it.call is not None:
                    if should_filter(str(it.call.input.get("command") or "")):
                        kept = len(filter_output(it.text)) / len(it.text)
                        if kept <= 1 - MIN_GAIN:
                            d = it.tokens * (1 - kept)
                            noisy.add(d * it.rate_sum, d, it.label, it.detail)
                            cut[id(it)] = (it, d)
                if it.tool in EDIT_TOOLS and it.is_error and it.call is not None:
                    q = t.requests[it.call.req]
                    payload = it.call.payload_chars / CHARS_PER_TOKEN
                    a = asst.get(it.call.req)
                    waste = it.lifetime_cost + payload * q.out_rate + (payload * a.rate_sum if a else 0.0)
                    failed.add(waste, it.tokens + payload, it.label, it.detail)
            for q in t.requests:
                d = min(q.usage.output, q.text_chars / CHARS_PER_TOKEN) * TERSE_CUT
                a = asst.get(q.index)
                terse.add(d * q.out_rate + (d * a.rate_sum if a else 0.0), d, "assistant", "")
            for it, d in cut.values():
                combined.saved += d * it.rate_sum
                combined.tokens += d
    combined.saved += failed.saved + terse.saved + route.saved
    combined.tokens += failed.tokens + terse.tokens
    results = [reread, repeat, noisy, failed, terse, route]
    for r in results:
        r.trim()
    return results, combined


def guard_savings(sessions: Iterable[Session], events: List[dict], book: PriceBook) -> dict:
    items: Dict[str, Item] = {}
    spawned: Dict[str, Thread] = {}
    for s in sessions:
        threads = {t.agent_id: t for t in s.threads if t.is_subagent}
        for t in s.threads:
            for it in t.items:
                if it.call is not None:
                    items[it.call.id] = it
            for q in t.requests:
                for c in q.tool_calls:
                    if c.agent_id in threads:
                        spawned[c.id] = threads[c.agent_id]
    filtered = {"count": 0, "chars": 0, "saved": 0.0}
    routed = {"count": 0, "saved": 0.0, "ran_on": {}}
    for e in events:
        tid = e.get("tool_use_id")
        if e.get("action") == "filter" and tid in items:
            chars = max(0, int(e.get("before", 0)) - int(e.get("after", 0)))
            filtered["count"] += 1
            filtered["chars"] += chars
            filtered["saved"] += chars / CHARS_PER_TOKEN * items[tid].rate_sum
        elif e.get("action") == "route" and tid in spawned:
            price = book.lookup(e.get("from") or "")
            if price is None:
                continue
            thread = spawned[tid]
            would = sum(sum(cost_parts(price, q.usage).values()) for q in thread.requests)
            routed["count"] += 1
            routed["saved"] += would - thread.cost
            models = [normalize_model(q.model) for q in thread.requests]
            ran = max(set(models), key=models.count) if models else "?"
            routed["ran_on"][ran] = routed["ran_on"].get(ran, 0) + 1
    return {"filtered": filtered, "routed": routed}
