# Sidechain

See what your coding agent really costs per finished task, and which savers would have cut it, priced from your own Claude Code history.

```sh
pip install git+https://github.com/dfam13/sidechain
sidechain audit
```

No dependencies, no network calls. `audit` only reads; `guard` adds hooks that apply the savers live. Python 3.10+.

## Why

Token counts don't tell you what a session costs. With prompt caching, every turn re-sends the whole context. New content is written to the cache once (1.25x the input price, or 2x for the 1-hour cache) and then re-read on every later turn (0.05x to 0.1x input). In long sessions, cache reads are often more than half the bill, and a 10k-token test log that stays in context for 300 turns costs more than the reply that read it.

So the useful questions are:

- what did a finished, verified change cost?
- what in the context is paying rent, and for how long?
- which saver would have lowered the bill on *my* history, not on a benchmark?

Compressing prompts or trimming history cuts tokens, but removing content mid-session invalidates the cache and can cost more than it saves. Sidechain measures first, with exact cache pricing. The savers it replays all shrink content at the moment it enters the context, so the cache stays intact.

## What `sidechain audit` shows

It reads the session logs Claude Code keeps in `~/.claude/projects` and prints:

- **Where the money went.** Cache reads, cache writes (5-minute and 1-hour), output and the reasoning share of it, web search fees, and background calls that never reach the transcript (compaction, titles, summaries).
- **Cost per task.** A task is everything the agent did after one of your prompts. A code task counts as *verified* when its edits applied, then tests passed or a commit went through, and your next prompt didn't push back.
- **What your context cost.** Every tool output, file read, reply and prompt, priced over its real lifetime: written once, then re-read on every turn until compaction.
- **The most expensive things you put in context.**
- **Replay.** What each saver would have saved on your history.
- **Guard on vs off.** Once the guard has run for a while, whether sessions with it cost less per verified task without verifying less.
- **Plan limits.** On a Pro or Max plan, how much work fits in a 5-hour window before you hit the limit, and how much more the savers would fit. Shown when your logs record a limit hit.

When the logs carry Claude Code's own cost record, the totals reconcile with it.

## Example

A redacted run over six weeks of one developer's logs:

```
SIDECHAIN AUDIT  16 sessions · 8,750 model requests · 2026-11-09 → 2026-12-18

WHERE THE MONEY WENT                                                   $860.58
  re-reading context (cache reads)      51.4%  ██████████··········     $442.56
  new context (cache writes)            26.1%  █████···············     $224.55
  model output                          15.9%  ███·················     $136.43
    of which reasoning: $55.79
  uncached input                         0.0%  ····················       $0.07
  background calls (not in logs)         6.6%  █···················      $56.99
  subagents account for $136.35

PER TASK  a task is everything the agent did after one of your prompts
  1051 tasks · 184 changed code · 110 verified · 2 rejected
  per task $0.82  ·  per code task $2.43  ·  per verified task $4.07

WHAT YOUR CONTEXT COST  written once, then re-read on every later turn
  assistant replies                     25.8%  7.9M tokens              $222.38
  fixed overhead (system, tools)        23.8%                           $204.93
  Bash                                   9.5%  3.2M tokens               $81.79
  mcp:claude-in-chrome                   9.2%  2.0M tokens               $78.82
  Read                                   4.9%  2.0M tokens               $41.78
  injected context                       3.7%  1.1M tokens               $32.06

REPLAY  what each saver would have saved on this history
  Stub re-reads of unchanged files                              none found
  Stub repeated identical tool calls                   0.0%         $0.10
  Filter test, build and install output                0.0%         $0.04
  Auto-repair failed edits (upper bound)               0.0%         $0.27
  Terse prose, 50% shorter (estimate)                  1.4%        $11.79
  Run general-purpose subagents on Sonnet (estimate)   7.1%        $60.98
  Combined                                             8.5%        $73.18

PLAN LIMITS  Pro and Max plans reset usage in 5-hour windows
  limit reached in 5 of 57 windows, last on 2026-11-23
  a window that hit the limit held $39.07 of API-equivalent usage (4 of 5 between $38.17 and $42.71)
  1 hit came much sooner, likely the weekly limit or usage outside Claude Code
  reached 3.2 hours into the window (median)
  other windows used $4.99 (median)
  the replay's savers would fit 9% more work in each window
  Claude Code usage on this machine only; chat on claude.ai and other devices share the limit.

note: Claude Code's own cost record for 14 sessions: $838.84, Sidechain: $838.84 (-0.0%)
```

