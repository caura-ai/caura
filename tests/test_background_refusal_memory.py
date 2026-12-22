"""A process remembers a tenant's background-budget refusal until storage's hint.

While a tenant's budget is full, nearly every background attempt is refused,
and each refusal used to be a request to the storage writer. These tests pin
that a remembered refusal answers later attempts for that tenant alone, only
until the hint storage gave, and never admits anything.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from common import background_work
from common.background_work import (
    BackgroundWorkDeferred,
    asking_storage_for_admission,
    check_background_admission,
    reserve_background_attempt,
    set_background_reserver,
)
from common.llm import retry
from common.usage import UsageScope
from common.usage import scope as usage_context

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

BUSY = {"allowed": False, "retry_after_seconds": 1, "reason": "tenant_slots_busy"}
ADMIT = {"allowed": True, "retry_after_seconds": 0}


@pytest.fixture
def clock(monkeypatch):
    """The memory's clock alone; the event loop keeps the real one."""
    now = [1000.0]
    monkeypatch.setattr(
        background_work,
        "time",
        SimpleNamespace(monotonic=lambda: now[0]),
        raising=False,
    )
    return now


@pytest.fixture
def storage():
    reserver = AsyncMock(return_value=BUSY)
    checker = AsyncMock(return_value=BUSY)
    set_background_reserver(reserver, AsyncMock(), checker)
    return SimpleNamespace(reserve=reserver, check=checker)


async def _reserve(tenant="tenant-a"):
    return await reserve_background_attempt(
        tenant_id=tenant, attempt_id="a1", operation="entity-extraction"
    )


async def test_a_refusal_answers_the_same_tenant_until_its_hint(storage, clock):
    assert await _reserve() == BUSY
    second = await _reserve()

    assert storage.reserve.await_count == 1, (
        "a remembered refusal still reached storage"
    )
    assert second == {**BUSY, "remembered": True}

    clock[0] += 1
    assert await _reserve() == BUSY
    assert storage.reserve.await_count == 2, "the refusal outlived storage's hint"


async def test_another_tenant_still_asks_storage(storage, clock):
    await _reserve("tenant-a")
    storage.reserve.return_value = ADMIT

    assert await _reserve("tenant-b") == ADMIT
    assert storage.reserve.await_count == 2


async def test_a_window_refusal_counts_down_its_own_delay(storage, clock):
    storage.reserve.return_value = {"allowed": False, "retry_after_seconds": 37}
    await _reserve()

    clock[0] += 10.5
    answer = await _reserve()

    assert answer == {"allowed": False, "retry_after_seconds": 27, "remembered": True}
    assert retry._parse_admission(answer) == ("budget_exhausted", 27)
    assert storage.reserve.await_count == 1


@pytest.mark.parametrize(
    "decision",
    [
        ADMIT,
        {"allowed": False, "retry_after_seconds": 60, "reason": "reservation_released"},
        {"allowed": False, "retry_after_seconds": 1, "reason": "something_new"},
        {"allowed": False, "retry_after_seconds": 0, "reason": "tenant_slots_busy"},
        {"allowed": False, "retry_after_seconds": "1", "reason": "tenant_slots_busy"},
        {"allowed": False, "retry_after_seconds": 3601},
        {"allowed": "no", "retry_after_seconds": 1},
        None,
    ],
)
async def test_only_a_valid_tenant_wide_refusal_is_remembered(storage, clock, decision):
    storage.reserve.return_value = decision
    await _reserve()
    await _reserve()
    assert storage.reserve.await_count == 2


async def test_checks_and_reservations_share_what_they_heard(storage, clock):
    await check_background_admission(tenant_id="tenant-a")
    assert (await _reserve())["remembered"] is True
    assert storage.reserve.await_count == 0

    clock[0] += 1
    await _reserve("tenant-b")
    assert (await check_background_admission(tenant_id="tenant-b"))[
        "remembered"
    ] is True
    assert storage.check.await_count == 1


