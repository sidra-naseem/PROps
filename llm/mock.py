"""Deterministic mock LLM: lets the whole agent pipeline run without a model.

It 'knows' the bug catalog (finds a known buggy snippet inside the prompt code and
returns the reverse patch) and two canned features. It only sees what the agent put
in the prompt, so code localisation by the agents is genuinely exercised.

bad_first : the first answer to each task is a wrong patch (exercises retry paths)
always_bad: every answer is wrong (exercises retry exhaustion)
"""
import json
import re

from bugs.catalog import BUGS

from .base import LLM

MODULO_TEST = '''import pytest

from calculator.operations import CalcError, compute, modulo


def test_modulo_basic():
    assert modulo(10, 3) == 1
    assert compute("modulo", 7.5, 2) == 1.5


def test_modulo_by_zero_raises():
    with pytest.raises(CalcError):
        modulo(5, 0)
'''

ABS_TEST = '''from calculator.operations import absolute, compute


def test_absolute():
    assert absolute(-3.5) == 3.5
    assert compute("absolute", 4) == 4
'''

FEATURES = {
    "modulo": (
        "def modulo(a, b):\n    if b == 0:\n        raise CalcError(\"Modulo by zero is not allowed\")\n    return _r(a % b)\n\n\n",
        '    "modulo": modulo,\n', "tests/calc/test_modulo.py", MODULO_TEST),
    "absolute": (
        "def absolute(a):\n    return _r(abs(a))\n\n\n",
        '    "absolute": absolute,\n', "tests/calc/test_absolute.py", ABS_TEST),
}


class MockLLM(LLM):
    def __init__(self, bad_first: bool = False, always_bad: bool = False):
        super().__init__()
        self.bad_first, self.always_bad = bad_first, always_bad

    def chat(self, system: str, prompt: str) -> str:
        self._track(len(system + prompt) // 4, 120)
        if "TASK:classify" in prompt:
            return json.dumps({"intent": "test"})
        if "TASK:bugfix" in prompt:
            return json.dumps(self._bugfix(prompt))
        if "TASK:feature" in prompt:
            return json.dumps(self._feature(prompt))
        return json.dumps({})

    def _wrong(self, prompt: str) -> bool:
        return self.always_bad or (self.bad_first and "PREVIOUS ATTEMPT" not in prompt)

    def _bugfix(self, prompt: str) -> dict:
        for bug in BUGS:
            if bug.bad in prompt:
                new = bug.bad.rstrip("\n") + "  # attempted fix\n" if self._wrong(prompt) else bug.good
                return {"root_cause": bug.description,
                        "edits": [{"file": bug.file, "search": bug.bad, "replace": new}]}
        return {"root_cause": "Could not identify a known defect in the supplied code", "edits": []}

    def _feature(self, prompt: str) -> dict:
        request = prompt.split("REQUEST:", 1)[-1].split("\n", 1)[0].lower()
        key = "modulo" if re.search(r"modulo|remainder|mod\b", request) else \
              "absolute" if re.search(r"absolute|\babs\b", request) else None
        if not key:
            return {"summary": "Mock LLM only knows: modulo, absolute", "edits": []}
        func, entry, test_path, test_src = FEATURES[key]
        edits = [{"file": "calculator/operations.py", "search": "OPERATIONS = {\n",
                  "replace": func + "OPERATIONS = {\n" + entry},
                 {"file": test_path, "content": test_src}]
        if self._wrong(prompt):  # a 'feature' that quietly breaks existing behaviour
            edits.insert(1, {"file": "calculator/operations.py", "search": "    return _r(a - b)\n",
                             "replace": "    return _r(a + b)\n"})
        return {"summary": f"Add {key} operation and tests", "edits": edits}
