from __future__ import annotations

from collections import defaultdict
from random import Random
from typing import Dict, List, Optional

from .model import Session

MIN_SESSIONS = 5
RESAMPLES = 1000
RATE_DROP = 0.05


def _stats(sessions: List[Session]) -> dict:
    code = [t for s in sessions for t in s.tasks if t.is_code]
    verified = sum(t.verified for t in code)
    cost = sum(t.cost for t in code)
    return {"sessions": len(sessions), "code": len(code), "verified": verified, "cost": cost,
            "per_verified": cost / verified if verified else None,
            "rate": verified / len(code) if code else None}


def _interval(on: List[Session], off: List[Session], seed: int = 0) -> Optional[tuple]:
    rng = Random(seed)
    diffs = []
    for _ in range(RESAMPLES):
        a = _stats([rng.choice(on) for _ in on])
        b = _stats([rng.choice(off) for _ in off])
        if a["per_verified"] and b["per_verified"]:
            diffs.append(a["per_verified"] / b["per_verified"] - 1)
    if len(diffs) < RESAMPLES // 2:
        return None
    diffs.sort()
    return diffs[int(0.05 * len(diffs))], diffs[int(0.95 * len(diffs)) - 1]


def _verdict(diff, interval, rate_diff) -> str:
    if diff is None or interval is None or rate_diff is None:
        return "not clear yet"
    if interval[0] > 0 or rate_diff < -2 * RATE_DROP:
        return "roll back"
    if interval[1] < 0 and rate_diff >= -RATE_DROP:
        return "keep"
    return "not clear yet"


def _compare(on: List[Session], off: List[Session]) -> dict:
    a, b = _stats(on), _stats(off)
    with_code = lambda ss: sum(any(t.is_code for t in s.tasks) for s in ss)
    ready = with_code(on) >= MIN_SESSIONS and with_code(off) >= MIN_SESSIONS
    diff = a["per_verified"] / b["per_verified"] - 1 if a["per_verified"] and b["per_verified"] else None
    rate_diff = a["rate"] - b["rate"] if a["rate"] is not None and b["rate"] is not None else None
    interval = _interval(on, off) if ready and diff is not None else None
    return {"on": a, "off": b, "ready": ready, "diff": diff, "interval": interval, "rate_diff": rate_diff,
            "verdict": _verdict(diff, interval, rate_diff) if ready else "not enough data"}


def guard_comparison(sessions: List[Session], markers: Dict[str, dict]) -> Optional[dict]:
    if not markers:
        return None
    on = [s for s in sessions if s.session_id in markers]
    off = [s for s in sessions if s.session_id not in markers]
    result = _compare(on, off)
    result["min_sessions"] = MIN_SESSIONS
    by_project: Dict[str, List[List[Session]]] = defaultdict(lambda: [[], []])
    for s in sessions:
        by_project[s.project][0 if s.session_id in markers else 1].append(s)
    result["projects"] = [{"project": p, **_compare(a, b)} for p, (a, b) in sorted(by_project.items())
                          if a and b]
    return result
