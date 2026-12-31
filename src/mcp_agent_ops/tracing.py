"""Structured tracing: every agent run is a replayable JSON trace."""
from __future__ import annotations
import json, time, uuid
from dataclasses import dataclass, field, asdict
from .guardrails import redact

@dataclass
class Span:
    name: str
    kind: str                      # llm | tool | guardrail | workflow
    started_at: float
    duration_ms: float = 0.0
    status: str = "ok"
    attributes: dict = field(default_factory=dict)

@dataclass
class RunTrace:
    run_id: str
    goal: str
    status: str = "running"
    spans: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    final_answer: str = ""
    started_at: float = field(default_factory=time.time)
    duration_ms: float = 0.0

    def add_span(self, span: Span): self.spans.append(span)
    def to_dict(self) -> dict:
        d = asdict(self)
        d["goal"] = redact(d["goal"]); d["final_answer"] = redact(d["final_answer"])
        return d
    def to_json(self) -> str: return json.dumps(self.to_dict(), indent=2)

class Tracer:
    def __init__(self): self.traces: dict[str, RunTrace] = {}
    def start(self, goal: str) -> RunTrace:
        trace = RunTrace(run_id=uuid.uuid4().hex[:12], goal=goal)
        self.traces[trace.run_id] = trace
        return trace
    def span(self, trace: RunTrace, name: str, kind: str, fn, **attrs):
        start = time.monotonic()
        span = Span(name, kind, time.time(), attributes=attrs)
        try:
            result = fn()
            span.status = "ok"
            return result
        except Exception as exc:
            span.status = "error"; span.attributes["error"] = redact(str(exc))
            raise
        finally:
            span.duration_ms = round((time.monotonic() - start) * 1000, 3)
            trace.add_span(span)
    def finish(self, trace: RunTrace, status: str, answer: str = ""):
        trace.status = status; trace.final_answer = answer
        trace.duration_ms = round((time.time() - trace.started_at) * 1000, 3)
        return trace
    def get(self, run_id: str): return self.traces.get(run_id)
    def list(self): return [t.to_dict() for t in self.traces.values()]

def log_event(event: str, **fields) -> str:
    return json.dumps({"ts": round(time.time(), 3), "event": event,
                       **{k: redact(str(v)) for k, v in fields.items()}})
