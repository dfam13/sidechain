# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Set up

```sh
git clone https://github.com/dfam13/sidechain
cd sidechain
pip install -e .
python -m unittest discover -s tests
```

There are no dependencies, and it should stay that way.

## Where things are

| File | What it does |
|---|---|
| `claude_code.py` | reads Claude Code's logs |
| `pricing.py` | model prices |
| `ledger.py` | prices each request, each piece of context and each task |
| `whatif.py` | what a saver would take off, and the advice |
| `policies.py` | the replay behind the full report |
| `report.py`, `card.py` | the text and the image |
| `guard.py`, `filters.py`, `install.py` | the optional hooks |

## Good things to work on

- **A number that looks wrong.** Open an issue with `sidechain audit --redact` output. It hashes names, paths and commands; check it before you post it.
- **A new model or price.** Edit `pricing.py` and link the price page.
- **Logs from another agent.** Start with an issue and a small, cleaned-up sample.

## Pull requests

- Name branches `feat/...`, `fix/...` or `docs/...`, and start the title the same way: `fix: count retries once`.
- Add a test when you change a number.
- Any saving you claim needs a measurement on real logs, and say how you got it.
