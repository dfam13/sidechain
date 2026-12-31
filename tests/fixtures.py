import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def usage(inp=0, w5=0, w1h=0, read=0, out=0, thinking=0, searches=0):
    return {
        "input_tokens": inp,
        "cache_creation_input_tokens": w5 + w1h,
        "cache_read_input_tokens": read,
        "output_tokens": out,
        "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1h},
        "output_tokens_details": {"thinking_tokens": thinking},
        "server_tool_use": {"web_search_requests": searches},
    }


class Log:
    def __init__(self, session="s1", agent=None, cwd="/work/demo"):
        self.session, self.agent, self.cwd = session, agent, cwd
        self.records = []
        self._tick = 0
        self._now = None

    def at(self, iso):
        self._now = datetime.fromisoformat(iso)
        self._tick = 0
        return self

    def _stamp(self):
        if self._now:
            return (self._now + timedelta(seconds=self._tick)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return f"2026-12-01T10:{self._tick // 60:02d}:{self._tick % 60:02d}Z"

    def _base(self, kind):
        self._tick += 1
        rec = {"type": kind, "sessionId": self.session, "cwd": self.cwd, "timestamp": self._stamp(),
               "isSidechain": self.agent is not None}
        if self.agent:
            rec["agentId"] = self.agent
        self.records.append(rec)
        return rec

    def prompt(self, text):
        rec = self._base("user")
        rec["origin"] = {"kind": "human"}
        rec["message"] = {"role": "user", "content": text}
        return self

    def note(self, text, meta=False):
        rec = self._base("user")
        rec["message"] = {"role": "user", "content": text}
        if meta:
            rec["isMeta"] = True
        return self

    def reply(self, msg_id, model="claude-opus-5-5", text="", tools=(), **u):
        content = [{"type": "text", "text": text}] if text else []
        content += [{"type": "tool_use", "id": tid, "name": name, "input": inp} for tid, name, inp in tools]
        rec = self._base("assistant")
        rec["message"] = {"id": msg_id, "model": model, "role": "assistant", "usage": usage(**u), "content": content}
        return self

    def result(self, tool_id, content, is_error=False, agent_id=None):
        rec = self._base("user")
        rec["message"] = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tool_id, "content": content, "is_error": is_error}]}
        if agent_id:
            rec["toolUseResult"] = {"agentId": agent_id}
        return self

    def attach(self, rendered, **attachment):
        rec = self._base("attachment")
        rec["rendered"], rec["attachment"] = rendered, attachment
        return self

    def compact(self):
        self._base("system")["subtype"] = "compact_boundary"
        return self

    def cost_state(self, total, model_usage):
        self.records.append({"type": "cost-state", "sessionId": self.session, "totalCostUSD": total,
                             "modelUsage": model_usage})
        return self

    def fork(self, session):
        copy = Log(session, self.agent, self.cwd)
        copy.records = [{**r, "sessionId": session, "forkedFrom": {"sessionId": self.session}} for r in self.records]
        copy._tick, copy._now = self._tick, self._now
        return copy

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(r) for r in self.records) + "\n", encoding="utf-8")
        return path


def load(root: Path, since=None):
    from sidechain.claude_code import find_logs, only_since, read_session_files
    from sidechain.ledger import price_sessions
    from sidechain.pricing import PriceBook

    sessions = {s.session_id: s for s in only_since(read_session_files(find_logs(root)).values(), since)}
    book = PriceBook()
    price_sessions(sessions.values(), book)
    return sessions, book
