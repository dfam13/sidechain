from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, Iterable, List

from .filters import TEST_CMD
from .model import Item, Session, Task, Thread, Usage
from .pricing import PriceBook, cost_parts, normalize_model

PROSE_CHARS = 2.7
OTHER_CHARS = 2.3
OLD_TOKENIZER = re.compile(r"claude-(3|[a-z]+-4(-[0-6])?$)")
OLD_TOKENIZER_CHARS = 1.3
COLD_READ = 0.5
CONTEXT_DROP = 0.5
SCALE_CLAMP = (0.25, 4.0)
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

COMMIT_CMD = re.compile(r"\bgit\b[^|;&]*\bcommit\b(?![^|;&]*--dry-run)")
NEGATIVE = re.compile(
    r"(?i)^\s*(no\b|nope\b|wrong\b|that'?s (wrong|not)|this is (wrong|broken)|revert|undo|roll ?back|"
    r"(it )?(didn'?t|doesn'?t|does not|did not) work|not working|still (broken|failing|wrong|not)|"
    r"(it'?s|is) broken|you broke|stop\b)")


def chars_per_token(model: str, prose: bool = False) -> float:
    chars = PROSE_CHARS if prose else OTHER_CHARS
    return chars * OLD_TOKENIZER_CHARS if OLD_TOKENIZER.match(normalize_model(model)) else chars


def prose_tokens(q) -> float:
    return min(max(0, q.usage.output - q.usage.thinking), q.text_chars / chars_per_token(q.model, prose=True))


def _write_rate(price, u: Usage) -> float:
    w = u.write_5m + u.write_1h
    if w:
        return (u.write_5m * price.write_5m + u.write_1h * price.write_1h) / w / 1e6
    return (price.input if u.input else price.write_5m) / 1e6


def _segments(thread: Thread) -> List[int]:
    reqs = thread.requests
    starts = set(thread.segment_starts) | {0}
    for r in range(1, len(reqs)):
        prev, cur = reqs[r - 1].usage.prompt, reqs[r].usage.prompt
        if prev > 20_000 and cur < CONTEXT_DROP * prev:
            starts.add(r)
    return sorted(starts)


def price_thread(thread: Thread, book: PriceBook) -> None:
    reqs = thread.requests
    n = len(reqs)
    if not n:
        return
    thread.segment_starts = _segments(thread)
    starts = set(thread.segment_starts)
    bounds = thread.segment_starts + [n]
    seg_of = [0] * n
    for k in range(len(bounds) - 1):
        for r in range(bounds[k], bounds[k + 1]):
            seg_of[r] = k

    thread.full_cost = 0.0
    for r, q in enumerate(reqs):
        prev = reqs[r - 1].usage.prompt if r else 0
        q.cold = r in starts or (prev > 0 and q.usage.read < COLD_READ * prev)
        q.parts, q.out_rate, q.birth_rate, q.old_rate = {}, 0.0, 0.0, 0.0
        price = book.for_request(q)
        if price is None:
            continue
        parts = cost_parts(price, q.usage)
        if q.forked or not q.copy:
            thread.full_cost += sum(parts.values())
        if not q.counted:
            continue
        q.parts = parts
        p = price.for_prompt(q.usage.prompt)
        q.out_rate = p.output / 1e6
        q.birth_rate = _write_rate(p, q.usage)
        q.old_rate = q.birth_rate if q.cold else p.cache_read / 1e6

    by_born: Dict[int, List[Item]] = defaultdict(list)
    for it in thread.items:
        if 0 <= it.born < n:
            it.chars_per_token = chars_per_token(reqs[it.born].model)
            if it.est_tokens <= 0:
                it.est_tokens = it.chars / it.chars_per_token
        by_born[it.born].append(it)
    for r, items in by_born.items():
        if not 0 <= r < n:
            continue
        est = sum(i.est_tokens for i in items)
        scale = 1.0
        if not reqs[r].cold and est > 0:
            scale = min(max(reqs[r].usage.written / est, SCALE_CLAMP[0]), SCALE_CLAMP[1])
        for i in items:
            i.tokens = i.est_tokens * scale

    old = [0.0] * (n + 1)
    for r in range(n):
        old[r + 1] = old[r] + reqs[r].old_rate
    attributed = 0.0
    for it in thread.items:
        if not 0 <= it.born < n:
            continue
        it.segment = seg_of[it.born]
        it.died = bounds[it.segment + 1]
        it.carried = max(0, it.died - it.born - 1)
        it.rate_sum = reqs[it.born].birth_rate + old[it.died] - old[it.born + 1]
        it.lifetime_cost = it.tokens * it.rate_sum
        attributed += it.lifetime_cost

    base = 0.0
    for k in range(len(bounds) - 1):
        s, e = bounds[k], bounds[k + 1]
        tokens = max(0.0, reqs[s].usage.prompt - sum(i.tokens for i in by_born.get(s, [])))
        base += tokens * (reqs[s].birth_rate + old[e] - old[s + 1])
    thread.base_cost = base
    thread.residual_cost = thread.cost_input - attributed - base


def price_background(session: Session, book: PriceBook) -> None:
    session.background = {}
    if not session.reported_usage:
        return
    seen: Dict[str, Usage] = defaultdict(Usage)
    for t in session.threads:
        for q in t.requests:
            if q.forked or not q.copy:
                key = normalize_model(q.model)
                seen[key] = seen[key] + q.usage
    totals: Dict[str, float] = defaultdict(float)
    for model, reported in session.reported_usage.items():
        price = book.lookup(model)
        if price is None:
            continue
        extra = reported.minus(seen.get(normalize_model(model), Usage()))
        for k, v in cost_parts(price, extra, tiered=False).items():
            totals[k] += v
    full = sum(t.full_cost for t in session.threads)
    share = session.cost / full if full else 1.0
    session.background = {k: v * share for k, v in totals.items()}


def build_tasks(session: Session) -> None:
    session.tasks = []
    main = session.main
    if main is None or not main.requests:
        return
    n = len(main.requests)
    starts = sorted({i for i, _ in main.prompts if i < n} | {0})
    texts = dict(main.prompts)
    sub_cost = session.subagent_costs()
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else n
        if not any(q.counted for q in main.requests[s:e]):
            continue
        task = Task(session_id=session.session_id, start=s, end=e)
        for q in main.requests[s:e]:
            task.cost += q.cost
            for c in q.tool_calls:
                if c.agent_id in sub_cost:
                    task.cost += sub_cost.pop(c.agent_id)
                if not q.counted:
                    continue
                if c.name in EDIT_TOOLS and c.is_error is not None:
                    if c.is_error:
                        task.edits_failed += 1
                    else:
                        task.edits_ok += 1
                elif c.name in SHELL_TOOLS and c.is_error is not None:
                    cmd = str(c.input.get("command") or "")
                    if TEST_CMD.search(cmd):
                        task.tests_run += 1
                        task.last_test_passed = not c.is_error
                    if COMMIT_CMD.search(cmd) and not c.is_error:
                        task.committed = True
        nxt = texts.get(e)
        task.rejected = bool(nxt and NEGATIVE.search(nxt))
        session.tasks.append(task)
    if sub_cost and session.tasks:
        session.tasks[-1].cost += sum(sub_cost.values())
    if session.background_cost and session.cost:
        overhead = 1 + session.background_cost / session.cost
        for task in session.tasks:
            task.cost *= overhead


def price_sessions(sessions: Iterable[Session], book: PriceBook) -> None:
    for s in sessions:
        for t in s.threads:
            price_thread(t, book)
        price_background(s, book)
        build_tasks(s)
