"""End-to-end agentic workflows using the mock LLM and real pytest runs."""
import pytest

from bugs import catalog
from llm.mock import MockLLM


def read(project, rel):
    return (project / rel).read_text(encoding="utf-8")


def senders(ctx):
    return [(m["from"], m["to"], m["kind"]) for m in ctx.messages]


def test_all_green_means_nothing_to_fix(make_orch):
    ctx = make_orch().run("fix the failing tests")
    assert ctx.status == "done" and "Nothing to fix" in ctx.result
    assert ctx.patches == [] and ctx.tokens == 0


def test_bugfix_end_to_end(project, make_orch):
    original = read(project, "calculator/operations.py")
    catalog.inject("div_zero", project)
    ctx = make_orch().run("Division by zero returns a 500 error, please fix")
    assert ctx.intent == "bugfix" and ctx.plan_source == "rules"
    assert ctx.status == "done", ctx.result
    assert read(project, "calculator/operations.py") == original
    assert [p["status"] for p in ctx.patches] == ["verified"]
    assert ("orchestrator", "bugfix", "task") in senders(ctx) and ("bugfix", "orchestrator", "result") in senders(ctx)
    assert ctx.test_runs[-1]["failed"] == 0 and ctx.agent_calls == 3


@pytest.mark.parametrize("bug_id", [b.id for b in catalog.BUGS])
def test_every_catalogued_bug_is_found_and_fixed(project, make_orch, bug_id):
    catalog.inject(bug_id, project)
    ctx = make_orch().run("fix the failing tests")
    assert ctx.status == "done", ctx.result
    assert catalog.status(catalog.BY_ID[bug_id], project) == "clean"


def test_multiple_bugs_fixed_in_rounds(project, make_orch):
    for b in ("percentage", "sqrt_negative", "malformed_json"):
        catalog.inject(b, project)
    ctx = make_orch().run("fix the failing tests")
    assert ctx.status == "done", ctx.result
    assert [p["status"] for p in ctx.patches] == ["verified"] * 3


def test_wrong_first_patch_is_rolled_back_then_retried(project, make_orch):
    catalog.inject("percentage", project)
    ctx = make_orch(MockLLM(bad_first=True)).run("fix the failing tests")
    assert ctx.status == "done", ctx.result
    assert [p["status"] for p in ctx.patches] == ["rolled_back", "verified"]
    assert any(m["kind"] == "retry" for m in ctx.messages)
    assert any(m["kind"] == "rollback" for m in ctx.messages)


def test_retries_are_bounded_then_human_is_needed(project, make_orch):
    catalog.inject("percentage", project)
    ctx = make_orch(MockLLM(always_bad=True), max_retries=1).run("fix the failing tests")
    assert ctx.status == "needs_human" and "Gave up after 2" in ctx.result
    assert [p["status"] for p in ctx.patches] == ["rolled_back", "rolled_back"]
    assert catalog.status(catalog.BY_ID["percentage"], project) == "injected"  # file left as found


def test_rejected_patch_changes_nothing(project, make_orch):
    catalog.inject("div_zero", project)
    before = read(project, "calculator/operations.py")
    ctx = make_orch(approver=lambda c, p: False).run("fix the failing tests")
    assert ctx.status == "needs_human" and "not approved" in ctx.result
    assert ctx.patches[0]["status"] == "rejected"
    assert read(project, "calculator/operations.py") == before


def test_unknown_defect_needs_human(project, make_orch):
    (project / "calculator" / "operations.py").write_text(
        read(project, "calculator/operations.py").replace("return _r(a - b)", "return _r(a - b - 1)"), encoding="utf-8")
    ctx = make_orch().run("fix the failing tests")  # mock only knows catalogued bugs
    assert ctx.status == "needs_human"


def test_feature_modulo(project, make_orch):
    ctx = make_orch().run("Add a modulo operation")
    assert ctx.intent == "feature" and ctx.status == "done", ctx.result
    assert "def modulo" in read(project, "calculator/operations.py")
    assert (project / "tests/calc/test_modulo.py").exists()
    assert ctx.test_runs[-1]["failed"] == 0


def test_feature_regression_is_detected_and_retried(project, make_orch):
    ctx = make_orch(MockLLM(bad_first=True)).run("Add a modulo operation")
    assert ctx.status == "done", ctx.result
    assert [p["status"] for p in ctx.patches] == ["rolled_back", "verified"]
    retry = next(m for m in ctx.messages if m["kind"] == "retry")
    assert "Regression" in retry["text"] and "test_basic_arithmetic" in retry["text"]
    assert "a + b" not in read(project, "calculator/operations.py").split("def subtract")[1].split("def multiply")[0]


def test_feature_unknown_request_needs_human(make_orch):
    ctx = make_orch().run("Add a quaternion transform")
    assert ctx.status == "needs_human"


def test_run_tests_only(make_orch):
    ctx = make_orch().run("run the tests")
    assert ctx.intent == "test" and ctx.status == "done" and ctx.agent_calls == 1


def test_agent_call_budget_is_enforced(project, make_orch):
    catalog.inject("percentage", project)
    ctx = make_orch(max_agent_calls=2).run("fix the failing tests")
    assert ctx.status == "needs_human" and "budget" in ctx.result


def test_state_is_persisted_as_json(project, make_orch):
    import json
    ctx = make_orch().run("run the tests")
    saved = json.loads((project / ".agent_state" / "runs" / f"{ctx.id}.json").read_text())
    assert saved["status"] == "done" and saved["plan"][0]["agent"] == "test"
