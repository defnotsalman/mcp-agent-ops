"""Retry with exponential backoff + circuit breaker."""
from __future__ import annotations
import random, time
from dataclasses import dataclass

class CircuitOpenError(Exception): pass

@dataclass
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 0.05
    max_delay_s: float = 2.0
    jitter: bool = True
    retryable: tuple = (Exception,)

    def delay(self, attempt: int, rng: random.Random) -> float:
        d = min(self.max_delay_s, self.base_delay_s * (2 ** attempt))
        return d * (0.5 + rng.random()) if self.jitter else d

class CircuitBreaker:
    """closed -> open after N failures -> half-open after cooldown."""
    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 30.0,
                 clock=time.monotonic):
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self.clock = clock
        self.failures = 0
        self.state = "closed"
        self.opened_at = 0.0
    def _refresh(self):
        if self.state == "open" and self.clock() - self.opened_at >= self.cooldown_s:
            self.state = "half_open"
    def call(self, fn, *args, **kwargs):
        self._refresh()
        if self.state == "open":
            raise CircuitOpenError("circuit breaker is open")
        try:
            result = fn(*args, **kwargs)
        except Exception:
            self.failures += 1
            if self.state == "half_open" or self.failures >= self.failure_threshold:
                self.state = "open"; self.opened_at = self.clock()
            raise
        self.failures = 0; self.state = "closed"
        return result

def call_with_retry(fn, policy: RetryPolicy | None = None,
                    breaker: CircuitBreaker | None = None,
                    sleep=time.sleep, rng: random.Random | None = None):
    policy = policy or RetryPolicy()
    rng = rng or random.Random(42)
    last = None
    for attempt in range(policy.max_attempts):
        try:
            return breaker.call(fn) if breaker else fn()
        except CircuitOpenError:
            raise
        except policy.retryable as exc:  # noqa: PERF203
            last = exc
            if attempt + 1 < policy.max_attempts:
                sleep(policy.delay(attempt, rng))
    raise last
