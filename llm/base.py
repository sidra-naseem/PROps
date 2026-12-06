"""One LLM interface shared by every agent (Ollama or mock)."""
from __future__ import annotations

import json
import re
import threading


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self):
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
        self._lock = threading.Lock()

    def total_tokens(self) -> int:
        return self.usage["prompt_tokens"] + self.usage["completion_tokens"]

    def _track(self, prompt_tokens: int, completion_tokens: int) -> None:
        with self._lock:
            self.usage["calls"] += 1
            self.usage["prompt_tokens"] += prompt_tokens
            self.usage["completion_tokens"] += completion_tokens

    def chat(self, system: str, prompt: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def json(self, system: str, prompt: str) -> dict:
        """Ask for a JSON object; tolerate prose/code fences around it."""
        raw = self.chat(system, prompt)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", raw, re.S)
            if not match:
                raise LLMError(f"Model did not return JSON: {raw[:120]!r}")
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError as exc:
                raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise LLMError("Model JSON was not an object")
        return data
