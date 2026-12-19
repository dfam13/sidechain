import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures import Log, load
from sidechain.cli import main
from sidechain.mcp import unused_servers


def listed():
    block = 'This connector is named "Maps". ' + "x" * 3000
    lines = ["mcp__ab-12__find", "mcp__used__go", "WebSearch"]
    return (Log().prompt("go")
            .attach(block, type="mcp_instructions_delta", addedNames=["ab-12"], addedBlocks=[block])
            .attach("\n".join(lines), type="deferred_tools_delta", addedNames=lines, addedLines=lines)
            .reply("m1", tools=[("t1", "mcp__used__go", {})], w1h=1000, out=10).result("t1", "ok")
            .reply("m2", read=1000, w1h=20, out=10))


class UnusedServersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_only_servers_never_called(self):
        listed().write(self.root / "proj" / "s1.jsonl")
        sessions, _ = load(self.root)
        found = unused_servers(sessions.values(), 1.0)
        self.assertEqual([s["name"] for s in found["servers"]], ["Maps"])
        items = [i for s in sessions.values() for t in s.threads for i in t.items if i.servers]
        self.assertGreater(found["cost"], 0)
        self.assertLess(found["cost"], sum(i.lifetime_cost for i in items))

    def test_a_call_in_another_session_counts(self):
        listed().write(self.root / "proj" / "s1.jsonl")
        Log(session="s2").prompt("map").reply("x1", tools=[("t9", "mcp__ab-12__find", {})], w1h=100, out=5).write(
            self.root / "proj" / "s2.jsonl")
        sessions, _ = load(self.root)
        self.assertIsNone(unused_servers(sessions.values(), 1.0))

    def test_in_the_audit(self):
        listed().write(self.root / "proj" / "s1.jsonl")
        for flags, name in ((["--no-color"], "Maps"), (["--json", "--redact"], "#")):
            with mock.patch("sys.stdout", io.StringIO()) as out, mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(main(["audit", "--root", str(self.root), *flags]), 0)
            if "--json" in flags:
                self.assertTrue(json.loads(out.getvalue())["unused_mcp"]["servers"][0]["name"].startswith(name))
            else:
                self.assertIn("UNUSED MCP SERVERS", out.getvalue())
                self.assertIn(name, out.getvalue())


if __name__ == "__main__":
    unittest.main()