async def test_without_a_checker_a_check_still_has_no_answer(clock):
    reserver = AsyncMock(return_value=BUSY)
    set_background_reserver(reserver, AsyncMock())
    await _reserve()
    assert await check_background_admission(tenant_id="tenant-a") is None


async def test_claimed_work_asks_storage_and_its_answer_is_kept(storage, clock):
    await _reserve()
    storage.reserve.return_value = ADMIT
    with asking_storage_for_admission():
        assert await _reserve() == ADMIT
        storage.reserve.return_value = BUSY
        assert await _reserve() == BUSY
    assert storage.reserve.await_count == 3
    assert (await _reserve())["remembered"] is True
    assert storage.reserve.await_count == 3


async def test_a_new_authority_forgets_the_old_ones_refusals(storage, clock):
    await _reserve()
    reserver = AsyncMock(return_value=ADMIT)
    set_background_reserver(reserver, AsyncMock())
    assert await _reserve() == ADMIT
    reserver.assert_awaited_once()


async def test_the_memory_is_bounded(storage, clock, monkeypatch):
    monkeypatch.setattr(background_work, "_MAX_REMEMBERED_TENANTS", 2, raising=False)
    await _reserve("tenant-a")
    clock[0] += 1
    await _reserve("tenant-b")
    await _reserve("tenant-c")  # tenant-a's refusal had run out: room is made
    assert set(background_work._refusals) == {"tenant-b", "tenant-c"}

    await _reserve("tenant-d")  # both still live: not remembered, nothing evicted
    assert set(background_work._refusals) == {"tenant-b", "tenant-c"}
    await _reserve("tenant-d")
    assert storage.reserve.await_count == 5


# The model-call path, through the real retry code.


@dataclass(frozen=True)
class _BackgroundScope(UsageScope):
    background: bool = True


@contextmanager
def _background(tenant="tenant-a"):
    token = usage_context._scope.set(
        _BackgroundScope(
            tenant_id=tenant, agent_id="agent-a", operation="entity-extraction"
        )
    )
    try:
        yield
    finally:
        usage_context._scope.reset(token)


async def test_a_burst_of_refused_model_calls_asks_storage_once(storage, clock, caplog):
    provider = AsyncMock(return_value="answer")
    with caplog.at_level(logging.INFO), _background():
        for _ in range(5):
            with pytest.raises(BackgroundWorkDeferred) as deferred:
                await retry.call_with_retry(
                    provider, "entity-extraction", max_attempts=1
                )
            assert deferred.value.reason == "tenant_slots_busy"

    provider.assert_not_awaited()
    assert storage.reserve.await_count == 1
    logged = [
        r for r in caplog.records if r.getMessage() == "background model work deferred"
    ]
    assert [getattr(r, "remembered", False) for r in logged] == [
        False,
        True,
        True,
        True,
        True,
    ]


async def test_the_precheck_defers_on_a_remembered_refusal(storage, clock):
    with _background():
        with pytest.raises(BackgroundWorkDeferred):
            await retry.call_with_retry(AsyncMock(), "contradiction", max_attempts=1)
        with pytest.raises(BackgroundWorkDeferred) as deferred:
            await retry.require_background_admission()

    assert deferred.value.reason == "tenant_slots_busy"
    storage.check.assert_not_awaited()


async def test_a_replayed_item_asks_storage_even_after_a_refusal(
    storage, clock, monkeypatch
):
    from core_api.services import background_retry

    await _reserve()
    storage.reserve.return_value = ADMIT
    answers = []

    async def replay(work, state):
        answers.append(await _reserve(work["tenant_id"]))

    monkeypatch.setattr(background_retry, "_retry_one", replay)
    await background_retry.retry_one(
        {
            "tenant_id": "tenant-a",
            "memory_id": "m1",
            "kind": "extraction",
            "generation": 1,
        }
    )

    assert answers == [ADMIT], (
        "storage claimed this item, yet a remembered refusal deferred it"
    )
    assert (await _reserve())["remembered"] is True, (
        "the bypass leaked out of the replay"
    )
