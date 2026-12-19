import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures import Log, load
from sidechain import guard
from sidechain.cli import main, parse_window
from sidechain.install import install, installed, uninstall
from sidechain.policies import guard_savings

SRC = str(Path(__file__).resolve().parents[1] / "src")


def noisy(n=300):
    lines = [f"tests/test_mod.py::test_case_{i} PASSED" for i in range(n)]
    lines[n // 2] = "tests/test_mod.py::test_broken FAILED - AssertionError: 1 != 2"
    return "\n".join(lines)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"SIDECHAIN_HOME": str(self.home)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def bash(self, command, stdout, stderr=""):
        return {"session_id": "s1", "tool_use_id": "t1", "tool_name": "Bash",
                "tool_input": {"command": command, "description": "run"},
                "tool_response": {"stdout": stdout, "stderr": stderr, "interrupted": False, "isImage": False}}

    def test_trims_test_output_and_keeps_it_on_disk(self):
        out = guard.post_tool_use(self.bash("cd app && python -m pytest -v", noisy()))
        updated = out["hookSpecificOutput"]["updatedToolOutput"]
        self.assertEqual(set(updated), {"stdout", "stderr", "interrupted", "isImage"})
        self.assertIn("test_broken FAILED", updated["stdout"])
        self.assertLess(len(updated["stdout"]), len(noisy()) / 3)
        saved = next((self.home / "out" / "s1").glob("t1.txt"))
        self.assertIn(str(saved), updated["stdout"])
        self.assertTrue("test_case_151 PASSED" in saved.read_text(encoding="utf-8"))
        event = guard.read_events()[0]
        self.assertEqual(event["action"], "filter")
        self.assertGreater(event["before"], event["after"])

    def test_windows_line_endings(self):
        text = noisy().replace("\n", "\r\n") + "\r\n\r\nRan 300 tests in 0.5s\r\n\r\nFAILED (failures=1)"
        out = guard.post_tool_use(self.bash("python -m unittest -v", text))
        kept = out["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
        self.assertIn("test_case_0 PASSED", kept)
        self.assertIn("test_broken FAILED", kept)
        self.assertIn("Ran 300 tests", kept)
        self.assertNotIn("repeated", kept)

    def test_leaves_other_commands_alone(self):
        self.assertIsNone(guard.post_tool_use(self.bash("python scripts/report.py --json", noisy())))
        self.assertIsNone(guard.post_tool_use(self.bash("cat build.log && make", noisy())))
        self.assertIsNone(guard.post_tool_use(self.bash("pytest", "3 passed")))
        self.assertEqual(guard.read_events(), [])

    def test_string_response(self):
        event = self.bash("npm test", "")
        event["tool_response"] = noisy()
        updated = guard.post_tool_use(event)["hookSpecificOutput"]["updatedToolOutput"]
        self.assertIsInstance(updated, str)
        self.assertIn("test_broken FAILED", updated)

    def transcript(self, model):
        path = self.home / "t.jsonl"
        path.write_text(json.dumps({"type": "assistant", "message": {"model": model}}) + "\n", encoding="utf-8")
        return str(path)

    def agent(self, model="claude-opus-5-5", **inp):
        return {"session_id": "s1", "tool_use_id": "t9", "tool_name": "Agent", "permission_mode": "default",
                "transcript_path": self.transcript(model),
                "tool_input": {"prompt": "dig", "description": "research", **inp}}

    def test_routes_general_purpose_from_opus(self):
        out = guard.pre_tool_use(self.agent(subagent_type="general-purpose"), "sonnet", via="hook")
        updated = out["hookSpecificOutput"]["updatedInput"]
        self.assertEqual(updated, {"prompt": "dig", "description": "research",
                                   "subagent_type": "general-purpose", "model": "sonnet"})
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        self.assertEqual(guard.read_events()[0]["from"], "claude-opus-5-5")

    def test_does_not_route(self):
        self.assertIsNone(guard.pre_tool_use(self.agent(subagent_type="general-purpose"), None, via="hook"))
        self.assertIsNone(guard.pre_tool_use(self.agent(model="opus"), "sonnet", via="hook"))
        self.assertIsNone(guard.pre_tool_use(self.agent(subagent_type="fork"), "sonnet", via="hook"))
        self.assertIsNone(guard.pre_tool_use(self.agent("claude-sonnet-5-5"), "sonnet", via="hook"))
        auto = self.agent()
        auto["permission_mode"] = "auto"
        self.assertIsNone(guard.pre_tool_use(auto, "sonnet", via="hook"))
        self.assertEqual(guard.read_events(), [])

    def test_env_mode_only_logs(self):
        auto = self.agent()
        auto["permission_mode"] = "auto"
        self.assertIsNone(guard.pre_tool_use(auto, "sonnet", via="env"))
        event = guard.read_events()[0]
        self.assertEqual((event["action"], event["via"], event["to"]), ("route", "env", "sonnet"))

    def test_run_hook_never_fails(self):
        out = io.StringIO()
        self.assertEqual(guard.run_hook("post-tool-use", stdin=io.StringIO("not json"), stdout=out), 0)
        self.assertEqual(out.getvalue(), "")
        self.assertTrue((self.home / "errors.log").exists())

    def hook(self, name, event, *args):
        out = io.StringIO()
        self.assertEqual(guard.run_hook(name, *args, stdin=io.StringIO(json.dumps(event)), stdout=out), 0)
        return out.getvalue()

    def test_repo_can_turn_the_filter_off(self):
        event = {**self.bash("pytest", noisy()), "cwd": str(self.home / "repo" / "sub")}
        guard.set_saver("filter", False, str(self.home / "repo"))
        self.assertEqual(self.hook("post-tool-use", event), "")
        self.assertEqual(guard.read_markers()["s1"]["savers"]["filter"], False)
        guard.set_saver("filter", True, str(self.home / "repo"))
        self.assertEqual(guard.load_config(), {"projects": {}})
        other = {**event, "session_id": "s2", "cwd": str(self.home / "repo2")}
        self.assertIn("updatedToolOutput", self.hook("post-tool-use", other))

    def test_session_start_marks_and_prints_nothing(self):
        event = {"session_id": "s9", "cwd": str(self.home), "hook_event_name": "SessionStart", "source": "startup"}
        self.assertEqual(self.hook("session-start", event, "sonnet"), "")
        self.hook("session-start", event, None)
        marker = guard.read_markers()["s9"]
        self.assertEqual(marker["savers"], {"filter": True, "route": "sonnet"})

    def shot(self, name="computer", **inp):
        return {"session_id": "s1", "tool_use_id": "t5", "tool_name": f"mcp__claude-in-chrome__{name}",
                "tool_input": inp, "tool_response": [{"type": "image"}], "cwd": str(self.home)}

    def test_screenshot_tip_once_per_context(self):
        full = self.shot(action="screenshot", tabId=1)
        self.assertIn("scale 0.5", self.hook("post-tool-use", full))
        self.assertEqual(self.hook("post-tool-use", full), "")
        self.assertIn("scale 0.5", self.hook("post-tool-use", {**full, "agent_id": "a1"}))
        self.hook("session-start", {"session_id": "s1", "cwd": str(self.home), "source": "compact"})
        batch = self.shot("browser_batch", actions=[{"name": "computer", "input": {"action": "screenshot"}}])
        self.assertIn("scale 0.5", self.hook("post-tool-use", batch))

    def test_no_screenshot_tip_when_not_needed(self):
        for event in (self.shot(action="screenshot", scale=0.6), self.shot(action="zoom"),
                      self.shot(action="left_click"), self.shot("browser_batch", actions="oops"),
                      self.shot("browser_batch", actions=[{"name": "navigate", "input": {"url": "x"}}, None])):
            self.assertEqual(self.hook("post-tool-use", event), "", event)
        self.assertFalse((self.home / "errors.log").exists())
        guard.set_saver("shots", False, str(self.home))
        self.assertEqual(self.hook("post-tool-use", self.shot(action="screenshot")), "")

    def test_one_session_only(self):
        def run(sid):
            out = io.StringIO()
            event = {**self.bash("pytest", noisy()), "session_id": sid}
            guard.run_hook("post-tool-use", session="mine", stdin=io.StringIO(json.dumps(event)), stdout=out)
            return out.getvalue()
        self.assertEqual(run("other"), "")
        self.assertEqual(guard.read_markers(), {})
        self.assertIn("updatedToolOutput", run("mine"))
        self.assertEqual(set(guard.read_markers()), {"mine"})

    def test_hook_process(self):
        env = {**os.environ, "PYTHONPATH": SRC, "SIDECHAIN_HOME": str(self.home)}
        payload = json.dumps(self.bash("cargo test", noisy()))
        proc = subprocess.run([sys.executable, "-m", "sidechain", "hook", "post-tool-use"], input=payload.encode(),
                              capture_output=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0)
        result = json.loads(proc.stdout)
        self.assertEqual(result["hookSpecificOutput"]["hookEventName"], "PostToolUse")


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"
        self.mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
        self.path.write_text(json.dumps({"model": "opus", "hooks": {"PostToolUse": [self.mine]}}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def settings(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_install_keeps_existing_settings(self):
        install(self.path, route_to="sonnet")
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        self.assertIn(self.mine, s["hooks"]["PostToolUse"])
        self.assertEqual(s["env"], {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"})
        self.assertEqual(len(installed(self.path)), 6)
        self.assertTrue(self.path.with_name("settings.json.sidechain-backup").exists())

    def test_install_twice_is_idempotent(self):
        install(self.path)
        install(self.path)
        self.assertEqual(len(installed(self.path)), 4)
        self.assertEqual(len(self.settings()["hooks"]["PostToolUse"]), 3)

    def test_uninstall_leaves_user_hooks(self):
        install(self.path, route_to="sonnet")
        self.assertTrue(uninstall(self.path))
        self.assertEqual(self.settings(), {"model": "opus", "hooks": {"PostToolUse": [self.mine]}})
        self.assertFalse(uninstall(self.path))

    def test_hook_routing_sets_no_env(self):
        install(self.path, route_to="sonnet", via="hook")
        self.assertNotIn("env", self.settings())
        self.assertIn("--route-via hook", " ".join(installed(self.path)))

    def test_session_is_passed_to_every_hook(self):
        install(self.path, session="abc")
        self.assertEqual(len(installed(self.path)), 4)
        self.assertTrue(all(h.endswith("--session abc") for h in installed(self.path)))
        with self.assertRaises(ValueError):
            install(self.path, route_to="sonnet", session="abc")

    def test_session_install_stays_out_of_user_settings(self):
        folder = Path(self.tmp.name)
        env = {"CLAUDE_CONFIG_DIR": str(folder / "user"), "CLAUDE_CODE_SESSION_ID": "abc"}
        here = os.getcwd()
        os.chdir(folder)
        try:
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdout", io.StringIO()) as out:
                self.assertEqual(main(["guard", "install", "--session"]), 0)
        finally:
            os.chdir(here)
        self.assertFalse((folder / "user").exists())
        self.assertEqual(len(installed(folder / ".claude" / "settings.local.json")), 4)
        self.assertIn("uninstall --scope local", out.getvalue())

    def test_compaction_window(self):
        install(self.path, compact=300_000)
        self.assertEqual(self.settings()["autoCompactWindow"], 300_000)
        install(self.path, compact=250_000)
        self.assertEqual(self.settings()["autoCompactWindow"], 250_000)
        uninstall(self.path)
        self.assertEqual(self.settings(), {"model": "opus", "hooks": {"PostToolUse": [self.mine]}})
        with self.assertRaises(ValueError):
            install(self.path, compact=300_000, session="abc")

    def test_own_compaction_window_is_kept(self):
        self.path.write_text(json.dumps({"autoCompactWindow": 500_000}), encoding="utf-8")
        with self.assertRaises(ValueError):
            install(self.path, compact=300_000)
        install(self.path)
        uninstall(self.path)
        self.assertEqual(self.settings(), {"autoCompactWindow": 500_000})

    def test_window_sizes(self):
        self.assertEqual([parse_window(x) for x in ("300k", "1M", "250000")], [300_000, 1_000_000, 250_000])
        for bad in ("300", "50k", "lots"):
            with self.assertRaises(argparse.ArgumentTypeError):
                parse_window(bad)

    def test_env_conflict_is_refused(self):
        self.path.write_text(json.dumps({"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            install(self.path, route_to="sonnet")
        self.assertEqual(self.settings(), {"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}})

    def test_user_env_kept_on_uninstall(self):
        self.path.write_text(json.dumps({"env": {"OTHER": "1", "CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}}),
                             encoding="utf-8")
        install(self.path)
        uninstall(self.path)
        self.assertEqual(self.settings(), {"env": {"OTHER": "1", "CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}})

    def test_dry_run_writes_nothing(self):
        before = self.path.read_text(encoding="utf-8")
        settings = install(self.path, route_to="sonnet", dry_run=True)
        self.assertIn("PreToolUse", settings["hooks"])
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)


class MeasuredSavingsTest(unittest.TestCase):
    def test_savings_from_guard_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = Log().prompt("test it")
            log.reply("m1", tools=[("t1", "Bash", {"command": "pytest"}), ("t2", "Agent", {"prompt": "x"})],
                      w5=1000, out=10)
            log.result("t1", "trimmed output " * 20).result("t2", "done", agent_id="a1")
            log.reply("m2", read=1000, w5=100, out=10).reply("m3", read=1100, w5=10, out=10)
            log.write(root / "proj" / "s1.jsonl")
            Log(agent="a1").reply("x1", model="claude-sonnet-5-5", w5=10_000, out=1000).write(
                root / "proj" / "s1" / "subagents" / "agent-a1.jsonl")
            sessions, book = load(root)
            events = [{"action": "filter", "tool_use_id": "t1", "before": 36_000, "after": 3_600},
                      {"action": "route", "tool_use_id": "t2", "from": "claude-opus-5-5", "to": "sonnet"},
                      {"action": "filter", "tool_use_id": "elsewhere", "before": 9_000, "after": 10}]
            g = guard_savings(sessions.values(), events, book)
        self.assertEqual(g["filtered"]["count"], 1)
        self.assertGreater(g["filtered"]["saved"], 9000 * 5 / 1e6)
        self.assertAlmostEqual(g["routed"]["saved"], (10_000 * 5 + 1000 * 20 - 10_000 * 2.5 - 1000 * 10) / 1e6)
        self.assertEqual(g["routed"]["ran_on"], {"claude-sonnet-5-5": 1})


if __name__ == "__main__":
    unittest.main()
