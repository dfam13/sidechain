import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_redact_hides_mcp_servers(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Log("s1").prompt("hi").reply("m1", tools=[("t1", "mcp__secretserver__read", {})], out=10)
             .result("t1", "x" * 9000).reply("m2", w5=5000, out=10).write(Path(tmp) / "p" / "s1.jsonl"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                main(["audit", "--root", tmp, "--json", "--redact"])
            self.assertIn("mcp:#", out.getvalue())
            self.assertNotIn("secretserver", out.getvalue())

    def test_odd_log_entries_are_skipped(self):
        def variants(value, path=()):
            """Every entry with one field replaced by something of another type."""
            if path:
                yield from ((path, odd) for odd in (5, "x", [1], {"a": 1}, None, [["x"]]))
            items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
            for key, inner in items:
                yield from variants(inner, (*path, key))

        def put(rec, path, odd):
            rec = json.loads(json.dumps(rec))
            at = rec
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = odd
            return rec

        records = [json.loads(line) for line in (self.root / "proj" / "s1.jsonl").read_text("utf-8").splitlines()]
        base = {"sessionId": "s1", "timestamp": records[-1]["timestamp"]}
        records += [{**base, "type": "attachment", "rendered": "abc", "attachment": {
                        "type": "deferred_tools_delta", "addedNames": ["mcp__a__b"], "addedLines": ["c"]}},
                    {**base, "type": "cost-state", "totalCostUSD": 1, "modelUsage": {"claude-opus-5-5": {"inputTokens": 5}}},
                    {**base, "type": "custom-title", "customTitle": "t"}]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "p" / "s1.jsonl"
            log.parent.mkdir()
            Log("s2").prompt("hi").reply("other", w5=1000, out=10).write(log.with_name("s2.jsonl"))
            for i, rec in enumerate(records):
                for path, odd in variants(rec):
                    lines = [*records[:i], put(rec, path, odd), *records[i + 1:]]
                    log.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
                    with self.subTest(type=rec["type"], path=path, odd=odd), \
                            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(main(["audit", "--root", tmp]), 0)

    def test_help_hides_the_hook_command(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as out:
            main(["--help"])
        self.assertNotIn("SUPPRESS", out.getvalue())

    def test_unusable_price_file(self):
        for text in (None, "{", "[]", '{"m": {"input": 1}}', '{"m": 5}'):
            path = self.root / "prices.json"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            self.assertEqual(self.run_cli("--pricing", str(path))[0], 2, text)

    def test_unreadable_log_is_skipped(self):
        real = open

        def locked(path, *args, **kwargs):
            if str(path).endswith("locked.jsonl"):
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kwargs)

        (self.root / "proj" / "locked.jsonl").write_text("{}", encoding="utf-8")
        with mock.patch("builtins.open", locked):
            self.assertEqual(self.run_cli()[0], 0)

    def test_redact_hides_unlisted_model_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("arn:aws:bedrock:us-east-1:123456789012:x/abc", "arn:aws:bedrock:us-east-1:123456789012:x/claude-opus-z"):
                Log("s1").prompt("hi").reply("m1", model=name, w5=1000, out=10).write(Path(tmp) / "p" / "s1.jsonl")
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    main(["audit", "--root", tmp, "--json", "--redact"])
                self.assertNotIn("123456789012", out.getvalue())

    def test_no_match(self):
        code, _ = self.run_cli("--project", "nothing-like-this")
        self.assertEqual(code, 1)

    def test_since(self):
        for value in ("2026-11-01", "20261101", "2026-11-01T00:00:00Z", "2026-11-01T02:00:00+02:00"):
            self.assertEqual(parse_since(value), "2026-11-01T00:00:00", value)
        self.assertRegex(parse_since("7d"), r"^\d{4}-\d{2}-\d{2}T")
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_since("30")
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_since("99999999999d")

    def test_model_only_in_the_cost_record_is_shown(self):
        Log("s2").prompt("hi").reply("x1", w5=1000).cost_state(1, {"gpt-5": {"outputTokens": 1_000_000}}).write(
            self.root / "proj" / "s2.jsonl")
        self.assertIn("no price for gpt-5", self.run_cli("--no-color")[1])

    def test_unsure_prices_are_shown_everywhere(self):
        Log("s2").prompt("hi").reply("x1", model="claude-opus-9", w5=1000).reply("x2", model="gpt-5", w5=10).write(
            self.root / "proj" / "s2.jsonl")
        for command in ("audit", "check"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                main([command, "--root", str(self.root), "--no-color"])
            self.assertIn("no listed price for claude-opus-9, so the price of claude-opus-5-6 is used", out.getvalue())
            self.assertIn("no price for gpt-5", out.getvalue())

    def test_provider_pricing_override(self):
        log_root = self.root / "provider-only"
        Log().prompt("fictional task").reply(
            "provider-message", model="claude-haiku-4-5", inp=1000,
            w5=1000, w1h=1000, read=1000, out=1000,
        ).write(log_root / "fixture.jsonl")
        pricing = Path(__file__).resolve().parents[1] / "pricing"
        for filename, values in (
            ("bedrock-us-east-2-standard.json", (1.1, 5.5, .11, 1.375, 2.2)),
            ("vertex-global.json", (1, 5, .1, 1.25, 2)),
        ):
            with self.subTest(filename=filename):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = main(["audit", "--root", str(log_root), "--json",
                                 "--pricing", str(pricing / filename)])
                self.assertEqual(code, 0)
                self.assertAlmostEqual(json.loads(out.getvalue())["total"],
                                       sum(values) / 1000)



if __name__ == "__main__":
    unittest.main()
