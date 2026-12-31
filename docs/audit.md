# The full report

It reads the session logs Claude Code keeps in `~/.claude/projects` and prints:

- **Where the money went.** Cache reads, cache writes (5-minute and 1-hour), output and the reasoning share of it, web search fees, and background calls that never reach the transcript (compaction, titles, summaries).
- **Cost per task.** A task is everything the agent did after one of your prompts. A code task counts as *verified* when its edits applied, then tests passed or a commit went through, and your next prompt didn't push back.
- **What your context cost.** Every tool output, file read, reply and prompt, priced over its real lifetime: written once, then re-read on every turn until compaction.
- **The most expensive things you put in context.**
- **Replay.** What each saver would have saved on your history.
- **Guard on vs off.** Once the guard has run for a while, whether sessions with it cost less per verified task without verifying less.
- **Model switches.** Each switch mid-conversation rewrites the whole context, so a short stint on a cheaper model can cost more than it saves. The audit shows which switches paid off and the break-even on your history.
- **Unused MCP servers.** Connectors and servers you never call still put their tool names and instructions into every conversation. The audit lists them with what they cost, so you can turn them off.
- **Plan limits.** On a Pro or Max plan, how much work fits in a 5-hour window before you hit the limit, and how much more the savers would fit. Shown when your logs record a limit hit.

When the logs carry Claude Code's own cost record, a note at the end compares it with the requests in the logs. The gap is mostly background calls, which Claude Code counts but doesn't log. Sidechain takes those from that same record and includes them in the total.

## Example

Real use by one developer from 9 November to 31 December 2026, redacted and shortened:

```
SIDECHAIN AUDIT  22 sessions · 9,609 model requests · 2026-11-09 → 2026-12-31

WHERE THE MONEY WENT                                                   $982.43
  re-reading context (cache reads)      49.2%  ██████████··········     $482.88
  new context (cache writes)            27.8%  ██████··············     $272.94
  model output                          16.6%  ███·················     $162.83
    of which reasoning: $66.27
  uncached input                         0.0%  ····················       $0.08
  background calls (not in logs)         6.5%  █···················      $63.71
  subagents account for $162.28

PER TASK  a task is everything the agent did after one of your prompts
  1148 tasks · 193 changed code · 115 verified · 2 rejected
  per task $0.86  ·  per code task $2.43  ·  per verified task $4.08

WHAT YOUR CONTEXT COST  written once, then re-read on every later turn
  fixed overhead (system, tools)        22.7%                           $223.02
  assistant replies                     21.8%  8.2M tokens              $214.55
  Bash                                  11.3%  5.1M tokens              $110.82
  mcp:claude-in-chrome                   9.0%  2.2M tokens               $88.56
  injected context                       5.4%  1.9M tokens               $52.84
  Read                                   4.8%  2.3M tokens               $47.11
  unattributed (token estimates): $-31.64

REPLAY  what each saver would have saved on this history
  Stub re-reads of unchanged files                     0.0%         $0.18
  Stub repeated identical tool calls                   0.0%         $0.12
  Filter test, build and install output                         none found
  Auto-repair failed edits (upper bound)               0.0%         $0.41
  Terse prose, 50% shorter (estimate)                  1.7%        $16.77
  Subagents on Sonnet (quality trade)                  7.4%        $72.44
  Start fresh after breaks (upper bound)               8.5%        $83.16
  Skip model switches too short to pay off             2.7%        $26.36
  Combined, same quality                              12.3%       $120.62
  With quality trades                                 19.6%       $193.04

MODEL SWITCHES  switching models mid-conversation rewrites the whole context
  18 switches in main conversations, net $52.87 saved
  9 were too short to pay off and lost $26.36
  a switch pays off after about 50 requests on the new model (median)

PLAN LIMITS  Pro and Max plans reset usage in 5-hour windows
  limit reached in 5 of 68 windows, last on 2026-11-23
  a window that hit the limit held $38.91 of API-equivalent usage (4 of 5 between $38.01 and $42.53)
  1 hit came much sooner, likely the weekly limit or usage outside Claude Code
  reached 3.2 hours into the window (median)
  other windows used $5.27 (median)
  the replay's savers would fit 14% more work in each window
  Claude Code usage on this machine only; chat on claude.ai and other devices share the limit.

note: Claude Code recorded $932.06 for 19 sessions. The requests in their logs come to $872.21 (93.6%)
```

## Options

| Flag | |
|---|---|
| `--since` | only what was spent in the last `12h`, `30d` or `2w`, or since a date like `2026-11-01` |
| `--project` | only sessions whose folder or title contains this text |
| `--session` | only the session whose id starts with this |
| `--top` | how many expensive context items to list (default 8) |
| `--json` | machine-readable output |
| `--redact` | hash titles, paths and commands so the output is safer to share |
| `--pricing` | JSON file overriding model prices |
| `--root` | logs folder, default `~/.claude/projects` (or `$CLAUDE_CONFIG_DIR/projects`) |

Prices are USD per million tokens. Write prices default to 1.25x and 2x input, cache reads to 0.1x:

```json
{
  "claude-opus-5-5": {"input": 4, "output": 20, "cache_read": 0.2}
}
```

Fast mode and US-only inference are still added on top of your prices. The 10% for regional Bedrock ids is not.

## Bedrock and Vertex prices

For scoped provider-specific estimates, use the ready-made JSON overrides in
[pricing/README.md](../pricing/README.md). The guide lists supported models,
region/endpoint assumptions, primary price sources and limitations.
