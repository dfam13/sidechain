<p align="center">
  <img src="https://raw.githubusercontent.com/dfam13/sidechain/main/assets/mark.svg" alt="" width="72">
</p>

<h1 align="center">Sidechain</h1>

<p align="center">
  <b>See the most a token saver could take off your Claude Code bill.</b>
</p>

<p align="center">
  <a href="https://github.com/dfam13/sidechain/actions/workflows/test.yml"><img src="https://github.com/dfam13/sidechain/actions/workflows/test.yml/badge.svg" alt="tests"></a>
  <a href="https://github.com/dfam13/sidechain/releases"><img src="https://img.shields.io/github/v/release/dfam13/sidechain?color=7A4BFF" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-7A4BFF" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-0-7A4BFF" alt="no dependencies">
  <a href="https://github.com/dfam13/sidechain/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-7A4BFF" alt="Apache-2.0"></a>
</p>

Sidechain is a free command line tool. It reads the session logs Claude Code keeps on your computer, prices each request, and shows the most you could have saved with shorter replies or smaller tool output.

```sh
uvx sidechain
```

It runs locally, makes no network calls and only reads your logs. No `uv`? Use `pip install sidechain`.

<p align="center">
  <img src="https://raw.githubusercontent.com/dfam13/sidechain/main/assets/terminal.png" alt="Sidechain output for $982 of Claude Code use. Cutting replies by 50% takes at most 1.7% off the bill, cutting command output by 90% at most 10.7%, cutting all tool output by 85% at most 24.0%. 49% of the bill was re-reading old context." width="820">
</p>

This is one developer's usage, and one long session is 85% of the spend. Your result will differ, so run it on your own logs.

## Why a 90% cut doesn't save 90%

A token saver shortens one part of the conversation. What that is worth depends on how much of your bill that part is. In the sample above, at API prices:

| Cut | Share of the bill | Best case |
|---|---|---|
| Reply text, 50% shorter | 3.4% | 1.7% |
| Command output, 90% smaller | 11.9% | 10.7% |
| All tool output, 85% smaller | 28.3% | 24.0% |

Without the long session, the last column is 1.1%, 11.5% and 18.2%. Command output is part of all tool output, so the rows don't add up.

The largest cost, 49%, was cache reads: every request reads the conversation so far again. Running `/clear` before a new task after a long break would have saved up to 8.5%.

<sub>The cuts are applied to the logs. No token saver was run. 90% is the upper end [rtk](https://github.com/rtk-ai/rtk) gives for command output, and 85% is close to what [caveman](https://github.com/JuliusBrussee/caveman) measured for tool output in its own benchmark.</sub>

## Install

`uvx sidechain` runs it without installing, using [uv](https://docs.astral.sh/uv/). With pip, you need Python 3.10 or newer on Windows, macOS or Linux:

```sh
pip install sidechain
sidechain
```

As a Claude Code plugin, followed by `/sidechain:check`:

```
/plugin marketplace add dfam13/sidechain
/plugin install sidechain@sidechain
```

## Commands

| Command | What it does |
|---|---|
| `sidechain` | The screen above, for your logs |
| `sidechain --shell 60 --replies 65` | The same with your own cuts, such as the figures a tool advertises |
| `sidechain audit` | [Full report](https://github.com/dfam13/sidechain/blob/main/docs/audit.md): cost per task, what filled your context, plan limits, unused MCP servers |
| `sidechain card -o card.png` | Your result as an [image to share](https://github.com/dfam13/sidechain/blob/main/assets/card.png), without names, paths or prompts. `--no-amounts` hides the dollars |
| `sidechain guard install` | [Optional hooks](https://github.com/dfam13/sidechain/blob/main/docs/guard.md) that trim long test and build output, and warn before an expired conversation is reloaded |

The first four accept `--since 30d`, `--project NAME` and `--session ID`. With `uvx`, put `uvx` in front. The guard needs the pip install.

## Limits

- **Savings are a best case.** They assume the cut reaches every output and the agent does the same work with less context. They cover the requests in the logs. Background calls read the same context again and could add a point or two.
- **Dollars are API list prices.** Pro and Max subscribers don't pay them, so look at the percentages.
- **The cost of a single reply or tool output is an estimate** from the length of its text. Totals use the token counts Claude Code records.
- **Not every call is in the logs.** Claude Code recorded $932.06 for 19 sessions in the sample, and the requests in their logs come to $872.21 (93.6%). The gap is probably background calls, and Sidechain adds it from Claude Code's record. That record is an estimate at list prices too, not an invoice.
- **Claude Code only.** Codex is [planned](https://github.com/dfam13/sidechain/issues/19).

[How it works](https://github.com/dfam13/sidechain/blob/main/docs/how-it-works.md) explains the method.

## Privacy

Sidechain makes no network calls and has no telemetry. `uvx` and `pip` download the package from PyPI, and the rest happens on your computer. The [source](https://github.com/dfam13/sidechain/tree/main/src/sidechain) is plain Python, so you can check.

`card` opens your installed Chrome or Edge in the background to draw a `.png`. An `.svg` needs no browser. The optional guard changes Claude Code's settings and keeps the full version of the output it trims in `~/.sidechain` for 14 days.

## Related tools

- [ccusage](https://github.com/ccusage/ccusage) and [codeburn](https://github.com/getagentseal/codeburn) show what you spent.
- [rtk](https://github.com/rtk-ai/rtk) and [caveman](https://github.com/JuliusBrussee/caveman) are token savers.
- [saver-audit](https://github.com/VladUZH/saver-audit) is the closest to Sidechain. It runs your recorded output through some of the real savers, and also reads Codex logs.

## Contributing

If a figure looks wrong, please [open an issue](https://github.com/dfam13/sidechain/issues/new/choose). Don't paste raw logs: `sidechain audit --redact` hashes names, paths and commands. [CONTRIBUTING.md](https://github.com/dfam13/sidechain/blob/main/CONTRIBUTING.md) covers the rest.

[Apache-2.0](https://github.com/dfam13/sidechain/blob/main/LICENSE)
