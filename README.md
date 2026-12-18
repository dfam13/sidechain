# Sidechain

See what your coding agent really costs per finished task, and which savers would have cut it, priced from your own Claude Code history.

```sh
pip install git+https://github.com/dfam13/sidechain
sidechain audit
```

No dependencies, no network calls, nothing changed in your setup. Python 3.10+.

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

When the logs carry Claude Code's own cost record, the totals reconcile with it.

## Example

A redacted run over six weeks of one developer's logs:

```
SIDECHAIN AUDIT  16 sessions · 8,653 model requests · 2026-11-09 → 2026-12-18

WHERE THE MONEY WENT                                                   $850.91
  re-reading context (cache reads)      51.4%  ██████████··········     $437.56
  new context (cache writes)            26.1%  █████···············     $222.42
  model output                          15.7%  ███·················     $133.88
    of which reasoning: $54.67
  uncached input                         0.0%  ····················       $0.07
  background calls (not in logs)         6.7%  █···················      $56.99
  subagents account for $136.33

PER TASK  a task is everything the agent did after one of your prompts
  1042 tasks · 179 changed code · 107 verified · 2 rejected
  per task $0.82  ·  per code task $2.46  ·  per verified task $4.11

WHAT YOUR CONTEXT COST  written once, then re-read on every later turn
  assistant replies                     25.8%  7.7M tokens              $219.30
  fixed overhead (system, tools)        23.7%                           $201.70
  Bash                                   9.6%  3.1M tokens               $81.32
  mcp:claude-in-chrome                   9.3%  2.0M tokens               $78.82
  Read                                   4.9%  2.0M tokens               $41.66
  injected context                       3.7%  1.0M tokens               $31.80

REPLAY  what each saver would have saved on this history
  Stub re-reads of unchanged files                              none found
  Stub repeated identical tool calls                   0.0%         $0.10
  Filter noisy command output                          2.7%        $22.84
  Auto-repair failed edits (upper bound)               0.0%         $0.21
  Terse prose, 50% shorter (estimate)                  1.4%        $11.69
  Run subagents on Sonnet 5.5 (estimate)               7.5%        $63.52
  Combined                                            11.6%        $98.36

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
| Filter noisy output | command output (never file dumps like `cat` or `git diff`) keeps the head, the tail and every error or warning line with context; repeats collapse, colour codes go | exact |
| Auto-repair failed edits | everything a failed edit cost, as an upper bound | upper bound |
| Terse prose | assistant prose 50% shorter, as caveman-style prompts aim for | estimate |
| Subagents on Sonnet 5.5 | Opus and Fable subagent calls repriced at Sonnet 5.5 with the same tokens | estimate |

The combined figure counts each piece of content once, at its largest cut.

## Privacy

Everything runs locally. Sidechain reads usage numbers, tool names and inputs, and the size and hash of each tool output. It keeps command output in memory only for the filter replay, and writes nothing to disk.

## Roadmap

- **v0.2 `sidechain guard`**: Claude Code hooks that apply the savers live. Stub unchanged re-reads and repeated calls, filter noisy output before it enters the context, route exploration subagents to a cheaper model. Insert less, never delete, so the cache survives.
- **v0.3 adaptive**: per repo, keep only the savers that lower cost per verified task, and roll back any that lower the verified rate.
- Logs from other agents.

## Limitations

- The replay is first-order. Leaner context can change what the agent does next, for better or worse; v0.2 measures that for real.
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
