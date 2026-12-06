"""Environment-based configuration (supports a simple .env file) and logging setup."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    llm_mode: str = "ollama"              # "ollama" | "mock"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_timeout: int = 240                # seconds per LLM call (CPU inference is slow)
    num_ctx: int = 2048                   # small context window = faster + less RAM
    max_output_tokens: int = 600
    max_prompt_chars: int = 4500          # hard cap on prompt size (~1.1k tokens)
    max_retries: int = 2                  # correction retries per fix
    max_agent_calls: int = 12             # global budget per task
    max_fix_rounds: int = 6               # distinct bugs fixed per task
    approval_timeout: int = 900           # seconds to wait for a human decision
    test_target: str = "tests/calc"       # tests that define "the app works"
    test_timeout: int = 120
    writable: tuple = ("calculator", "tests/calc")  # agents may only write here
    mock_bad_first: bool = False          # mock LLM: first patch is wrong (demos retry)
    ui_port: int = 5001

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        _load_dotenv(ROOT / ".env")
        values = {}
        for f in fields(cls):
            raw = os.environ.get(f.name.upper())
            if raw is None or f.name in ("root", "writable"):
                continue
            if f.type in ("int", int):
                values[f.name] = int(raw)
            elif f.type in ("bool", bool):
                values[f.name] = raw.lower() in ("1", "true", "yes", "on")
            else:
                values[f.name] = raw
        return replace(cls(), **{**values, **overrides})


def setup_logging(settings: Settings | None = None) -> None:
    settings = settings or Settings()
    log_dir = settings.root / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_dir / "agentic.log", encoding="utf-8")],
        force=True,
    )
