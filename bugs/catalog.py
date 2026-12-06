"""Reproducible bugs. Each bug is an exact text mutation of the calculator source.

`inject` swaps `good` -> `bad`; `restore` swaps back. The agents are never told which
bug is active: they must find it from failing tests. (The mock LLM uses this catalog
as its 'knowledge', see llm/mock.py.)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Bug:
    id: str
    file: str
    description: str
    good: str
    bad: str


BUGS = [
    Bug("div_zero", "calculator/operations.py", "Division by zero is not guarded (500 / ZeroDivisionError)",
        'def divide(a, b):\n    if b == 0:\n        raise CalcError("Division by zero is not allowed")\n    return _r(a / b)\n',
        'def divide(a, b):\n    return _r(a / b)\n'),
    Bug("percentage", "calculator/operations.py", "percentage() returns a*b instead of a*b/100",
        '    """Return b percent of a."""\n    return _r(a * b / 100)\n',
        '    """Return b percent of a."""\n    return _r(a * b)\n'),
    Bug("sqrt_negative", "calculator/operations.py", "sqrt() silently accepts negative numbers",
        '    if a < 0:\n        raise CalcError("Cannot take the square root of a negative number")\n    return _r(math.sqrt(a))\n',
        '    return _r(math.sqrt(abs(a)))\n'),
    Bug("float_precision", "calculator/operations.py", "add() leaks binary floating-point error (0.1+0.2)",
        'def add(a, b):\n    return _r(a + b)\n',
        'def add(a, b):\n    return a + b\n'),
    Bug("missing_input", "calculator/validation.py", "A missing operand is silently defaulted to 0",
        '        if key not in payload:\n            raise ValidationError(f"Missing operand \'{key}\'")\n',
        '        if key not in payload:\n            payload = {**payload, key: 0}\n'),
    Bug("wrong_type", "calculator/validation.py", "String/None/list operands are not rejected (500)",
        '    if isinstance(value, bool) or not isinstance(value, (int, float)):\n',
        '    if isinstance(value, bool):\n'),
    Bug("unknown_operation", "calculator/validation.py", "Unknown operation names crash with KeyError (500)",
        '    if not isinstance(op, str) or op not in OPERATIONS:\n',
        '    if not isinstance(op, str):\n'),
    Bug("malformed_json", "calculator/app.py", "Malformed JSON returns HTTP 500 instead of 400",
        '        return _error("Malformed or missing JSON body", 400)\n',
        '        return _error("Malformed or missing JSON body", 500)\n'),
    Bug("duplicate_history", "calculator/app.py", "Every calculation is written to history twice",
        '        saved = _record(app, op, operands, result)\n',
        '        _record(app, op, operands, result)\n        saved = _record(app, op, operands, result)\n'),
    Bug("db_failure", "calculator/app.py", "Database failures are not handled when saving history",
        '    except history.HistoryError:\n        log.exception("Could not save history")\n',
        '    except KeyError:\n        log.exception("Could not save history")\n'),
]
BY_ID = {b.id: b for b in BUGS}


def _path(root: Path, bug: Bug) -> Path:
    return Path(root) / bug.file


def status(bug: Bug, root: Path = ROOT) -> str:
    text = _path(root, bug).read_text(encoding="utf-8")
    if bug.bad in text:
        return "injected"
    return "clean" if bug.good in text else "unknown"


def _swap(bug: Bug, root: Path, src: str, dst: str) -> None:
    p = _path(root, bug)
    text = p.read_text(encoding="utf-8")
    if text.count(src) != 1:
        raise ValueError(f"Cannot apply '{bug.id}': expected exactly one match in {bug.file}")
    p.write_text(text.replace(src, dst), encoding="utf-8", newline="\n")


def inject(bug_id: str, root: Path = ROOT) -> None:
    bug = BY_ID[bug_id]
    if status(bug, root) == "injected":
        return
    _swap(bug, root, bug.good, bug.bad)


def restore(bug_id: str, root: Path = ROOT) -> None:
    bug = BY_ID[bug_id]
    if status(bug, root) != "injected":
        return
    _swap(bug, root, bug.bad, bug.good)


def restore_all(root: Path = ROOT) -> None:
    for bug in BUGS:
        restore(bug.id, root)
