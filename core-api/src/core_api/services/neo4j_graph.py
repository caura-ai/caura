"""The Neo4j knowledge graph, written beside the Postgres one.

Off unless ``NEO4J_URI`` is set. When on, ``process_entity_extraction`` hands
each memory's resolved entities and relations here AFTER its Postgres writes,
and this module mirrors them into Neo4j, typed by :mod:`common.ontology`:

* ``(:Entity:<Type>:<Ancestor>... {id, tenant_id, fleet_id, name, type})``.
  ``id`` is the Postgres entity id, so the two stores name the same node the
  same way. A person is ``:Entity:Person:Agent``, so ``MATCH (a:Agent)`` finds
  people and organizations alike.
* ``(:Memory {id, tenant_id, fleet_id})-[:MENTIONS {role}]->(:Entity)``. A
  memory's mentions are replaced on every extraction, so a re-extracted memory
  does not keep the edges of its old text.
* ``(:Entity)-[:<RELATION_TYPE> {tenant_id, evidence, raw_types, weight}]->(:Entity)``,
  one edge per (from, type, to). ``evidence`` lists the memory ids that
  asserted it and ``weight`` counts them; ``raw_types`` keeps the model's own
  spellings.

Labels and relationship types cannot be Cypher parameters, so they are written
into the query text. Every one comes from the ontology's closed vocabulary and
is checked against it first; no extracted string reaches a query except as a
parameter.

The Postgres graph stays the system of record. Recall reads this graph only
when ``GRAPH_READ_BACKEND=neo4j``, through :func:`expand`, and falls back to
Postgres whenever that raises.
Nothing here can fail extraction: every error is logged and swallowed.

Deletes: a soft-deleted memory's node is marked ``deleted`` and recall skips
an edge none of whose evidence is live, as Postgres does (M-92). Tenant and
fleet purges remove their nodes. Mirrored from the storage client's
id-carrying deletes (``soft_delete_memory``, ``soft_delete_by_ids``) and its
purges. Deletes by filter or by run (storage returns only a count) and
quarantine are reconciled later by :mod:`core_api.services.neo4j_sweep`.
Not mirrored yet: entity merges.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from common import ontology
from common.constants import DEFAULT_RELATION_TYPE_WEIGHT, RELATION_TYPE_WEIGHTS
from core_api.config import settings
from core_api.constants import GRAPH_MAX_EXPANDED_ENTITIES

logger = logging.getLogger(__name__)

_driver: Any = None
_schema_ready = False

_SCHEMA = (
    "CREATE CONSTRAINT caura_entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT caura_memory_id IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE",
    "CREATE INDEX caura_entity_tenant IF NOT EXISTS FOR (e:Entity) ON (e.tenant_id)",
)


@dataclass(frozen=True)
class GraphEntity:
    id: UUID
    name: str
    raw_type: str
    role: str


@dataclass(frozen=True)
class GraphRelation:
    from_id: UUID
    raw_type: str
    to_id: UUID


def enabled() -> bool:
    return bool(settings.neo4j_uri)


def labels_for(type_: str) -> list[str]:
    """``person`` -> ``["Entity", "Person", "Agent"]``: the type and its ancestors."""
    # ``ancestors`` only walks ``ENTITY_TYPES``, so every label is an ontology name.
    return ["Entity"] + [t.title() for t in ontology.ancestors(type_) if t != ontology.ROOT_TYPE]


def relationship_type(relation_type: str) -> str:
    """``works_on`` -> ``WORKS_ON``, refusing anything outside the ontology."""
    if relation_type not in ontology.RELATION_TYPES:
        raise ValueError(f"not an ontology relation: {relation_type!r}")
    return relation_type.upper()


async def _best_effort(what: str, query: str, params: dict[str, Any]) -> bool:
    """Run one auto-commit query; True if it ran. Logs and swallows any error."""
    if not enabled():
        return False
    try:
        async with _get_driver().session(database=settings.neo4j_database) as session:
            await (await session.run(query, params)).consume()
    except Exception:
        logger.warning("neo4j %s failed (non-fatal)", what, exc_info=True)
        return False
    return True


async def mark_memories_deleted(tenant_id: str, memory_ids: list[str]) -> bool:
    """Mirror a soft delete: recall stops walking edges only these memories assert."""
    if not memory_ids:
        return False
    return await _best_effort(
        "delete mirror",
        "MATCH (m:Memory) WHERE m.id IN $ids AND m.tenant_id = $tenant_id SET m.deleted = true",
        {"ids": [str(i) for i in memory_ids], "tenant_id": tenant_id},
    )


async def purge(tenant_id: str, fleet_id: str | None = None) -> bool:
    """Mirror a tenant purge, or a fleet purge when ``fleet_id`` is given."""
    return await _best_effort(
        "purge mirror",
        "MATCH (n) WHERE n.tenant_id = $tenant_id AND ($fleet_id IS NULL OR n.fleet_id = $fleet_id) "
        "CALL { WITH n DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS",
        {"tenant_id": tenant_id, "fleet_id": fleet_id},
    )


def _get_driver() -> Any:
    global _driver
    if _driver is None:
        from neo4j import AsyncGraphDatabase

        _driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        )
    return _driver


async def close() -> None:
    """Close the driver at shutdown; a no-op when it was never opened."""
    global _driver, _schema_ready
    if _driver is not None:
        await _driver.close()
    _driver, _schema_ready = None, False


async def _ensure_schema(session: Any) -> None:
    global _schema_ready
    if _schema_ready:
        return
    for statement in _SCHEMA:
        await session.run(statement)
    _schema_ready = True


def build_statements(
    *,
    tenant_id: str,
    fleet_id: str | None,
    memory_id: UUID,
    entities: list[GraphEntity],
    relations: list[GraphRelation],
) -> list[tuple[str, dict[str, Any]]]:
    """The Cypher that mirrors one memory's graph, in the order it must run."""
    types = {e.id: ontology.entity_type(e.raw_type) for e in entities}
    statements: list[tuple[str, dict[str, Any]]] = []

    by_labels: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for e in entities:
        by_labels[tuple(labels_for(types[e.id]))].append(
            {"id": str(e.id), "name": e.name, "type": types[e.id]}
        )
    for labels, rows in by_labels.items():
        statements.append(
            (
                "UNWIND $rows AS row "
                "MERGE (e:Entity {id: row.id}) "
                f"SET e:{':'.join(labels)}, e.tenant_id = $tenant_id, e.fleet_id = $fleet_id, "
                "e.name = row.name, e.type = row.type",
                {"rows": rows, "tenant_id": tenant_id, "fleet_id": fleet_id},
            )
        )

    statements.append(
        (
            "MERGE (m:Memory {id: $memory_id}) "
            "SET m.tenant_id = $tenant_id, m.fleet_id = $fleet_id "
            "WITH m OPTIONAL MATCH (m)-[old:MENTIONS]->() DELETE old "
            "WITH DISTINCT m UNWIND $rows AS row "
            "MATCH (e:Entity {id: row.id}) "
            "MERGE (m)-[r:MENTIONS]->(e) SET r.role = row.role",
            {
                "memory_id": str(memory_id),
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "rows": [{"id": str(e.id), "role": e.role} for e in entities],
            },
        )
    )

    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in relations:
        if r.from_id not in types or r.to_id not in types:
            continue
        typed = ontology.relation(
            str(r.from_id), r.raw_type, str(r.to_id), from_type=types[r.from_id], to_type=types[r.to_id]
        )
        by_type[typed.relation_type].append(
            {"from_id": typed.from_entity, "to_id": typed.to_entity, "raw": typed.raw_type}
        )
    for relation_type, rows in by_type.items():
        statements.append(
            (
                "UNWIND $rows AS row "
                "MATCH (a:Entity {id: row.from_id}), (b:Entity {id: row.to_id}) "
                f"MERGE (a)-[r:{relationship_type(relation_type)}]->(b) "
                "ON CREATE SET r.tenant_id = $tenant_id, r.evidence = [], r.raw_types = [] "
                "SET r.evidence = CASE WHEN $memory_id IN r.evidence THEN r.evidence "
                "ELSE r.evidence + $memory_id END, "
                "r.raw_types = CASE WHEN row.raw IN r.raw_types THEN r.raw_types "
                "ELSE r.raw_types + row.raw END "
                "SET r.weight = size(r.evidence)",
                {"rows": rows, "tenant_id": tenant_id, "memory_id": str(memory_id)},
            )
        )
    return statements


