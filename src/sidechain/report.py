from __future__ import annotations

import hashlib
import heapq
from collections import defaultdict
from typing import Dict, List

from .model import Session
from .policies import PolicyResult
from .pricing import AS_OF, PriceBook, normalize_model


def money(x: float) -> str:
    if abs(x) >= 1000:
        return f"${x:,.0f}"
    if abs(x) >= 0.01 or x == 0:
        return f"${x:,.2f}"
    return f"${x:.4f}"


def tokens(x: float) -> str:
    if x >= 1e6:
        return f"{x / 1e6:.1f}M"
    if x >= 1e3:
        return f"{x / 1e3:.0f}k"
    return f"{x:.0f}"


def _redact(s: str, on: bool) -> str:
    if not on or not s:
        return s
    return "#" + hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:8]


def _redact_label(label: str, on: bool) -> str:
    return f"mcp:{_redact(label[4:], on)}" if label.startswith("mcp:") else label


def _redact_projects(compare, redact: bool):
    if not compare or not redact:
        return compare
    return {**compare, "projects": [{**p, "project": _redact(p["project"], True)} for p in compare["projects"]]}


def _redact_servers(mcp, redact: bool):
    if not mcp or not redact:
        return mcp
    return {**mcp, "servers": [{**s, "name": _redact(s["name"], True)} for s in mcp["servers"]]}


def _pct(x: float) -> str:
    return f"{x * 100:+.0f}%"


def summarize(sessions: List[Session], book: PriceBook, policies: List[PolicyResult],
              combined: PolicyResult, top: int = 8, redact: bool = False, guard: dict = None,
              limits: dict = None, compare: dict = None, switches: dict = None, mcp: dict = None) -> dict:
    parts: Dict[str, float] = defaultdict(float)
    background: Dict[str, float] = defaultdict(float)
    models: Dict[str, float] = defaultdict(float)
    cats: Dict[str, List[float]] = defaultdict(lambda: [0.0, 0.0])
    n_req = cold = 0
    thinking = sub_cost = base = residual = 0.0
    items, billed, times = [], set(), []
    for s in sessions:
        if s.background_cost or book.unknown.keys() & s.reported_usage.keys():
            billed.update(s.reported_usage)
        name = s.title or s.session_id[:8]
        for k, v in s.background.items():
            background[k] += v
        for t in s.threads:
            if t.is_subagent:
                sub_cost += t.cost
            base += t.base_cost
            residual += t.residual_cost
            for q in t.requests:
                if not q.counted:
                    continue
                n_req += 1
                billed.add(q.model)
                if q.timestamp:
                    times.append(q.timestamp)
                cold += q.cold
                for k, v in q.parts.items():
                    parts[k] += v
                models[normalize_model(q.model)] += q.cost
                thinking += min(q.usage.thinking, q.usage.output) * q.out_rate
            for it in t.items:
                c = cats[it.label]
                c[0] += it.lifetime_cost
                c[1] += it.tokens if it.rate_sum else 0
                if it.lifetime_cost > 0:
                    items.append((it.lifetime_cost, it.label, it.detail, it.tokens, it.carried, name))
    transcript = sum(parts.values())
    bg = sum(background.values())
    total = transcript + bg

    tasks = [t for s in sessions for t in s.tasks]
    code = [t for t in tasks if t.is_code]
    verified = [t for t in code if t.verified]
    code_cost = sum(t.cost for t in code)
    reported = [s for s in sessions if s.reported_cost and s.complete]
    unlisted = {normalize_model(m) for m in {*book.unknown, *book.fallbacks}}

    def model_name(m: str) -> str:
        """An id that isn't in the price list can hold an account number."""
        return _redact(m, redact and normalize_model(m) in unlisted)

    return {
        "prices_as_of": AS_OF,
        "sessions": len(sessions),
        "requests": n_req,
        "cold_requests": cold,
        "range": [min(times, default="")[:10], max(times, default="")[:10]],
        "total": total,
        "components": dict(parts),
        "reasoning": thinking,
        "background": {"total": bg, "components": dict(background)},
        "subagents": sub_cost,
        "models": {model_name(m): c for m, c in sorted(models.items(), key=lambda kv: -kv[1])},
        "unknown_models": {model_name(m): n for m, n in book.unknown.items() if m in billed},
        "guessed_models": {model_name(normalize_model(m)): k for m, k in book.fallbacks.items() if m in billed},
        "no_fast_price": sorted({normalize_model(m) for m in book.no_fast & billed}),
        "context": {
            "categories": sorted(({"label": _redact_label(k, redact), "cost": v[0], "tokens": v[1]} for k, v in cats.items()),
                                 key=lambda x: -x["cost"]),
            "fixed_overhead": base,
            "unattributed": residual,
        },
        "top_items": [
            {"cost": c, "label": _redact_label(lab, redact), "detail": _redact(det, redact), "tokens": tk, "carried": car,
             "session": _redact(sess, redact)}
            for c, lab, det, tk, car, sess in heapq.nlargest(top, items, key=lambda x: x[0])
        ],
        "tasks": {
            "total": len(tasks),
            "code": len(code),
            "verified": len(verified),
            "rejected": sum(t.rejected for t in code),
            "per_task": total / len(tasks) if tasks else None,
            "per_code_task": code_cost / len(code) if code else None,
            "per_verified_task": code_cost / len(verified) if verified else None,
        },
        "replay": [
            {"key": p.key, "name": p.name, "kind": p.kind, "trade": p.trade, "saved": p.saved,
             "share": p.saved / total if total else 0.0, "tokens": p.tokens, "count": p.count,
             "examples": [{"saved": a, "label": _redact_label(b, redact), "detail": _redact(c, redact)} for a, b, c in p.examples]}
            for p in policies
        ],
        "replay_combined": {"saved": combined.saved, "share": combined.saved / total if total else 0.0},
        "replay_with_trades": {"saved": combined.with_trades,
                               "share": combined.with_trades / total if total else 0.0},
        "guard": guard,
        "limits": limits,
        "switches": switches,
        "unused_mcp": _redact_servers(mcp, redact),
        "compare": _redact_projects(compare, redact),
        "claude_code_reported": {
            "sessions": len(reported),
            "claude_code": sum(s.reported_cost for s in reported),
            "sidechain": sum(s.total_cost for s in reported),
            "in_logs": sum(s.cost for s in reported),
        } if reported else None,
    }


