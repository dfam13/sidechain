import unittest

import fixtures  # noqa: F401
from sidechain.model import Request, Usage
from sidechain.pricing import PriceBook, cost_parts, normalize_model


class PricingTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_model("claude-opus-5-5[1m]"), "claude-opus-5-5")
        self.assertEqual(normalize_model("claude-sonnet-4-6-20260101"), "claude-sonnet-4-6")
        for model in ("us.anthropic.claude-haiku-4-5", "global.anthropic.claude-haiku-4-5-20251001-v1:0",
                      "claude-haiku-4-5@20251001", "anthropic/claude-haiku-4-5", "claude-haiku-4-5-latest", "anthropic/claude-haiku-4.5",
                      "arn:aws:bedrock:us-east-1:1:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0"):
            self.assertEqual(normalize_model(model), "claude-haiku-4-5", model)
        self.assertEqual(normalize_model("claude-opus-4-0"), "claude-opus-4")
        self.assertEqual(normalize_model("gpt-5"), "gpt-5")

    def test_lookup_fallbacks(self):
        book = PriceBook()
        self.assertEqual(book.lookup("claude-opus-5-5").input, 4)
        self.assertEqual(book.lookup("claude-opus-4-6-v1:0").input, 5)
        self.assertEqual(book.lookup("claude-opus-9").input, 4)
        self.assertEqual(book.lookup("claude-opus-4-9").input, 4)
        self.assertEqual(book.fallbacks, {"claude-opus-9": "claude-opus-5-6", "claude-opus-4-9": "claude-opus-5-6"})
        self.assertIsNone(book.lookup("gpt-5"))
        self.assertIn("gpt-5", book.unknown)

    def test_point_releases_do_not_use_an_older_price(self):
        book = PriceBook()
        for model, inp, read in (("claude-opus-5-6", 4, 0.2), ("claude-sonnet-5-6", 2, 0.1), ("claude-opus-4-5", 5, 0.5),
                                 ("claude-opus-4-1-20250805", 15, 1.5), ("claude-opus-4-20250514", 15, 1.5),
                                 ("claude-sonnet-4-20250514", 3, 0.3), ("claude-sonnet-4-5-20250929", 3, 0.3)):
            price = book.lookup(model)
            self.assertEqual((price.input, price.cache_read), (inp, read), model)
        self.assertEqual(book.fallbacks, {})

    def test_regional_endpoints_cost_more(self):
        book = PriceBook()
        for model, inp in (("us.anthropic.claude-opus-4-6-v1", 5.5), ("eu.anthropic.claude-opus-4-6-v1", 5.5),
                           ("global.anthropic.claude-opus-4-6-v1", 5), ("anthropic.claude-opus-4-6-v1", 5.5),
                           ("us-gov.anthropic.claude-opus-4-6-v1", 6), ("anthropic/claude-opus-4-6", 5),
                           ("arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-opus-4-6-v1", 5.5),
                           ("claude-opus-5-5-fast", 8), ("claude-mythos-preview", 25),
                           ("us.anthropic.claude-sonnet-4-20250514-v1:0", 3)):
            self.assertAlmostEqual(book.lookup(model).input, inp, msg=model)

    def test_fast_mode(self):
        book = PriceBook()
        q = Request(0, "m", "claude-opus-5-6", "", Usage(), fast=True, us_only=True)
        self.assertAlmostEqual(book.for_request(q).output, 20 * 2 * 1.1)
        self.assertAlmostEqual(book.for_request(q, "claude-sonnet-5-5").output, 10 * 1.1)
        self.assertEqual(book.no_fast, set())
        q.model = "claude-opus-4-6"
        self.assertAlmostEqual(book.for_request(q).output, 25 * 1.1)
        self.assertEqual(book.no_fast, {"claude-opus-4-6"})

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


class ProviderPricingTest(unittest.TestCase):
    def test_provider_snapshots(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1] / "pricing"
        expected = {
            "bedrock-us-east-2-standard.json": {
                "claude-haiku-4-5": (1.1, 5.5, .11, 1.375, 2.2),
                "claude-sonnet-4-6": (3.3, 16.5, .33, 4.125, 6.6),
                "claude-opus-4-6": (5.5, 27.5, .55, 6.875, 11),
            },
            "vertex-global.json": {
                "claude-haiku-4-5": (1, 5, .1, 1.25, 2),
                "claude-sonnet-4-6": (3, 15, .3, 3.75, 6),
                "claude-opus-4-6": (5, 25, .5, 6.25, 10),
            },
        }
        for filename, prices in expected.items():
            with self.subTest(filename=filename):
                path = root / filename
                self.assertTrue(path.is_file(), "Missing provider pricing snapshot")
                book = PriceBook.from_file(str(path))
                for model, values in prices.items():
                    price = book.lookup(model)
                    self.assertEqual((price.input, price.output, price.cache_read,
                                      price.write_5m, price.write_1h), values)
                self.assertEqual(book.lookup("claude-opus-5-5"),
                                 PriceBook().lookup("claude-opus-5-5"))
                self.assertEqual(book.lookup("us.anthropic.claude-haiku-4-5-20251001-v1:0"),
                                 book.lookup("claude-haiku-4-5"))
                self.assertEqual(book.lookup("anthropic.claude-opus-4-6-v1"),
                                 book.lookup("claude-opus-4-6"))
                self.assertEqual(book.lookup("claude-sonnet-4-6@20260101"),
                                 book.lookup("claude-sonnet-4-6"))


if __name__ == "__main__":
    unittest.main()