async def mirror_extraction(
    *,
    tenant_id: str,
    fleet_id: str | None,
    memory_id: UUID,
    entities: list[GraphEntity],
    relations: list[GraphRelation],
) -> bool:
    """Write one memory's graph to Neo4j. True if written; never raises."""
    if not enabled() or not entities:
        return False
    statements = build_statements(
        tenant_id=tenant_id, fleet_id=fleet_id, memory_id=memory_id, entities=entities, relations=relations
    )

    async def _write(tx: Any) -> None:
        for query, params in statements:
            await tx.run(query, params)

    try:
        async with _get_driver().session(database=settings.neo4j_database) as session:
            await _ensure_schema(session)
            await session.execute_write(_write)
    except Exception:
        logger.warning("neo4j mirror failed for memory %s (non-fatal)", memory_id, exc_info=True)
        return False
    return True


# Both directions, as the Postgres expansion walks both. ``b:Entity`` leaves
# out the Memory nodes, and with them MENTIONS edges. An edge is walked only
# while some memory asserting it is not deleted (M-92).
_EXPAND = (
    "MATCH (a:Entity)-[r]-(b:Entity) "
    "WHERE a.id IN $ids AND a.tenant_id = $tenant_id AND b.tenant_id = $tenant_id "
    "AND ($fleet_id IS NULL OR b.fleet_id IS NULL OR b.fleet_id = $fleet_id) "
    "AND (size(r.evidence) = 0 OR EXISTS { MATCH (m:Memory) WHERE m.id IN r.evidence AND m.deleted IS NULL }) "
    "RETURN b.id AS id, type(r) AS type"
)


