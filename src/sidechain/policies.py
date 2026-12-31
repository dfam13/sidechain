from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime
from statistics import median
from typing import Dict, Iterable, List, Optional, Tuple

from .filters import filter_output, should_filter
from .guard import MIN_CHARS, MIN_GAIN, RETURN_MIN_CARRIED, RETURN_MIN_SAVING, ROUTE_FROM, ROUTE_TYPES
from .ledger import EDIT_TOOLS, chars_per_token, prose_tokens
from .model import Item, Request, Session, Thread, Usage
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
    trade: bool = False
    with_trades: float = 0.0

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
    if not thread.is_subagent or kind not in ROUTE_TYPES:
        return
    for q in thread.requests:
        target = book.for_request(q, ROUTE_TO)
        if q.counted and target is not None and normalize_model(q.model).startswith(ROUTE_FROM):
            saved = q.cost - sum(cost_parts(target, q.usage).values())
            result.add(saved, 0.0, "subagent", thread.agent_id or "")


def _ts(s: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def _old_sums(thread: Thread) -> List[float]:
    old = [0.0]
    for q in thread.requests:
        old.append(old[-1] + q.old_rate)
    return old


def _after_break(thread: Thread, result: PolicyResult) -> List[tuple]:
    reqs, breaks = thread.requests, []
    if thread.is_subagent or len(reqs) < 2:
        return breaks
    old = _old_sums(thread)
    bounds = sorted(set(thread.segment_starts) | {i for i, _ in thread.prompts} | {0, len(reqs)})
    fresh = reqs[0].usage.prompt
    for r, _ in thread.prompts:
        if not 0 < r < len(reqs) or r in thread.segment_starts or not reqs[r].cold:
            continue
        a, b = _ts(reqs[r - 1].timestamp), _ts(reqs[r].timestamp)
        if a is None or b is None or b - a < 300:
            continue
        carried = reqs[r - 1].usage.prompt + reqs[r - 1].usage.output - fresh
        if carried < RETURN_MIN_CARRIED:
            continue
        end = next(e for e in bounds if e > r)
        saved = carried * (reqs[r].birth_rate + old[end] - old[r + 1])
        if carried * reqs[r].birth_rate >= RETURN_MIN_SAVING:
            result.add(saved, carried, "after a break", f"{(b - a) / 3600:.1f} h, {carried / 1000:.0f}k tokens")
            breaks.append((r, end, carried, saved / carried))
    return breaks


def _repriced(price, u: Usage, cached: int) -> float:
    if cached:
        k1 = min(cached, u.write_1h)
        k5 = min(cached - k1, u.write_5m)
        u = replace(u, write_1h=u.write_1h - k1, write_5m=u.write_5m - k5, read=u.read + k1 + k5)
    return sum(cost_parts(price, u).values())


def switch_stints(thread: Thread, book: PriceBook) -> List[dict]:
    reqs, out, r = thread.requests, [], 1
    while r < len(reqs):
        base = normalize_model(reqs[r - 1].model)
        if normalize_model(reqs[r].model) == base:
            r += 1
            continue
        e = r
        while e < len(reqs) and normalize_model(reqs[e].model) != base:
            e += 1
        stint, home = reqs[r:e], reqs[r - 1].model
        if book.lookup(home) is not None and all(q.parts for q in stint):
            prev = reqs[r - 1].usage.prompt + reqs[r - 1].usage.output
            first_base = _repriced(book.for_request(stint[0], home), stint[0].usage, prev)
            rest_base = sum(_repriced(book.for_request(q, home), q.usage, 0) for q in stint[1:])
            back_extra = 0.0
            if e < len(reqs) and reqs[e].cold and reqs[e].parts:
                price = book.for_request(reqs[e], home)
                cached = min(stint[-1].usage.prompt + stint[-1].usage.output, reqs[e].usage.write_5m + reqs[e].usage.write_1h)
                back_extra = cached * (reqs[e].birth_rate - price.for_prompt(reqs[e].usage.prompt).cache_read / 1e6)
            switch_cost = stint[0].cost - first_base + back_extra
            rest_saving = rest_base - sum(q.cost for q in stint[1:])
            per_req = rest_saving / (len(stint) - 1) if len(stint) > 1 else 0.0
            out.append({"start": r, "from": base, "to": normalize_model(stint[0].model), "requests": len(stint),
                        "net": rest_saving - switch_cost, "switch_cost": switch_cost,
                        "break_even": switch_cost / per_req if per_req > 0 else None, "ts": stint[0].timestamp})
        r = e + 1
    return out


def model_switches(sessions: Iterable[Session], book: PriceBook) -> Optional[dict]:
    stints = [x for s in sessions if s.main for x in switch_stints(s.main, book)]
    if not stints:
        return None
    losing = [x for x in stints if x["net"] < 0]
    evens = [x["break_even"] for x in stints if x["break_even"]]
    return {"count": len(stints), "net": sum(x["net"] for x in stints), "losing": len(losing),
            "lost": -sum(x["net"] for x in losing), "break_even": median(evens) if evens else None}


def replay(sessions: Iterable[Session], book: PriceBook = None) -> Tuple[List[PolicyResult], PolicyResult]:
    reread = PolicyResult("reread", "Stub re-reads of unchanged files", "exact")
    repeat = PolicyResult("repeat", "Stub repeated identical tool calls", "exact")
    noisy = PolicyResult("noisy", "Filter test, build and install output", "exact")
    failed = PolicyResult("failed", "Auto-repair failed edits", "upper bound")
    terse = PolicyResult("terse", f"Terse prose, {int(TERSE_CUT * 100)}% shorter", "estimate")
    route = PolicyResult("route", "Subagents on Sonnet", "estimate", trade=True)
    fresh = PolicyResult("fresh", "Start fresh after breaks", "upper bound")
    switch = PolicyResult("switch", "Skip model switches too short to pay off", "exact")
    combined, trades = PolicyResult("all", "Combined", ""), 0.0

    for s in sessions:
        kinds = _subagent_types(s)
        for t in s.threads:
            short, before, routed = [], combined.saved, route.saved
            if book is not None:
                _route(t, kinds.get(t.agent_id, ""), book, route)
                if not t.is_subagent:
                    for x in switch_stints(t, book):
                        if x["net"] < 0:
                            short.append(x)
                            switch.add(-x["net"], 0, f"{x['from']} -> {x['to']}", f"{x['requests']} requests")
            started = fresh.saved
            breaks = _after_break(t, fresh)

            def left(it):
                return it.rate_sum - sum(rate for r, _, _, rate in breaks if 0 < it.born < r < it.died)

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
                if it.text and len(it.text) >= MIN_CHARS and it.call is not None and not it.is_error:
                    if should_filter(str(it.call.input.get("command") or "")):
                        kept = len(filter_output(it.text)) / len(it.text)
                        if kept <= 1 - MIN_GAIN:
                            d = it.tokens * (1 - kept)
                            noisy.add(d * it.rate_sum, d, it.label, it.detail)
                            cut[id(it)] = (it, d)
                if it.tool in EDIT_TOOLS and it.is_error and it.call is not None:
                    q = t.requests[it.call.req]
                    payload = min(it.call.payload_chars / chars_per_token(q.model), q.usage.output)
                    a = asst.get(it.call.req)
                    waste = it.lifetime_cost + payload * q.out_rate + (payload * a.rate_sum if a else 0.0)
                    failed.add(waste, it.tokens + payload, it.label, it.detail)
                    combined.saved += it.tokens * left(it) + payload * (q.out_rate + (left(a) if a else 0.0))
            for q in t.requests:
                d = prose_tokens(q) * TERSE_CUT
                a = asst.get(q.index)
                terse.add(d * q.out_rate + (d * a.rate_sum if a else 0.0), d, "assistant", "")
                combined.saved += d * (q.out_rate + (left(a) if a else 0.0))
            for it, d in cut.values():
                combined.saved += d * left(it)
                combined.tokens += d
            combined.saved += fresh.saved - started
            for x in short:
                r = x["start"]
                gone = (sum(d for it, d in cut.values() if it.born <= r < it.died)
                        + sum(c for b, e, c, _ in breaks if b <= r < e))
                combined.saved += -x["net"] * max(0.0, 1 - gone / max(1, t.requests[r].usage.prompt))
            if t.cost:
                trades += (route.saved - routed) * max(0.0, 1 - (combined.saved - before) / t.cost)
    combined.with_trades = combined.saved + trades
    combined.tokens += failed.tokens + terse.tokens + fresh.tokens
    results = [reread, repeat, noisy, failed, terse, route, fresh, switch]
    for r in results:
        r.trim()
    return results, combined


def guard_savings(sessions: Iterable[Session], events: List[dict], book: PriceBook) -> dict:
    items: Dict[str, List[Item]] = defaultdict(list)
    spawned: Dict[str, Thread] = {}
    for s in sessions:
        threads = {t.agent_id: t for t in s.threads if t.is_subagent}
        for t in s.threads:
            for it in t.items:
                if it.call is not None:
                    items[it.call.id].append(it)
            for q in t.requests:
                for c in q.tool_calls:
                    if c.agent_id in threads:
                        spawned[c.id] = threads[c.agent_id]
    mains = {s.session_id: s.main for s in sessions if s.main}
    returns = {"count": 0, "fresh": 0, "saved": 0.0, "continued": 0, "paid": 0.0}
    filtered = {"count": 0, "chars": 0, "tokens": 0.0, "saved": 0.0}
    routed = {"count": 0, "saved": 0.0, "ran_on": {}}
    for e in events:
        tid = e.get("tool_use_id")
        if e.get("action") == "filter" and tid in items:
            chars = max(0, int(e.get("before", 0)) - int(e.get("after", 0)))
            filtered["count"] += 1
            filtered["chars"] += chars
            tokens = chars / (items[tid][0].chars_per_token or chars_per_token(""))
            filtered["tokens"] += tokens
            filtered["saved"] += tokens * sum(it.rate_sum for it in items[tid])
        elif e.get("action") == "return" and e.get("session_id") in mains:
            when = _ts(e.get("ts") or "")
            after = [q for q in mains[e["session_id"]].requests if (_ts(q.timestamp) or 0) > (when or 0)]
            returns["count"] += 1
            if after and after[0].usage.prompt >= 0.5 * float(e.get("context", 0)):
                returns["continued"] += 1
                returns["paid"] += float(e.get("rewrite", 0))
            else:
                returns["fresh"] += 1
                returns["saved"] += float(e.get("rewrite", 0)) - float(e.get("start_fresh", 0))
        elif e.get("action") == "route" and tid in spawned:
            home, thread = e.get("from") or "", spawned[tid]
            if book.lookup(home) is None:
                continue
            would = sum(sum(cost_parts(book.for_request(q, home), q.usage).values())
                        for q in thread.requests if q.counted)
            routed["count"] += 1
            routed["saved"] += would - thread.cost
            models = [normalize_model(q.model) for q in thread.requests]
            ran = max(set(models), key=models.count) if models else "?"
            routed["ran_on"][ran] = routed["ran_on"].get(ran, 0) + 1
    return {"filtered": filtered, "routed": routed, "returns": returns}
