"""Agent runner: plan -> guardrail -> approve -> tool (retry+breaker) -> observe."""
from __future__ import annotations
from dataclasses import dataclass
from .guardrails import GuardrailEngine, Policy, redact
from .providers import MockLLM
from .registry import ToolRegistry, validate_args, ValidationError, ToolError
from .resilience import CircuitBreaker, RetryPolicy, call_with_retry
from .tracing import Tracer

@dataclass
class AgentResult:
    run_id: str
    status: str            # completed | blocked | approval_denied | failed
    answer: str
    tool_calls: list
    trace: dict

class AgentRunner:
    def __init__(self, registry: ToolRegistry, provider=None,
                 policy: Policy | None = None, approve=None,
                 retry: RetryPolicy | None = None, tracer: Tracer | None = None):
        self.registry = registry
        self.provider = provider or MockLLM()
        self.guardrails = GuardrailEngine(policy)
        self.approve = approve or (lambda spec, args: False)  # deny by default
        self.retry = retry or RetryPolicy()
        self.tracer = tracer or Tracer()
        self.breakers: dict[str, CircuitBreaker] = {}

    def run(self, goal: str) -> AgentResult:
        trace = self.tracer.start(goal)
        decision = self.guardrails.check_input(goal)
        if not decision.allowed:
            self.tracer.finish(trace, "blocked", decision.reason)
            return AgentResult(trace.run_id, "blocked", decision.reason, [], trace.to_dict())
        history: list[dict] = []
        try:
            for step in range(self.guardrails.policy.max_steps):
                plan = self.tracer.span(trace, "plan", "llm",
                    lambda: self.provider.plan(goal, history, self.registry.list()))
                if plan.answer is not None and plan.tool is None:
                    self.tracer.finish(trace, "completed", plan.answer)
                    return AgentResult(trace.run_id, "completed", plan.answer,
                                       history, trace.to_dict())
                spec = self.registry.get(plan.tool)
                args = plan.arguments or {}
                validate_args(spec.input_schema, args)
                check = self.guardrails.check_tool(spec, step, len(history))
                if not check.allowed:
                    self.tracer.finish(trace, "blocked", check.reason)
                    return AgentResult(trace.run_id, "blocked", check.reason,
                                       history, trace.to_dict())
                if check.needs_approval and not self.approve(spec, args):
                    msg = f"approval denied for {spec.name} ({spec.risk})"
                    self.tracer.finish(trace, "approval_denied", msg)
                    return AgentResult(trace.run_id, "approval_denied", msg,
                                       history, trace.to_dict())
                breaker = self.breakers.setdefault(spec.name, CircuitBreaker())
                result = self.tracer.span(trace, spec.name, "tool",
                    lambda: call_with_retry(lambda: spec.handler(**args),
                                            self.retry, breaker),
                    risk=spec.risk)
                history.append({"tool": spec.name, "arguments": args,
                                "result": redact(str(result))})
                trace.tool_calls = history
            msg = "max_steps reached without a final answer"
            self.tracer.finish(trace, "failed", msg)
            return AgentResult(trace.run_id, "failed", msg, history, trace.to_dict())
        except (ToolError, ValidationError) as exc:
            self.tracer.finish(trace, "failed", str(exc))
            return AgentResult(trace.run_id, "failed", str(exc), history, trace.to_dict())
        except Exception as exc:  # tool/provider failure after retries
            self.tracer.finish(trace, "failed", redact(str(exc)))
            return AgentResult(trace.run_id, "failed", redact(str(exc)),
                               history, trace.to_dict())
