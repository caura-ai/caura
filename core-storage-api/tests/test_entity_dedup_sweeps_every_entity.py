"""The nightly entity duplicate merge reaches every entity, and fast.

``entity_resolve_duplicates`` took a tenant's first ``batch_size`` entities by
``id`` every night, the same ones each time: in prod on 2026-12-01, 100 of one
tenant's 409,694. Each was scored against every entity of its type in the
tenant, ~87k rows and 587ms an entity. Now a batch is the tenant's unchecked
entities and is stamped (migration 082), and a type with more than
``_ENTITY_DEDUP_EXACT_GROUP_MAX_ROWS`` entities walks
``ix_entities_name_embedding_hnsw`` instead (~12ms in prod).
"""

from __future__ import annotations

import contextlib
import uuid

import pytest
from sqlalchemy import select, text

import core_storage_api.services.postgres_service as ps
from common.models import Entity
from core_storage_api.services.postgres_service import get_session
from tests.conftest import plan_with_only_index
from tests.test_dedup_neighbours_use_the_fleet_index import (
    _capture_pairs_statement,
    _executed_plan,
    _neighbour_scans,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _tenant() -> str:
    return f"test-tenant-{uuid.uuid4().hex[:8]}"


def _vector(axis: int, nudge: float = 0.0) -> list[float]:
    v = [0.0] * 1024
    v[axis] = 1.0
    v[axis + 1] = nudge
    return v


async def _entity(
    tenant: str,
    name: str,
    embedding: list[float],
    *,
    entity_type: str = "tool",
    fleet_id: str | None = None,
    entity_id: uuid.UUID | None = None,
) -> uuid.UUID:
    entity_id = entity_id or uuid.uuid4()
    async with get_session() as session:
        session.add(
            Entity(
                id=entity_id,
                tenant_id=tenant,
                fleet_id=fleet_id,
                entity_type=entity_type,
                canonical_name=name,
                name_embedding=embedding,
            )
        )
    return entity_id


async def _resolve(tenant: str, batch_size: int = 100) -> dict:
    return await ps.PostgresService().entity_resolve_duplicates(
        tenant_id=tenant, fleet_id=None, batch_size=batch_size, threshold=0.85, candidate_limit=3
    )


async def _checked(tenant: str) -> set[uuid.UUID]:
    async with get_session() as session:
        rows = await session.execute(
            select(Entity.id).where(Entity.tenant_id == tenant, Entity.dedup_checked_at.is_not(None))
        )
        return set(rows.scalars())


async def test_each_batch_takes_the_next_unchecked_entities(_ensure_schema) -> None:
    tenant = _tenant()
    written = {await _entity(tenant, f"tool {i}", _vector(10 * i)) for i in range(5)}

    seen: list[set[uuid.UUID]] = []
    for expected in (2, 2, 1, 0):
        before = await _checked(tenant)
        resp = await _resolve(tenant, batch_size=2)
        assert resp["checked"] == expected
        seen.append(await _checked(tenant) - before)

    assert [len(s) for s in seen] == [2, 2, 1, 0]
    assert set().union(*seen) == written


async def test_a_duplicate_written_after_its_twin_was_checked_is_merged(_ensure_schema) -> None:
    # The later one has the higher id. Pairs used to be looked for only from
    # the lower-id side, so with the first one checked the pair was never found.
    tenant = _tenant()
    low = uuid.UUID(int=uuid.uuid4().int >> 4)  # leading hex digit 0
    high = uuid.UUID(int=uuid.uuid4().int | (0xF << 124))  # leading hex digit f
    first = await _entity(tenant, "Acme", _vector(0), entity_id=low)
    assert (await _resolve(tenant))["checked"] == 1

    later = await _entity(tenant, "Acme Corporation", _vector(0, 0.01), entity_id=high)
    resp = await _resolve(tenant)

    assert resp["merge_count"] == 1
    assert set(resp["merged_entity_ids"]) <= {str(first), str(later)}


async def test_a_renamed_entity_is_checked_again(_ensure_schema) -> None:
    tenant = _tenant()
    entity_id = await _entity(tenant, "Acme", _vector(0))
    await _resolve(tenant)
    svc = ps.PostgresService()

    await svc.entity_update(entity_id, tenant, {"attributes": {"note": "unchanged name"}})
    assert entity_id in await _checked(tenant)

    await svc.entity_update(entity_id, tenant, {"canonical_name": "Acme Inc"})
    assert entity_id not in await _checked(tenant)


async def test_a_large_types_neighbours_can_come_from_the_vector_index(_ensure_schema, monkeypatch) -> None:
    tenant = _tenant()
    await _entity(tenant, "Acme", _vector(0))
    captured = _capture_pairs_statement(monkeypatch)
    await _resolve(tenant)
    [stmt] = captured

    plan = await plan_with_only_index(stmt, "ix_entities_name_embedding_hnsw", table="entities")
    nodes = plan.split("->")
    assert any(
        "Index Scan using ix_entities_name_embedding_hnsw" in node
        and "((tenant_id || ''::text) = " in node
        and "((entity_type || ''::text) = " in node
        for node in nodes
    ), f"a large type's neighbours can't come from the vector index:\n{plan}"

    plan = await plan_with_only_index(stmt, "uq_entities_tenant_type_name_fleet", table="entities")
    type_conds = [
        line
        for line in plan.splitlines()
        if "Index Cond:" in line and "(entity_type = b.entity_type)" in line
    ]
    assert len(type_conds) == 1, (
        f"a small type is not scored through the unique index, or a large one is:\n{plan}"
    )


async def test_each_entity_runs_the_branch_its_type_size_calls_for(_ensure_schema, monkeypatch) -> None:
    monkeypatch.setattr(ps, "_ENTITY_DEDUP_EXACT_GROUP_MAX_ROWS", 3)
    tenant = _tenant()
    # Four tools, one pair among them, make "tool" a large type.
    tool_a = await _entity(tenant, "Acme", _vector(0))
    tool_b = await _entity(tenant, "Acme Corporation", _vector(0, 0.01))
    await _entity(tenant, "Wrench", _vector(10))
    await _entity(tenant, "Hammer", _vector(20))
    person_a = await _entity(tenant, "Dana", _vector(30), entity_type="person")
    person_b = await _entity(tenant, "Dana Smith", _vector(30, 0.01), entity_type="person")
    # The same name in another fleet, another type and another tenant must not pair.
    other_fleet = await _entity(tenant, "Acme Ltd", _vector(0, 0.005), fleet_id="elsewhere")
    other_type = await _entity(tenant, "Acme the band", _vector(0, 0.005), entity_type="band")
    other_tenant = await _entity(_tenant(), "Acme Co", _vector(0, 0.005))

    captured = _capture_pairs_statement(monkeypatch)
    resp = await _resolve(tenant)
    merged = set(resp["merged_entity_ids"])
    assert len(merged & {str(tool_a), str(tool_b)}) == 1
    assert len(merged & {str(person_a), str(person_b)}) == 1
    assert not merged & {str(other_fleet), str(other_type), str(other_tenant)}

    # Run the same statement again on the surviving rows, unchecked, to see
    # which branch each entity took.
    async with get_session() as session:
        await session.execute(
            text("UPDATE entities SET dedup_checked_at = NULL WHERE tenant_id = :t"), {"t": tenant}
        )
        counts = dict(
            (
                await session.execute(
                    text("SELECT entity_type, count(*) FROM entities WHERE tenant_id = :t GROUP BY 1"),
                    {"t": tenant},
                )
            ).all()
        )
    [stmt] = captured
    plan = await _executed_plan(stmt, seqscan_off=True)
    scans = _neighbour_scans(plan, relation="entities", alias_prefix="e")
    large = [s["loops"] for s in scans if "(tenant_id || ''::text)" in s["match"]]
    exact = [s["loops"] for s in scans if "(entity_type = b.entity_type)" in s["match"]]
    assert large == [counts["tool"]], plan
    assert exact == [counts["person"] + counts["band"]], plan


async def test_sequential_scans_are_off_for_the_pair_statement_alone(_ensure_schema, monkeypatch) -> None:
    # With every btree kept out of a large type's lookup, a sequential scan of
    # every entity is the planner's other choice. In prod that lookup timed out
    # (2026-12-01); with sequential scans off it walked the vector index. The
    # merges after it keep the default.
    tenant = _tenant()
    await _entity(tenant, "Acme", _vector(0))
    seen: list[tuple[str, tuple]] = []
    real_get_session = ps.get_session

    @contextlib.asynccontextmanager
    async def _recording():
        async with real_get_session() as session:

            class _Recorder:
                async def execute(self, stmt, params=None, *args, **kwargs):
                    compiled = stmt.compile()
                    seen.append(("LATERAL" in str(stmt), tuple(compiled.params.values())))
                    return await session.execute(stmt, params, *args, **kwargs)

                def __getattr__(self, name):
                    return getattr(session, name)

            yield _Recorder()

    monkeypatch.setattr(ps, "get_session", _recording)
    await _resolve(tenant)

    pair = next(i for i, (is_pair, _) in enumerate(seen) if is_pair)
    assert seen[pair - 1][1] == ("enable_seqscan", "off", True)
    assert seen[pair + 1][1] == ("enable_seqscan", "on", True)
