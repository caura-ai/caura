"""Background-only model admission. Service startup supplies the storage adapter."""

from __future__ import annotations

import math
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

Reserver = Callable[..., Awaitable[dict]]
_reserver: Reserver | None = None
_releaser: Reserver | None = None
_checker: Reserver | None = None

# Refusals this process heard from storage, per tenant, until storage said to
# come back: tenant id -> (``time.monotonic()`` deadline, the refusal).
#
# While a tenant's background budget is full, almost every attempt is refused,
# and each refusal used to cost the storage writer a request. In staging's
# load test of 2026-12-06, one tenant's bulk import asked for about 17 model
# calls a second against 4 slots. Its reserves and admission checks were 539
# of the 2,033 requests the single writer took in 30 seconds, most of them
# refused, and another tenant's ordinary writes queued behind them for 2.4
# times their usual time. Remembering a refusal until its
# ``retry_after_seconds`` answers the rest of those attempts here.
#
# This only ever refuses. Admitting still takes a reservation on the writer,
# so the memory cannot let a tenant past its budget. Its cost is the other
# way: a slot that frees before the refusal runs out goes to another process,
# or waits for the next attempt to ask. A refusal lasts only as long as the
# hint storage gave: one second for busy slots, the rest of the window for a
# full one.
_refusals: dict[str, tuple[float, dict]] = {}
# Bounds the memory against many refused tenants at once. Past it, a new
# refusal is not remembered and the next attempt asks storage, as before.
_MAX_REMEMBERED_TENANTS = 1024
# Refusals about the tenant's budget, which every attempt would meet. A
# window refusal names no reason. ``reservation_released`` is about one
# attempt id, so it says nothing about the next attempt.
_TENANT_WIDE_REASONS = frozenset({None, "tenant_slots_busy"})
_ask_storage: ContextVar[bool] = ContextVar(
    "background_admission_ask_storage", default=False
)


class BackgroundWorkDeferred(Exception):
    """A scheduling decision, never a provider failure or a foreground refusal."""

    def __init__(self, reason: str, retry_after_seconds: int = 60) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds


def set_background_reserver(
    reserver: Reserver | None,
    releaser: Reserver | None = None,
    checker: Reserver | None = None,
) -> None:
    global _reserver, _releaser, _checker
    _reserver, _releaser, _checker = reserver, releaser, checker
    # A new authority owes nothing to what the last one said.
    _refusals.clear()


@contextmanager
def asking_storage_for_admission() -> Iterator[None]:
    """Admission inside this block asks storage, never a remembered refusal.

    For work storage has just claimed: it hands work out only while the
    tenant's budget would admit it, so that answer is newer than any refusal
    this process remembers. Tasks started inside the block inherit it.
    """
    token = _ask_storage.set(True)
    try:
        yield
    finally:
        _ask_storage.reset(token)


def _remembered_refusal(tenant_id: object) -> dict | None:
    if _ask_storage.get() or not isinstance(tenant_id, str):
        return None
    entry = _refusals.get(tenant_id)
    if entry is None:
        return None
    deadline, refusal = entry
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        if _refusals.get(tenant_id) is entry:
            del _refusals[tenant_id]
        return None
    return {
        **refusal,
        "retry_after_seconds": max(1, math.ceil(remaining)),
        "remembered": True,
    }


def _remember_refusal(tenant_id: object, decision: object) -> None:
    if not isinstance(tenant_id, str) or not isinstance(decision, dict):
        return
    if decision.get("allowed") is not False:
        return
    reason = decision.get("reason")
    delay = decision.get("retry_after_seconds")
    if (
        reason not in _TENANT_WIDE_REASONS
        or type(delay) is not int
        or not 1 <= delay <= 3600
    ):
        return
    now = time.monotonic()
    if tenant_id not in _refusals and len(_refusals) >= _MAX_REMEMBERED_TENANTS:
        for tenant, (deadline, _) in list(_refusals.items()):
            if deadline <= now:
                del _refusals[tenant]
        if len(_refusals) >= _MAX_REMEMBERED_TENANTS:
            return
    # The latest answer wins. Storage checks the window before the slots, so
    # a busy-slots refusal after a window refusal means the window has room.
    refusal: dict = {"allowed": False}
    if reason is not None:
        refusal["reason"] = reason
    _refusals[tenant_id] = (now + delay, refusal)


async def reserve_background_attempt(**payload) -> dict:
    if _reserver is None:
        raise BackgroundWorkDeferred("budget_unavailable")
    tenant_id = payload.get("tenant_id")
    remembered = _remembered_refusal(tenant_id)
    if remembered is not None:
        return remembered
    decision = await _reserver(**payload)
    _remember_refusal(tenant_id, decision)
    return decision


async def release_background_attempt(**payload) -> None:
    if _releaser is not None:
        await _releaser(**payload)


async def check_background_admission(**payload) -> dict | None:
    """Whether a reservation would be admitted now, without reserving one.

    ``None`` when the service registered no checker: the caller then has no
    answer and goes on to the reservation, which still decides.
    """
    if _checker is None:
        return None
    tenant_id = payload.get("tenant_id")
    remembered = _remembered_refusal(tenant_id)
    if remembered is not None:
        return remembered
    decision = await _checker(**payload)
    _remember_refusal(tenant_id, decision)
    return decision
