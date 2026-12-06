import pytest

from llm.base import LLM, LLMError
from orchestrator.planner import classify
from tools.patching import PatchError, Patcher
from tools.sandbox import Sandbox, SandboxError


@pytest.fixture
def sb(project):
    return Sandbox(project, ("calculator", "tests/calc"))


# ---- sandbox ---------------------------------------------------------------
@pytest.mark.parametrize("rel", ["../outside.txt", "/etc/passwd", "C:/Windows/win.ini", "calculator/../../x"])
def test_sandbox_blocks_escapes(sb, rel):
    with pytest.raises(SandboxError):
        sb.resolve(rel)


def test_sandbox_write_scope(sb):
    sb.write("calculator/new.py", "x = 1\n")
    with pytest.raises(SandboxError):
        sb.write("agents/evil.py", "x = 1\n")
    with pytest.raises(SandboxError):
        sb.write("pytest.ini", "x")


@pytest.mark.parametrize("args", [["-c", "print(1)"], ["-m", "pip", "install", "x"], ["-m", "pytest", "../x"], []])
def test_sandbox_blocks_commands(sb, args):
    with pytest.raises(SandboxError):
        sb.run(args)


def test_sandbox_allows_pytest(sb):
    assert sb.run(["-m", "pytest", "tests/calc/test_validation.py", "-q"]).returncode == 0


# ---- patching ----------------------------------------------------------------
def test_search_replace_apply_and_rollback(sb):
    p = Patcher(sb)
    before = sb.read("calculator/operations.py")
    patch = p.prepare([{"file": "calculator/operations.py", "search": "PRECISION = 10", "replace": "PRECISION = 6"}])
    assert sb.read("calculator/operations.py") == before  # nothing written yet
    assert "-PRECISION = 10" in patch.diff and "+PRECISION = 6" in patch.diff
    p.apply(patch)
    assert "PRECISION = 6" in sb.read("calculator/operations.py")
    p.rollback(patch)
    assert sb.read("calculator/operations.py") == before and patch.status == "rolled_back"


def test_function_replace_keeps_neighbours(sb):
    p = Patcher(sb)
    patch = p.prepare([{"file": "calculator/operations.py", "function": "subtract",
                        "new_code": "def subtract(a, b):\n    return _r(b - a)"}])
    p.apply(patch)
    text = sb.read("calculator/operations.py")
    assert "return _r(b - a)" in text and "def add" in text and "def multiply" in text


def test_function_replace_nested_route_is_reindented(sb):
    p = Patcher(sb)
    patch = p.prepare([{"file": "calculator/app.py", "function": "index",
                        "new_code": "@app.get(\"/\")\ndef index():\n    return \"hi\""}])
    assert "    @app.get(\"/\")\n    def index():\n        return \"hi\"" in patch.new_texts["calculator/app.py"]


def test_append_edit(sb):
    code = "def modulo(a, b):\n    return a % b\n\nOPERATIONS[\"modulo\"] = modulo"
    patch = Patcher(sb).prepare([{"file": "calculator/operations.py", "append": code}])
    assert patch.new_texts["calculator/operations.py"].endswith("= modulo\n")


def test_create_file_and_rollback_deletes_it(sb):
    p = Patcher(sb)
    patch = p.prepare([{"file": "tests/calc/test_new.py", "content": "def test_x():\n    assert True\n"}])
    p.apply(patch)
    assert sb.exists("tests/calc/test_new.py")
    p.rollback(patch)
    assert not sb.exists("tests/calc/test_new.py")


@pytest.mark.parametrize("edit", [
    {"file": "calculator/operations.py", "search": "return", "replace": "x"},            # not unique
    {"file": "calculator/operations.py", "search": "NOPE", "replace": "x"},              # not found
    {"file": "calculator/operations.py", "content": "x = 1"},                           # exists
    {"file": "calculator/operations.py", "search": "def add(a, b):", "replace": "def add(a, b"},  # syntax error
    {"file": "calculator/operations.py", "function": "nope", "new_code": "def nope(): pass"},
    {"file": "pytest.ini", "content": "x"},                                              # outside write scope
    {"file": "calculator/operations.py"},                                                # no operation
])
def test_invalid_patches_are_rejected(sb, edit):
    with pytest.raises(PatchError):
        Patcher(sb).prepare([edit])


def test_noop_patch_rejected(sb):
    with pytest.raises(PatchError):
        Patcher(sb).prepare([{"file": "calculator/operations.py", "search": "PRECISION = 10", "replace": "PRECISION = 10"}])


# ---- planner / llm -----------------------------------------------------------
class Fixed(LLM):
    def __init__(self, reply):
        super().__init__()
        self.reply = reply

    def chat(self, system, prompt):
        return self.reply


@pytest.mark.parametrize("text,intent,via", [
    ("Add a modulo operation", "feature", "rules"),
    ("Fix the crash when dividing by zero", "bugfix", "rules"),
    ("run the tests", "test", "rules"),
    ("Add a fix for the broken percentage", "test", "llm"),   # ambiguous -> LLM (mock says 'test')
    ("hello there", "test", "llm"),
])
def test_classify(text, intent, via):
    from llm.mock import MockLLM
    assert classify(text, MockLLM()) == (intent, via)


def test_classify_llm_failure_defaults():
    class Broken(LLM):
        def chat(self, s, p):
            raise LLMError("down")
    assert classify("hello there", Broken()) == ("test", "default")


def test_llm_json_tolerates_prose_and_rejects_garbage():
    assert Fixed('Sure! ```json\n{"a": 1}\n```').json("s", "p") == {"a": 1}
    for bad in ("no json here", "{broken", "[1, 2]"):
        with pytest.raises(LLMError):
            Fixed(bad).json("s", "p")


def test_ollama_client_payload_usage_and_errors(monkeypatch):
    import requests
    from config import Settings
    from llm.ollama import OllamaLLM

    seen = {}

    class Resp:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": '{"ok": true}'}, "prompt_eval_count": 50, "eval_count": 7}

    def fake_post(url, json, timeout):
        seen.update(url=url, body=json, timeout=timeout)
        return Resp()

    monkeypatch.setattr(requests, "post", fake_post)
    llm = OllamaLLM(Settings())
    assert llm.json("sys", "hi") == {"ok": True}
    assert seen["body"]["model"] == "qwen2.5:3b" and seen["body"]["options"]["temperature"] == 0
    assert llm.usage == {"calls": 1, "prompt_tokens": 50, "completion_tokens": 7}

    def down(*a, **k):
        raise requests.ConnectionError()
    monkeypatch.setattr(requests, "post", down)
    with pytest.raises(LLMError, match="ollama serve"):
        llm.chat("s", "p")
