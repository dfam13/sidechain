import tempfile
import unittest
from pathlib import Path

from fixtures import Log, load
from sidechain.filters import filter_output, is_file_dump
from sidechain.policies import replay


class FilterTest(unittest.TestCase):
    def test_keeps_errors_and_edges(self):
        lines = [f"step {i} ok" for i in range(300)]
        lines[150] = "ERROR: database refused connection"
        out = filter_output("\n".join(lines))
        self.assertIn("ERROR: database refused connection", out)
        self.assertIn("step 0 ok", out)
        self.assertIn("step 299 ok", out)
        self.assertIn("lines omitted", out)
        self.assertLess(len(out), len("\n".join(lines)) / 3)

    def test_collapses_repeats_and_ansi(self):
        out = filter_output("\x1b[32mdownloading\x1b[0m\n" * 50 + "done")
        self.assertEqual(out, "downloading\n[previous line repeated 49x]\ndone")

    def test_short_output_untouched(self):
        self.assertEqual(filter_output("a\nb\nc"), "a\nb\nc")

    def test_file_dumps_are_not_filtered(self):
        self.assertTrue(is_file_dump("cat src/app.py"))
        self.assertTrue(is_file_dump("cd repo && git diff HEAD~1"))
        self.assertFalse(is_file_dump("pytest -q"))


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_replay(self, log: Log, *extra):
        log.write(self.root / "proj" / "s1.jsonl")
        for agent_log, path in extra:
            agent_log.write(self.root / path)
        sessions, book = load(self.root)
        results, combined = replay(sessions.values(), book)
        return {r.key: r for r in results}, combined

    def test_repeated_identical_call(self):
        out = "line\n" * 200
        log = Log().prompt("go")
        log.reply("m1", tools=[("t1", "Bash", {"command": "git status"})], w5=1000, out=10)
        log.result("t1", out)
        log.reply("m2", tools=[("t2", "Bash", {"command": "git status"})], read=1000, w5=300, out=10)
        log.result("t2", out)
        log.reply("m3", read=1300, w5=300, out=10)
        results, _ = self.run_replay(log)
        self.assertEqual(results["repeat"].count, 1)
        self.assertGreater(results["repeat"].saved, 0)

    def test_noisy_output(self):
        for failed in (False, True):
            log = Log().prompt("run tests")
            log.reply("m1", tools=[("t1", "Bash", {"command": "pytest"})], w5=1000, out=10)
            log.result("t1", "\n".join(f"collecting module {i}" for i in range(400)), is_error=failed)
            log.reply("m2", read=1000, w5=2800, out=10)
            log.reply("m3", read=3800, w5=10, out=10)
            results, combined = self.run_replay(log)
            self.assertEqual(results["noisy"].count, 0 if failed else 1)
            self.assertEqual(results["noisy"].saved > 0, not failed)
            self.assertGreaterEqual(combined.saved, results["noisy"].saved)

    def test_overlapping_savings_count_once(self):
        noise = "\n".join(f"collecting module {i}" for i in range(20_000))
        log = Log().at("2026-12-01T10:00:00").prompt("run tests")
        log.reply("m1", tools=[("t1", "Bash", {"command": "pytest"})], w5=1000, out=10).result("t1", noise)
        log.reply("m2", read=1000, w5=200_000, out=10)
        log.at("2026-12-01T15:00:00").prompt("something else").reply("m3", w5=201_100, out=10)
        log.reply("m4", read=201_100, w5=50, out=10)
        log.write(self.root / "proj" / "s1.jsonl")
        sessions, book = load(self.root)
        results, combined = replay(sessions.values(), book)
        parts = {r.key: r.saved for r in results}
        bill = sessions["s1"].total_cost
        self.assertGreater(parts["noisy"] + parts["fresh"], bill)
        self.assertLess(combined.saved, bill)
        self.assertGreaterEqual(combined.saved, max(parts["noisy"], parts["fresh"]))
        self.assertGreaterEqual(combined.with_trades, combined.saved)

    def test_route_subagents(self):
        log = Log().prompt("look")
        log.reply("m1", tools=[("t1", "Agent", {"prompt": "find"})], w5=1000, out=10)
        log.result("t1", "found", agent_id="a1")
        sub = Log(agent="a1").reply("x1", w5=10_000, out=1000)
        results, combined = self.run_replay(log, (sub, "proj/s1/subagents/agent-a1.jsonl"))
        opus = 10_000 * 5 / 1e6 + 1000 * 20 / 1e6
        sonnet = 10_000 * 2.5 / 1e6 + 1000 * 10 / 1e6
        self.assertAlmostEqual(results["route"].saved, opus - sonnet)
        self.assertTrue(results["route"].trade)
        self.assertLess(combined.saved, results["route"].saved)


if __name__ == "__main__":
    unittest.main()
