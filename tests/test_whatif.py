import contextlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from fixtures import Log, load
from sidechain.card import render_card, write_card
from sidechain.cli import main, parse_percent
from sidechain.whatif import advice, what_if


def history():
    log = Log().prompt("look around")
    log.reply("m1", text="x" * 720, tools=[("t1", "Bash", {"command": "ls"}), ("t2", "Read", {"file_path": "/secret/a"})],
              w5=1000, out=300)
    log.result("t1", "a" * 3600)
    log.result("t2", "b" * 3600)
    return log.reply("m2", text="done", read=1000, w5=2300, out=20)


class WhatIfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        history().write(self.root / "p" / "s1.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([*args, "--root", str(self.root)])
        return code, out.getvalue(), err.getvalue()

    def test_command_output_is_part_of_tool_output(self):
        sessions, _ = load(self.root)
        rows = {r["key"]: r for r in what_if(list(sessions.values()), sum(s.total_cost for s in sessions.values()))}
        self.assertAlmostEqual(rows["shell"]["spent"] * 2, rows["tools"]["spent"])
        self.assertAlmostEqual(rows["shell"]["saved"], rows["shell"]["spent"] * 0.9)
        self.assertLess(rows["tools"]["share"], 0.85)

    def test_replies_pay_for_output_and_for_being_carried(self):
        sessions, book = load(self.root)
        rows = {r["key"]: r for r in what_if(list(sessions.values()), 1.0, {"replies": 1.0})}
        price = book.lookup("claude-opus-5-5")
        self.assertGreater(rows["replies"]["spent"], 200 * price.output / 1e6)

    def test_own_cuts(self):
        _, out, _ = self.run_cli("check", "--json", "--shell", "60%")
        rows = {r["key"]: r for r in json.loads(out)["what_if"]}
        self.assertEqual((rows["shell"]["cut"], rows["tools"]["cut"]), (0.6, 0.85))

    def test_percent(self):
        self.assertEqual(parse_percent("65"), 0.65)
        for bad in ("0", "101", "lots"):
            with self.assertRaises(Exception):
                parse_percent(bad)

    def test_check_is_the_default(self):
        code, out, _ = self.run_cli("--no-color")
        self.assertEqual(code, 0)
        self.assertIn("WHAT A TOKEN SAVER WOULD TAKE OFF", out)
        self.assertIn("cut command output by 90%", out)

    def test_advice_ranks_by_money_and_skips_small_savings(self):
        row = {"kind": "exact", "trade": False}
        summary = {"replay": [{"key": "switch", "saved": 1, "share": 0.01, **row},
                              {"key": "fresh", "saved": 5, "share": 0.05, "kind": "upper bound", "trade": False},
                              {"key": "noisy", "saved": 0.1, "share": 0.001, **row}],
                   "unused_mcp": {"count": 1, "cost": 2, "share": 0.02}}
        got = advice(summary)
        self.assertEqual([x["saved"] for x in got], [5, 2, 1])
        self.assertIn("1 MCP server you", got[1]["text"])
        self.assertTrue(got[0]["upper"])

    def test_card_is_valid_svg_without_private_details(self):
        target = self.root / "card.svg"
        code, _, _ = self.run_cli("card", "-o", str(target))
        self.assertEqual(code, 0)
        svg = target.read_text(encoding="utf-8")
        ET.fromstring(svg)
        self.assertNotIn("secret", svg)
        self.assertIn("$", svg)

    def test_card_without_amounts(self):
        target = self.root / "card.svg"
        self.run_cli("card", "--no-amounts", "-o", str(target))
        self.assertNotIn("$", target.read_text(encoding="utf-8"))

    def test_png_needs_a_browser(self):
        from unittest import mock

        with mock.patch("sidechain.card.find_browser", return_value=None), self.assertRaises(RuntimeError):
            write_card("<svg/>", self.root / "card.png")

    def test_empty_bill(self):
        self.assertIn("<svg", render_card({"sessions": 1, "range": ["", ""], "total": 0, "components": {},
                                           "what_if": what_if([], 0)}))


if __name__ == "__main__":
    unittest.main()
