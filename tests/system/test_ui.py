"""The UI's approval gate, driven over HTTP exactly as a browser would."""
import time

import pytest

from bugs import catalog
from config import Settings
from llm.mock import MockLLM
from ui.app import create_ui


@pytest.fixture
def client(project):
    settings = Settings.from_env(root=project, llm_mode="mock", approval_timeout=30)
    return create_ui(settings, MockLLM()).test_client()


def wait_for(client, run_id, statuses, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        run = client.get(f"/api/runs/{run_id}").get_json()
        if run["status"] in statuses:
            return run
        time.sleep(0.2)
    raise AssertionError(f"timed out; last status {run['status']}")


def start(client, text):
    r = client.post("/api/runs", json={"request": text})
    assert r.status_code == 202
    return r.get_json()["id"]


def test_approve_flow_over_http(project, client):
    catalog.inject("percentage", project)
    rid = start(client, "fix the failing tests")
    run = wait_for(client, rid, {"awaiting_approval", "done", "failed"})
    assert run["status"] == "awaiting_approval" and run["pending_patch"] == "p" + run["pending_patch"][1:]
    assert "a * b / 100" in run["patches"][0]["diff"]
    assert client.get("/api/info").get_json()["busy"] is True
    assert client.post("/api/runs", json={"request": "again"}).status_code == 409           # one run at a time
    assert client.post("/api/bugs/div_zero/inject").status_code == 409                       # no code changes mid-run
    assert client.post(f"/api/runs/{rid}/decision", json={"patch_id": "nope", "approved": True}).status_code == 409
    assert client.post(f"/api/runs/{rid}/decision", json={"patch_id": run["pending_patch"], "approved": True}).status_code == 200
    run = wait_for(client, rid, {"done", "needs_human", "failed"})
    assert run["status"] == "done" and run["patches"][0]["status"] == "verified"
    assert any(r["id"] == rid for r in client.get("/api/runs").get_json()["runs"])


def test_reject_flow_over_http(project, client):
    catalog.inject("percentage", project)
    rid = start(client, "fix the failing tests")
    run = wait_for(client, rid, {"awaiting_approval"})
    client.post(f"/api/runs/{rid}/decision", json={"patch_id": run["pending_patch"], "approved": False})
    run = wait_for(client, rid, {"needs_human"})
    assert run["patches"][0]["status"] == "rejected"
    assert catalog.status(catalog.BY_ID["percentage"], project) == "injected"


def test_input_validation_and_bug_lab(client):
    assert client.post("/api/runs", json={"request": "  "}).status_code == 400
    assert client.post("/api/runs", data="{bad", content_type="application/json").status_code == 400
    assert client.get("/api/runs/..%2Fsecret").status_code == 404
    assert client.get("/api/runs/does-not-exist").status_code == 404
    assert client.post("/api/runs/x/decision", json={"approved": "yes"}).status_code == 400
    assert client.post("/api/bugs/div_zero/inject").status_code == 200
    states = {b["id"]: b["status"] for b in client.get("/api/bugs").get_json()["bugs"]}
    assert states["div_zero"] == "injected"
    assert client.post("/api/bugs/div_zero/restore").status_code == 200
    assert client.post("/api/bugs/nope/inject").status_code == 404
    assert client.get("/").status_code == 200
