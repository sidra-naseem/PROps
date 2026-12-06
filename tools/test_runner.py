"""Run pytest and return *structured* results (deterministic; no LLM involved)."""
from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET

JUNIT = ".agent_state/junit.xml"


def run_tests(sandbox, target: str, timeout: int = 120) -> dict:
    xml_path = sandbox.root / JUNIT
    xml_path.parent.mkdir(exist_ok=True)
    xml_path.unlink(missing_ok=True)
    try:
        proc = sandbox.run(["-m", "pytest", target, "-q", "--tb=short", f"--junitxml={JUNIT}"], timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"crashed": True, "output": f"pytest timed out after {timeout}s", "failures": [],
                "passed_ids": [], "failed_ids": [], "total": 0, "passed": 0, "failed": 0}
    if not xml_path.exists():
        return {"crashed": True, "output": (proc.stdout + proc.stderr)[-800:], "failures": [],
                "passed_ids": [], "failed_ids": [], "total": 0, "passed": 0, "failed": 0}
    passed_ids, failures = [], []
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        tid = f"{case.get('classname')}::{case.get('name')}"
        bad = case.find("failure")
        if bad is None:
            bad = case.find("error")
        if bad is not None:
            failures.append({"id": tid, "message": (bad.get("message") or "")[:300],
                             "traceback": (bad.text or "")[-1500:]})
        elif case.find("skipped") is None:
            passed_ids.append(tid)
    return {"crashed": False, "total": len(passed_ids) + len(failures), "passed": len(passed_ids),
            "failed": len(failures), "failures": failures, "passed_ids": passed_ids,
            "failed_ids": [f["id"] for f in failures]}
