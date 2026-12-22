"""The dedup sweep's neighbour lookup is narrowed to one fleet by an index.

A near-duplicate pair never spans fleets, and the nightly sweep passes no fleet,
so ``memory_find_near_duplicate_pairs`` matches each neighbour to its
candidate's fleet inside the ``LATERAL``. That match was spelled
``n.fleet_id IS NOT DISTINCT FROM c.fleet_id``, which Postgres cannot use as an
index condition. On a 231k-row prod tenant whose shared rows sit in 8 fleets,
each candidate's lookup read all 166,508 of the tenant's live shared rows and
dropped 165,033 of them for being in another fleet: ~0.57s per candidate, so
every 500-row batch outran its statement timeout and the sweep fell behind.

``ix_memories_tenant_fleet`` (migration 001) answers the match once each kind
of candidate fleet gets its own branch: ``n.fleet_id = c.fleet_id`` for a
fleet, ``n.fleet_id IS NULL`` for none. An ``OR`` of those two arms is not
enough; under a plain index scan it stays a filter, which is the plan this test
saw for it. So this pins, on the statement the service actually issues, that
with that index as the table's only one both fleet matches are index
conditions. ``tests/test_lifecycle_visibility_and_entity_identity.py`` pins
what the match means (pairs stay in one fleet, NULL pairs only with NULL).

That index condition still reads every row of the fleet, ~10µs a row. In prod
on 2026-12-01 one tenant's 91k-row fleet took 1.15s a candidate, so the sweep
checked 225 rows a night. A fleet larger than ``_DEDUP_EXACT_FLEET_MAX_ROWS``
now walks ``ix_memories_embedding_hnsw`` instead: 2.5ms a candidate on the same
rows, with the same pairs. The rest of this file pins that each candidate runs
the branch its fleet's size calls for, that the large branch keeps the fleet
out of the fleet index, and that it still pairs only inside one fleet.
"""

from __future__ import annotations

import contextlib
import json
import re
import uuid

import pytest
from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ARRAY

import core_storage_api.services.postgres_service as ps
from tests.conftest import plan_with_only_index

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _capture_pairs_statement(monkeypatch) -> list:
    """Collect the pairs statement, bound to its parameters, as the sweep issues it."""
    captured: list = []
    real_get_session = ps.get_session

    @contextlib.asynccontextmanager
    async def _wrapped():
        async with real_get_session() as session:

            class _Spy:
                async def execute(self, stmt, params=None, *args, **kwargs):
                    if "LATERAL" in str(stmt):
                        # ``plan_with_only_index`` renders binds as literals,
                        # which a list can only be once it is typed.
                        binds = [
                            bindparam(k, v, type_=ARRAY(Text)) if isinstance(v, list) else bindparam(k, v)
                            for k, v in params.items()
                        ]
                        captured.append(stmt.bindparams(*binds))
                    return await session.execute(stmt, params, *args, **kwargs)

                def __getattr__(self, name):
                    # Everything else the caller does, such as a merge's
                    # ``begin_nested``, goes to the real session.
                    return getattr(session, name)

            yield _Spy()

    monkeypatch.setattr(ps, "get_session", _wrapped)
    return captured


async def test_the_nightly_sweep_finds_neighbours_through_the_fleet_index(
    _ensure_schema, tenant_id, monkeypatch
) -> None:
    captured = _capture_pairs_statement(monkeypatch)
    await ps.PostgresService().memory_find_near_duplicate_pairs(
        tenant_id=tenant_id, fleet_id=None, batch_size=10
    )
    [stmt] = captured

    plan = await plan_with_only_index(stmt, "ix_memories_tenant_fleet")
    # The candidates are not narrowed by fleet (the sweep passed none). Counting
    # a fleet's rows matches ``f.fleet_id``; a neighbour lookup matches the
    # candidate's.
    index_conds = [line for line in plan.splitlines() if "Index Cond:" in line]
    neighbour_fleet_conds = [
        line for line in index_conds if re.search(r"\(fleet_id = (?!f\.)\w+\.fleet_id\)", line)
    ]
    assert len(neighbour_fleet_conds) == 1, (
        f"a small fleet's neighbour lookup is not narrowed by index, or a large one's is:\n{plan}"
    )
    assert any("(fleet_id IS NULL)" in line for line in index_conds), (
        f"a candidate with no fleet does not narrow its neighbour lookup by index:\n{plan}"
    )


