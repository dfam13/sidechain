import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from fixtures import Log, load

from sidechain import guard
from sidechain.policies import guard_savings, model_switches, replay

T0 = "2026-12-01T09:00:00"


def epoch(iso):
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp()


def big_session(session="s1"):
    log = Log(session=session).at(T0).prompt("start").reply("m1", w1h=10_000, out=100)
    log.prompt("more").reply("m2", read=10_000, w1h=150_000, out=500)
    return log


class ReturnHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"SIDECHAIN_HOME": str(self.dir / "home")})
        self.env.start()
        self.path = big_session().write(self.dir / "s1.jsonl")
        self.event = {"session_id": "s1", "transcript_path": str(self.path), "prompt": "next task", "cwd": "/x"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_blocks_once_after_the_cache_expired(self):
        later = epoch(T0) + 2 * 3600
        out = guard.user_prompt_submit(self.event, now=later)
        self.assertEqual(out["decision"], "block")
        self.assertIn("160k tokens", out["reason"])
        self.assertIn("$1.28", out["reason"])
        self.assertIn("/clear", out["reason"])
        self.assertIsNone(guard.user_prompt_submit(self.event, now=later + 60))
        actions = [e["action"] for e in guard.read_events()]
        self.assertEqual(actions, ["return", "return_pass"])

    def test_leaves_warm_small_and_automatic_prompts_alone(self):
        self.assertIsNone(guard.user_prompt_submit(self.event, now=epoch(T0) + 600))
        for prompt in ("/compact", "<task-notification>done</task-notification>",
                       "I hit my usage limit while you were working, but it has reset now.",
                       "Scheduled start (the user asked at 20:48 to begin)", "Check-in the user asked for",
                       "Reminder the user asked for: apply", "Another Claude session sent a message: hi",
                       "(Re-invocation of /apply-jobs)", "This session is being continued from a previous one"):
            self.assertIsNone(guard.user_prompt_submit({**self.event, "prompt": prompt}, now=epoch(T0) + 7200))
        small = Log(session="s2").at(T0).prompt("a").reply("m1", w1h=10_000, out=100)
        small.prompt("b").reply("m2", read=10_000, w1h=5_000, out=100)
        path = small.write(self.dir / "s2.jsonl")
        self.assertIsNone(guard.user_prompt_submit({**self.event, "transcript_path": str(path)},
                                                   now=epoch(T0) + 7200))

    def test_compaction_after_the_last_reply(self):
        log = big_session()
        log.compact()
        path = log.write(self.dir / "c.jsonl")
        self.assertIsNone(guard.user_prompt_submit({**self.event, "transcript_path": str(path)},
                                                   now=epoch(T0) + 7200))

    def test_typed_prompts_that_look_like_markup_still_count(self):
        for prompt in ("<pasted_content id=1>log</pasted_content> why does this fail", "/home/me/app.py fails",
                       "(quick one) rename it"):
            out = guard.user_prompt_submit({**self.event, "prompt": prompt, "session_id": prompt[:5]},
                                           now=epoch(T0) + 7200)
            self.assertEqual(out["decision"], "block", prompt)

    def test_shared_prefix_is_priced_as_a_read(self):
        log = Log(session="s3").at(T0).prompt("a").reply("m1", read=40_000, w1h=10_000, out=100)
        log.prompt("b").reply("m2", read=50_000, w1h=150_000, out=500)
        path = log.write(self.dir / "s3.jsonl")
        found = guard.return_check({**self.event, "transcript_path": str(path)}, now=epoch(T0) + 7200)
        self.assertAlmostEqual(found["start_fresh"], 10_000 * 8 / 1e6 + 40_000 * 0.2 / 1e6)
        self.assertAlmostEqual(found["rewrite"], 160_500 * 8 / 1e6 + 40_000 * 0.2 / 1e6)

    def test_odd_lines_do_not_break_it(self):
        path = big_session().write(self.dir / "odd.jsonl")
        text = path.read_text(encoding="utf-8")
        path.write_text('["usage"]\n"usage"\n' + text.replace('"assistant"', '"assistant", "note": "a\u2028b"'), encoding="utf-8")
        out = guard.user_prompt_submit({**self.event, "transcript_path": str(path)}, now=epoch(T0) + 7200)
        self.assertEqual(out["decision"], "block")

    def test_headless_runs_are_left_alone(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            self.assertIsNone(guard.user_prompt_submit(self.event, now=epoch(T0) + 7200))

    def test_repo_switch_turns_it_off(self):
        guard.set_saver("return", False, "/x")
        out = io.StringIO()
        with mock.patch("time.time", return_value=epoch(T0) + 7200):
            guard.run_hook("user-prompt-submit", stdin=io.StringIO(json.dumps(self.event)), stdout=out)
        self.assertEqual(out.getvalue(), "")


class ReturnReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def sessions(self, log):
        log.write(self.root / "p" / f"{log.session}.jsonl")
        sessions, book = load(self.root)
        return list(sessions.values()), book

    def test_start_fresh_after_break(self):
        log = big_session()
        log.at("2026-12-01T12:00:00").prompt("new thing").reply("m3", read=0, w1h=161_000, out=100)
        log.reply("m4", read=161_100, w1h=200, out=100)
        sessions, book = self.sessions(log)
        policies, _ = replay(sessions, book)
        fresh = next(p for p in policies if p.key == "fresh")
        carried = 160_500 - 10_000
        self.assertAlmostEqual(fresh.saved, carried * (8 + 0.2) / 1e6, places=4)

    def test_short_switch_loses_money(self):
        log = big_session()
        log.reply("m3", model="claude-sonnet-5-5", read=0, w1h=161_000, out=100)
        log.reply("m4", model="claude-sonnet-5-5", read=161_100, w1h=100, out=100)
        log.reply("m5", read=0, w1h=161_300, out=100)
        sessions, book = self.sessions(log)
        sw = model_switches(sessions, book)
        self.assertEqual((sw["count"], sw["losing"]), (1, 1))
        self.assertGreater(sw["lost"], 1.0)
        policies, _ = replay(sessions, book)
        self.assertAlmostEqual(next(p for p in policies if p.key == "switch").saved, sw["lost"])

    def test_measured_outcome_of_warnings(self):
        log = big_session()
        sessions, book = self.sessions(log)
        events = [{"action": "return", "session_id": "s1", "ts": "2026-12-01T11:00:00Z", "context": 160_500,
                   "rewrite": 1.28, "start_fresh": 0.08}]
        r = guard_savings(sessions, events, book)["returns"]
        self.assertEqual((r["count"], r["fresh"], r["continued"]), (1, 1, 0))
        self.assertAlmostEqual(r["saved"], 1.2)


if __name__ == "__main__":
    unittest.main()
