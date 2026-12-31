from __future__ import annotations

import bisect
from datetime import datetime, timedelta
from statistics import median
from typing import List, Optional

from .model import Session

WINDOW = timedelta(hours=5)
TYPICAL = 0.25


def _ts(s: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def windows(sessions: List[Session]) -> List[dict]:
    spend = []
    for s in sessions:
        scale = s.total_cost / s.cost if s.cost else 1.0
        for t in s.threads:
            for q in t.requests:
                when = _ts(q.timestamp)
                if when and not q.copy:
                    spend.append((when, q.cost * scale, q.counted))
    spend.sort(key=lambda x: x[0])
    resets = sorted({r for s in sessions for t in s.threads for r in map(_ts, t.limit_resets) if r})
    out: List[dict] = []
    for when, cost, counted in spend:
        reset = bool(out) and any(out[-1]["start"] < r <= when for r in resets)
        if not out or reset or when >= out[-1]["start"] + WINDOW:
            out.append({"start": when, "spend": [], "whole": True})
        out[-1]["spend"].append((when, cost))
        out[-1]["whole"] &= counted
    return [w for w in out if w["whole"]]


def plan_limits(sessions: List[Session], saved_share: float = 0.0) -> Optional[dict]:
    hits = sorted({h for s in sessions for t in s.threads for h in map(_ts, t.limit_hits) if h})
    if not hits:
        return None
    ws = windows(sessions)
    starts = [w["start"] for w in ws]
    found = {}
    for h in hits:
        i = bisect.bisect_right(starts, h) - 1
        if i < 0 or h >= ws[i]["start"] + WINDOW or i in found:
            continue
        used = sum(c for when, c in ws[i]["spend"] if when <= h)
        found[i] = {"at": h.isoformat(), "used": used, "hours": (h - ws[i]["start"]).total_seconds() / 3600}
    full = list(found.values())
    if not full:
        return None
    used = [f["used"] for f in full]
    mid = median(used)
    typical = [u for u in used if abs(u - mid) <= TYPICAL * mid]
    other = [sum(c for _, c in w["spend"]) for i, w in enumerate(ws) if i not in found]
    return {
        "windows": len(ws),
        "hit": len(full),
        "last": max(f["at"] for f in full),
        "used_median": mid,
        "typical": len(typical),
        "typical_min": min(typical),
        "typical_max": max(typical),
        "early": sum(u < mid * (1 - TYPICAL) for u in used),
        "hours_median": median(f["hours"] for f in full),
        "other_median": median(other) if other else None,
        "more_work": saved_share / (1 - saved_share) if saved_share < 1 else None,
        "hits": full,
    }
