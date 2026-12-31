# Changelog

## Unreleased

- Bedrock: `us-gov.` ids cost 20% more, and ids without a prefix are priced as single-region (10% more).
- Prices for Claude Mythos Preview and for Foundry's `-fast` ids.
- The docs say more clearly what is assumed: savings are a best case for the logged requests, and plan limits are not published.

## 0.4.3

Totals and savings can differ from earlier versions, for the reasons below.

- Security fix: the guard and the plugin could run code from the folder you have open, so update, and if you installed the guard, also run `sidechain guard install` again with the same options and scope, because updating alone does not replace the old hook.
- The guard keeps more error lines, such as Python tracebacks, Rust panics and crashes, and no longer keeps passed tests just because their name contains "error".
- Estimated savings are usually higher than before, because the token estimate changed from 3.6 characters per token to 2.7 for prose and 2.3 for other content (30% more characters for models with the older tokenizer).
- `--since` counts only what you spent in that period instead of every session active in it in full, and `--since 30` now says which formats work.
- The combined saving no longer counts the same tokens twice, which could add up to more than the bill.
- Requests that a forked session shares with its original are counted once.
- Opus 4 and Sonnet 4 have their own prices, regional Bedrock ids cost 10% more, fast mode and US-only inference are priced, and reports say when another model's price is used.
- Log entries in an unknown shape are skipped instead of stopping the report, and the guard installs and uninstalls cleanly on unusual settings files.
- `--redact` also hides the names of MCP servers and unlisted model ids.
- The audit compares Claude Code's own cost record with the logged requests only, because the old comparison included background calls taken from that same record.

## 0.4.2

- Correct prices for Opus 5.6 and Sonnet 5.6, which were counted at the Opus 5 and Sonnet 5 rates. Also for Opus 4.5, Opus 4.1 and Sonnet 4.5.
- [Price files](pricing/README.md) for Bedrock and Vertex, by @kr1shhna.
- Clearer README and docs, and a shorter title on the share card.
- Tests also run on macOS.
- Available on PyPI: `uvx sidechain` or `pip install sidechain`.

## 0.4.1

- New logo and colours, on the share card too.

## 0.4.0

- `sidechain` now opens with what each kind of token saver would take off your bill, and the three changes that would help most. The full report moved to `sidechain audit`.
- `--replies`, `--shell` and `--tools` set the cut to test.
- `sidechain card` saves the result as an SVG or PNG to share.
- Claude Code plugin with `/sidechain:check`.
- Docs split into [the full report](docs/audit.md), [the guard](docs/guard.md) and [how it works](docs/how-it-works.md).

## 0.3

- Plan limits, guard on vs off, model switches and unused MCP servers in the report.
- After-break guard, screenshot tip, earlier compaction, and a guard limited to one session.

## 0.2

- `sidechain guard`: trims long test and build output as it happens.

## 0.1

- `sidechain audit`: cost per verified task and replay of each saver on your own logs.
