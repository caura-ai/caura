from unittest.mock import AsyncMock

import pytest

from core_api.pipeline.context import PipelineContext
from core_api.pipeline.steps.search import execute_scored_search

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


@pytest.mark.parametrize(
    ("query", "fts_weight", "expected_order"),
    [
        ("Should I attend my high school reunion?", 0.3, ["school", "other"]),
        ("Should I attend my high-school reunion?", 0.3, ["school", "other"]),
        ("Should I attend my high school reunion?", 0.0, ["other", "school"]),
        ("Should I attend my family reunion?", 0.3, ["other", "school"]),
    ],
)
async def test_school_reunion_relevance(monkeypatch, query, fts_weight, expected_order):
    storage = AsyncMock()
    storage.scored_search.return_value = [
        {"id": "other", "score": 0.17, "content": "I am planning a family gathering."},
        {
            "id": "school",
            "score": 0.158,
            "content": "I was on the debate team in high school.",
        },
    ]
    monkeypatch.setattr(execute_scored_search, "get_storage_client", lambda: storage)
    ctx = PipelineContext(
        data={
            "tenant_id": "school-reunion",
            "query": query,
            "embedding": [0.0] * 8,
            "search_params": {"top_k": 5, "fts_weight": fts_weight},
            "temporal_window": None,
            "boosted_memory_ids": [],
            "memory_boost_factor": {},
        },
    )

    await execute_scored_search.ExecuteScoredSearch().execute(ctx)

    assert [row.Memory.id for row in ctx.data["raw_rows"]] == expected_order
