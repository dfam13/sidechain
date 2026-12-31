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

When the logs carry Claude Code's own cost record, the totals reconcile with it.

## Example

Six weeks of real use by one developer, redacted:

```
SIDECHAIN AUDIT  16 sessions · 8,830 model requests · 2026-11-09 → 2026-12-18

WHERE THE MONEY WENT                                                   $869.35
  re-reading context (cache reads)      51.5%  ██████████··········     $447.50
  new context (cache writes)            26.2%  █████···············     $227.47
  model output                          16.0%  ███·················     $138.76
    of which reasoning: $56.79
  uncached input                         0.0%  ····················       $0.07
  background calls (not in logs)         6.4%  █···················      $55.54
  subagents account for $136.36

PER TASK  a task is everything the agent did after one of your prompts
  1056 tasks · 188 changed code · 112 verified · 2 rejected
  per task $0.82  ·  per code task $2.42  ·  per verified task $4.06

WHAT YOUR CONTEXT COST  written once, then re-read on every later turn
  assistant replies                     25.8%  8.0M tokens              $224.67
  fixed overhead (system, tools)        24.0%                           $208.25
  Bash                                   9.6%  3.2M tokens               $83.04
  mcp:claude-in-chrome                   9.1%  2.0M tokens               $78.82
  Read                                   4.8%  2.0M tokens               $41.78
  injected context                       3.7%  1.1M tokens               $32.41

REPLAY  what each saver would have saved on this history
  Stub re-reads of unchanged files                              none found
  Stub repeated identical tool calls                   0.0%         $0.10
  Filter test, build and install output                         none found
  Auto-repair failed edits (upper bound)               0.0%         $0.27
  Terse prose, 50% shorter (estimate)                  1.4%        $12.13
  Subagents on Sonnet (quality trade)                  7.0%        $61.42
  Start fresh after breaks (upper bound)               7.8%        $68.63
  Skip model switches too short to pay off             1.9%        $16.59
  Combined, same quality                              11.1%        $97.73
  With quality trades                                 18.1%       $159.15

MODEL SWITCHES  switching models mid-conversation rewrites the whole context
  18 switches in main conversations, net $62.94 saved
  9 were too short to pay off and lost $16.30
  a switch pays off after about 50 requests on the new model (median)

PLAN LIMITS  Pro and Max plans reset usage in 5-hour windows
  limit reached in 5 of 57 windows, last on 2026-11-23
  a window that hit the limit held $38.98 of API-equivalent usage (4 of 5 between $38.08 and $42.61)
  1 hit came much sooner, likely the weekly limit or usage outside Claude Code
  reached 3.2 hours into the window (median)
  other windows used $4.97 (median)
  the replay's savers would fit 12% more work in each window
  Claude Code usage on this machine only; chat on claude.ai and other devices share the limit.

note: Claude Code's own cost record for 14 sessions: $838.84, Sidechain: $842.80 (+0.5%)
```

## Options

| Flag | |
|---|---|
| `--since` | only sessions active since `12h`, `30d`, `2w` or a date like `2026-11-01`; a session counts in full |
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

## Bedrock and Vertex prices

For scoped provider-specific estimates, use the ready-made JSON overrides in
[pricing/README.md](../pricing/README.md). The guide lists supported models,
region/endpoint assumptions, primary price sources and limitations.
