"""Control UI for the orchestrator (Flask, port 5001): submit requests, watch the plan and
agent traffic, review diffs, approve/reject patches, see tests and history."""
import json
import logging
import re
import threading

from flask import Flask, jsonify, render_template, request

from bugs import catalog
from config import Settings, setup_logging
from llm import get_llm
from orchestrator import ApprovalGate, Orchestrator, TaskContext

log = logging.getLogger("ui")
RUN_ID = re.compile(r"^[\w-]+$")


def create_ui(settings: Settings | None = None, llm=None) -> Flask:
    settings = settings or Settings.from_env()
    llm = llm or get_llm(settings)
    gate = ApprovalGate(settings.approval_timeout)
    orch = Orchestrator(settings, llm, gate)
    runs_dir = settings.root / ".agent_state" / "runs"
    state = {"thread": None, "ctx": None}
    app = Flask(__name__)

    def busy() -> bool:
        return state["thread"] is not None and state["thread"].is_alive()

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/info")
    def info():
        return jsonify({"mode": settings.llm_mode, "model": settings.ollama_model if settings.llm_mode == "ollama" else "mock",
                        "usage": llm.usage, "busy": busy(), "max_retries": settings.max_retries,
                        "max_agent_calls": settings.max_agent_calls})

    @app.post("/api/runs")
    def start_run():
        body = request.get_json(silent=True) or {}
        text = str(body.get("request", "")).strip()
        if not text or len(text) > 500:
            return jsonify({"error": "Request must be 1-500 characters"}), 400
        if busy():
            return jsonify({"error": "A run is already in progress"}), 409
        ctx = TaskContext(text, settings.root)
        ctx.save()
        state["ctx"] = ctx
        state["thread"] = threading.Thread(target=orch.run, args=(text, ctx), daemon=True)
        state["thread"].start()
        return jsonify({"id": ctx.id}), 202

    @app.get("/api/runs")
    def list_runs():
        out = []
        for f in sorted(runs_dir.glob("*.json"), reverse=True)[:30] if runs_dir.exists() else []:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                out.append({k: d.get(k) for k in ("id", "request", "status", "intent", "tokens", "agent_calls")})
            except (OSError, ValueError):
                continue  # file being rewritten; skip this poll
        return jsonify({"runs": out})

    @app.get("/api/runs/<run_id>")
    def get_run(run_id):
        live = state["ctx"]
        if live is not None and live.id == run_id:  # active/most recent run: serve from memory
            return jsonify(live.to_dict())
        path = runs_dir / f"{run_id}.json"
        if not RUN_ID.match(run_id) or not path.exists():
            return jsonify({"error": "Unknown run"}), 404
        try:
            return app.response_class(path.read_text(encoding="utf-8"), mimetype="application/json")
        except OSError:
            return jsonify({"error": "Run is being updated, retry"}), 503

    @app.post("/api/runs/<run_id>/decision")
    def decision(run_id):
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("approved"), bool) or not isinstance(body.get("patch_id"), str):
            return jsonify({"error": "Need 'patch_id' (string) and 'approved' (boolean)"}), 400
        if not gate.decide(run_id, body["patch_id"], body["approved"]):
            return jsonify({"error": "No matching patch is waiting for approval"}), 409
        return jsonify({"ok": True})

    @app.get("/api/bugs")
    def bugs():
        return jsonify({"bugs": [{"id": b.id, "description": b.description, "status": catalog.status(b, settings.root)}
                                 for b in catalog.BUGS]})

    @app.post("/api/bugs/<bug_id>/<action>")
    def bug_action(bug_id, action):
        if bug_id not in catalog.BY_ID or action not in ("inject", "restore"):
            return jsonify({"error": "Unknown bug or action"}), 404
        if busy():
            return jsonify({"error": "Cannot change code while a run is in progress"}), 409
        getattr(catalog, action)(bug_id, settings.root)
        return jsonify({"ok": True})

    return app


if __name__ == "__main__":
    cfg = Settings.from_env()
    setup_logging(cfg)
    log.info("UI on http://127.0.0.1:%s (llm=%s)", cfg.ui_port, cfg.llm_mode)
    create_ui(cfg).run(host="127.0.0.1", port=cfg.ui_port, threaded=True)
