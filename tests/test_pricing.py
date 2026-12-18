import unittest

import fixtures  # noqa: F401
from sidechain.model import Usage
from sidechain.pricing import PriceBook, cost_parts, normalize_model


class PricingTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_model("claude-opus-5-5[1m]"), "claude-opus-5-5")
        self.assertEqual(normalize_model("claude-sonnet-4-6-20260101"), "claude-sonnet-4-6")
        self.assertEqual(normalize_model("us.anthropic.claude-haiku-4-5"), "claude-haiku-4-5")

    def test_lookup_fallbacks(self):
        book = PriceBook()
        self.assertEqual(book.lookup("claude-opus-5-5").input, 4)
        self.assertEqual(book.lookup("claude-opus-4-6-v1:0").input, 5)
        self.assertEqual(book.lookup("claude-opus-9").input, 4)
        self.assertIsNone(book.lookup("gpt-5"))
        self.assertIn("gpt-5", book.unknown)

    def test_cost_parts(self):
        price = PriceBook().lookup("claude-opus-5-5")
        parts = cost_parts(price, Usage(input=1000, write_5m=1000, write_1h=1000, read=1000, output=1000,
                                        web_searches=2))
        self.assertAlmostEqual(parts["uncached"], 0.004)
        self.assertAlmostEqual(parts["writes"], 0.005 + 0.008)
        self.assertAlmostEqual(parts["reads"], 0.0002)
        self.assertAlmostEqual(parts["output"], 0.02)
        self.assertAlmostEqual(parts["fees"], 0.02)

    def test_long_prompt_tier(self):
        haiku = PriceBook().lookup("claude-haiku-5-5")
        short = cost_parts(haiku, Usage(input=50_000))
        long = cost_parts(haiku, Usage(input=200_000))
        self.assertAlmostEqual(short["uncached"], 50_000 * 0.10 / 1e6)
        self.assertAlmostEqual(long["uncached"], 200_000 * 0.50 / 1e6)


if __name__ == "__main__":
    unittest.main()
