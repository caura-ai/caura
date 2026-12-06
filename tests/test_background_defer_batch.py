"""Retry references deferred together reach storage in one request.

While a tenant's background budget is full, nearly every attempt defers, and one
``/defer`` request per reference made those a large share of the storage
writer's load. These drive ``defer_work`` through the real ``CoreStorageClient``
over a mock transport, so batching, shielding and logging are all in play.
"""

from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from common.background_work import BackgroundWorkDeferred
from core_api.clients import defer_batch
from core_api.clients.storage_client import CoreStorageClient
from core_api.services import background_retry as replay
from core_api.tasks import wait_for_tracked_tasks

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

_BATCH = "/api/v1/storage/background-work/defer-batch"
_SINGLE = "/api/v1/storage/background-work/defer"


class _Storage:
    """Records what reaches storage; answers each path with ``answer``."""

    def __init__(self, answer=None) -> None:
        self.requests: list[tuple[str, dict]] = []
        self.answer = answer or (
            lambda path, body: httpx.Response(200, json=_acked(path, body))
        )
        http = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))
        self.client = CoreStorageClient(
            base_url="http://storage.test", http=http, read_http=http
        )

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append((request.url.path, body))
        return await _maybe_await(self.answer(request.url.path, body))

    def batch_sizes(self) -> list[int]:
        return [len(body["items"]) for path, body in self.requests if path == _BATCH]


async def _maybe_await(value):
    return await value if asyncio.iscoroutine(value) else value


def _acked(path: str, body: dict) -> dict:
    return {"queued": len(body["items"])} if path == _BATCH else {"queued": True}


async def _defer(sc, n: int, kind: str = "extraction") -> list:
    memories = [uuid4() for _ in range(n)]
    await asyncio.gather(
        *(
            replay.defer_work(
                sc,
                "tenant-a",
                memory,
                kind,
                BackgroundWorkDeferred("tenant_slots_busy", 1),
            )
            for memory in memories
        )
    )
    await wait_for_tracked_tasks()
    return memories


def _records(caplog, message: str):
    return [r for r in caplog.records if r.getMessage() == message]


@pytest.fixture(autouse=True)
def _logs(caplog):
    caplog.set_level("INFO", logger="core_api.services.background_retry")


async def test_references_deferred_together_are_saved_in_one_request(caplog):
    storage = _Storage()
    memories = await _defer(storage.client, 30)

    assert storage.batch_sizes() == [30]
    [(_, body)] = storage.requests
    assert body["tenant_id"] == "tenant-a"
    assert [item["memory_id"] for item in body["items"]] == [str(m) for m in memories]
    assert body["items"][0] == {
        "memory_id": str(memories[0]),
        "kind": "extraction",
        "retry_after_seconds": 1,
    }
    assert len(_records(caplog, "background work queued for retry")) == 30
    assert not _records(caplog, "background retry could not be persisted")


async def test_each_tenant_gets_its_own_request_and_outcome(caplog):
    """The writer stores a batch under the one tenant it names."""

    def answer(path, body):
        if body["tenant_id"] == "tenant-b":
            return httpx.Response(400, json={"detail": "refused"})
        return httpx.Response(200, json=_acked(path, body))

    storage = _Storage(answer)
    await asyncio.gather(
        *(
            replay.defer_work(
                storage.client,
                tenant,
                uuid4(),
                "extraction",
                BackgroundWorkDeferred("x", 1),
            )
            for tenant in ["tenant-a", "tenant-b", "tenant-a", "tenant-c"]
        )
    )
    await wait_for_tracked_tasks()

    assert sorted(
        (body["tenant_id"], len(body["items"])) for _, body in storage.requests
    ) == [
        ("tenant-a", 2),
        ("tenant-b", 1),
        ("tenant-c", 1),
    ]
    assert all(
        "tenant_id" not in item
        for _, body in storage.requests
        for item in body["items"]
    )
    assert sorted(
        r.tenant_id for r in _records(caplog, "background work queued for retry")
    ) == [
        "tenant-a",
        "tenant-a",
        "tenant-c",
    ]
    [lost] = _records(caplog, "background retry could not be persisted")
    assert lost.tenant_id == "tenant-b"


