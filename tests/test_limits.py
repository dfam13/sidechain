import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from fixtures import Log, load

from sidechain.cli import main
from sidechain.limits import plan_limits

HIT = "[Usage limit reached; a short grace allowance remains, then this turn is cut off."
RESET = "I hit my usage limit while you were working, but it has reset now. Please continue."


class LimitsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def sessions(self, log):
        log.write(self.root / "p" / f"{log.session}.jsonl")
        sessions, _ = load(self.root)
        return list(sessions.values())

    def test_grace_notice_is_a_hit_and_not_a_prompt(self):
        log = Log().at("2026-12-01T09:00:00").prompt("go").reply("m1", out=1000)
        log.at("2026-12-01T11:00:00").note(HIT, meta=True).reply("m2", out=1000)
        log.at("2026-12-01T15:00:00").note(RESET).reply("m3", out=1000)
        t = self.sessions(log)[0].main
        self.assertEqual(t.limit_hits, ["2026-12-01T11:00:01Z"])
        self.assertEqual(t.limit_resets, ["2026-12-01T15:00:01Z"])
        self.assertEqual([p for _, p in t.prompts], ["go"])

    def test_reset_without_notice_uses_last_request(self):
        log = Log().at("2026-12-01T09:00:00").prompt("go").reply("m1", out=1000)
        log.at("2026-12-01T14:30:00").note(RESET).reply("m2", out=1000)
        self.assertEqual(self.sessions(log)[0].main.limit_hits, ["2026-12-01T09:00:02Z"])

    def test_window_usage_before_hit(self):
        log = Log().at("2026-12-01T08:00:00").prompt("a").reply("m0", out=50_000)
        log.at("2026-12-01T13:30:00").prompt("b").reply("m1", out=100_000)
        log.at("2026-12-01T15:00:00").reply("m2", out=100_000)
        log.at("2026-12-01T16:00:00").note(HIT, meta=True).reply("m3", out=100_000)
        lim = plan_limits(self.sessions(log), saved_share=0.2)
        self.assertEqual((lim["windows"], lim["hit"]), (2, 1))
        self.assertAlmostEqual(lim["used_median"], 200_000 * 20 / 1e6)
        self.assertAlmostEqual(lim["hours_median"], 2.5, places=2)
        self.assertAlmostEqual(lim["other_median"], 50_000 * 20 / 1e6)
        self.assertAlmostEqual(lim["more_work"], 0.25)

    def test_reset_starts_a_new_window(self):
        log = Log().at("2026-12-01T08:00:00").prompt("a").reply("m0", out=100_000)
        log.at("2026-12-01T09:00:00").note(HIT, meta=True).reply("m1", out=1000)
        log.at("2026-12-01T11:00:00").note(RESET).reply("m2", out=100_000)
        log.at("2026-12-01T12:00:00").note(HIT, meta=True).reply("m3", out=1000)
        lim = plan_limits(self.sessions(log))
        self.assertEqual((lim["windows"], lim["hit"]), (2, 2))
        self.assertAlmostEqual(lim["hits"][1]["used"], 100_000 * 20 / 1e6)

    def test_early_hit_is_set_apart(self):
        log = Log()
        for day, out in (("01", 100_000), ("02", 100_000), ("03", 110_000), ("04", 5_000)):
            log.at(f"2026-12-{day}T08:00:00").prompt("x").reply(f"m{day}", out=out)
            log.at(f"2026-12-{day}T09:00:00").note(HIT, meta=True)
        lim = plan_limits(self.sessions(log))
        self.assertEqual((lim["hit"], lim["typical"], lim["early"]), (4, 3, 1))

    def test_audit_shows_plan_limits(self):
        log = Log().at("2026-12-01T08:00:00").prompt("a").reply("m0", out=100_000)
        log.at("2026-12-01T09:00:00").note(HIT, meta=True).reply("m1", out=1000)
        log.write(self.root / "p" / "s1.jsonl")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["audit", "--root", str(self.root), "--no-color"]), 0)
        self.assertIn("PLAN LIMITS", out.getvalue())
        self.assertIn("limit reached in 1 of 1 windows", out.getvalue())

    def test_no_hits(self):
        log = Log().prompt("go").reply("m1", out=1000)
        self.assertIsNone(plan_limits(self.sessions(log)))


if __name__ == "__main__":
    unittest.main()
