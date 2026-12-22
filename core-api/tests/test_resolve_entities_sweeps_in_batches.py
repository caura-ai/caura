"""The nightly entity resolve step sends batches until the tenant has none left.

Storage takes each batch from the tenant's unchecked entities and stamps it, and
says how many it took (``checked``). One batch of 100 used to be the whole run,
and storage took the same first 100 every night: in prod on 2026-12-01, 100 of
one tenant's 409,694 entities.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from core_api.pipeline.context import PipelineContext
from core_api.pipeline.step import StepOutcome
from core_api.pipeline.steps.entity_linking import resolve_entities as step_mod

pytestmark = pytest.mark.asyncio

_BATCH = 3


def _batch(checked: int, *, merges: int = 0, error: bool = False, skipped: bool = False) -> dict:
    if skipped:
        return {
            "skipped": True,
            "merge_count": 0,
            "clusters": 0,
            "cluster_errors": 0,
            "merged_entity_ids": [],
            "checked": checked,
        }
    if error:
        return {"error": "all clusters failed to merge", "cluster_errors": 1, "checked": checked}
    return {
        "merge_count": merges,
        "clusters": merges,
        "cluster_errors": 0,
        "merged_entity_ids": [f"e{i}" for i in range(merges)],
        "checked": checked,
    }


async def _run(monkeypatch, *responses: dict):
    client = MagicMock()
    client.resolve_entities = AsyncMock(side_effect=list(responses))
    monkeypatch.setattr(step_mod, "get_storage_client", lambda: client)
    ctx = PipelineContext(data={"tenant_id": "t1", "entity_resolution_batch_size": _BATCH})
    result = await step_mod.ResolveEntities().execute(ctx)
    return result, client.resolve_entities.await_count


async def test_batches_continue_until_one_comes_back_short(monkeypatch) -> None:
    result, calls = await _run(monkeypatch, _batch(3, merges=1), _batch(3, merges=2), _batch(1))
    assert calls == 3
    assert result.outcome == StepOutcome.SUCCESS
    assert result.detail["merge_count"] == 3
    assert result.detail["checked"] == 7
    assert result.detail["merged_entity_ids"] == ["e0", "e0", "e1"]


async def test_no_batch_starts_once_the_budget_is_spent(monkeypatch) -> None:
    monkeypatch.setattr(step_mod, "ENTITY_RESOLUTION_SWEEP_BUDGET_SECONDS", 0.0)
    result, calls = await _run(monkeypatch, _batch(3, merges=1), _batch(3))
    assert calls == 1
    assert result.outcome == StepOutcome.SUCCESS


async def test_a_storage_that_does_not_report_checked_gets_one_batch(monkeypatch) -> None:
    # An older core-storage neither takes unchecked entities nor stamps them;
    # sending it more batches would repeat the same one.
    old = _batch(0, merges=1)
    del old["checked"]
    result, calls = await _run(monkeypatch, old, _batch(3))
    assert calls == 1
    assert result.outcome == StepOutcome.SUCCESS


async def test_no_pairs_in_any_batch_is_skipped(monkeypatch) -> None:
    result, _ = await _run(monkeypatch, _batch(3, skipped=True), _batch(2, skipped=True))
    assert result.outcome == StepOutcome.SKIPPED


async def test_a_run_whose_merges_all_failed_is_a_failure(monkeypatch) -> None:
    result, _ = await _run(monkeypatch, _batch(3, error=True), _batch(1, skipped=True))
    assert result.outcome == StepOutcome.FAILED
    assert result.detail["error"] == "all clusters failed to merge"


async def test_a_failed_batch_beside_merged_ones_is_a_partial_success(monkeypatch) -> None:
    result, calls = await _run(monkeypatch, _batch(3, error=True), _batch(2, merges=1))
    assert calls == 2
    assert result.outcome == StepOutcome.SUCCESS
    assert result.detail["cluster_errors"] == 1
    assert result.detail["merge_count"] == 1
