# How the numbers are computed

**Requests.** Each billed model call is priced from its `usage` block at that model's list price (see [`pricing.py`](../src/sidechain/pricing.py), as of 2026-12-31): uncached input, cache writes by TTL, cache reads, output, and web search requests. Claude Code splits one response over several log lines; they are counted once. So are requests that a forked session shares with its original. With `--since`, only requests made in that period count. Dollars are API list prices. On a Pro or Max plan you don't pay them, but they're a good proxy for how fast you use up your limits.

**Price differences.** Regional Bedrock ids (such as `us.` or `eu.`) cost 10% more than global ones, except for Opus 4.1, Opus 4 and Sonnet 4. US-only inference also costs 10% more. Fast mode costs twice the normal price on the models that list a price for it. When a model has no listed price, Sidechain uses the price of a related model and the report says which one.

**Context lifetime.** Each piece of content costs its token count times the write price at the request where it first appears, plus the read price on every later request in the same context window. A window ends at compaction or when the context suddenly shrinks. Token counts are estimated from text length: 2.7 characters per token for prose and 2.3 for other content, with 30% more characters per token for Claude 4.6 and older, which use an older tokenizer. These values were measured on the sample in the README. The estimates for new context are then reconciled against what each request actually wrote to the cache. What the first request of a window carries beyond that (system prompt, tool definitions, CLAUDE.md) is fixed overhead, and whatever the estimates miss is shown as unattributed. That figure is negative when the estimates are too high.

**What a token saver would take off.** The first screen prices everything of one kind over its real lifetime (all replies, all command output, all tool output) and applies the cut to it: 50% off replies, 90% off command output, 85% off all tool output. Change them with `--replies`, `--shell` and `--tools`. It is a best case. It assumes the cut reaches every output, small ones too, and that the agent never asks for the missing part again. Command output is part of all tool output, so the rows don't add up.

**Background calls.** Claude Code keeps a per-model usage total for each session, which includes calls it never writes to the transcript. The difference is priced the same way and spread over the session's tasks in proportion to their cost. The usage total has no dates, so with `--since` a session's background calls are counted in proportion to how much of its logged cost falls in the period.

**Check against Claude Code's record.** Claude Code recorded $932.06 for 19 sessions in the sample. The requests in their logs, priced by Sidechain, come to $872.21 (93.6%). The gap is mostly background calls. Sidechain takes those from the same record, so comparing the full totals would prove nothing. The audit prints this comparison for your own logs.

**Tasks.** Work after each prompt you typed, including the subagents it started. A code task has at least one edit that applied. It is verified when the last test command passed (pytest, npm/pnpm/yarn test, jest, vitest, cargo test, go test, and others) or a `git commit` succeeded, and your next prompt doesn't open with "no", "wrong", "revert", "still broken" and similar. This is a heuristic, and the report says so.

**Replay.** First-order: the agent is assumed to act the same with leaner content, and every saving is priced over the content's real lifetime.

| Saver | What it does | |
|---|---|---|
| Stub re-reads | a file read again unchanged in the same context window becomes a one-line stub | exact |
| Stub repeated calls | same tool, same input, same output | exact |
| Filter test, build and install output | the guard's output filter, same rule: output over 2,000 characters keeps the head, the tail, lines that look like errors or warnings, and Python tracebacks (whole up to 50 lines, else the first 15 and last 35); repeats collapse, colour codes go. Failed commands don't count, because the guard can't trim them. See [what the filter keeps](guard.md#what-the-filter-keeps) | exact |
| Auto-repair failed edits | everything a failed edit cost, as an upper bound | upper bound |
| Terse prose | assistant prose 50% shorter, as caveman-style prompts aim for | estimate |
| Subagents on Sonnet | the guard's routing: general-purpose subagents' Opus and Fable calls repriced at Sonnet 5.5 with the same tokens | quality trade |
| Start fresh after breaks | the after-break guard: when a new task starts on an expired cache with 40k+ tokens of old context, that context is neither rewritten nor re-read for the task | upper bound |
| Skip short model switches | switches whose stint on the other model saved less than the two rewrites cost, repriced as if you had stayed | exact |

The combined figure counts each piece of content once, at its largest cut. Where two savers would remove the same tokens, such as trimmed output that a fresh start would also have dropped, it counts them once. It leaves out quality trades: savers that hand work to a smaller model. Those are added on a second line.

## Known limits

- The replay is first-order. Leaner context can change what the agent does next, for better or worse.
- Verification is a heuristic built from test commands, commits and your next prompt.
- Token counts of single items are estimates. The totals use the token counts in the logs and, for background calls, in Claude Code's record.
- Plan limits are inferred from the limit hits in your logs. Sidechain can't see chat on claude.ai, other devices or the weekly cap.
- With `--route-via hook`, routing relies on Claude Code honouring a hook's change to the Agent call. The report lists the model each routed subagent really ran on, so you can check.
- Claude Code only, for now.
