from __future__ import annotations

from typing import Dict, Iterable, List, Optional

from .ledger import CHARS_PER_TOKEN, SHELL_TOOLS
from .model import Session

CUTS = {"replies": 0.50, "shell": 0.90, "tools": 0.85}
NAMES = {"replies": "replies", "shell": "command output", "tools": "all tool output"}
MIN_SHARE = 0.005


def spend_by_kind(sessions: Iterable[Session]) -> Dict[str, float]:
    spent = {"replies": 0.0, "shell": 0.0, "tools": 0.0}
    for s in sessions:
        for t in s.threads:
            carried = {it.src_req: it.rate_sum for it in t.items if it.kind == "assistant"}
            for it in t.items:
                if it.kind == "tool_result":
                    spent["tools"] += it.lifetime_cost
                    if it.tool in SHELL_TOOLS:
                        spent["shell"] += it.lifetime_cost
            for q in t.requests:
                prose = min(q.usage.output, q.text_chars / CHARS_PER_TOKEN)
                spent["replies"] += prose * (q.out_rate + carried.get(q.index, 0.0))
    return spent


def what_if(sessions: List[Session], total: float, cuts: Optional[Dict[str, float]] = None) -> List[dict]:
    cuts = {**CUTS, **{k: v for k, v in (cuts or {}).items() if v is not None}}
    spent = spend_by_kind(sessions)
    return [{"key": k, "name": NAMES[k], "cut": cuts[k], "spent": spent[k], "saved": spent[k] * cuts[k],
             "share": spent[k] * cuts[k] / total if total else 0.0} for k in NAMES]


def advice(summary: dict, top: int = 3) -> List[dict]:
    replay = {p["key"]: p for p in summary["replay"]}
    found = []

    def add(key: str, text: str) -> None:
        p = replay.get(key)
        if p and p["share"] >= MIN_SHARE:
            found.append({"text": text, "saved": p["saved"], "share": p["share"], "upper": p["kind"] == "upper bound"})

    add("fresh", "Run /clear when you start a new task after a break")
    add("switch", "Don't switch model for a short stint")
    add("noisy", "Trim test and build output: sidechain guard install")
    mcp = summary.get("unused_mcp")
    if mcp and mcp["share"] >= MIN_SHARE:
        n = mcp["count"]
        found.append({"text": f"Turn off {n} MCP server{'s' if n > 1 else ''} you never call", "saved": mcp["cost"],
                      "share": mcp["share"], "upper": False})
    return sorted(found, key=lambda x: -x["saved"])[:top]
