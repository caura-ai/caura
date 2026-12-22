"""ResolveEntities — merge duplicate entities via embedding-based resolution.

DB-free as of Fix 2 Ph6: the entire merge (pgvector pair-find, union-find
clustering, per-dupe SAVEPOINT re-pointing) runs in ONE atomic core-storage-api
transaction behind ``POST /entities/resolve``. This step only reads tuning from
``ctx.data`` + ``core_api.constants``, calls the storage client, and maps the
response into the same ``ctx.data`` outputs + ``StepResult`` it produced before.

Each call takes the tenant's next batch of unchecked entities and stamps it, so
the step calls again until a batch comes back short (none left) or
``ENTITY_RESOLUTION_SWEEP_BUDGET_SECONDS`` is spent. It used to send one batch
of 100, and storage took the same first 100 every night.
"""

from __future__ import annotations

import logging
import time

from core_api.clients.storage_client import get_storage_client
from core_api.constants import (
    ENTITY_RESOLUTION_BATCH_SIZE,
    ENTITY_RESOLUTION_CANDIDATE_LIMIT,
    ENTITY_RESOLUTION_SWEEP_BUDGET_SECONDS,
    ENTITY_RESOLUTION_THRESHOLD,
)
from core_api.pipeline.context import PipelineContext
from core_api.pipeline.step import StepOutcome, StepResult

logger = logging.getLogger(__name__)


class ResolveEntities:
    """Merge duplicate entities whose name embeddings exceed the similarity threshold."""

    @property
    def name(self) -> str:
        return "resolve_entities"

    async def execute(self, ctx: PipelineContext) -> StepResult | None:
        tenant_id: str = ctx.data["tenant_id"]
        fleet_id: str | None = ctx.data.get("fleet_id")
        batch_size: int = ctx.data.get("entity_resolution_batch_size", ENTITY_RESOLUTION_BATCH_SIZE)
        threshold: float = ctx.data.get("entity_resolution_threshold", ENTITY_RESOLUTION_THRESHOLD)

        deadline = time.monotonic() + ENTITY_RESOLUTION_SWEEP_BUDGET_SECONDS
        merge_count = clusters = cluster_errors = checked = 0
        merged_entity_ids: list[str] = []
        found_pairs = False
        failure: str | None = None
        while True:
            resp = await get_storage_client().resolve_entities(
                tenant_id=tenant_id,
                fleet_id=fleet_id,
                batch_size=batch_size,
                threshold=threshold,
                candidate_limit=ENTITY_RESOLUTION_CANDIDATE_LIMIT,
            )
            # Storage reports "all clusters failed to merge" as an ``error``
            # key (it cannot return a StepResult across HTTP). The batch is
            # stamped all the same, so the sweep goes on to the next one.
            if "error" in resp:
                failure = resp["error"]
            if not resp.get("skipped"):
                found_pairs = True
                merge_count += resp.get("merge_count", 0)
                clusters += resp.get("clusters", 0)
                merged_entity_ids.extend(resp.get("merged_entity_ids", []))
            cluster_errors += resp.get("cluster_errors", 0)
            # A storage without ``checked`` takes one batch and never stamps it.
            batch_checked = resp.get("checked", 0)
            checked += batch_checked
            if batch_checked < batch_size or time.monotonic() >= deadline:
                break

        if batch_checked == batch_size:
            logger.info(
                "Entity resolution for tenant %s stopped at its budget after %d entities; the next run continues",
                tenant_id,
                checked,
            )

        # No similar pairs in any batch → nothing to merge (mirrors the
        # source's early SKIPPED return when the pair-find query is empty). A
        # pairs-found-but-zero-merges run still returns SUCCESS(0) like the
        # source.
        if not found_pairs:
            return StepResult(StepOutcome.SKIPPED)
        # FAILED as before only when no merge landed at all; a batch whose
        # clusters all failed beside batches that merged is a partial run,
        # as a failed cluster beside merged ones is within a batch (L-51).
        if failure is not None and merge_count == 0:
            return StepResult(
                StepOutcome.FAILED,
                detail={"error": failure, "cluster_errors": cluster_errors},
            )

        ctx.data["merge_count"] = merge_count
        ctx.data["merged_entity_ids"] = merged_entity_ids

        return StepResult(
            StepOutcome.SUCCESS,
            detail={
                "merge_count": merge_count,
                "clusters": clusters,
                "cluster_errors": cluster_errors,
                "merged_entity_ids": merged_entity_ids,
                "checked": checked,
            },
        )
