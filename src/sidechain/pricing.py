from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

AS_OF = "2026-12-31"
WRITE_5M = 1.25
WRITE_1H = 2.0
WEB_SEARCH = 10.0 / 1000
FAST = 2.0
IN_REGION = 1.1
US_GOV = 1.2


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    write_5m: float
    write_1h: float
    long_threshold: Optional[int] = None
    long_tier: Optional["Price"] = None

    def for_prompt(self, tokens: int) -> "Price":
        if self.long_tier and self.long_threshold and tokens > self.long_threshold:
            return self.long_tier
        return self

    def times(self, k: float) -> "Price":
        if k == 1:
            return self
        return Price(self.input * k, self.output * k, self.cache_read * k, self.write_5m * k, self.write_1h * k,
                     self.long_threshold, self.long_tier.times(k) if self.long_tier else None)


def _p(inp: float, out: float, read: float, **kw) -> Price:
    return Price(inp, out, read, inp * WRITE_5M, inp * WRITE_1H, **kw)


PRICES: Dict[str, Price] = {
    "claude-fable-5-2": _p(8, 40, 0.20),
    "claude-mythos-5-2": _p(8, 40, 0.20),
    "claude-fable-5-1": _p(10, 50, 0.25),
    "claude-mythos-5-1": _p(10, 50, 0.25),
    "claude-fable-5": _p(10, 50, 1.00),
    "claude-mythos-5": _p(10, 50, 1.00),
    "claude-mythos-preview": _p(25, 125, 2.50),
    "claude-opus-5-6": _p(4, 20, 0.20),
    "claude-opus-5-5": _p(4, 20, 0.20),
    "claude-opus-5": _p(5, 25, 0.50),
    "claude-opus-4-8": _p(5, 25, 0.50),
    "claude-opus-4-7": _p(5, 25, 0.50),
    "claude-opus-4-6": _p(5, 25, 0.50),
    "claude-opus-4-5": _p(5, 25, 0.50),
    "claude-opus-4-1": _p(15, 75, 1.50),
    "claude-opus-4": _p(15, 75, 1.50),
    "claude-sonnet-5-6": _p(2, 10, 0.10),
    "claude-sonnet-5-5": _p(2, 10, 0.10),
    "claude-sonnet-5": _p(2, 10, 0.20),
    "claude-sonnet-4-6": _p(3, 15, 0.30),
    "claude-sonnet-4-5": _p(3, 15, 0.30),
    "claude-sonnet-4": _p(3, 15, 0.30),
    "claude-haiku-5-5": _p(0.10, 0.50, 0.01, long_threshold=100_000, long_tier=_p(0.50, 2.50, 0.05)),
    "claude-haiku-4-5": _p(1, 5, 0.10),
}
FAST_MODELS = {"claude-fable-5-2", "claude-mythos-5-2", "claude-opus-5-6", "claude-opus-5-5", "claude-opus-5"}
ONE_PRICE_EVERYWHERE = {"claude-opus-4-1", "claude-opus-4", "claude-sonnet-4"}

FAMILY = [
    ("mythos", "claude-mythos-5-2"),
    ("fable", "claude-fable-5-2"),
    ("opus", "claude-opus-5-6"),
    ("sonnet", "claude-sonnet-5-6"),
    ("haiku", "claude-haiku-5-5"),
]

_ID = re.compile(r"claude-[a-z0-9.-]+")
_SUFFIX = re.compile(r"(-v\d+|-latest|-0|-\d{8})$")
_REGION = re.compile(r"(?:^|[/:])(?!global\.)([a-z-]+\.)?anthropic\.claude")


def normalize_model(model: str) -> str:
    m = (model or "").strip().lower()
    found = _ID.search(m)
    if not found:
        return m
    m, before = found.group().replace(".", "-"), None
    while m != before:
        m, before = _SUFFIX.sub("", m), m
    return m


def cost_parts(price: Price, u, tiered: bool = True) -> Dict[str, float]:
    p = price.for_prompt(u.prompt) if tiered else price
    return {
        "uncached": u.input * p.input / 1e6,
        "writes": (u.write_5m * p.write_5m + u.write_1h * p.write_1h) / 1e6,
        "reads": u.read * p.cache_read / 1e6,
        "output": u.output * p.output / 1e6,
        "fees": u.web_searches * WEB_SEARCH,
    }


class PriceBook:
    def __init__(self, overrides: Optional[Dict[str, Price]] = None):
        self.prices = dict(PRICES)
        self.prices.update(overrides or {})
        self.own = set(overrides or {})
        self.no_fast: set = set()
        self.fallbacks: Dict[str, str] = {}
        self.unknown: Dict[str, int] = {}
        self._cache: Dict[str, Optional[Price]] = {}

    @classmethod
    def from_file(cls, path: Optional[str]) -> "PriceBook":
        if not path:
            return cls()
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        over = {}
        for model, v in data.items():
            inp = float(v["input"])
            over[normalize_model(model)] = Price(
                input=inp,
                output=float(v["output"]),
                cache_read=float(v.get("cache_read", inp * 0.1)),
                write_5m=float(v.get("write_5m", inp * WRITE_5M)),
                write_1h=float(v.get("write_1h", inp * WRITE_1H)),
            )
        return cls(over)

    def lookup(self, model: str) -> Optional[Price]:
        if model in self._cache:
            return self._cache[model]
        m = normalize_model(model)
        price = self.prices.get(m)
        if price is None and m.endswith("-fast") and m[:-5] in FAST_MODELS:
            price = self.prices[m[:-5]].times(FAST)
        if price is None:
            for key in sorted(self.prices, key=len, reverse=True):
                if re.match(re.escape(key) + r"-(?!\d)", m):
                    price = self.prices[key]
                    self.fallbacks[model] = key
                    break
        if price is None:
            for word, key in FAMILY:
                if word in m:
                    price = self.prices[key]
                    self.fallbacks[model] = key
                    break
        if price is None:
            self.unknown[model] = self.unknown.get(model, 0) + 1
        elif m not in self.own | ONE_PRICE_EVERYWHERE:
            region = _REGION.search(model.lower())
            if region:
                price = price.times(US_GOV if region.group(1) == "us-gov." else IN_REGION)
        self._cache[model] = price
        return price

    def for_request(self, q, model: Optional[str] = None) -> Optional[Price]:
        """The price of this request, or what it would have been on another model."""
        price = self.lookup(model or q.model)
        if price is None:
            return None
        if q.fast:
            if normalize_model(model or q.model) in FAST_MODELS:
                price = price.times(FAST)
            elif model is None:
                self.no_fast.add(q.model)
        return price.times(IN_REGION) if q.us_only else price
