"""Shared execution context & task state. Persisted as JSON after every change so the UI
(and you) can inspect a run at any moment."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger("context")


class TaskContext:
    def __init__(self, request: str, root, run_id: str | None = None):
        self.id = run_id or f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
        self.request = request
        self.status = "planning"  # planning|running|awaiting_approval|done|needs_human|failed
        self.intent = None
        self.plan_source = None
        self.plan: list[dict] = []
        self.messages: list[dict] = []
        self.patches: list[dict] = []
        self.test_runs: list[dict] = []
        self.agent_calls = 0
        self.tokens = 0
        self.result = ""
        self.pending_patch = None
        self.created = time.time()
        self._lock = threading.RLock()
        self._path = Path(root) / ".agent_state" / "runs" / f"{self.id}.json"

    def to_dict(self) -> dict:
        with self._lock:
            return {k: v for k, v in self.__dict__.items() if not k.startswith("_")} | {"updated": time.time()}

    def save(self) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.to_dict(), default=str), encoding="utf-8")
            for attempt in range(8):  # Windows: replace fails while a reader has the file open
                try:
                    os.replace(tmp, self._path)
                    return
                except PermissionError:
                    time.sleep(0.05 * (attempt + 1))
            log.warning("could not persist %s (kept in memory)", self._path.name)

    # -- mutators (each one persists) ------------------------------------
    def log(self, sender: str, recipient: str, kind: str, text: str, data: dict | None = None) -> None:
        with self._lock:
            self.messages.append({"t": round(time.time() - self.created, 1), "from": sender, "to": recipient,
                                  "kind": kind, "text": text, "data": data or {}})
            self.save()

    def set_plan(self, intent: str, source: str, steps: list[dict]) -> None:
        with self._lock:
            self.intent, self.plan_source, self.plan, self.status = intent, source, steps, "running"
            self.save()

    def set_step(self, index: int, status: str) -> None:
        with self._lock:
            self.plan[index]["status"] = status
            self.save()

    def upsert_patch(self, patch) -> None:
        with self._lock:
            d = patch.to_dict()
            for i, p in enumerate(self.patches):
                if p["id"] == d["id"]:
                    self.patches[i] = d
                    break
            else:
                self.patches.append(d)
            self.save()

    def add_test_run(self, label: str, data: dict) -> None:
        with self._lock:
            self.test_runs.append({"label": label, "total": data.get("total", 0), "passed": data.get("passed", 0),
                                   "failed": data.get("failed", 0),
                                   "failures": [{"id": f["id"], "message": f["message"]} for f in data.get("failures", [])[:12]],
                                   "regressions": data.get("regressions", []), "fixed": data.get("fixed", [])})
            self.save()

    def set_pending(self, patch_id: str | None) -> None:
        with self._lock:
            self.pending_patch = patch_id
            self.status = "awaiting_approval" if patch_id else "running"
            self.save()

    def finish(self, status: str, result: str) -> None:
        with self._lock:
            self.status, self.result, self.pending_patch = status, result, None
            self.save()
