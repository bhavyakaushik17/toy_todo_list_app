"""
DeepEval E2E evals: agent chat (single-turn) with EvaluationDataset and assert_test.
Requires OPENAI_API_KEY. Run with: deepeval test run evals/test_agent_e2e.py
"""
import os

import pytest
from deepeval import assert_test
from deepeval.dataset import EvaluationDataset, Golden
from deepeval.metrics import AnswerRelevancyMetric
from deepeval.test_case import LLMTestCase, LLMTestCaseParams
from deepeval.metrics import GEval

# Skip entire module if no API key (agent needs it)
pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="OPENAI_API_KEY required for agent evals",
)

# Goldens: user message + optional expected substring in response
E2E_DATASET = EvaluationDataset(
    goldens=[
        Golden(input="Add buy milk", expected_output="buy milk"),
        Golden(input="List my tasks", expected_output="task"),
        Golden(input="What are my action items from emails?", expected_output="action"),
    ]
)


def get_agent_response(client, message: str) -> str:
    """Call POST /agent/chat and return the assistant response."""
    r = client.post("/agent/chat", json={"message": message})
    r.raise_for_status()
    return r.json()["response"]


@pytest.mark.parametrize("golden", E2E_DATASET.goldens)
def test_agent_e2e(golden: Golden, client):
    """E2E: each golden input -> agent response is relevant and (if expected) contains expected substring."""
    actual_output = get_agent_response(client, golden.input)
    test_case = LLMTestCase(
        input=golden.input,
        actual_output=actual_output,
        expected_output=golden.expected_output,
    )
    # AnswerRelevancy: output is relevant to the input
    # GEval: response reflects expected concept (lenient: extra helpful text is fine)
    assert_test(
        test_case,
        [
            AnswerRelevancyMetric(threshold=0.5),
            GEval(
                name="ContainsExpected",
                criteria="Does the actual output mention or reflect the expected concept? (e.g. expected 'task' -> listing tasks or saying 'task' is enough; expected 'buy milk' -> confirming the item was added; expected 'action' -> listing action items. Extra helpful wording is fine.)",
                evaluation_params=[LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT],
                threshold=0.25,
            ),
        ],
    )
