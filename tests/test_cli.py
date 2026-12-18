import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from fixtures import Log
from sidechain.cli import main, parse_since


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        log = Log().prompt("fix it")
        log.reply("m1", tools=[("t1", "Edit", {"file_path": "/secret/app.py"})], w5=1000, out=50)
        log.result("t1", "ok")
        log.reply("m2", tools=[("t2", "Bash", {"command": "git commit -m fix"})], read=1000, w5=50, out=20)
        log.result("t2", "[main 1a2b3c] fix")
        log.write(self.root / "proj" / "s1.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["audit", "--root", str(self.root), *args])
        return code, out.getvalue()

    def test_json(self):
        code, out = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["sessions"], 1)
        self.assertEqual(data["tasks"]["verified"], 1)
        self.assertGreater(data["total"], 0)

    def test_text_report(self):
        code, out = self.run_cli("--no-color")
        self.assertEqual(code, 0)
        self.assertIn("WHERE THE MONEY WENT", out)
        self.assertIn("per verified task", out)

    def test_redact(self):
        _, out = self.run_cli("--json", "--redact", "--top", "20")
        self.assertNotIn("/secret/app.py", out)
        self.assertNotIn("git commit", out)

    def test_no_match(self):
        code, _ = self.run_cli("--project", "nothing-like-this")
        self.assertEqual(code, 1)

    def test_since(self):
        self.assertEqual(parse_since("2026-11-01"), "2026-11-01")
        self.assertRegex(parse_since("7d"), r"^\d{4}-\d{2}-\d{2}T")


if __name__ == "__main__":
    unittest.main()
