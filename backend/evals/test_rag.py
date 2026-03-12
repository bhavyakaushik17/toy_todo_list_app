"""
DeepEval RAG component evals: retrieve + action-items with retrieval_context and RAG metrics.
Requires OPENAI_API_KEY (action-items extraction) and PINECONE_API_KEY (vector store).
The Pinecone index must exist and have data (run the backend once so ensure_vector_store upserts dummy emails).
Run with: deepeval test run evals/test_rag.py
"""
import os

import pytest
from deepeval import assert_test
from deepeval.dataset import EvaluationDataset, Golden
from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
from deepeval.test_case import LLMTestCase

pytestmark = pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY") or not os.environ.get("PINECONE_API_KEY"),
    reason="OPENAI_API_KEY and PINECONE_API_KEY required for RAG evals (retrieve + action-items)",
)

RAG_DATASET = EvaluationDataset(
    goldens=[
        Golden(input="action items from emails", expected_output="action"),
        Golden(input="follow-up tasks from my emails", expected_output="task"),
    ]
)


def get_rag_outputs(client, query: str):
    """Return (retrieval_context, actual_output) for the query."""
    retrieve_r = client.post("/rag/retrieve", json={"query": query, "top_k": 5})
    retrieve_r.raise_for_status()
    chunks = retrieve_r.json().get("chunks", [])
    retrieval_context = [c.get("text", "") for c in chunks if c.get("text")]

    action_r = client.post("/rag/action-items", json={"query": query, "top_k": 5})
    action_r.raise_for_status()
    data = action_r.json()
    action_items = data.get("action_items", [])
    actual_output = "\n".join(f"- {item}" for item in action_items) if action_items else "No action items found."

    return retrieval_context, actual_output


@pytest.mark.parametrize("golden", RAG_DATASET.goldens)
def test_rag_action_items(golden: Golden, client):
    """RAG: action-items output is relevant to query and faithful to retrieval context."""
    retrieval_context, actual_output = get_rag_outputs(client, golden.input)
    test_case = LLMTestCase(
        input=golden.input,
        actual_output=actual_output,
        retrieval_context=retrieval_context if retrieval_context else ["No chunks retrieved."],
    )
    assert_test(
        test_case,
        [
            AnswerRelevancyMetric(threshold=0.5),
            FaithfulnessMetric(threshold=0.5),
        ],
    )
