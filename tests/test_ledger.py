import tempfile
import unittest
from pathlib import Path

from fixtures import Log, load
from sidechain.ledger import chars_per_token


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, log: Log, name="s1"):
        log.write(self.root / "proj" / f"{name}.jsonl")
        sessions, _ = load(self.root)
        return sessions[name]

    def test_request_cost(self):
        s = self.session(Log().prompt("hi").reply("m1", w5=1000, out=100))
        self.assertAlmostEqual(s.cost, 1000 * 5 / 1e6 + 100 * 20 / 1e6)

    def test_one_hour_writes(self):
        s = self.session(Log().prompt("hi").reply("m1", w1h=1000))
        self.assertAlmostEqual(s.cost, 1000 * 8 / 1e6)

    def test_split_assistant_records_count_once(self):
        log = Log().prompt("hi")
        log.reply("m1", text="a", w5=1000, out=10)
        log.reply("m1", tools=[("t1", "Bash", {"command": "ls"})], w5=1000, out=10)
        s = self.session(log)
        self.assertEqual(len(s.main.requests), 1)
        self.assertEqual(len(s.main.requests[0].tool_calls), 1)

    def test_lifetime_costs_add_up(self):
        log = Log().prompt("x" * 230)
        log.reply("m1", tools=[("t1", "Bash", {"command": "make"})], w5=2000, out=100)
        log.result("t1", "y" * 230)
        log.reply("m2", read=2000, w5=200, out=50)
        log.prompt("z" * 72).reply("m3", read=2200, w5=70, out=20)
        main = self.session(log).main
        attributed = sum(i.lifetime_cost for i in main.items)
        self.assertAlmostEqual(attributed + main.base_cost, main.cost_input, places=12)
        self.assertAlmostEqual(main.residual_cost, 0.0, places=12)
        tool = next(i for i in main.items if i.kind == "tool_result")
        self.assertAlmostEqual(tool.tokens, 100)
        self.assertEqual(tool.carried, 1)
        self.assertAlmostEqual(tool.lifetime_cost, 100 * 5 / 1e6 + 100 * 0.2 / 1e6)

    def test_compaction_ends_lifetimes(self):
        log = Log().prompt("start")
        log.reply("m1", tools=[("t1", "Read", {"file_path": "a.py"})], w5=1000, out=10)
        log.result("t1", "code " * 100)
        log.reply("m2", read=1000, w5=150, out=10)
        log.compact()
        log.prompt("again").reply("m3", w5=800, out=10).reply("m4", read=800, w5=20, out=10)
        main = self.session(log).main
        self.assertEqual(main.segment_starts, [0, 2])
        tool = next(i for i in main.items if i.kind == "tool_result")
        self.assertEqual(tool.died, 2)
        self.assertEqual(tool.carried, 0)

    def test_verified_task(self):
        log = Log().prompt("fix the parser")
        log.reply("m1", tools=[("t1", "Edit", {"file_path": "p.py"})], w5=1000, out=50)
        log.result("t1", "ok")
        log.reply("m2", tools=[("t2", "Bash", {"command": "python -m pytest -q"})], read=1000, w5=50, out=20)
        log.result("t2", "3 passed")
        log.reply("m3", text="done", read=1050, w5=30, out=10)
        log.prompt("thanks").reply("m4", text="np", read=1080, w5=10, out=5)
        tasks = self.session(log).tasks
        self.assertEqual(len(tasks), 2)
        self.assertTrue(tasks[0].verified)
        self.assertFalse(tasks[1].is_code)

    def test_rejected_and_failed_tests(self):
        log = Log().prompt("fix it")
        log.reply("m1", tools=[("t1", "Edit", {"file_path": "p.py"})], w5=1000, out=50)
        log.result("t1", "ok")
        log.reply("m2", tools=[("t2", "Bash", {"command": "npm test"})], read=1000, w5=50, out=20)
        log.result("t2", "1 failing", is_error=True)
        log.prompt("no, that's wrong").reply("m3", read=1050, w5=20, out=5)
        task = self.session(log).tasks[0]
        self.assertFalse(task.last_test_passed)
        self.assertTrue(task.rejected)
        self.assertFalse(task.verified)

    def test_subagent_cost_goes_to_its_task(self):
        log = Log().prompt("research this")
        log.reply("m1", tools=[("t1", "Agent", {"prompt": "look around"})], w5=1000, out=20)
        log.result("t1", "found it", agent_id="a1")
        log.reply("m2", read=1000, w5=20, out=5)
        log.write(self.root / "proj" / "s1.jsonl")
        Log(agent="a1").reply("x1", model="claude-sonnet-5-5", w5=4000, out=200).write(
            self.root / "proj" / "s1" / "subagents" / "agent-a1.jsonl")
        sessions, _ = load(self.root)
        s = sessions["s1"]
        self.assertEqual(len(s.threads), 2)
        sub = s.subagent_costs()["a1"]
        self.assertAlmostEqual(sub, 4000 * 2.5 / 1e6 + 200 * 10 / 1e6)
        self.assertAlmostEqual(s.tasks[0].cost, s.cost)

    def test_background_calls_from_cost_record(self):
        log = Log().prompt("hi").reply("m1", w5=1000, out=100)
        log.cost_state(0.1, {"claude-opus-5-5": {
            "inputTokens": 0, "outputTokens": 600, "cacheReadInputTokens": 0,
            "cacheCreationInputTokens": 1000, "cacheCreationEphemeral5mInputTokens": 1000,
            "cacheCreationEphemeral1hInputTokens": 0, "webSearchRequests": 3}})
        s = self.session(log)
        self.assertAlmostEqual(s.background_cost, 500 * 20 / 1e6 + 3 * 0.01)
        self.assertAlmostEqual(s.tasks[0].cost, s.total_cost)

    def long_session(self):
        log = Log().at("2026-12-01T10:00:00").prompt("read it")
        log.reply("m1", tools=[("t1", "Bash", {"command": "cat big"})], w5=10_000, out=100)
        log.result("t1", "y" * 2300)
        log.reply("m2", text="done", read=10_000, w5=1100, out=50)
        log.at("2026-12-20T10:00:00").prompt("go on").reply("m3", text="ok", read=11_100, w5=60, out=10)
        return log

    def test_since_counts_only_later_requests(self):
        log = self.long_session()
        log.cost_state(1, {"claude-opus-5-5": {"outputTokens": 10_160, "cacheReadInputTokens": 21_100,
                                               "cacheCreationInputTokens": 11_160,
                                               "cacheCreationEphemeral5mInputTokens": 11_160}})
        log.write(self.root / "proj" / "s1.jsonl")
        everything = load(self.root)[0]["s1"]
        recent = load(self.root, "2026-12-15")[0]["s1"]
        before = load(self.root, "2026-11-01")[0]["s1"]
        self.assertAlmostEqual(before.total_cost, everything.total_cost)
        self.assertAlmostEqual(recent.cost, (11_100 * 0.2 + 60 * 5 + 10 * 20) / 1e6)
        self.assertAlmostEqual(recent.background_cost / everything.background_cost, recent.cost / everything.cost)
        self.assertEqual(len(recent.tasks), 1)
        self.assertAlmostEqual(recent.tasks[0].cost, recent.total_cost)
        self.assertFalse(recent.complete)
        tool = next(i for i in recent.main.items if i.kind == "tool_result")
        self.assertAlmostEqual(tool.lifetime_cost, tool.tokens * 0.2 / 1e6)
        self.assertAlmostEqual(sum(i.lifetime_cost for i in recent.main.items) + recent.main.base_cost
                               + recent.main.residual_cost, recent.main.cost_input)
        self.assertEqual(load(self.root, "2026-12-25")[0], {})

    def test_forked_session_counts_shared_requests_once(self):
        log = self.long_session()
        original = self.session(log).cost
        fork = log.fork("a-fork").prompt("another way").reply("m4", text="sure", read=11_160, w5=40, out=20)
        fork.write(self.root / "proj" / "a-fork.jsonl")
        sessions, _ = load(self.root)
        own = (11_160 * 0.2 + 40 * 5 + 20 * 20) / 1e6
        self.assertAlmostEqual(sessions["s1"].cost, original)
        self.assertAlmostEqual(sessions["a-fork"].cost, own)
        self.assertEqual(len(sessions["a-fork"].tasks), 1)
        (self.root / "proj" / "s1.jsonl").unlink()
        self.assertAlmostEqual(load(self.root)[0]["a-fork"].cost, original + own)

    def test_work_before_the_cutoff_verifies_nothing(self):
        log = Log().at("2026-12-01T10:00:00").prompt("fix it")
        log.reply("m1", tools=[("t1", "Edit", {"file_path": "p.py"})], w5=1000, out=50).result("t1", "ok")
        log.reply("m2", tools=[("t2", "Bash", {"command": "pytest"})], read=1000, w5=50, out=20).result("t2", "1 passed")
        log.at("2026-12-20T10:00:00").reply("m3", text="done", read=1050, w5=30, out=10)
        self.assertTrue(self.session(log).tasks[0].verified)
        self.assertFalse(load(self.root, "2026-12-15")[0]["s1"].tasks[0].is_code)

    def test_message_repeated_in_a_subagent_log_keeps_background(self):
        log = Log().prompt("hi").reply("m1", w5=1000, out=100)
        log.cost_state(0.1, {"claude-opus-5-5": {"outputTokens": 1100, "cacheCreationInputTokens": 1000}})
        alone = self.session(log).background_cost
        Log(agent="a1").reply("m1", w5=1000, out=100).reply("x1", w5=10).write(
            self.root / "proj" / "s1" / "subagents" / "agent-a1.jsonl")
        self.assertGreater(alone, 0)
        self.assertAlmostEqual(load(self.root)[0]["s1"].background_cost, alone)

    def test_fork_without_new_requests_is_left_out(self):
        log = self.long_session()
        log.fork("a-fork").write(self.root / "proj" / "a-fork.jsonl")
        self.session(log)
        self.assertEqual(set(load(self.root)[0]), {"s1"})

    def test_fast_and_us_only_requests(self):
        log = Log().prompt("hi").reply("m1", w5=1000, out=100).reply("m2", read=1000, out=100)
        log.records[-2]["message"]["usage"]["speed"] = "fast"
        log.records[-1]["message"]["usage"]["inference_geo"] = "us"
        a, b = self.session(log).main.requests
        self.assertAlmostEqual(a.cost, 2 * (1000 * 5 + 100 * 20) / 1e6)
        self.assertAlmostEqual(b.cost, 1.1 * (1000 * 0.2 + 100 * 20) / 1e6)

    def test_tokens_follow_the_model(self):
        for model, tokens in (("claude-opus-5-6", 100), ("claude-opus-4-7", 100), ("claude-opus-4-6", 100 / 1.3),
                              ("claude-haiku-4-5-20251001", 100 / 1.3), ("claude-sonnet-4-20250514", 100 / 1.3)):
            self.assertAlmostEqual(270 / chars_per_token(model, prose=True), tokens, msg=model)


if __name__ == "__main__":
    unittest.main()
