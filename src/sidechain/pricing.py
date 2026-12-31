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


def _p(inp: float, out: float, read: float, **kw) -> Price:
    return Price(inp, out, read, inp * WRITE_5M, inp * WRITE_1H, **kw)


PRICES: Dict[str, Price] = {
    "claude-fable-5-2": _p(8, 40, 0.20),
    "claude-mythos-5-2": _p(8, 40, 0.20),
    "claude-fable-5-1": _p(10, 50, 0.25),
    "claude-mythos-5-1": _p(10, 50, 0.25),
    "claude-fable-5": _p(10, 50, 1.00),
    "claude-mythos-5": _p(10, 50, 1.00),
    "claude-opus-5-6": _p(4, 20, 0.20),
    "claude-opus-5-5": _p(4, 20, 0.20),
    "claude-opus-5": _p(5, 25, 0.50),
    "claude-opus-4-8": _p(5, 25, 0.50),
    "claude-opus-4-7": _p(5, 25, 0.50),
    "claude-opus-4-6": _p(5, 25, 0.50),
    "claude-opus-4-5": _p(5, 25, 0.50),
    "claude-opus-4-1": _p(15, 75, 1.50),
    "claude-sonnet-5-6": _p(2, 10, 0.10),
    "claude-sonnet-5-5": _p(2, 10, 0.10),
    "claude-sonnet-5": _p(2, 10, 0.20),
    "claude-sonnet-4-6": _p(3, 15, 0.30),
    "claude-sonnet-4-5": _p(3, 15, 0.30),
    "claude-haiku-5-5": _p(0.10, 0.50, 0.01, long_threshold=100_000, long_tier=_p(0.50, 2.50, 0.05)),
    "claude-haiku-4-5": _p(1, 5, 0.10),
}
ASSUMED_READ = {"claude-sonnet-5"}

FAMILY = [
    ("mythos", "claude-mythos-5-2"),
    ("fable", "claude-fable-5-2"),
    ("opus", "claude-opus-5-6"),
    ("sonnet", "claude-sonnet-5-6"),
    ("haiku", "claude-haiku-5-5"),
]

_DATE = re.compile(r"[-@]\d{8}$")
_REGION = ("anthropic.", "us.", "eu.", "global.", "apac.")


def normalize_model(model: str) -> str:
    m = (model or "").strip().lower().split("[", 1)[0]
    if m.startswith(_REGION):
        m = m.rsplit(".", 1)[-1]
    return _DATE.sub("", m)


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
        if price is None:
            for key in sorted(self.prices, key=len, reverse=True):
                if m.startswith(key):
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
        self._cache[model] = price
        return price
