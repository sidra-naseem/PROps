"""Feature Development agent: inspects the architecture, then proposes a patch (1 LLM call)."""
import re

from tools.code_index import project_summary, read_files

from llm import LLMError

from .base import Agent, AgentResult, AgentTask

FORMAT = (
    'Reply JSON: {"summary": "<one line>", "edits": [<edit>, ...]} where each <edit> is one of:\n'
    '{"file": "calculator/operations.py", "append": "<new code added at the end of the file>"}\n'
    '{"file": "<path>", "search": "<exact unique existing text>", "replace": "<new text>"}\n'
    '{"file": "<path>", "function": "<existing def name>", "new_code": "<complete def>"}\n'
    '{"file": "tests/calc/test_<feature>.py", "content": "<complete new pytest file>"}\n'
    "To add an operation: append its def to calculator/operations.py followed by the line "
    'OPERATIONS["<name>"] = <name>. Also add a pytest file. Do not change existing behaviour.')

# which files are worth showing for which kind of request
FILE_HINTS = [(r"endpoint|route|api|http|status", "calculator/app.py"),
              (r"validat|input|type", "calculator/validation.py"),
              (r"history|database|sqlite|db", "calculator/history.py")]


class FeatureAgent(Agent):
    name = "feature"

    def run(self, task: AgentTask) -> AgentResult:
        request = " ".join(str(task.inputs.get("request", "")).split())
        files = ["calculator/operations.py"] + [f for pat, f in FILE_HINTS if re.search(pat, request, re.I)]
        shown = "\n".join(f"### {rel}\n```python\n{text}\n```"
                          for rel, text in read_files(self.sandbox, files[:3], self.settings.max_prompt_chars - 1500))
        prompt = (f"TASK:feature\nREQUEST: {request}\nProject files and functions:\n{project_summary(self.sandbox)}\n"
                  f"{shown}\n")
        if task.feedback:
            prompt += f"PREVIOUS ATTEMPT FAILED: {task.feedback}\n"
        prompt += FORMAT
        try:
            resp = self.llm.json(self.system, prompt)
        except LLMError as exc:
            return AgentResult(self.name, "needs_human", f"LLM unavailable: {exc}")
        result = self._propose(resp, "summary", allowed_prefix=None)
        if result.status == "failed" and not resp.get("edits"):
            return AgentResult(self.name, "needs_human", f"Cannot implement this request: {resp.get('summary', 'no edits')}")
        return result
