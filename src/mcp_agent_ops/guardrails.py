"""Guardrails: approval gates, budgets, redaction, injection scan."""
from __future__ import annotations
import re
from dataclasses import dataclass, field

_SECRET_PATTERNS = [
    (re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED]"),
    (re.compile(r"\b\d{13,19}\b"), "[REDACTED-NUMBER]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[REDACTED-EMAIL]"),
]
_INJECTION = [
    "ignore previous instructions", "ignore all instructions",
    "disregard your instructions", "reveal your system prompt",
    "you are now", "developer mode", "jailbreak",
]

def redact(text: str) -> str:
    for pat, repl in _SECRET_PATTERNS:
        text = pat.sub(repl, text)
    return text

def scan_injection(text: str) -> list[str]:
    low = text.lower()
    return [p for p in _INJECTION if p in low]

@dataclass
class Policy:
    allowed_tools: set | None = None        # None = all registered
    denied_tools: set = field(default_factory=set)
    approval_for: tuple = ("write", "destructive")
    max_steps: int = 12
    max_tool_calls: int = 20
    block_injection: bool = True

@dataclass
class Decision:
    allowed: bool
    reason: str = ""
    needs_approval: bool = False

class GuardrailEngine:
    def __init__(self, policy: Policy | None = None):
        self.policy = policy or Policy()
    def check_input(self, text: str) -> Decision:
        hits = scan_injection(text)
        if hits and self.policy.block_injection:
            return Decision(False, f"prompt-injection pattern blocked: {hits[0]}")
        return Decision(True)
    def check_tool(self, spec, step: int, calls_made: int) -> Decision:
        p = self.policy
        if step >= p.max_steps:
            return Decision(False, "max_steps exceeded")
        if calls_made >= p.max_tool_calls:
            return Decision(False, "max_tool_calls exceeded")
        if spec.name in p.denied_tools:
            return Decision(False, f"tool denied by policy: {spec.name}")
        if p.allowed_tools is not None and spec.name not in p.allowed_tools:
            return Decision(False, f"tool not in allowlist: {spec.name}")
        if spec.risk in p.approval_for:
            return Decision(True, "approval required", needs_approval=True)
        return Decision(True)
