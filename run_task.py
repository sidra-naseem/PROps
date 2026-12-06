"""Headless runner: python run_task.py "Fix the failing tests" [--yes]
Asks for approval in the terminal (type y/n) unless --yes is given."""
import sys

from config import Settings, setup_logging
from llm import get_llm
from orchestrator import Orchestrator, auto_approve


def ask(ctx, patch) -> bool:
    print(f"\n--- Proposed patch {patch.id}: {patch.summary}\n{patch.diff}\n")
    return input("Apply this patch? [y/N] ").strip().lower() == "y"


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    settings = Settings.from_env()
    setup_logging(settings)
    llm = get_llm(settings)
    ctx = Orchestrator(settings, llm, auto_approve if "--yes" in argv else ask).run(" ".join(args))
    print(f"\n[{ctx.status}] {ctx.result}\nagent calls: {ctx.agent_calls}, LLM tokens: {ctx.tokens}")
    for m in ctx.messages:
        print(f"  +{m['t']:>6}s {m['from']:>12} -> {m['to']:<12} {m['kind']:<17} {m['text'][:110]}")
    return 0 if ctx.status == "done" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
