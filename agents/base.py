"""Structured agent contract. Agents never talk to each other: they receive an
AgentTask from the orchestrator and return an AgentResult, nothing else."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentTask:
    agent: str
    goal: str
    inputs: dict = field(default_factory=dict)
    attempt: int = 1
    feedback: str | None = None  # why the previous attempt was rejected

    def to_dict(self) -> dict:
        return {"agent": self.agent, "goal": self.goal, "attempt": self.attempt,
                "feedback": self.feedback, "input_keys": sorted(self.inputs)}


@dataclass
class AgentResult:
    agent: str
    status: str            # ok | failed | needs_human
    summary: str
    data: dict = field(default_factory=dict)
    retryable: bool = False
    patch: Any = None      # a tools.patching.Patch proposal (never applied by the agent)
    tokens: int = 0

    def to_dict(self) -> dict:
        return {"agent": self.agent, "status": self.status, "summary": self.summary,
                "retryable": self.retryable, "tokens": self.tokens,
                "patch": self.patch.id if self.patch else None}


class Agent:
    name = "agent"
    system = "You are a precise Python engineer. Reply with one JSON object and nothing else."

    def __init__(self, settings, llm, sandbox, patcher):
        self.settings, self.llm, self.sandbox, self.patcher = settings, llm, sandbox, patcher

    def run(self, task: AgentTask) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError

    def _fail(self, summary: str, retryable: bool = False) -> AgentResult:
        return AgentResult(self.name, "failed", summary, retryable=retryable)

    def _propose(self, resp: dict, summary_key: str, allowed_prefix: str | None = None) -> AgentResult:
        """Turn an LLM JSON answer into a validated Patch proposal (nothing is written)."""
        from tools.patching import PatchError

        edits = resp.get("edits")
        if not isinstance(edits, list) or not edits:
            return self._fail(f"Model proposed no edits: {resp.get(summary_key, '')[:120]}", retryable=True)
        if allowed_prefix and any(not str(e.get("file", "")).startswith(allowed_prefix) for e in edits if isinstance(e, dict)):
            return self._fail(f"Edits must stay under '{allowed_prefix}' (fix the application, not the tests)", retryable=True)
        try:
            patch = self.patcher.prepare(edits, str(resp.get(summary_key, "")))
        except PatchError as exc:
            return self._fail(f"Invalid patch: {exc}", retryable=True)
        return AgentResult(self.name, "ok", patch.summary or "Patch proposed", {"files": patch.files}, patch=patch)
