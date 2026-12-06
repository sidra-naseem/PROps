"""Bug Investigation & Fix agent.

Deterministic: rank failures, localise suspect functions from tracebacks / test bodies.
LLM (1 call): root cause + corrected function. Output is a *proposal*; never applied here.
"""
from tools.code_index import locate_suspects

from llm import LLMError

from .base import Agent, AgentResult, AgentTask

FORMAT = ('Reply JSON: {"root_cause": "<one sentence>", "edits": [{"file": "<path>", "function": "<name>", '
          '"new_code": "<complete corrected function incl. decorators>"}]}\n'
          "Fix the application code, never the tests. Change as little as possible.")


class BugFixAgent(Agent):
    name = "bugfix"

    def run(self, task: AgentTask) -> AgentResult:
        failures = task.inputs.get("failures") or []
        if not failures:
            return AgentResult(self.name, "ok", "No failures to investigate")
        # most precise failure first = fewest suspect functions
        ranked = sorted(((len(s), i, f, s) for i, f in enumerate(failures) for s in [locate_suspects(self.sandbox, f)] if s),
                        key=lambda t: t[:2])
        if not ranked:
            return AgentResult(self.name, "needs_human",
                               f"Could not localise the code behind '{failures[0]['id']}' from its traceback")
        _, _, target, suspects = ranked[0]
        code = "\n".join(f"### {s['file']} :: {s['name']}\n```python\n{s['source']}\n```" for s in suspects)
        others = [f["id"].split("::")[-1] for f in failures if f is not target][:4]
        prompt = (f"TASK:bugfix\nFailing test: {target['id']}\nError: {target['message']}\n"
                  f"Traceback tail: {target['traceback'][-400:]}\n"
                  f"Other failing tests ({len(failures) - 1}): {', '.join(others)}\n{code}\n")
        if task.feedback:
            prompt += f"PREVIOUS ATTEMPT FAILED: {task.feedback}\n"
        prompt += FORMAT
        try:
            resp = self.llm.json(self.system, prompt[: self.settings.max_prompt_chars])
        except LLMError as exc:
            return AgentResult(self.name, "needs_human", f"LLM unavailable: {exc}")
        result = self._propose(resp, "root_cause", allowed_prefix="calculator/")
        result.data.update(target=target["id"], root_cause=resp.get("root_cause", ""),
                           suspects=[f"{s['file']}::{s['name']}" for s in suspects])
        if result.status == "ok":
            result.summary = f"{resp.get('root_cause', 'Fix proposed')} (target: {target['id'].split('::')[-1]})"
        return result