class _Style:
    def __init__(self, color: bool):
        self.color = color

    def __call__(self, code: str, s: str) -> str:
        return f"\x1b[{code}m{s}\x1b[0m" if self.color else s


def _bar(frac: float, width: int = 20) -> str:
    n = max(0, min(width, round(frac * width)))
    return "█" * n + "·" * (width - n)


def price_notes(r: dict) -> List[str]:
    notes = [f"no listed price for {m}, so the price of {k} is used" for m, k in r["guessed_models"].items()]
    if r["unknown_models"]:
        notes.append("no price for " + ", ".join(r["unknown_models"]) + " (counted as $0, set one with --pricing)")
    if r["no_fast_price"]:
        notes.append("no listed fast mode price for " + ", ".join(r["no_fast_price"]) + ", so the standard one is used")
    return notes


def render(r: dict, color: bool = True) -> str:
    st = _Style(color)
    bold, dim, green, cyan = (lambda s: st("1", s)), (lambda s: st("2", s)), (lambda s: st("32", s)), (lambda s: st("36", s))
    total = r["total"] or 1e-12
    out: List[str] = []

    def heading(title: str, note: str = "", right: str = "") -> None:
        line = bold(title) + (dim("  " + note) if note else "")
        if right:
            line = bold(f"{title:<66}{right:>12}")
        out.append(line)

    def row(label: str, value: float, extra: str = "", bar: bool = True) -> None:
        f = value / total
        middle = cyan(_bar(f)) if bar else extra.ljust(20)
        out.append(f"  {label[:36]:<36}{f * 100:6.1f}%  {middle}  {money(value):>10}")

    a, b = r["range"]
    out.append(bold("SIDECHAIN AUDIT") + dim(f"  {r['sessions']} sessions · {r['requests']:,} model requests"
                                              + (f" · {a} → {b}" if a else "")))
    out.append(dim(f"API list prices as of {r['prices_as_of']}. On a subscription you don't pay these amounts,"))
    out.append(dim("but they track how fast you burn through your limits."))
    out.append("")

    heading("WHERE THE MONEY WENT", right=money(r["total"]))
    c = r["components"]
    row("re-reading context (cache reads)", c.get("reads", 0))
    row("new context (cache writes)", c.get("writes", 0))
    row("model output", c.get("output", 0))
    if r["reasoning"]:
        out.append(dim(f"    of which reasoning: {money(r['reasoning'])}"))
    row("uncached input", c.get("uncached", 0))
    if c.get("fees"):
        row("web search fees", c["fees"])
    if r["background"]["total"]:
        row("background calls (not in logs)", r["background"]["total"])
    if r["subagents"]:
        out.append(dim(f"  subagents account for {money(r['subagents'])}"))
    out.append("")

    t = r["tasks"]
    heading("PER TASK", "a task is everything the agent did after one of your prompts")
    if t["total"]:
        out.append(f"  {t['total']} tasks · {t['code']} changed code · {t['verified']} verified · {t['rejected']} rejected")
        line = f"  per task {money(t['per_task'])}"
        if t["per_code_task"]:
            line += f"  ·  per code task {money(t['per_code_task'])}"
        if t["per_verified_task"]:
            line += "  ·  " + bold(f"per verified task {money(t['per_verified_task'])}")
        out.append(line)
        out.append(dim("  verified: edits applied, then tests passed or a commit went through, and your next"))
        out.append(dim("  prompt didn't reject it. Per verified task = all code-task spend / verified tasks."))
    out.append("")

    ctx = r["context"]
    heading("WHAT YOUR CONTEXT COST", "written once, then re-read on every later turn")
    rows = [(x["label"], x["cost"], x["tokens"]) for x in ctx["categories"]]
    rows.append(("fixed overhead (system, tools)", ctx["fixed_overhead"], 0))
    for label, cost, tk in sorted(rows, key=lambda x: -x[1])[:10]:
        row(label, cost, f"{tokens(tk)} tokens" if tk else "", bar=False)
    if abs(ctx["unattributed"]) / total > 0.005:
        out.append(dim(f"  unattributed (token estimates): {money(ctx['unattributed'])}"))
    out.append("")

    if r["top_items"]:
        heading("MOST EXPENSIVE THINGS IN CONTEXT")
        for x in r["top_items"]:
            label = f"{x['label']} {x['detail']}".strip()
            out.append(f"  {money(x['cost']):>9}  {label}"[:100])
            out.append(dim(f"             {tokens(x['tokens'])} tokens, re-read {x['carried']:,}x · {x['session']}"[:100]))
        out.append("")

    heading("REPLAY", "what each saver would have saved on this history")
    for p in r["replay"]:
        name = p["name"] + (" (quality trade)" if p.get("trade") else
                            {"exact": "", "upper bound": " (upper bound)", "estimate": " (estimate)"}[p["kind"]])
        if not p["count"]:
            out.append(f"  {name[:50]:<50}{dim('none found'):>{22 + (9 if color else 0)}}")
            continue
        out.append(f"  {name[:50]:<50}{p['share'] * 100:6.1f}%  {green(money(p['saved']).rjust(12))}")
    comb = r["replay_combined"]
    out.append(f"  {bold('Combined, same quality'.ljust(50))}{comb['share'] * 100:6.1f}%  "
               f"{green(bold(money(comb['saved']).rjust(12)))}")
    both = r.get("replay_with_trades")
    if both and both["saved"] > comb["saved"]:
        out.append(f"  {'With quality trades'.ljust(50)}{both['share'] * 100:6.1f}%  {money(both['saved']).rjust(12)}")
    out.append(dim("  First-order: assumes the agent acts the same with leaner context. No label = priced from"))
    out.append(dim("  your logs, upper bound = best case, estimate = assumed reduction. A quality trade hands"))
    out.append(dim("  work to a smaller model, so it is left out of the same-quality figure."))

    g = r.get("guard")
    if g and (g["filtered"]["count"] or g["routed"]["count"] or g.get("returns", {}).get("count")):
        out.append("")
        heading("GUARD", "measured on sessions where sidechain guard was on")
        f, rt = g["filtered"], g["routed"]
        if f["count"]:
            out.append(f"  trimmed {f['count']} outputs ({tokens(f['tokens'])} tokens)"
                       f"{'':<18}{green(money(f['saved']).rjust(12))}")
        if rt["count"]:
            out.append(f"  routed {rt['count']} subagents to a cheaper model{'':<16}{green(money(rt['saved']).rjust(12))}")
            ran = ", ".join(f"{n} on {m}" for m, n in sorted(rt.get("ran_on", {}).items(), key=lambda kv: -kv[1]))
            if ran:
                out.append(dim(f"    ran: {ran}"))
        rt = g.get("returns") or {}
        if rt.get("count"):
            out.append(f"  stopped {rt['count']} prompts after a break, you started fresh {rt['fresh']} times"
                       f"{'':<3}{green(money(rt['saved']).rjust(12))}")
            if rt["continued"]:
                out.append(dim(f"    continued {rt['continued']} times, rewriting {money(rt['paid'])} of old context"))

    cmp = r.get("compare")
    if cmp:
        out.append("")
        on, off = cmp["on"], cmp["off"]
        if not cmp["ready"]:
            heading("GUARD ON VS OFF", f"guard on in {on['sessions']} sessions so far")
            out.append(dim(f"  a comparison needs {cmp['min_sessions']} sessions with code changes on each side"))
        else:
            heading("GUARD ON VS OFF", "your sessions with the guard on against the rest")
            out.append(dim(f"  {'':<12}{'sessions':>9}{'code tasks':>12}{'verified':>10}{'per verified task':>19}"))
            for name, g in (("guard on", on), ("guard off", off)):
                rate = f"{g['rate'] * 100:.0f}%" if g["rate"] is not None else "-"
                per = money(g["per_verified"]) if g["per_verified"] else "-"
                out.append(f"  {name:<12}{g['sessions']:>9}{g['code']:>12}{rate:>10}{per:>19}")
            if cmp["diff"] is not None:
                rng = (f" (90% range {_pct(cmp['interval'][0])} to {_pct(cmp['interval'][1])})"
                       if cmp["interval"] else "")
                rate = (f", verified rate {cmp['rate_diff'] * 100:+.0f} points" if cmp["rate_diff"] is not None else "")
                out.append(f"  per verified task {bold(_pct(cmp['diff']))}{rng}{rate}: {bold(cmp['verdict'])}")
            for p in cmp["projects"]:
                if p["ready"] and p["diff"] is not None:
                    name = p["project"].replace("\\", "/").rstrip("/").split("/")[-1]
                    out.append(f"    {name[:30]:<30} {_pct(p['diff']):>6}  {p['verdict']}")
            out.append(dim("  Sessions differ in more than the guard, so read this as a trend, not proof."))

    sw = r.get("switches")
    if sw:
        out.append("")
        heading("MODEL SWITCHES", "switching models mid-conversation rewrites the whole context")
        out.append(f"  {sw['count']} switches in main conversations, net {money(sw['net'])} saved")
        if sw["losing"]:
            out.append(f"  {sw['losing']} were too short to pay off and lost {money(sw['lost'])}")
        if sw["break_even"]:
            out.append(f"  a switch pays off after about {sw['break_even']:.0f} requests on the new model (median)")

    mcp = r.get("unused_mcp")
    if mcp:
        out.append("")
        heading("UNUSED MCP SERVERS", "listed in your conversations, never called")
        for s in mcp["servers"]:
            out.append(f"  {s['name'][:38]:<38}{tokens(s['tokens']):>7} tokens each time {money(s['cost']):>12}")
        rest = mcp["count"] - len(mcp["servers"])
        more = f", {rest} smaller one{'s' if rest > 1 else ''} included" if rest else ""
        out.append(f"  {mcp['share'] * 100:.1f}% of spend, {money(mcp['cost'])}{more}")
        out.append(dim("  Turn off what you don't need with /mcp or in the app's connector settings."))

    lim = r.get("limits")
    if lim:
        out.append("")
        heading("PLAN LIMITS", "Pro and Max plans reset usage in 5-hour windows")
        out.append(f"  limit reached in {lim['hit']} of {lim['windows']} windows, last on {lim['last'][:10]}")
        spread = ""
        if lim["typical"] > 1:
            spread = (f" ({lim['typical']} of {lim['hit']} between {money(lim['typical_min'])}"
                      f" and {money(lim['typical_max'])})")
        out.append(f"  a window that hit the limit held {bold(money(lim['used_median']))} of API-equivalent usage"
                   + spread)
        if lim["early"]:
            out.append(f"  {lim['early']} hit{'s' if lim['early'] > 1 else ''} came much sooner, likely the weekly"
                       " limit or usage outside Claude Code")
        out.append(f"  reached {lim['hours_median']:.1f} hours into the window" + (" (median)" if lim["hit"] > 1 else ""))
        if lim["other_median"] is not None:
            out.append(f"  other windows used {money(lim['other_median'])} (median)")
        if lim["more_work"]:
            more = f"{lim['more_work'] * 100:.0f}%"
            out.append(f"  the replay's savers would fit {green(bold(more))} more work in each window")
        out.append(dim("  Claude Code usage on this machine only; chat on claude.ai and other devices share the limit."))

    notes = []
    cc = r.get("claude_code_reported")
    if cc:
        share = cc["in_logs"] / cc["claude_code"] * 100
        notes.append(f"Claude Code recorded {money(cc['claude_code'])} for {cc['sessions']} sessions. The requests in "
                     f"their logs come to {money(cc['in_logs'])} ({share:.1f}%)")
    notes += price_notes(r)
    if notes:
        out.append("")
        out.extend(dim("note: " + n) for n in notes)
    return "\n".join(out)


