"""LLM providers: deterministic mock for local runs, pluggable real API."""
from __future__ import annotations
import json, os, re, urllib.request
from dataclasses import dataclass

@dataclass
class PlanStep:
    tool: str | None = None
    arguments: dict | None = None
    answer: str | None = None

class MockLLM:
    """Rule-based planner: runs the full agent loop with zero API keys.

    Understands demo intents (calculate / summarize / ticket / email draft)
    and otherwise answers directly. Swap in a real provider for production.
    """
    name = "mock"
    def plan(self, goal: str, history: list, tools: list) -> PlanStep:
        g = goal.lower()
        done = {h["tool"] for h in history}
        names = {t["name"] for t in tools}
        if ("calculate" in g or re.search(r"\d+\s*[-+*/x]\s*\d+", g)) \
                and "calculator" in names and "calculator" not in done:
            expr = re.search(r"[\d\s.+\-*/()]+", goal)
            return PlanStep("calculator", {"expression": (expr.group(0).strip() if expr else "2+2")})
        if "summarize" in g and "summarize_text" in names and "summarize_text" not in done:
            text = goal.split(":", 1)[1].strip() if ":" in goal else goal
            return PlanStep("summarize_text", {"text": text, "max_sentences": 2})
        if "ticket" in g and "create_ticket" in names and "create_ticket" not in done:
            return PlanStep("create_ticket", {"title": goal[:80], "priority": "normal"})
        if "email" in g and "draft_email" in names and "draft_email" not in done:
            return PlanStep("draft_email", {"subject": goal[:60], "body": goal})
        if history:
            last = history[-1]
            return PlanStep(answer=f"Done. {last['tool']} returned: {last['result']}")
        return PlanStep(answer=f"No tool needed. Answering directly: {goal}")

class OpenAICompatibleProvider:
    """Real provider interface (OpenAI-compatible chat completions).

    Key comes from the environment only; never hard-code secrets.
    Not exercised in tests.
    """
    name = "openai-compatible"
    def __init__(self, base_url: str | None = None, model: str = "gpt-4o-mini",
                 api_key_env: str = "LLM_API_KEY", timeout_s: float = 30.0):
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL",
                        "https://api.openai.com/v1")).rstrip("/")
        self.model = model; self.api_key_env = api_key_env
        self.timeout_s = timeout_s
    def plan(self, goal: str, history: list, tools: list) -> PlanStep:
        key = os.environ.get(self.api_key_env)
        if not key:
            raise RuntimeError(f"set {self.api_key_env} to use the real provider")
        payload = {"model": self.model, "messages": [
            {"role": "system", "content":
             "You are an agent. Reply with JSON only: "
             '{"tool": name|null, "arguments": {...}, "answer": string|null}. '
             f"Tools: {json.dumps(tools)}"},
            {"role": "user", "content": f"Goal: {goal}\nHistory: {json.dumps(history)}"}],
            "temperature": 0}
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.loads(resp.read())
        parsed = json.loads(data["choices"][0]["message"]["content"])
        return PlanStep(parsed.get("tool"), parsed.get("arguments"),
                        parsed.get("answer"))