async def test_a_large_fleets_neighbours_can_come_from_the_vector_index(
    _ensure_schema, tenant_id, monkeypatch
) -> None:
    captured = _capture_pairs_statement(monkeypatch)
    await ps.PostgresService().memory_find_near_duplicate_pairs(
        tenant_id=tenant_id, fleet_id=None, batch_size=10
    )
    [stmt] = captured

    plan = await plan_with_only_index(stmt, "ix_memories_embedding_hnsw")
    # Each plan node starts at an arrow; keep the HNSW scans with what follows.
    nodes = re.split(r"\n\s*->\s*", plan)
    hnsw_fleet_scans = [
        node
        for node in nodes
        if "Index Scan using ix_memories_embedding_hnsw" in node
        and "((fleet_id || ''::text) = c.fleet_id)" in node
    ]
    assert hnsw_fleet_scans, f"a large fleet's neighbours can't come from the vector index:\n{plan}"


async def test_each_fleet_runs_the_branch_its_size_calls_for(_ensure_schema, monkeypatch) -> None:
    monkeypatch.setattr(ps, "_DEDUP_EXACT_FLEET_MAX_ROWS", 3)
    svc = ps.PostgresService()
    tenant = f"test-tenant-{uuid.uuid4().hex[:8]}"

    def vector(axis: int, nudge: float = 0.0) -> list[float]:
        v = [0.0] * 1024
        v[axis] = 1.0
        v[axis + 1] = nudge
        return v

    async def memory(fleet_id: str, embedding: list[float], tenant_id: str = tenant):
        row = await svc.memory_add(
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": "dedup-branch-tester",
                "content": f"dedup branch canary {uuid.uuid4()}",
                "memory_type": "fact",
                "weight": 0.5,
                "status": "active",
                "visibility": "scope_team",
                "embedding": embedding,
            }
        )
        return row.id

    # Four rows make "large" a large fleet; two of them are a near-duplicate pair.
    large_a = await memory("large", vector(0))
    large_b = await memory("large", vector(0, 0.01))
    await memory("large", vector(10))
    await memory("large", vector(20))
    small_a = await memory("small", vector(30))
    small_b = await memory("small", vector(30, 0.01))
    # The same vector in another fleet and in another tenant must not pair.
    await memory("other", vector(0, 0.005))
    await memory("large", vector(0, 0.005), tenant_id=f"test-tenant-{uuid.uuid4().hex[:8]}")

    captured = _capture_pairs_statement(monkeypatch)
    rows = await svc.memory_find_near_duplicate_pairs(tenant_id=tenant, fleet_id=None, batch_size=50)
    pairs = {frozenset((c, n)) for c, n, _ in rows if n is not None}
    assert pairs == {frozenset((large_a, large_b)), frozenset((small_a, small_b))}

    [stmt] = captured
    plan = await _executed_plan(stmt)
    large_scans = [s for s in _neighbour_scans(plan) if "|| ''" in s["match"]]
    exact_scans = [
        s for s in _neighbour_scans(plan) if "fleet_id = c.fleet_id" in s["match"] and "||" not in s["match"]
    ]
    assert [s["loops"] for s in large_scans] == [4], plan
    # Two candidates in "small" and one in "other".
    assert [s["loops"] for s in exact_scans] == [3], plan


async def _executed_plan(stmt, *, seqscan_off: bool = False) -> dict:
    from core_storage_api.database.init import get_engine

    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    async with get_engine().connect() as conn:
        if seqscan_off:
            await conn.execute(text("SET LOCAL enable_seqscan = off"))
        result = await conn.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}"))
        await conn.rollback()
    raw = result.scalar_one()
    return (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]


def _neighbour_scans(plan: dict, *, relation: str = "memories", alias_prefix: str = "n") -> list[dict]:
    """The scans of ``relation`` in a neighbour branch, with what they match
    on and how many candidates ran them."""
    found = []
    stack = [plan]
    while stack:
        node = stack.pop()
        stack.extend(node.get("Plans", []))
        if node.get("Relation Name") == relation and str(node.get("Alias", "")).startswith(alias_prefix):
            match = f"{node.get('Index Cond', '')} {node.get('Filter', '')}"
            found.append({"match": match, "loops": node.get("Actual Loops", 0)})
    return found