## Usage

```
sidechain audit [--since 30d] [--project NAME] [--session ID] [--top N]
                [--json] [--redact] [--pricing FILE] [--root PATH]
```

| Flag | |
|---|---|
| `--since` | only sessions active since `12h`, `30d`, `2w` or a date like `2026-11-01` |
| `--project` | only sessions whose folder or title contains this text |
| `--session` | only the session whose id starts with this |
| `--top` | how many expensive context items to list (default 8) |
| `--json` | machine-readable output |
| `--redact` | hash titles, paths and commands so the output is safe to share |
| `--pricing` | JSON file overriding model prices |
| `--root` | logs folder, default `~/.claude/projects` (or `$CLAUDE_CONFIG_DIR/projects`) |

`sidechain` with no command runs `audit`.

Prices are USD per million tokens. Write prices default to 1.25x and 2x input, cache reads to 0.1x:

```json
{
  "claude-opus-5-5": {"input": 4, "output": 20, "cache_read": 0.2}
}
```

## Guard

`sidechain guard install` adds hooks to Claude Code's `~/.claude/settings.json`:

- **Output filter**, on by default. When a test, build, install or lint command (pytest, npm test, cargo build, pip install, eslint and so on) prints more than 2,000 characters, the agent gets the head, the tail and every error or warning line with a little context around it. The full output is saved under `~/.sidechain/out/`, and the trimmed version ends with its path, so the agent can still read the rest. Everything else passes through untouched, including your own scripts and anything that prints files (`cat`, `git diff`).
- **Subagent routing**, opt-in with `--route sonnet`. Subagents that don't choose a model run on Sonnet instead of inheriting the main conversation's model. By default this sets Claude Code's `CLAUDE_CODE_SUBAGENT_MODEL` in the same settings file, which works in every permission mode, auto mode included. Subagents whose definition or call names a model keep it. If you already set that variable yourself, the install stops instead of overwriting it. Skip routing if your main conversation runs on Haiku: it would move subagents up to Sonnet.

  `--route-via hook` is narrower: it changes only general-purpose subagents started from Opus or Fable, by editing the Agent call. It stays off in auto mode, where Claude Code can reject a call a hook changed after review.

```sh
sidechain guard install                  # output filter
sidechain guard install --route sonnet   # plus subagent routing
sidechain guard status
sidechain guard disable filter           # in this repo only; enable turns it back on
sidechain guard uninstall
```

`--scope project` writes `.claude/settings.json` in the current repo instead, and `--scope local` writes `.claude/settings.local.json`. `--dry-run` prints the result without writing it. Your own settings and hooks are kept, and the first install leaves a backup next to the file. Restart Claude Code sessions after installing.

`disable` and `enable` take `--project PATH` to name another repo. They cover the filter, and routing when it runs with `--route-via hook`; env routing applies everywhere.

Each trimmed output and routed subagent is logged to `~/.sidechain/guard.jsonl`, and each session the guard sees is marked under `~/.sidechain/sessions/`. `sidechain audit` matches that log to your sessions and reports what the guard actually saved: trimmed output priced over its real lifetime in context, and each routed subagent priced at the model it would have inherited against the one it actually ran on.

Once five sessions with code changes have run on each side, `sidechain audit` adds **GUARD ON VS OFF**: cost per verified task and verified rate for sessions with the guard against those without, with a 90% range from resampling sessions, a verdict (keep, roll back or not clear yet) and the same split per repo. If a repo shows roll back, `sidechain guard disable filter` there. Sessions before and after the install also differ in what you worked on, so treat it as a trend.

