"""Ollama client. One local model, temperature 0, small context, bounded output."""
import logging

import requests

from .base import LLM, LLMError

log = logging.getLogger("llm.ollama")


class OllamaLLM(LLM):
    def __init__(self, settings):
        super().__init__()
        self.s = settings

    def chat(self, system: str, prompt: str) -> str:
        body = {
            "model": self.s.ollama_model,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"temperature": 0, "num_ctx": self.s.num_ctx, "num_predict": self.s.max_output_tokens},
        }
        try:
            r = requests.post(f"{self.s.ollama_url}/api/chat", json=body, timeout=self.s.llm_timeout)
            r.raise_for_status()
            data = r.json()
        except requests.ConnectionError as exc:
            raise LLMError(f"Cannot reach Ollama at {self.s.ollama_url} (is `ollama serve` running?)") from exc
        except requests.Timeout as exc:
            raise LLMError(f"Ollama timed out after {self.s.llm_timeout}s") from exc
        except (requests.RequestException, ValueError) as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        self._track(data.get("prompt_eval_count", 0), data.get("eval_count", 0))
        log.info("LLM call: %s prompt tok, %s completion tok", data.get("prompt_eval_count"), data.get("eval_count"))
        return data.get("message", {}).get("content", "")
