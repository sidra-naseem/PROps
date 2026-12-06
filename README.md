# Agentic AI Calculator Development System

A small, real multi-agent system: an **Orchestrator** coordinates three specialised agents
(Feature, Bug-fix, Test/Review) that read, patch and test a Flask calculator, with a
**human approval gate** before any code changes. One local LLM (`qwen2.5:3b` via Ollama) is shared
by all agents; a deterministic **mock LLM** lets everything run without a model.

## Setup (Windows PowerShell)

```powershell
cd D:\DevelopmentPractices\claude-code\Agentic-ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt

# Real model (CPU, ~2 GB RAM). Skip the pull if you already have it (`ollama list`).
ollama pull qwen2.5:3b
```

## Run

```powershell
# 1) Control UI  ->  http://127.0.0.1:5001
$env:LLM_MODE = "ollama"              # or "mock" (no model needed)
python -m ui.app

# 2) The calculator being developed (separate terminal)  ->  http://127.0.0.1:5000
python -m calculator

# Headless alternative (asks y/n in the terminal; add --yes to auto-approve)
python run_task.py "Fix the failing tests"
```

Try in the UI: use **Bug lab** to inject `percentage`, then submit *"Fix the failing tests"*, review the
diff, and click **Approve**. Or submit *"Add a modulo operation"* (mock mode knows `modulo` and `absolute`).
Set `$env:MOCK_BAD_FIRST = "true"` (mock mode) to make the first patch wrong and watch
rollback + retry. Bugs from PowerShell: `python -m bugs list | inject <id>|all | restore <id>|all`.

## Tests

```powershell
pytest                       # everything (~3 min: it runs real pytest subprocesses, mock LLM)
pytest tests\calc            # calculator only (1 s)
pytest tests\system -k bugfix
```

`tests/calc` is the calculator's own suite (the agents run this). `tests/system` tests the agent
system itself against an isolated temp copy of the project, including every catalogued bug being found
and fixed, retries, rejection, regressions, the sandbox and the UI approval flow over HTTP.

## Architecture

```
request -> Planner (rules; LLM only if ambiguous) -> plan
        -> Orchestrator selects agent per step -> AgentTask (structured) -> AgentResult (structured)
        -> evaluate -> human approval -> apply -> Test agent verifies -> accept | rollback + retry | stop
```

| Piece | Where | Does |
|---|---|---|
| Orchestrator | `orchestrator/engine.py` | Plan, delegate, evaluate, bounded retry, stop (`done` / `needs_human` / `failed`) |
| Shared state | `orchestrator/context.py` | Plan, messages, patches, test runs, token use; saved to `.agent_state/runs/*.json` |
| Feature agent | `agents/feature_agent.py` | Summarises project (AST), picks relevant files, 1 LLM call -> patch **proposal** |
| Bug-fix agent | `agents/bugfix_agent.py` | Parses traceback / test body to find suspect functions, 1 LLM call -> patch **proposal** |
| Test/Review agent | `agents/review_agent.py` | Runs pytest (JUnit XML), baseline diff -> regressions, reviews patch. **No LLM** |
| Tools | `tools/` | `sandbox` (path + command confinement), `patching` (diff/apply/rollback), `test_runner`, `code_index` |
| LLM | `llm/` | Ollama client, mock client, same interface; token accounting |

Key decisions:
- **Agents never apply changes.** They return proposals; only the orchestrator applies a patch, after
  approval, and rolls it back if tests show no progress, a regression or a failed review.
- **Deterministic wherever possible.** Test running, failure parsing, bug localisation, regression
  detection, planning for clear requests and patch validation are plain Python. The LLM is called once
  per fix/feature attempt with only the relevant functions (prompt capped at ~4.5k chars, output at 600 tokens).
- **Bounded loops.** `MAX_RETRIES` (2) per fix, `MAX_AGENT_CALLS` (12) per task, LLM timeout, approval timeout.
- **Small-model friendly patch format.** Edits are `search/replace`, whole-`function` replacement,
  `append`, or new-`content`, all validated (unique match, valid Python syntax) before anything is written.
- **Safety.** All paths resolve inside the project; agents can write only under `calculator/` and
  `tests/calc/`; the only commands that can run are `python -m pytest|py_compile` (no shell).

## Reproducible bugs (`bugs/catalog.py`)

`div_zero`, `percentage`, `sqrt_negative`, `float_precision`, `missing_input`, `wrong_type`,
`unknown_operation` (invalid API operation), `malformed_json` (wrong HTTP status), `duplicate_history`,
`db_failure`. Regression failures are exercised by a feature patch that silently breaks `subtract`
(mock `bad_first`); the Test agent flags it, the orchestrator rolls back and retries with the failure as feedback.

## Configuration (environment variables or `.env`, see `.env.example`)

`LLM_MODE` (`ollama`|`mock`), `OLLAMA_MODEL`, `OLLAMA_URL`, `LLM_TIMEOUT`, `NUM_CTX`, `MAX_OUTPUT_TOKENS`,
`MAX_RETRIES`, `MAX_AGENT_CALLS`, `APPROVAL_TIMEOUT`, `UI_PORT`, `MOCK_BAD_FIRST`, `CALC_DB`, `LOG_LEVEL`.
Logs go to `logs\agentic.log`.

## Limits worth knowing

- `qwen2.5:3b` on CPU takes ~30-60 s per call. It reliably fixes single, well-localised bugs; for
  open-ended features it may produce wrong code or wrong tests. Then the retry bound and rollback stop
  the run with `needs_human` rather than leaving broken code. A bigger model improves this: `$env:OLLAMA_MODEL`.
- One run at a time (agents share one working tree). Run state is persisted for viewing, not resumed after a restart.
- The mock LLM only knows the catalogued bugs and two features (`modulo`, `absolute`).
