from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Dict, List, Optional, Tuple


@dataclass
class Usage:
    input: int = 0
    write_5m: int = 0
    write_1h: int = 0
    read: int = 0
    output: int = 0
    thinking: int = 0
    web_searches: int = 0

    @property
    def prompt(self) -> int:
        return self.input + self.write_5m + self.write_1h + self.read

    @property
    def written(self) -> int:
        return self.input + self.write_5m + self.write_1h

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(*(getattr(self, f.name) + getattr(other, f.name) for f in fields(self)))

    def minus(self, other: "Usage") -> "Usage":
        return Usage(*(max(0, getattr(self, f.name) - getattr(other, f.name)) for f in fields(self)))


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict
    req: int
    payload_chars: int = 0
    is_error: Optional[bool] = None
    agent_id: Optional[str] = None


@dataclass
class Request:
    index: int
    msg_id: str
    model: str
    timestamp: str
    usage: Usage
    text_chars: int = 0
    tool_calls: List[ToolCall] = field(default_factory=list)
    fast: bool = False
    us_only: bool = False
    forked: bool = False
    copy: bool = False
    counted: bool = True
    parts: Dict[str, float] = field(default_factory=dict)
    cold: bool = False
    out_rate: float = 0.0
    old_rate: float = 0.0
    birth_rate: float = 0.0

    @property
    def cost(self) -> float:
        return sum(self.parts.values())

    @property
    def cost_input(self) -> float:
        p = self.parts
        return p.get("uncached", 0.0) + p.get("writes", 0.0) + p.get("reads", 0.0)


@dataclass
class Item:
    kind: str
    label: str
    detail: str = ""
    chars: int = 0
    est_tokens: float = 0.0
    born: int = -1
    tool: Optional[str] = None
    call: Optional[ToolCall] = None
    is_error: bool = False
    content_hash: Optional[str] = None
    text: Optional[str] = None
    src_req: Optional[int] = None
    servers: Optional[Dict[str, int]] = None
    chars_per_token: float = 0.0
    tokens: float = 0.0
    died: int = -1
    segment: int = 0
    rate_sum: float = 0.0
    lifetime_cost: float = 0.0
    carried: int = 0


@dataclass
class Thread:
    session_id: str
    agent_id: Optional[str]
    path: str
    requests: List[Request] = field(default_factory=list)
    items: List[Item] = field(default_factory=list)
    segment_starts: List[int] = field(default_factory=list)
    prompts: List[Tuple[int, str]] = field(default_factory=list)
    limit_hits: List[str] = field(default_factory=list)
    limit_resets: List[str] = field(default_factory=list)
    mcp_names: Dict[str, str] = field(default_factory=dict)
    full_cost: float = 0.0
    base_cost: float = 0.0
    residual_cost: float = 0.0

    @property
    def cost(self) -> float:
        return sum(q.cost for q in self.requests)

    @property
    def cost_input(self) -> float:
        return sum(q.cost_input for q in self.requests)

    @property
    def is_subagent(self) -> bool:
        return self.agent_id is not None


@dataclass
class Task:
    session_id: str
    start: int
    end: int
    cost: float = 0.0
    edits_ok: int = 0
    edits_failed: int = 0
    tests_run: int = 0
    last_test_passed: Optional[bool] = None
    committed: bool = False
    rejected: bool = False

    @property
    def is_code(self) -> bool:
        return self.edits_ok > 0

    @property
    def verified(self) -> bool:
        return self.is_code and not self.rejected and (self.last_test_passed is True or self.committed)


@dataclass
class Session:
    session_id: str
    project: str
    title: str = ""
    threads: List[Thread] = field(default_factory=list)
    tasks: List[Task] = field(default_factory=list)
    reported_cost: Optional[float] = None
    reported_usage: Dict[str, Usage] = field(default_factory=dict)
    background: Dict[str, float] = field(default_factory=dict)
    first_ts: str = ""
    last_ts: str = ""

    @property
    def cost(self) -> float:
        return sum(t.cost for t in self.threads)

    @property
    def background_cost(self) -> float:
        return sum(self.background.values())

    @property
    def total_cost(self) -> float:
        return self.cost + self.background_cost

    @property
    def complete(self) -> bool:
        return all(q.counted or q.copy and not q.forked for t in self.threads for q in t.requests)

    @property
    def main(self) -> Optional[Thread]:
        return next((t for t in self.threads if not t.is_subagent), None)

    def subagent_costs(self) -> Dict[str, float]:
        return {t.agent_id: t.cost for t in self.threads if t.is_subagent}
