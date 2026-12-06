"""Deterministic code inspection: project summary and failure -> suspect-function localisation.

This is the 'use Python, not the LLM, wherever possible' part: the LLM only ever sees the
few functions that the traceback / failing test point at, never the whole code base.
"""
from __future__ import annotations

import ast
import re

APP_DIR = "calculator"
FRAME = re.compile(r"^\s*([\w./\\:-]+\.py):(\d+): in (\S+)", re.M)
URL = re.compile(r"[\"'](/api/[\w/]*)[\"']")
SUSPECT_BUDGET = 2600  # chars of source per prompt


def _py_files(sandbox, folder):
    base = sandbox.resolve(folder)
    return sorted(sandbox.rel(p) for p in base.rglob("*.py") if "__pycache__" not in p.parts) if base.exists() else []


def _defs(sandbox, rel):
    """Yield (name, source, node) for leaf functions (those without nested defs)."""
    src = sandbox.read(rel)
    lines = src.split("\n")
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(n is not node and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(node)):
                continue
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            yield node.name, "\n".join(lines[start - 1: node.end_lineno]), node


def project_summary(sandbox) -> str:
    out = []
    for rel in _py_files(sandbox, APP_DIR):
        src = sandbox.read(rel)
        names = [n.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
        out.append(f"{rel}: {', '.join(names) or '(no functions)'}")
    out.append("tests: " + ", ".join(p.split("/")[-1] for p in _py_files(sandbox, "tests/calc")))
    return "\n".join(out)


def _index(sandbox):
    idx = {}
    for rel in _py_files(sandbox, APP_DIR):
        for name, src, node in _defs(sandbox, rel):
            idx.setdefault(name, {"file": rel, "name": name, "source": src, "node": node})
    return idx


def _called(node):
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name and name not in out:
                out.append(name)
    return out


def _norm(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def locate_suspects(sandbox, failure: dict) -> list[dict]:
    """Return [{file, name, source}] ordered by relevance for one failing test."""
    idx = _index(sandbox)
    tb = failure.get("traceback", "")
    frames = [(_norm(f), n) for f, _, n in FRAME.findall(tb)]
    picked: list[str] = []

    def add(name):
        if name in idx and name not in picked:
            picked.append(name)

    for f, name in reversed(frames):  # deepest application frame first
        if f.startswith(APP_DIR + "/"):
            add(name)
    if not picked:  # assertion failed inside the test: inspect what the test calls
        test_frame = next(((f, n) for f, n in frames if f.startswith("tests/")), None)
        test_name = test_frame[1] if test_frame else failure["id"].split("::")[-1].split("[")[0]
        test_file = test_frame[0] if test_frame else failure["id"].split("::")[0].replace(".", "/") + ".py"
        try:
            tests = {n: (s, node) for n, s, node in _defs(sandbox, test_file)}
        except (OSError, SyntaxError):
            tests = {}
        if test_name in tests:
            tsrc, tnode = tests[test_name]
            for helper in _called(tnode):  # follow helpers defined in the same test file (e.g. calc())
                if helper in tests and helper != test_name:
                    tsrc += "\n" + tests[helper][0]
                    tnode_calls = _called(tests[helper][1])
                    for name in tnode_calls:
                        add(name)
            for name in _called(tnode):
                add(name)
            for url in URL.findall(tsrc):  # API test: the route handler + what it calls
                for entry in list(idx.values()):
                    if any(url in (ast.unparse(d) if hasattr(ast, "unparse") else "") for d in entry["node"].decorator_list):
                        add(entry["name"])
                        for callee in _called(entry["node"]):
                            add(callee)
    out, used = [], 0
    for name in picked:
        e = idx[name]
        if out and used + len(e["source"]) > SUSPECT_BUDGET:
            break
        out.append({"file": e["file"], "name": name, "source": e["source"]})
        used += len(e["source"])
    return out


def read_files(sandbox, rels, budget):
    """Whole files, clipped to a total char budget."""
    chunks, used = [], 0
    for rel in rels:
        if not sandbox.exists(rel):
            continue
        text = sandbox.read(rel)
        if used + len(text) > budget:
            text = text[: max(0, budget - used)] + "\n# ...truncated"
        chunks.append((rel, text))
        used += len(text)
    return chunks
