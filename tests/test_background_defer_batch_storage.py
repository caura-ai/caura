"""Batched retry references, from ``defer_work`` through to the stored rows.

The API's batch and the writer's ``/defer-batch`` are tested apart in
``test_background_defer_batch.py`` and the storage suite. This drives the
real client against the real endpoint, so the two cannot drift.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select

from common.background_work import BackgroundWorkDeferred
from common.models.background_work import BackgroundModelWork as Work
from core_api.clients.storage_client import get_storage_client
from core_api.services import background_retry as replay
from core_api.tasks import wait_for_tracked_tasks

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_references_deferred_together_are_all_stored(caplog, monkeypatch):
    from core_storage_api.services.postgres_service import get_session

    caplog.set_level("INFO", logger="core_api.services.background_retry")
    sc = get_storage_client()
    paths: list[str] = []
    post = sc._post

    async def spy(path, *args, **kwargs):
        paths.append(path)
        return await post(path, *args, **kwargs)

    monkeypatch.setattr(sc, "_post", spy)
    tenant = f"test-tenant-{uuid4()}"
    memories = [uuid4() for _ in range(25)]
    await asyncio.gather(
        *(
            replay.defer_work(
                sc,
                tenant,
                memory,
                "contradiction_content" if n % 2 else "extraction",
                BackgroundWorkDeferred("tenant_slots_busy", 1),
            )
            for n, memory in enumerate(memories)
        )
    )
    await wait_for_tracked_tasks()
    # A writer without /defer-batch gets one /defer each from the fallback,
    # and the rows below would not tell the difference.
    assert paths == ["/background-work/defer-batch"]

    async with get_session() as session:
        rows = (
            (await session.execute(select(Work).where(Work.tenant_id == tenant)))
            .scalars()
            .all()
        )
    assert sorted((row.memory_id, row.kind, row.deferrals) for row in rows) == sorted(
        (memory, "contradiction_content" if n % 2 else "extraction", 1)
        for n, memory in enumerate(memories)
    )
    assert (
        len(
            [
                r
                for r in caplog.records
                if r.getMessage() == "background work queued for retry"
            ]
        )
        == 25
    )
