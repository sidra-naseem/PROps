"""Propose -> review -> apply -> rollback of code edits.

Three edit forms (all JSON-friendly, so a small LLM can produce them):
  {"file", "search", "replace"}        exact, unique text replacement
  {"file", "function", "new_code"}     replace a whole def (incl. decorators) by name
  {"file", "append"}                   add code at the end of an existing file
  {"file", "content"}                  create a new file (must not exist)
`prepare` computes everything in memory; nothing touches disk until `apply`.
"""
from __future__ import annotations

import ast
import difflib
import itertools
import textwrap
from dataclasses import dataclass, field

from .sandbox import Sandbox, SandboxError

MAX_EDITS = 6
_ids = itertools.count(1)


class PatchError(ValueError):
    pass


@dataclass
class Patch:
    id: str
    summary: str
    edits: list
    diff: str
    files: list
    changed_lines: int
    status: str = "proposed"  # proposed|applied|verified|rolled_back|rejected
    originals: dict = field(default_factory=dict, repr=False)
    new_texts: dict = field(default_factory=dict, repr=False)

    def to_dict(self) -> dict:
        return {"id": self.id, "summary": self.summary, "status": self.status, "files": self.files,
                "changed_lines": self.changed_lines, "diff": self.diff}


def _find_function(source: str, name: str):
    tree = ast.parse(source)
    hits = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    if len(hits) != 1:
        raise PatchError(f"Function '{name}' found {len(hits)} times (need exactly 1)")
    node = hits[0]
    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return start, node.end_lineno, node.col_offset


def _apply_one(key: str, current, edit: dict) -> str:
    if "content" in edit:
        if current is not None:
            raise PatchError(f"{key} already exists; use search/replace or function edits")
        return edit["content"]
    if current is None:
        raise PatchError(f"{key} does not exist")
    if "append" in edit:
        if not isinstance(edit["append"], str) or not edit["append"].strip():
            raise PatchError("'append' must be non-empty text")
        return current.rstrip("\n") + "\n\n\n" + edit["append"].strip("\n") + "\n"
    if "search" in edit:
        search = edit["search"]
        if not search or current.count(search) != 1:
            raise PatchError(f"'search' text must match exactly once in {key} (matched {current.count(search) if search else 0})")
        return current.replace(search, edit.get("replace", ""))
    if "function" in edit and "new_code" in edit:
        start, end, indent = _find_function(current, edit["function"])
        lines = current.split("\n")
        block = textwrap.indent(textwrap.dedent(edit["new_code"]).strip("\n"), " " * indent)
        return "\n".join(lines[: start - 1] + block.split("\n") + lines[end:])
    raise PatchError("Edit must contain one of: append | search+replace | function+new_code | content")


class Patcher:
    def __init__(self, sandbox: Sandbox):
        self.sandbox = sandbox

    def prepare(self, edits: list, summary: str = "") -> Patch:
        if not isinstance(edits, list) or not edits:
            raise PatchError("No edits proposed")
        if len(edits) > MAX_EDITS:
            raise PatchError(f"Too many edits ({len(edits)} > {MAX_EDITS})")
        originals, texts = {}, {}
        try:
            for e in edits:
                if not isinstance(e, dict):
                    raise PatchError("Each edit must be an object")
                path = self.sandbox.resolve(e.get("file"), write=True)
                key = self.sandbox.rel(path)
                if key not in texts:
                    originals[key] = path.read_text(encoding="utf-8") if path.exists() else None
                    texts[key] = originals[key]
                texts[key] = _apply_one(key, texts[key], e)
        except SandboxError as exc:
            raise PatchError(str(exc)) from exc
        diff, changed = [], 0
        for key, new in texts.items():
            if key.endswith(".py"):
                try:
                    ast.parse(new)
                except SyntaxError as exc:
                    raise PatchError(f"Patch would create a syntax error in {key}: {exc.msg} (line {exc.lineno})") from exc
            old = originals[key] or ""
            for line in difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{key}", f"b/{key}", lineterm=""):
                diff.append(line)
                changed += line[:1] in "+-" and not line.startswith(("+++", "---"))
        if not changed:
            raise PatchError("Patch changes nothing")
        return Patch(f"p{next(_ids)}", summary[:200], edits, "\n".join(diff), sorted(texts), changed,
                     originals=originals, new_texts=texts)

    def apply(self, patch: Patch) -> None:
        for key, text in patch.new_texts.items():
            self.sandbox.write(key, text)
        patch.status = "applied"

    def rollback(self, patch: Patch) -> None:
        for key, old in patch.originals.items():
            if old is None:
                self.sandbox.delete(key)
            else:
                self.sandbox.write(key, old)
        patch.status = "rolled_back"