def render_check(r: dict, color: bool = True) -> str:
    st = _Style(color)
    bold, dim, green, cyan = (lambda s: st("1", s)), (lambda s: st("2", s)), (lambda s: st("32", s)), (lambda s: st("36", s))
    total = r["total"] or 1e-12
    a, b = r["range"]
    c = r["components"]
    out = [bold("SIDECHAIN") + dim(f"  {money(r['total'])} of Claude Code at API prices · {r['sessions']} session"
                                   f"{'s' if r['sessions'] != 1 else ''}" + (f" · {a} → {b}" if a else "")), ""]

    out.append(bold(f"{'WHAT A TOKEN SAVER WOULD TAKE OFF':<47}{'your bill':>12}"))
    for w in r["what_if"]:
        out.append(f"  {'cut ' + w['name'] + ' by ' + format(w['cut'] * 100, '.0f') + '%':<45}"
                   f"{bold(('-' + format(w['share'] * 100, '.1f') + '%').rjust(12))}  "
                   f"{cyan(_bar(w['share']))}")
    out.append(dim("  At best: the full cut on everything of that kind you ever sent, with nothing read"))
    out.append(dim("  back. Command output is part of all tool output, so don't add them up."))
    out.append("")

    out.append(bold("WHY"))
    for label, value in (("re-reading old context", c.get("reads", 0)), ("new context", c.get("writes", 0)),
                         ("model output", c.get("output", 0)), ("background calls", r["background"]["total"])):
        if value / total >= 0.005:
            out.append(f"  {label:<33}{money(value):>12}{value / total * 100:>11.0f}%  {cyan(_bar(value / total))}")
    out.append("")

    out.append(bold("WHAT WOULD HELP YOU MOST") + dim("  without a smaller model"))
    for i, x in enumerate(r["advice"], 1):
        share = ("up to " if x["upper"] else "") + f"{x['share'] * 100:.1f}%"
        out.append(f"  {i}. {x['text']:<51}{share:>12}  {green(money(x['saved']).rjust(9))}")
    if not r["advice"]:
        out.append("  Nothing worth changing. Your sessions are already lean.")
    out.append("")
    out.extend(dim("note: " + n) for n in price_notes(r))
    out.append(dim("full report: sidechain audit · your own numbers: --replies 65 --shell 60 · share it: sidechain card"))
    return "\n".join(out)
