# Evals with DeepEval

Evals for the agentic todo app use [DeepEval](https://docs.confident-ai.com/docs/getting-started): component-level (RAG) and E2E (agent chat), with `EvaluationDataset`, goldens, and `assert_test` + metrics.

## What's included

| Test file | Level | What it does |
|-----------|--------|---------------|
| `test_agent_e2e.py` | E2E | Single-turn agent: goldens (input + expected substring) → `POST /agent/chat` → `AnswerRelevancyMetric` + `GEval` (contains expected). |
| `test_rag.py` | Component | RAG: goldens (query) → retrieve + action-items → `AnswerRelevancyMetric` + `FaithfulnessMetric`. |

Both require **OPENAI_API_KEY** (agent and RAG extraction use OpenAI). RAG evals also need **PINECONE_API_KEY** and a populated Pinecone index (start the backend once with dummy emails so the `emails` namespace has vectors). If metric evaluation times out, conftest sets higher DeepEval timeouts; you can override with `DEEPEVAL_PER_TASK_TIMEOUT_SECONDS_OVERRIDE` and `DEEPEVAL_PER_ATTEMPT_TIMEOUT_SECONDS_OVERRIDE`.

## Run evals

From the **backend** directory:

```bash
cd backend
export OPENAI_API_KEY=sk-...
uv run deepeval test run evals/
```

Run a single file:

```bash
uv run deepeval test run evals/test_agent_e2e.py
uv run deepeval test run evals/test_rag.py
```

## Track runs and results

| Where | How |
|-------|-----|
| **Terminal** | Each `deepeval test run` prints a summary: pass/fail per test, metric scores, and token cost. |
| **Local cache** | DeepEval caches the latest run locally so you can open it with `deepeval view` without re-running. |
| **Confident AI (cloud)** | Log in once, then view and compare runs in the browser: `uv run deepeval login` then `uv run deepeval view`. Good for sharing, regression views, and history. |
| **JSON export** | To save each run as a file, set `DEEPEVAL_RESULTS_FOLDER` to a directory; DeepEval will write a timestamped JSON of the latest run there. Example: `export DEEPEVAL_RESULTS_FOLDER=evals/results` then run evals; results appear under `evals/results/`. |

**Quick cloud setup:**

```bash
uv run deepeval login   # one-time; paste API key from https://app.confident-ai.com/
uv run deepeval test run evals/
uv run deepeval view    # opens latest run in browser
```

**Local JSON only (no login):**

```bash
export DEEPEVAL_RESULTS_FOLDER=evals/results
uv run deepeval test run evals/
# Inspect evals/results/*.json
```

## Layout

- `conftest.py` — In-memory DB + FastAPI `TestClient` fixture.
- `test_agent_e2e.py` — E2E agent evals with `EvaluationDataset` and goldens.
- `test_rag.py` — RAG evals with retrieval context and RAG metrics.

## Metrics used

- **E2E:** `AnswerRelevancyMetric` (response relevant to input), `GEval` (response reflects expected substring).
- **RAG:** `AnswerRelevancyMetric`, `FaithfulnessMetric` (output faithful to retrieval context).

You can add more goldens to `E2E_DATASET` / `RAG_DATASET` or load datasets from JSON/CSV/Confident AI.
