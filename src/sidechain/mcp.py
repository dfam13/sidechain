from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable, Optional

from .claude_code import server_key
from .model import Session

TOP = 5


def unused_servers(sessions: Iterable[Session], total: float) -> Optional[dict]:
    cost, names, listings, sizes, calls = defaultdict(float), {}, Counter(), Counter(), Counter()
    for s in sessions:
        for t in s.threads:
            names.update(t.mcp_names)
            for q in t.requests:
                calls.update(server_key(c.name.split("__")[1]) for c in q.tool_calls if c.name.count("__") >= 2)
            for it in t.items:
                for server, chars in (it.servers or {}).items():
                    part = min(1.0, chars / it.chars) if it.chars else 0.0
                    cost[server] += it.lifetime_cost * part
                    sizes[server] += it.tokens * part
                    listings[server] += it.detail == "deferred_tools_delta"
    unused = sorted((k for k in cost if not calls[k] and cost[k] > 0), key=lambda k: -cost[k])
    if not unused:
        return None
    spent = sum(cost[k] for k in unused)
    return {"count": len(unused), "cost": spent, "share": spent / total if total else 0.0,
            "servers": [{"name": names.get(k, k), "cost": cost[k], "tokens": sizes[k] / max(1, listings[k])}
                        for k in unused[:TOP]]}
