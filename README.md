<p align="center">
  <img src="https://raw.githubusercontent.com/dfam13/sidechain/main/assets/social-preview.png" alt="sidechain: 90% off? Prove it." width="820">
</p>

<p align="center">
  <b>See what a token saver would really take off your Claude Code bill.</b>
</p>

<p align="center">
  <a href="https://github.com/dfam13/sidechain/actions/workflows/test.yml"><img src="https://github.com/dfam13/sidechain/actions/workflows/test.yml/badge.svg" alt="tests"></a>
  <a href="https://github.com/dfam13/sidechain/releases"><img src="https://img.shields.io/github/v/release/dfam13/sidechain?color=7A4BFF" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-7A4BFF" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-0-7A4BFF" alt="no dependencies">
  <a href="https://github.com/dfam13/sidechain/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-7A4BFF" alt="Apache-2.0"></a>
</p>

```sh
uvx sidechain
```

<p align="center">
  <img src="https://raw.githubusercontent.com/dfam13/sidechain/main/assets/terminal.png" alt="sidechain output for $982 of Claude Code. Cutting replies by 50% takes at most 1.7% off the bill, cutting command output by 90% at most 10.7%, cutting all tool output by 85% at most 24.0%. 49% of the bill was re-reading old context." width="820">
</p>

Sidechain prices every request in your Claude Code history and shows how much each kind of token saving would have lowered the total. It runs locally in a few seconds, without calling a model.

## Why a 90% cut doesn't save 90%

Token savers report how much smaller they make one part of a conversation. What that is worth depends on how much of your spend that part represents.

The table applies three typical cuts to a sample of real Claude Code use from 9 November to 31 December 2026, $982 at API prices:

| Reduction | Share of spend affected | Maximum saving |
|---|---|---|
| Replies, 50% shorter | 3.4% | 1.7% |
| Command output, 90% smaller | 11.9% | 10.7% |
| All tool output, 85% smaller | 28.3% | 24.0% |

The largest cost in the sample, 49%, was cache reads: Claude Code sends the whole conversation again on every turn. Starting a new task with `/clear` after a long break would have saved up to 8.5%, more than the best case for shorter replies.

<sub>The sample comes from one user, and a single long session makes up 85% of the spend. Without that session the maximum savings are 1.1%, 11.5% and 18.2%. The 90% figure is the upper end [rtk](https://github.com/rtk-ai/rtk) advertises for command output, and 85% is close to what [caveman](https://github.com/JuliusBrussee/caveman) reports for tool output in its own benchmark. The cuts are applied to the logs; neither tool was run.</sub>

## Install

**Run without installing**, using [uv](https://docs.astral.sh/uv/):

```sh
uvx sidechain
```

**Install:**

```sh
pip install sidechain
sidechain
```

**Claude Code plugin:**

```
/plugin marketplace add dfam13/sidechain
/plugin install sidechain@sidechain
```

Then run `/sidechain:check`. Its description is not loaded into context until you use it.

Requires Python 3.10 or newer, on Windows, macOS or Linux. No dependencies.

## Commands

| Command | Description |
|---|---|
| `sidechain` | Savings by type, and the three changes with the largest effect |
| `sidechain --shell 60 --replies 65` | The same, using the figures of a specific tool |
| `sidechain audit` | [Full report](https://github.com/dfam13/sidechain/blob/main/docs/audit.md): cost per completed task, context costs, plan limits, unused MCP servers |
| `sidechain card -o card.png` | The result as an image, without names, paths or prompts |
| `sidechain guard install` | [Optional hooks](https://github.com/dfam13/sidechain/blob/main/docs/guard.md) that trim long test and build output, and warn before an expired conversation is reloaded |

`check`, `audit` and `card` accept `--since 30d`, `--project NAME` and `--session ID`. `check` and `audit` also accept `--json` and `--redact`.

<p align="center">
  <img src="https://raw.githubusercontent.com/dfam13/sidechain/main/assets/card.png" alt="The share card: what token savers really take off a Claude Code bill" width="640">
</p>

## Related tools

| Type | Reports | Examples |
|---|---|---|
| Usage trackers | What you spent | [ccusage](https://github.com/ccusage/ccusage), [codeburn](https://github.com/getagentseal/codeburn) |
| Token savers | How much smaller the input or output became | [rtk](https://github.com/rtk-ai/rtk), [caveman](https://github.com/JuliusBrussee/caveman) |
| Sidechain | What a given saving is worth on your usage | |

Sidechain is useful before installing a token saver, to see whether it is worth it, and afterwards, to check the effect.

## Accuracy

- Each request is priced on its own, with separate rates for cache reads and for 5-minute and 1-hour cache writes.
- Claude Code recorded $932.06 for 19 sessions in the sample. The requests in their logs, priced by Sidechain, come to $872.21 (93.6%). The gap is mostly background calls, which Claude Code counts but doesn't log. Sidechain takes those from Claude Code's record.
- The cost of a single reply or tool output is an estimate, based on the length of its text.
- Savings are upper limits. They assume the agent would have done the same work with less context.
- Amounts are API list prices. Pro and Max subscribers don't pay them, but they are a good proxy for how quickly a plan's limits are used.

[How it works](https://github.com/dfam13/sidechain/blob/main/docs/how-it-works.md) describes the method and its limitations.

## Privacy

Sidechain makes no network calls and collects no telemetry. The reports only read your logs. If you install the guard, it keeps a copy of the output it trims in `~/.sidechain` for 14 days.

## FAQ

**Which agents are supported?** Claude Code. Codex support is [planned](https://github.com/dfam13/sidechain/issues/19), and sample logs are welcome.

**Can the guard affect quality?** It trims output before it enters the conversation and saves the full version to a file the agent can read. Anything that moves work to a smaller model is off by default.

**Where does the name come from?** In audio, sidechain compression uses one signal to control the level of another. Here, your usage data decides what to reduce.

## Contributing

Reports of incorrect figures are especially helpful. See [CONTRIBUTING.md](https://github.com/dfam13/sidechain/blob/main/CONTRIBUTING.md) to get started.

[Apache-2.0](https://github.com/dfam13/sidechain/blob/main/LICENSE)
