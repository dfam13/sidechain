# Changelog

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