The hook runs with the Python that ran the install, so install sidechain with pip (or pipx) first. It adds about 0.1 s per shell command. If it fails, the output passes through unchanged and the error goes to `~/.sidechain/errors.log`.

## How the numbers are computed

**Requests.** Each billed model call is priced from its `usage` block at that model's list price (see [`pricing.py`](src/sidechain/pricing.py), as of 2026-11-03): uncached input, cache writes by TTL, cache reads, output, and web search requests. Claude Code splits one response over several log lines; they are counted once. Dollars are API list prices. On a Pro or Max plan you don't pay them, but they're a good proxy for how fast you use up your limits.

**Context lifetime.** Each piece of content costs its token count times the write price at the request where it first appears, plus the read price on every later request in the same context window. A window ends at compaction or when the context suddenly shrinks. Token counts are estimated from text length and reconciled against what each request actually wrote to the cache. What the first request of a window carries beyond that (system prompt, tool definitions, CLAUDE.md) is fixed overhead, and whatever the estimates miss is shown as unattributed.

**Background calls.** Claude Code keeps a per-model usage total for each session, which includes calls it never writes to the transcript. The difference is priced the same way and spread over the session's tasks in proportion to their cost.

**Tasks.** Work after each prompt you typed, including the subagents it started. A code task has at least one edit that applied. It is verified when the last test command passed (pytest, npm/pnpm/yarn test, jest, vitest, cargo test, go test, and others) or a `git commit` succeeded, and your next prompt doesn't open with "no", "wrong", "revert", "still broken" and similar. This is a heuristic, and the report says so.

**Replay.** First-order: the agent is assumed to act the same with leaner content, and every saving is priced over the content's real lifetime.

| Saver | What it does | |
|---|---|---|
| Stub re-reads | a file read again unchanged in the same context window becomes a one-line stub | exact |
| Stub repeated calls | same tool, same input, same output | exact |
| Filter test, build and install output | the guard's output filter, same rule: output over 2,000 characters keeps the head, the tail and every error or warning line; repeats collapse, colour codes go | exact |
| Auto-repair failed edits | everything a failed edit cost, as an upper bound | upper bound |
| Terse prose | assistant prose 50% shorter, as caveman-style prompts aim for | estimate |
| General-purpose subagents on Sonnet | the guard's routing: those subagents' Opus and Fable calls repriced at Sonnet 5.5 with the same tokens | estimate |

The combined figure counts each piece of content once, at its largest cut.

## Privacy

Everything runs locally. `audit` reads usage numbers, tool names and inputs, and the size and hash of each tool output; it keeps command output in memory only for the filter replay and writes nothing. `guard` saves the full output of each command it trims under `~/.sidechain/out/`, deleted after 14 days, and logs sizes and ids, never content, to `~/.sidechain/guard.jsonl`.

## Roadmap

- **v0.4 adaptive**: act on the guard on vs off verdicts by itself, per repo and per saver, instead of leaving the switch to you.
- Logs from other agents.

## Limitations

- The replay is first-order. Leaner context can change what the agent does next, for better or worse. The guard measures the savings for real, but its effect on quality isn't measured yet; that's v0.4.
- With `--route-via hook`, routing relies on Claude Code honouring a hook's change to the Agent call; the docs don't promise this. Either way, `sidechain audit` lists the model each routed subagent actually ran on, so you can check.
- Plan limits are inferred. Sidechain finds limit hits and resets in your logs and rebuilds the 5-hour windows from your Claude Code requests; it can't see chat on claude.ai, other devices or the weekly cap, and API-equivalent dollars are a proxy for how plans count usage.
- Verification is a heuristic built from test commands, commits and your next prompt.
- Per-item token counts are estimates. The totals are exact.
- Claude Code only, for now.

## Development

```sh
git clone git@github.com:dfam13/sidechain.git
cd sidechain
python -m unittest discover -s tests
python -m sidechain audit
```

## License

[Apache-2.0](LICENSE)
