"""Request -> intent -> execution plan. Rules decide first (free); the LLM is only asked
when the wording is ambiguous."""
import re

from llm import LLMError

BUG = re.compile(r"\b(fix\w*|bugs?|errors?|fail\w*|crash\w*|broken|exceptions?|traceback|wrong|incorrect|regress\w*|5\d\d)\b", re.I)
FEATURE = re.compile(r"\b(add|implement|create|support|introduce|extend|new feature|build)\b", re.I)
TEST = re.compile(r"\b(tests?|pytest|review|check|verify|validate|run)\b", re.I)

PLANS = {
    "bugfix": [
        ("test", "Reproduce: run the suite and collect structured failures", "Evidence first; deterministic, no LLM needed"),
        ("bugfix", "Localise root cause and propose a patch", "Request mentions a defect; this agent maps tracebacks to code"),
        ("human", "Human approval of the proposed patch", "Code is never modified without approval"),
        ("test", "Verify: re-run tests, detect regressions, review patch", "Independent check of the applied change"),
    ],
    "feature": [
        ("test", "Baseline: record which tests pass before any change", "Needed to detect regressions afterwards"),
        ("feature", "Inspect architecture and propose a patch", "Request asks for new behaviour"),
        ("human", "Human approval of the proposed patch", "Code is never modified without approval"),
        ("test", "Verify: new tests pass, no regressions, review patch", "Independent check of the applied change"),
    ],
    "test": [("test", "Run the test suite and report", "Request only asks for test results")],
}


def classify(request: str, llm) -> tuple[str, str]:
    bug, feat, test = BUG.search(request), FEATURE.search(request), TEST.search(request)
    if bug and not feat:
        return "bugfix", "rules"
    if feat and not bug:
        return "feature", "rules"
    if test and not bug and not feat:
        return "test", "rules"
    try:  # ambiguous or unrecognised -> one tiny LLM call
        intent = llm.json("Classify the request. Reply JSON only.",
                          f'TASK:classify\nRequest: {request[:300]}\nReply {{"intent": "feature" | "bugfix" | "test"}}').get("intent")
        if intent in PLANS:
            return intent, "llm"
    except LLMError:
        pass
    return "test", "default"


def make_plan(request: str, llm) -> tuple[str, str, list[dict]]:
    intent, source = classify(request, llm)
    steps = [{"id": i, "agent": a, "goal": g, "reason": r, "status": "pending"} for i, (a, g, r) in enumerate(PLANS[intent])]
    return intent, source, steps
