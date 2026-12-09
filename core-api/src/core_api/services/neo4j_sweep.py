"""Reconcile Neo4j's memory liveness with Postgres.

The storage client mirrors deletes it can see the ids of (see
``neo4j_graph``). Deletes by filter or by run return only a count, and
quarantine is a status change, so those memories stay live in Neo4j until
this sweep visits them. Each round walks every ``Memory`` node in id order,
asks storage which are still live (``bulk_get_memories`` returns ``None`` for
a row that is deleted, quarantined or gone, the same rule as the Postgres
graph's evidence filter), and sets or clears ``deleted`` to match. Clearing
covers the way back: a memory released from quarantine is walked again.

Off unless NEO4J_URI is set. Every replica runs it; a round is idempotent,
so overlapping rounds repeat work but never disagree. Errors end the round
and are logged; the next round starts over.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from core_api.clients.storage_client import get_storage_client
from core_api.config import settings
from core_api.services import neo4j_graph

logger = logging.getLogger(__name__)

PAGE_SIZE = 1000

_PAGE = (
    "MATCH (m:Memory) WHERE m.id > $after "
    "RETURN m.id AS id, m.tenant_id AS tenant_id, m.deleted IS NOT NULL AS deleted "
    "ORDER BY m.id LIMIT $limit"
)
_SET = (
    "UNWIND $rows AS row MATCH (m:Memory {id: row.id}) "
    "SET m.deleted = CASE WHEN row.deleted THEN true ELSE null END"
)


async def reconcile_once(page_size: int = PAGE_SIZE) -> dict[str, int]:
    """One full pass. Returns how many memories were marked and unmarked."""
    counts = {"checked": 0, "marked": 0, "unmarked": 0}
    if not neo4j_graph.enabled():
        return counts
    sc = get_storage_client()
    after = ""
    async with neo4j_graph._get_driver().session(database=settings.neo4j_database) as session:
        while True:
            page = [r.data() async for r in await session.run(_PAGE, {"after": after, "limit": page_size})]
            if not page:
                return counts
            after = page[-1]["id"]
            counts["checked"] += len(page)
            by_tenant: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in page:
                by_tenant[row["tenant_id"]].append(row)
            flips: list[dict[str, Any]] = []
            for tenant_id, rows in by_tenant.items():
                found = await sc.bulk_get_memories([r["id"] for r in rows], tenant_id)
                for row, mem in zip(rows, found, strict=True):
                    should_be_deleted = mem is None
                    if should_be_deleted != row["deleted"]:
                        flips.append({"id": row["id"], "deleted": should_be_deleted})
                        counts["marked" if should_be_deleted else "unmarked"] += 1
            if flips:
                await (await session.run(_SET, {"rows": flips})).consume()


async def sweep_loop() -> None:
    """Run ``reconcile_once`` every NEO4J_SWEEP_INTERVAL_SECONDS until cancelled."""
    while True:
        try:
            counts = await reconcile_once()
            if counts["marked"] or counts["unmarked"]:
                logger.info("neo4j sweep %s", counts)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("neo4j sweep round failed (non-fatal)", exc_info=True)
        await asyncio.sleep(settings.neo4j_sweep_interval_seconds)
