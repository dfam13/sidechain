<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="sidechain" width="420">
  </picture>
</p>

<p align="center">
  <b>That token saver promises 90%. See what it would take off <i>your</i> Claude Code bill.</b>
</p>

<p align="center">
  <a href="https://github.com/dfam13/sidechain/actions/workflows/test.yml"><img src="https://github.com/dfam13/sidechain/actions/workflows/test.yml/badge.svg" alt="tests"></a>
  <a href="https://github.com/dfam13/sidechain/releases"><img src="https://img.shields.io/github/v/release/dfam13/sidechain?color=4C7DFF" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-4C7DFF" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-0-4C7DFF" alt="no dependencies">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-4C7DFF" alt="Apache-2.0"></a>
</p>

```sh
uvx --from git+https://github.com/dfam13/sidechain sidechain
```

<p align="center">
  <img src="assets/terminal.png" alt="sidechain output for $891 of Claude Code. Cutting replies by 50% takes 1.4% off the bill, cutting command output by 90% takes 9.0%, cutting all tool output by 85% takes 21.6%. 51% of the bill was re-reading old context." width="820">
</p>

Sidechain reads the logs Claude Code already keeps on your machine, prices every request, and works out what each kind of saving would have been worth. It takes a few seconds, calls no model and sends nothing anywhere.

## Why 90% isn't 90%

A tool that makes command output 90% smaller does exactly that. But command output is only one slice of what you pay for. On my own logs it was 10% of the bill, so a perfect 90% cut is worth 9%.

Most of the money goes somewhere people don't look: every turn sends the whole conversation again, and re-reading it was 51% of my bill. That's why habits like running `/clear` before a new task can beat a compressor.

| If a tool cuts | by | my bill drops, at best |
|---|---|---|
| replies | 50% | 1.4% |
| command output | 90%, [rtk](https://github.com/rtk-ai/rtk)'s "up to" figure | 9.0% |
| all tool output | 85%, about what [caveman](https://github.com/JuliusBrussee/caveman) measured on its own benchmark | 21.6% |

That's one developer, and one very long session is 91% of it. Without that session the same three rows are 1.0%, 6.3% and 11.9%. Your split will be different, which is the point. Both are good projects, and rtk's README makes the same point about its own number. Sidechain didn't run either of them; it applied the cut to my logs.

## Install

**Try it once**, with [uv](https://docs.astral.sh/uv/):

```sh
uvx --from git+https://github.com/dfam13/sidechain sidechain
```

**Keep it:**

```sh
pip install git+https://github.com/dfam13/sidechain
sidechain
```

**Inside Claude Code**, as a plugin:

```
/plugin marketplace add dfam13/sidechain
/plugin install sidechain@sidechain
```

Then type `/sidechain:check`. It adds next to nothing to your context until you call it.

Needs Python 3.10 or newer. Works on Windows, macOS and Linux.

## What you can do with it

| | |
|---|---|
| `sidechain` | what each kind of saver would take off your bill, and the three changes worth making first |
| `sidechain --shell 60 --replies 65` | the same, with the numbers from the tool you're looking at |
| `sidechain audit` | [the full report](docs/audit.md): cost per finished task, what your context costs, plan limits, unused MCP servers |
| `sidechain card -o card.png` | your result as an image to share, with no names, paths or prompts on it |
| `sidechain guard install` | [optional hooks](docs/guard.md) that trim long test and build output, and warn you before you pay to reload an old conversation |

`check`, `audit` and `card` take `--since 30d`, `--project NAME` and `--session ID`. The first two also take `--json` and `--redact`.

<p align="center">
  <img src="assets/card.png" alt="The share card: what a token saver would really take off my Claude Code bill" width="640">
</p>

## How it compares

| | Tells you | Examples |
|---|---|---|
| Usage trackers | how much you spent, and where | [ccusage](https://github.com/ccusage/ccusage), [codeburn](https://github.com/getagentseal/codeburn) |
| Token savers | how much smaller they made something | [rtk](https://github.com/rtk-ai/rtk), [caveman](https://github.com/JuliusBrussee/caveman) |
| **Sidechain** | what a saving is worth on your bill, before you install anything | |

They work well together: pick a saver with Sidechain, install it, then check again.

## Can I trust the numbers?

- Prices are per request, with cache reads and both kinds of cache write priced apart.
- Claude Code keeps its own cost record. On my logs Sidechain lands within 0.5% of it.
- Savings are best cases and labelled that way. They assume the agent would have done the same work with less in context.
- Dollars are API list prices. On a Pro or Max plan you don't pay them, but they show how fast you use up your limit.

The method, with its weak spots, is in [how it works](docs/how-it-works.md).

## Privacy

Everything runs on your machine. There are no network calls and no telemetry. The reports only read your logs. The guard, if you install it, keeps a copy of each output it trims in `~/.sidechain` for 14 days.

## Questions

**Does it work with Codex, Cursor or Gemini?** Not yet, only Claude Code. Codex is the [likely next one](https://github.com/dfam13/sidechain/issues), and sample logs help a lot.

**Will the guard make Claude worse?** It never removes anything already in the conversation, and the full output is always one file read away. The savers that swap in a smaller model are off unless you ask for them.

**Why the name?** In music, sidechaining lets one signal turn another one down. Here it's your own bill deciding what gets turned down.

## Contributing

Bug reports with a wrong number in them are the most useful thing you can send. See [CONTRIBUTING.md](CONTRIBUTING.md).

[Apache-2.0](LICENSE)