async def test_a_request_carries_at_most_the_batch_limit():
    storage = _Storage()
    await _defer(storage.client, 2 * defer_batch.MAX_ITEMS + 50)
    assert storage.batch_sizes() == [defer_batch.MAX_ITEMS, defer_batch.MAX_ITEMS, 50]


async def test_references_deferred_during_a_save_go_in_the_next_request():
    first_batch_sent, finish_first = asyncio.Event(), asyncio.Event()

    async def answer(path, body):
        if not first_batch_sent.is_set():
            first_batch_sent.set()
            await finish_first.wait()
        return httpx.Response(200, json=_acked(path, body))

    storage = _Storage(answer)
    first = asyncio.create_task(_defer(storage.client, 2))
    await asyncio.wait_for(first_batch_sent.wait(), 1)
    later = asyncio.create_task(_defer(storage.client, 3))
    await asyncio.sleep(defer_batch.LINGER_SECONDS * 3)
    assert storage.batch_sizes() == [2], (
        "a second request went out while the first was in flight"
    )
    finish_first.set()
    await asyncio.gather(first, later)
    assert storage.batch_sizes() == [2, 3]


async def test_a_refused_batch_reports_every_reference_lost(caplog):
    storage = _Storage(
        lambda path, body: httpx.Response(
            400, json={"detail": "synthetic detail to withhold"}
        )
    )
    await _defer(storage.client, 4)

    lost = _records(caplog, "background retry could not be persisted")
    assert [r.error_type for r in lost] == ["HTTPStatusError"] * 4
    assert "synthetic detail to withhold" not in caplog.text
    assert not _records(caplog, "background work queued for retry")


async def test_an_unacknowledged_batch_is_not_reported_saved(caplog):
    storage = _Storage(lambda path, body: httpx.Response(200, json={"queued": 1}))
    await _defer(storage.client, 2)
    assert len(_records(caplog, "background retry could not be persisted")) == 2


async def test_a_writer_without_the_batch_endpoint_gets_one_request_each(caplog):
    """A rolling deploy can put a new API in front of an older writer."""
    refused: list[str] = []

    def answer(path, body):
        if path == _BATCH:
            return httpx.Response(404, json={"detail": "Not Found"})
        if body["memory_id"] == refused[0]:
            return httpx.Response(200, json={"queued": False})
        return httpx.Response(200, json={"queued": True})

    storage = _Storage(answer)
    memories = [uuid4() for _ in range(3)]
    refused.append(str(memories[1]))
    await asyncio.gather(
        *(
            replay.defer_work(
                storage.client,
                "tenant-a",
                m,
                "extraction",
                BackgroundWorkDeferred("x", 1),
            )
            for m in memories
        )
    )
    await wait_for_tracked_tasks()

    assert [path for path, _ in storage.requests].count(_SINGLE) == 3
    assert len(_records(caplog, "background work queued for retry")) == 2
    [lost] = _records(caplog, "background retry could not be persisted")
    assert lost.error_type == "RuntimeError"


async def test_a_batch_cancelled_at_shutdown_releases_its_waiters():
    sent, answered = asyncio.Event(), asyncio.Event()

    async def answer(path, body):
        sent.set()
        await answered.wait()
        return httpx.Response(200, json=_acked(path, body))

    storage = _Storage(answer)
    waiter = asyncio.create_task(
        storage.client.defer_background_work({"tenant_id": "t", "memory_id": "m"})
    )
    await asyncio.wait_for(sent.wait(), 1)
    storage.client._defer_batcher._flusher.cancel()
    try:
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(waiter, 1)
        assert storage.client._defer_batcher._flusher is None
    finally:
        # The request itself is shielded and still in flight: let it finish.
        answered.set()
        for _ in range(5):
            await asyncio.sleep(0)
