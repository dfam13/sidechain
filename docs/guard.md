# Guard

`sidechain guard install` adds hooks to Claude Code's `~/.claude/settings.json`:

- **Output filter**, on by default. When a test, build, install or lint command (pytest, npm test, cargo build, pip install, eslint and so on) succeeds and prints more than 2,000 characters, the agent gets the head, the tail and the error and warning lines with a little context around them. See [what the filter keeps](#what-the-filter-keeps). The full output is saved under `~/.sidechain/out/`, and the trimmed version ends with its path, so the agent can still read the rest. Everything else passes through untouched, including your own scripts and anything that prints files (`cat`, `git diff`).
- **Subagent routing**, opt-in with `--route sonnet`. This is a quality trade: a smaller model does the subagent's work. It pays off for mechanical work like searching and summarising, but Claude Code already runs its own search and fetch agents on Haiku. In the sample used for testing, every subagent it would have moved was doing a review, an audit or a build, and in a side-by-side code review Opus found the most serious bug, which Sonnet missed. It is therefore off by default, and the audit reports it separately. Subagents that don't choose a model run on Sonnet instead of inheriting the main conversation's model. By default this sets Claude Code's `CLAUDE_CODE_SUBAGENT_MODEL` in the same settings file, which works in every permission mode, auto mode included. Subagents whose definition or call names a model keep it. If you already set that variable yourself, the install stops instead of overwriting it. Skip routing if your main conversation runs on Haiku: it would move subagents up to Sonnet.

  `--route-via hook` is narrower: it changes only general-purpose subagents started from Opus or Fable, by editing the Agent call. It stays off in auto mode, where Claude Code can reject a call a hook changed after review.

- **Earlier compaction**, opt-in with `--compact 300k`. Claude Code already compacts near 400k tokens by default. Going lower only pays in very long sessions: on the sample, 300k saved 2 to 4% more than the default, all of it from one session with 6,800 requests. Shorter sessions came out 1 to 4% more expensive, and each summary drops detail. It sets `autoCompactWindow` in the same settings file, so use `--scope local` in the repo that needs it. If you already set a window yourself, the install stops instead of overwriting it.

- **After-break guard**, on by default. When you come back after the prompt cache expired (an hour for the main conversation) and the old context is large, the first prompt is stopped once with what it would cost: how many tokens get rewritten, the price, and the price of starting fresh with `/clear`. Send it again to go ahead, or `/compact` first to keep a summary. It never fires on slash commands or on turns Claude Code starts by itself, and only when starting fresh would save at least $0.30.

- **Screenshot tip**, on by default. The first time the agent takes a full-size browser screenshot, it's told once that `scale: 0.5` costs about a quarter of the tokens. It only adds that line; it never changes or approves a browser action. Expect little if your agent already scales down: in the sample most screenshots were already scaled, and the rest came to 0.4% of spend.

```sh
sidechain guard install                  # output filter and after-break guard
sidechain guard install --route sonnet   # plus subagent routing
sidechain guard install --compact 300k --scope local   # compact earlier in this repo
sidechain guard install --session        # only the Claude Code session you run it from
sidechain guard status
sidechain guard disable filter           # in this repo only; also route, return or shots
sidechain guard uninstall
```

`--scope project` writes `.claude/settings.json` in the current repo instead, and `--scope local` writes `.claude/settings.local.json`. `--dry-run` prints the result without writing it. Your own settings and hooks are kept, and the first install leaves a backup next to the file. Restart Claude Code sessions after installing.

`--session` limits the guard to one conversation. Run it from inside that session (or pass an id): the hooks go to `.claude/settings.local.json` in the current folder and do nothing in any other session. Remove it with `sidechain guard uninstall --scope local`.

`disable` and `enable` take `--project PATH` to name another repo. They cover the filter, and routing when it runs with `--route-via hook`; env routing applies everywhere.

## What the filter keeps

- The first 12 and the last 30 lines.
- Every line that looks like an error or a warning, with two lines before and after: words like `error`, `failed`, `warning`, `panicked` or `not found`, names ending in `Error`, `Exception` or `Warning`, marks like `✕` and `✗`, crashes such as `Segmentation fault`, and compiler or linter messages that start with `file:line:column:`.
- Whole Python tracebacks, up to 50 lines. A longer one keeps its first 15 and last 35 lines, so the exception itself stays.

A line that only reports a passed test is not an error, even if the test is called `test_ValueError`. Where lines were cut, a marker says how many. Repeated lines are shown once with a count, and progress bars are cut to their last state. The filter goes by patterns, so an error in an unusual form can still be cut; the full output is saved either way. If trimming would save less than 20%, the output passes through unchanged.

Commands that exit with an error are never trimmed. Claude Code sends those to another hook event, `PostToolUseFailure`, and a hook can't replace the output there. A failing test run is only trimmed when the command as a whole still succeeds, as in `pytest | tee log.txt`.

## Log and results

Each trimmed output, routed subagent and stopped prompt is logged to `~/.sidechain/guard.jsonl`, and each session the guard sees is marked under `~/.sidechain/sessions/`. `sidechain audit` matches that log to your sessions and reports what the guard actually saved: trimmed output priced over its real lifetime in context, each routed subagent priced at the model it would have inherited against the one it actually ran on, and each stopped prompt counted as saved when the session didn't go on with the old context.

Once five sessions with code changes have run on each side, `sidechain audit` adds **GUARD ON VS OFF**: cost per verified task and verified rate for sessions with the guard against those without, with a 90% range from resampling sessions, a verdict (keep, roll back or not clear yet) and the same split per repo. If a repo shows roll back, `sidechain guard disable filter` there. Sessions before and after the install also differ in what you worked on, so treat it as a trend.

## How the hook runs

The hook runs with the Python that ran the install, so it needs a permanent install: `pip install sidechain`. `uvx` and the plugin only run the reports. It adds about 0.1 s per shell command. If it fails, the output passes through unchanged and the error goes to `~/.sidechain/errors.log`.

Claude Code starts hooks in the folder you have open, and `python -m` looks for modules there first, so a repo with its own `sidechain` folder or `json.py` could run its code through the hook. The guard therefore starts Python in isolated mode (`-I -S -c`), which ignores the current folder and the `PYTHON*` variables, and then adds the folder sidechain was installed in. That also covers `pip install --user` and editable installs.

Installs made before 0.4.3 still use `python -m`. Run `sidechain guard install` again, with the same options and scope as the first time, to replace the old command. `sidechain guard status` marks old ones.
