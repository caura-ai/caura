"""Retry references deferred on one event loop, saved a batch per storage request.

While a tenant's background budget is full, nearly every background attempt is
refused and saves a retry reference. One ``/defer`` request each made those
saves a large share of what the storage writer served: in staging's load test
of 2026-12-06, 388 of the 2,033 requests the single writer took in 30 seconds,
while another tenant's writes queued behind them. The refused attempts of one
bulk write defer within milliseconds of each other, so a short wait collects
them into one request.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from core_api.tasks import track_task

# How long the first reference of a batch waits for others. The callers wait
# up to two seconds for their save (``background_retry._SAVE_WAIT_SECONDS``).
LINGER_SECONDS = 0.05
# References per request. Storage accepts up to 200 (``MAX_DEFER_BATCH``).
MAX_ITEMS = 100

# Saves one batch, which may hold several tenants' references, and returns,
# per reference in order, ``None`` or its error.
Sender = Callable[[list[dict]], Awaitable[list[BaseException | None]]]


class DeferBatcher:
    """Collects references and saves them one batch at a time.

    One batch is in flight at a time, so references deferred while storage is
    slow join the next batch rather than adding requests. A caller that stops
    waiting does not take its reference out: it is saved anyway, as a request
    the storage client shields from cancellation would be.
    """

    def __init__(self, send: Sender) -> None:
        self._send = send
        self.loop = asyncio.get_running_loop()
        self._pending: list[tuple[dict, asyncio.Future[None]]] = []
        self._flusher: asyncio.Task[None] | None = None

    async def submit(self, item: dict) -> None:
        """Save ``item`` with the batch it joins; raises that item's error."""
        future: asyncio.Future[None] = self.loop.create_future()
        self._pending.append((item, future))
        if self._flusher is None:
            # Tracked, so shutdown cancels it with the rest of the background work.
            self._flusher = track_task(self._flush())
        await future

    async def _flush(self) -> None:
        batch: list[tuple[dict, asyncio.Future[None]]] = []
        try:
            while self._pending:
                if len(self._pending) < MAX_ITEMS:
                    await asyncio.sleep(LINGER_SECONDS)
                batch = self._pending[:MAX_ITEMS]
                del self._pending[:MAX_ITEMS]
                try:
                    outcomes = await self._send([item for item, _ in batch])
                except Exception as error:
                    outcomes = [error] * len(batch)
                for (_, future), outcome in zip(batch, outcomes, strict=True):
                    if future.done():
                        continue
                    if outcome is None:
                        future.set_result(None)
                    elif isinstance(outcome, asyncio.CancelledError):
                        future.cancel()
                    else:
                        future.set_exception(outcome)
                batch = []
        finally:
            # Cancelled at shutdown: whoever still waits hears it, rather than
            # waiting on a batch that will never be sent.
            for _, future in batch + self._pending:
                future.cancel()
            self._pending.clear()
            self._flusher = None