def edge_weight(relationship_type: str) -> float:
    """The same per-type weight the Postgres expansion gives an edge."""
    return RELATION_TYPE_WEIGHTS.get(relationship_type.lower(), DEFAULT_RELATION_TYPE_WEIGHT)


async def expand(
    seed_entity_ids: list[UUID],
    tenant_id: str,
    fleet_id: str | None,
    max_hops: int,
) -> dict[UUID, tuple[int, float]]:
    """Recall's graph expansion over Neo4j: ``{entity_id: (hop, weight)}``.

    The contract of ``entity_expand_graph`` in core-storage-api, walked the
    same way: seeds at hop 0 / weight 1.0, one query per hop over edges in
    both directions, each entity kept at the hop it is first reached with the
    heaviest edge that reached it, and the frontier capped at
    ``GRAPH_MAX_EXPANDED_ENTITIES`` by (weight desc, id). A fleet keeps
    neighbours in that fleet or in none. An edge whose every evidence memory
    is marked deleted is skipped.

    Raises on any Neo4j error; the caller falls back to Postgres.
    """
    hops: dict[UUID, tuple[int, float]] = dict.fromkeys(seed_entity_ids, (0, 1.0))
    frontier: set[UUID] = set(seed_entity_ids)
    from neo4j import READ_ACCESS

    async with _get_driver().session(
        database=settings.neo4j_database, default_access_mode=READ_ACCESS
    ) as session:
        for hop in range(1, max_hops + 1):
            if not frontier:
                break
            if len(frontier) > GRAPH_MAX_EXPANDED_ENTITIES:
                frontier = set(
                    sorted(frontier, key=lambda eid: (-hops.get(eid, (hop, 0.0))[1], eid))[
                        :GRAPH_MAX_EXPANDED_ENTITIES
                    ]
                )
            result = await session.run(
                _EXPAND, {"ids": [str(e) for e in frontier], "tenant_id": tenant_id, "fleet_id": fleet_id}
            )
            neighbours: dict[UUID, float] = {}
            async for row in result:
                eid, w = UUID(row["id"]), edge_weight(row["type"])
                if w > neighbours.get(eid, -1.0):
                    neighbours[eid] = w
            for eid, w in neighbours.items():
                hops.setdefault(eid, (hop, w))
            frontier = neighbours.keys() - {eid for eid, (h, _) in hops.items() if h < hop}
    return hops
