import shutil
from pathlib import Path

import pytest

from config import Settings
from llm.mock import MockLLM
from orchestrator import Orchestrator, auto_approve

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path):
    """An isolated copy of the calculator + its tests the agents may modify."""
    root = tmp_path / "proj"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "data")
    shutil.copytree(REPO / "calculator", root / "calculator", ignore=ignore)
    shutil.copytree(REPO / "tests" / "calc", root / "tests" / "calc", ignore=ignore)
    return root


@pytest.fixture
def make_orch(project):
    def make(llm=None, approver=auto_approve, **overrides):
        settings = Settings.from_env(root=project, llm_mode="mock", **overrides)
        return Orchestrator(settings, llm or MockLLM(), approver)
    return make
