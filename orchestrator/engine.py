"""The orchestrator: plan -> select -> delegate -> evaluate -> (approve/apply) -> verify ->
retry-or-stop. All control flow is plain Python; agents are called with structured tasks."""
from __future__ import annotations

import json
import logging

from agents import AgentResult, AgentTask, BugFixAgent, FeatureAgent, ReviewAgent
from tools.patching import Patcher
from tools.sandbox import Sandbox

from .context import TaskContext
from .planner import make_plan

log = logging.getLogger("orchestrator")


class NeedsHuman(Exception):
    """Stop the run: a person must decide / intervene."""


def _compact(data: dict) -> dict:
    return {"passed_ids": data["passed_ids"], "failed_ids": data["failed_ids"]}


def _brief(obj, limit=260) -> str:
    return json.dumps(obj, default=str)[:limit]


class Orchestrator:
    def __init__(self, settings, llm, approver):
        self.s, self.llm, self.approver = settings, llm, approver
        self.sandbox = Sandbox(settings.root, settings.writable)
        self.patcher = Patcher(self.sandbox)
        args = (settings, llm, self.sandbox, self.patcher)
        self.agents = {"test": ReviewAgent(*args), "bugfix": BugFixAgent(*args), "feature": FeatureAgent(*args)}

    # ---- entry point ----------------------------------------------------
    def run(self, request: str, ctx: TaskContext | None = None) -> TaskContext:
        ctx = ctx or TaskContext(request, self.s.root)
        ctx.save()
        try:
            intent, source, steps = make_plan(request, self.llm)
            ctx.set_plan(intent, source, steps)
            ctx.log("orchestrator", "human", "plan", f"Intent '{intent}' (decided by {source}); {len(steps)} step(s)")
            getattr(self, f"_flow_{intent}")(ctx)
        except NeedsHuman as exc:
            ctx.finish("needs_human", str(exc))
        except Exception as exc:  # never crash the host process
            log.exception("run failed")
            ctx.finish("failed", f"Unexpected error: {exc}")
        log.info("run %s -> %s: %s", ctx.id, ctx.status, ctx.result)
        return ctx

    # ---- delegation -----------------------------------------------------
    def _call(self, ctx, step: int, agent: str, goal: str, inputs: dict, attempt=1, feedback=None) -> AgentResult:
        if ctx.agent_calls >= self.s.max_agent_calls:
            raise NeedsHuman(f"Agent-call budget exhausted ({self.s.max_agent_calls}); stopping for human review")
        task = AgentTask(agent, goal, inputs, attempt, feedback)
        ctx.agent_calls += 1
        ctx.set_step(step, "running")
        ctx.log("orchestrator", agent, "task", goal, {**task.to_dict(), "inputs": _brief({k: v for k, v in inputs.items() if k != "before"})})
        before = self.llm.total_tokens()
        result = self.agents[agent].run(task)
        result.tokens = self.llm.total_tokens() - before
        ctx.tokens += result.tokens
        ctx.log(agent, "orchestrator", "result", result.summary, result.to_dict())
        if "total" in result.data:
            ctx.add_test_run(goal.split(":")[0], result.data)
        ctx.set_step(step, "done" if result.status == "ok" else "failed")
        return result

    def _test(self, ctx, step, goal, mode="run", before=None, patch=None) -> AgentResult:
        inputs = {"mode": mode}
        if before:
            inputs["before"] = _compact(before)
        if patch:
            inputs["patch"] = {"files": patch.files, "changed_lines": patch.changed_lines,
                               "modified_tests": [k for k, v in patch.originals.items() if k.startswith("tests/") and v is not None]}
        res = self._call(ctx, step, "test", goal, inputs)
        if res.status != "ok":
            raise NeedsHuman(res.summary)
        return res

    def _approve_and_apply(self, ctx, step, patch) -> None:
        ctx.upsert_patch(patch)
        ctx.set_step(step, "awaiting_approval")
        ctx.log("orchestrator", "human", "approval_request", f"Patch {patch.id}: {patch.summary} ({', '.join(patch.files)})")
        if not self.approver(ctx, patch):
            patch.status = "rejected"
            ctx.upsert_patch(patch)
            ctx.set_step(step, "rejected")
            ctx.log("human", "orchestrator", "decision", f"Patch {patch.id} rejected (or approval timed out)")
            raise NeedsHuman(f"Patch {patch.id} was not approved; nothing was changed")
        self.patcher.apply(patch)
        ctx.upsert_patch(patch)
        ctx.set_step(step, "done")
        ctx.log("human", "orchestrator", "decision", f"Patch {patch.id} approved and applied")

    def _verdict(self, kind: str, d: dict) -> str | None:
        """None = accept; otherwise the reason (fed back to the agent as feedback)."""
        if d["regressions"]:
            return f"Regression: previously passing tests now fail: {', '.join(i.split('::')[-1] for i in d['regressions'][:4])}"
        if d["new_failures"]:
            first = next((f for f in d["failures"] if f["id"] == d["new_failures"][0]), {})
            return (f"New failing tests: {', '.join(i.split('::')[-1] for i in d['new_failures'][:4])}. "
                    f"First error: {first.get('message', '')[:160]}")
        if not d["review"]["ok"]:
            return "Review blocked the patch: " + "; ".join(d["review"]["notes"])
        if kind == "bugfix" and not d["fixed"]:
            return f"No progress: the same tests still fail ({', '.join(i.split('::')[-1] for i in d['failed_ids'][:4])})"
        return None

    def _attempt_failed(self, ctx, retries: int, reason: str) -> int:
        retries += 1
        ctx.log("orchestrator", "orchestrator", "retry", f"Attempt failed ({retries}/{self.s.max_retries + 1}): {reason}")
        if retries > self.s.max_retries:
            raise NeedsHuman(f"Gave up after {retries} failed attempts. Last problem: {reason}")
        return retries

    # ---- flows ------------------------------------------------------------
    def _flow_test(self, ctx):
        res = self._test(ctx, 0, "Run the test suite")
        ctx.finish("done", res.summary)

    def _flow_bugfix(self, ctx):
        base = self._test(ctx, 0, "Reproduce: run the suite")
        before = base.data
        if not before["failures"]:
            ctx.finish("done", f"Nothing to fix: {base.summary}")
            return
        retries, feedback, rounds, fixed = 0, None, 0, []
        while before["failures"]:
            rounds += 1
            if rounds > self.s.max_fix_rounds + self.s.max_retries * self.s.max_fix_rounds:
                raise NeedsHuman("Too many fix rounds")
            res = self._call(ctx, 1, "bugfix", "Localise root cause and propose a patch",
                             {"failures": before["failures"]}, attempt=retries + 1, feedback=feedback)
            if res.status == "needs_human":
                raise NeedsHuman(res.summary)
            if res.status == "failed":
                retries = self._attempt_failed(ctx, retries, res.summary)
                feedback = res.summary
                continue
            patch = res.patch
            self._approve_and_apply(ctx, 2, patch)
            ver = self._test(ctx, 3, "Verify: re-run tests and review", "verify", before, patch)
            reason = self._verdict("bugfix", ver.data)
            if reason is None:
                patch.status = "verified"
                ctx.upsert_patch(patch)
                fixed.append(patch.id)
                before, retries, feedback = ver.data, 0, None
                continue
            self.patcher.rollback(patch)
            ctx.upsert_patch(patch)
            ctx.log("orchestrator", "human", "rollback", f"Patch {patch.id} rolled back: {reason}")
            retries = self._attempt_failed(ctx, retries, reason)
            feedback = reason
        ctx.finish("done", f"Fixed with {len(fixed)} patch(es) ({', '.join(fixed)}); "
                           f"{before['passed']}/{before['total']} tests pass")

    def _flow_feature(self, ctx):
        base = self._test(ctx, 0, "Baseline: record passing tests")
        before = base.data
        retries, feedback = 0, None
        while True:
            res = self._call(ctx, 1, "feature", "Inspect architecture and propose a patch",
                             {"request": ctx.request}, attempt=retries + 1, feedback=feedback)
            if res.status == "needs_human":
                raise NeedsHuman(res.summary)
            if res.status == "failed":
                retries = self._attempt_failed(ctx, retries, res.summary)
                feedback = res.summary
                continue
            patch = res.patch
            self._approve_and_apply(ctx, 2, patch)
            ver = self._test(ctx, 3, "Verify: new tests, regressions, review", "verify", before, patch)
            reason = self._verdict("feature", ver.data)
            if reason is None:
                patch.status = "verified"
                ctx.upsert_patch(patch)
                note = f" ({len(before['failures'])} tests were already failing before the change)" if before["failures"] else ""
                ctx.finish("done", f"Feature implemented via {patch.id}; {ver.data['passed']}/{ver.data['total']} tests pass{note}")
                return
            self.patcher.rollback(patch)
            ctx.upsert_patch(patch)
            ctx.log("orchestrator", "human", "rollback", f"Patch {patch.id} rolled back: {reason}")
            retries = self._attempt_failed(ctx, retries, reason)
            feedback = reason
