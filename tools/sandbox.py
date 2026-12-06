"""Filesystem + command confinement. Every agent action goes through this class."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger("sandbox")

# The only command shapes agents may run (always without a shell).
ALLOWED_MODULES = ("pytest", "py_compile")


class SandboxError(PermissionError):
    pass


class Sandbox:
    def __init__(self, root, writable=("calculator", "tests/calc")):
        self.root = Path(root).resolve()
        self.writable = tuple(w.strip("/") for w in writable)

    def resolve(self, rel: str, write: bool = False) -> Path:
        if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
            raise SandboxError(f"Invalid path: {rel!r}")
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root):
            raise SandboxError(f"Path escapes the project directory: {rel}")
        if write:
            key = path.relative_to(self.root).as_posix()
            if not any(key == w or key.startswith(w + "/") for w in self.writable):
                raise SandboxError(f"Writes are only allowed under {', '.join(self.writable)}: {rel}")
        return path

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.root).as_posix()

    def exists(self, rel: str) -> bool:
        return self.resolve(rel).exists()

    def read(self, rel: str) -> str:
        return self.resolve(rel).read_text(encoding="utf-8")

    def write(self, rel: str, text: str) -> None:
        path = self.resolve(rel, write=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def delete(self, rel: str) -> None:
        self.resolve(rel, write=True).unlink(missing_ok=True)

    def run(self, args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
        """Run `python -m pytest|py_compile ...` inside the project root."""
        if len(args) < 2 or args[0] != "-m" or args[1] not in ALLOWED_MODULES:
            raise SandboxError(f"Command not allowed: {args[:2]}")
        for a in args[2:]:
            if not a.startswith("-"):
                self.resolve(a)  # positional args must be paths inside the project
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        log.info("run: python %s", " ".join(args))
        return subprocess.run([sys.executable, *args], cwd=self.root, capture_output=True, text=True,
                              timeout=timeout, env=env)
