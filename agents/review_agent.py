"""Testing & Code Review agent. Fully deterministic: runs pytest, diffs results against a
baseline to detect regressions, and sanity-reviews the applied patch. No LLM tokens used."""
from tools.test_runner import run_tests

from .base import Agent, AgentResult, AgentTask

MAX_REVIEW_LINES = 80


class ReviewAgent(Agent):
    name = "test"

    def run(self, task: AgentTask) -> AgentResult:
        res = run_tests(self.sandbox, self.settings.test_target, self.settings.test_timeout)
        if res["crashed"]:
            return AgentResult(self.name, "failed", f"Test suite could not run: {res['output'][-200:]}",
                               {"crashed": True, "failures": [], "passed_ids": [], "failed_ids": []})
        data = {k: res[k] for k in ("total", "passed", "failed", "failures", "passed_ids", "failed_ids")}
        data["crashed"] = False
        summary = f"{res['passed']}/{res['total']} tests pass"
        if task.inputs.get("mode") == "verify":
            before = task.inputs["before"]
            now_failed = set(res["failed_ids"])
            data["regressions"] = sorted(set(before["passed_ids"]) & now_failed)
            data["new_failures"] = sorted(now_failed - set(before["failed_ids"]))
            data["fixed"] = sorted(set(before["failed_ids"]) - now_failed)
            data["review"] = self._review(task.inputs.get("patch") or {})
            summary += (f"; fixed {len(data['fixed'])}, regressions {len(data['regressions'])}, "
                        f"new failures {len(data['new_failures'])}; review {'ok' if data['review']['ok'] else 'BLOCKED'}")
        elif res["failed"]:
            summary += f"; failing: {', '.join(i.split('::')[-1] for i in res['failed_ids'][:5])}"
        return AgentResult(self.name, "ok", summary, data)

    @staticmethod
    def _review(patch: dict) -> dict:
        notes, ok = [], True
        if patch.get("modified_tests"):
            ok = False
            notes.append(f"modifies existing tests: {patch['modified_tests']}")
        if patch.get("changed_lines", 0) > MAX_REVIEW_LINES:
            notes.append(f"large patch ({patch['changed_lines']} changed lines)")
        return {"ok": ok, "notes": notes or ["no issues found"]}
