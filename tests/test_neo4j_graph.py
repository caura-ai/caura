"""The Neo4j graph (``core_api.services.neo4j_graph``): the extraction mirror and recall's expansion over it.

Unit tests build the Cypher without a database. The ``live`` tests write to a
real Neo4j and run only when ``NEO4J_TEST_URI`` names one, e.g.:

    docker run -d -e NEO4J_AUTH=neo4j/caura-test-pw -p 127.0.0.1:57687:7687 neo4j:5.26-community
    NEO4J_TEST_URI=bolt://127.0.0.1:57687 NEO4J_TEST_PASSWORD=caura-test-pw pytest tests/test_neo4j_graph.py
"""

from __future__ import annotations

import asyncio
import os
import uuid
from types import SimpleNamespace

import pytest

from core_api.config import Settings, settings
from core_api.pipeline.steps.search.classify_query import ClassifyQuery
from core_api.services import entity_extraction_worker as worker
from core_api.services import neo4j_graph as g

ALICE, ACME, ATLAS, REPORT = (uuid.uuid4() for _ in range(4))
MEMORY = uuid.uuid4()


def _entities() -> list[g.GraphEntity]:
    return [
        g.GraphEntity(ALICE, "alice", "person", "subject"),
        g.GraphEntity(ACME, "acme", "company", "mentioned"),
        g.GraphEntity(ATLAS, "atlas", "project", "object"),
        g.GraphEntity(REPORT, "q3 report", "document", "mentioned"),
    ]


def _relations() -> list[g.GraphRelation]:
    return [
        g.GraphRelation(ALICE, "working_on", ATLAS),
        g.GraphRelation(ALICE, "employed by", ACME),
        g.GraphRelation(ALICE, "created", REPORT),  # inverse: report created_by alice
        g.GraphRelation(ATLAS, "admires", ACME),  # not in the ontology
        g.GraphRelation(ALICE, "works_on", uuid.uuid4()),  # endpoint not in this memory
    ]


def _statements() -> list[tuple[str, dict]]:
    return g.build_statements(
        tenant_id="t-1",
        fleet_id=None,
        memory_id=MEMORY,
        entities=_entities(),
        relations=_relations(),
    )


# ── labels and relationship types ─────────────────────────────────────────


def test_labels_carry_the_type_and_its_ancestors():
    assert g.labels_for("person") == ["Entity", "Person", "Agent"]
    assert g.labels_for("project") == ["Entity", "Project", "Work"]
    assert g.labels_for("concept") == ["Entity", "Concept"]
    assert g.labels_for("not-a-type") == ["Entity", "Unknown"]


def test_relationship_types_come_only_from_the_ontology():
    assert g.relationship_type("works_on") == "WORKS_ON"
    with pytest.raises(ValueError):
        g.relationship_type("works_on]->(x) DETACH DELETE x //")


# ── the statements one memory produces ───────────────────────────────────


def test_entities_are_typed_and_grouped_by_label_set():
    nodes = [(q, p) for q, p in _statements() if "MERGE (e:Entity" in q]
    by_type = {row["type"]: q for q, p in nodes for row in p["rows"]}
    assert set(by_type) == {"person", "organization", "project", "artifact"}
    assert "SET e:Entity:Person:Agent," in by_type["person"]
    assert (
        "SET e:Entity:Organization:Agent," in by_type["organization"]
    )  # "company" mapped
    assert "SET e:Entity:Artifact:Work," in by_type["artifact"]  # "document" mapped


def test_the_memory_replaces_its_mentions():
    (query, params) = next((q, p) for q, p in _statements() if "MERGE (m:Memory" in q)
    assert "DELETE old" in query
    assert params["memory_id"] == str(MEMORY)
    assert {r["id"]: r["role"] for r in params["rows"]}[str(ALICE)] == "subject"


def test_relations_are_typed_through_the_ontology():
    edges = {}
    for query, params in _statements():
        if "MERGE (a)-[r:" in query:
            rel = query.split("MERGE (a)-[r:", 1)[1].split("]", 1)[0]
            edges[rel] = params["rows"]
    assert edges["WORKS_ON"] == [
        {"from_id": str(ALICE), "to_id": str(ATLAS), "raw": "working_on"}
    ]
    assert edges["WORKS_FOR"] == [
        {"from_id": str(ALICE), "to_id": str(ACME), "raw": "employed by"}
    ]
    assert edges["CREATED_BY"] == [
        {"from_id": str(REPORT), "to_id": str(ALICE), "raw": "created"}
    ]
    assert edges["RELATED_TO"] == [
        {"from_id": str(ATLAS), "to_id": str(ACME), "raw": "admires"}
    ]
    assert (
        sum(len(rows) for rows in edges.values()) == 4
    )  # the dangling edge is left out


# ── on/off and failure ────────────────────────────────────────────────────


async def test_off_without_a_uri(monkeypatch):
    monkeypatch.setattr(settings, "neo4j_uri", "")
    monkeypatch.setattr(
        g, "_get_driver", lambda: pytest.fail("driver opened while off")
    )
    assert not g.enabled()
    assert (
        await g.mirror_extraction(
            tenant_id="t-1",
            fleet_id=None,
            memory_id=MEMORY,
            entities=_entities(),
            relations=[],
        )
        is False
    )


async def test_a_neo4j_failure_never_raises(monkeypatch):
    class _Broken:
        def session(self, **_kw):
            raise ConnectionError("neo4j is down")

    monkeypatch.setattr(settings, "neo4j_uri", "bolt://nowhere:7687")
    monkeypatch.setattr(g, "_get_driver", lambda: _Broken())
    assert (
        await g.mirror_extraction(
            tenant_id="t-1",
            fleet_id=None,
            memory_id=MEMORY,
            entities=_entities(),
            relations=[],
        )
        is False
    )


# ── the extraction worker hands over what it wrote ────────────────────────


async def test_the_worker_hands_over_resolved_entities_and_edges(monkeypatch):
    seen = {}

    async def _capture(**kwargs):
        seen.update(kwargs)
        return True

    monkeypatch.setattr(g, "mirror_extraction", _capture)
    filtered = [
        ("alice", "person", "subject"),
        ("Alice", "person", "mentioned"),
        ("atlas", "project", "object"),
    ]
    name_to_id = {"alice": ALICE, "Alice": ALICE, "atlas": ATLAS}
    relations = [
        SimpleNamespace(
            from_entity="alice", relation_type="works_on", to_entity="atlas"
        ),
        SimpleNamespace(from_entity="alice", relation_type="uses", to_entity="nobody"),
    ]
    await worker._mirror_to_neo4j(
        MEMORY, "t-1", "f-1", filtered, name_to_id, {}, relations
    )
    assert [e.id for e in seen["entities"]] == [ALICE, ATLAS]  # once per id
    assert seen["relations"] == [g.GraphRelation(ALICE, "works_on", ATLAS)]
    assert (seen["tenant_id"], seen["fleet_id"], seen["memory_id"]) == (
        "t-1",
        "f-1",
        MEMORY,
    )


# ── recall's graph expansion ──────────────────────────────────────────────


def test_edges_weigh_what_they_weigh_in_postgres():
    assert g.edge_weight("WORKS_ON") == 1.0
    assert g.edge_weight("USES") == 0.7
    assert g.edge_weight("LOCATED_IN") == 0.3
    assert g.edge_weight("WORKS_FOR") == 0.5  # not in the table: the default


def test_neo4j_reads_need_a_uri():
    with pytest.raises(ValueError, match="NEO4J_URI"):
        Settings(graph_read_backend="neo4j", neo4j_uri="")
    assert (
        Settings(
            graph_read_backend="neo4j", neo4j_uri="bolt://x:7687"
        ).graph_read_backend
        == "neo4j"
    )


class _Storage:
    def __init__(self):
        self.calls = []

    async def expand_graph(self, data):
        self.calls.append(data["fleet_id"])
        return {
            str(ALICE): {"hop": 0, "weight": 1.0},
            str(ACME): {"hop": 1, "weight": 0.5},
        }


async def _recall_expand(sc) -> dict:
    return await ClassifyQuery._expand_per_fleet(sc, [ALICE], "t-1", ["f-1"], 2)


async def test_recall_reads_postgres_by_default(monkeypatch):
    monkeypatch.setattr(settings, "graph_read_backend", "postgres")
    monkeypatch.setattr(
        g, "expand", lambda *a: pytest.fail("neo4j read while postgres selected")
    )
    sc = _Storage()
    assert await _recall_expand(sc) == {ALICE: (0, 1.0), ACME: (1, 0.5)}
    assert sc.calls == ["f-1"]


async def test_recall_reads_neo4j_when_selected(monkeypatch):
    async def _neo4j(seeds, tenant_id, fleet_id, max_hops):
        assert (seeds, tenant_id, fleet_id, max_hops) == ([ALICE], "t-1", "f-1", 2)
        return {ALICE: (0, 1.0), ATLAS: (1, 1.0)}

    monkeypatch.setattr(settings, "graph_read_backend", "neo4j")
    monkeypatch.setattr(g, "expand", _neo4j)
    sc = _Storage()
    assert await _recall_expand(sc) == {ALICE: (0, 1.0), ATLAS: (1, 1.0)}
    assert sc.calls == []


async def test_recall_falls_back_to_postgres_when_neo4j_fails(monkeypatch):
    async def _down(*_a):
        raise ConnectionError("neo4j is down")

    monkeypatch.setattr(settings, "graph_read_backend", "neo4j")
    monkeypatch.setattr(g, "expand", _down)
    sc = _Storage()
    assert await _recall_expand(sc) == {ALICE: (0, 1.0), ACME: (1, 0.5)}
    assert sc.calls == ["f-1"]


# ── deletes reach Neo4j through the storage client ───────────────────────


@pytest.fixture
def mirrored(monkeypatch):
    from core_api.clients import storage_client

    calls = []

    async def _mark(tenant_id, ids):
        calls.append(("deleted", tenant_id, list(ids)))
        return True

    async def _purge(tenant_id, fleet_id=None):
        calls.append(("purged", tenant_id, fleet_id))
        return True

    monkeypatch.setattr(g, "mark_memories_deleted", _mark)
    monkeypatch.setattr(g, "purge", _purge)
    sc = storage_client.CoreStorageClient.__new__(storage_client.CoreStorageClient)
    return sc, calls


async def test_a_soft_delete_is_mirrored_only_when_storage_deleted(
    mirrored, monkeypatch
):
    sc, calls = mirrored
    results = iter([True, False])

    async def _delete(*_a, **_kw):
        return next(results)

    monkeypatch.setattr(sc, "_delete", _delete, raising=False)
    assert await sc.soft_delete_memory("m-1", "t-1") is True
    assert await sc.soft_delete_memory("m-2", "t-1") is False
    assert calls == [("deleted", "t-1", ["m-1"])]


async def test_bulk_deletes_and_purges_are_mirrored(mirrored, monkeypatch):
    sc, calls = mirrored

    async def _post(path, data, **_kw):
        return {"deleted": 2 if path.endswith("by-ids") else {"memories": 2}}

    monkeypatch.setattr(sc, "_post", _post, raising=False)
    assert await sc.soft_delete_by_ids("t-1", ["m-1", "m-2"]) == 2
    await sc.purge_fleet_data("t-1", "f-1")
    await sc.purge_tenant_data("t-1")
    assert calls == [
        ("deleted", "t-1", ["m-1", "m-2"]),
        ("purged", "t-1", "f-1"),
        ("purged", "t-1", None),
    ]


async def test_delete_mirrors_are_off_without_a_uri(monkeypatch):
    monkeypatch.setattr(settings, "neo4j_uri", "")
    monkeypatch.setattr(
        g, "_get_driver", lambda: pytest.fail("driver opened while off")
    )
    assert await g.mark_memories_deleted("t-1", ["m-1"]) is False
    assert await g.purge("t-1") is False


async def test_a_delete_mirror_failure_never_raises(monkeypatch):
    class _Broken:
        def session(self, **_kw):
            raise ConnectionError("neo4j is down")

    monkeypatch.setattr(settings, "neo4j_uri", "bolt://nowhere:7687")
    monkeypatch.setattr(g, "_get_driver", lambda: _Broken())
    assert await g.mark_memories_deleted("t-1", ["m-1"]) is False
    assert await g.purge("t-1", "f-1") is False


# ── against a real Neo4j ──────────────────────────────────────────────────

live = pytest.mark.skipif(
    not os.environ.get("NEO4J_TEST_URI"), reason="NEO4J_TEST_URI not set"
)


@pytest.fixture
async def neo4j(monkeypatch):
    monkeypatch.setattr(settings, "neo4j_uri", os.environ["NEO4J_TEST_URI"])
    monkeypatch.setattr(
        settings, "neo4j_user", os.environ.get("NEO4J_TEST_USER", "neo4j")
    )
    monkeypatch.setattr(
        settings,
        "neo4j_password",
        type(settings.neo4j_password)(os.environ.get("NEO4J_TEST_PASSWORD", "")),
    )
    await g.close()
    tenant = f"test-{uuid.uuid4()}"

    async def query(cypher: str, **params):
        async with g._get_driver().session(database=settings.neo4j_database) as s:
            result = await s.run(cypher, {"tenant": tenant, **params})
            return [r.data() async for r in result]

    yield tenant, query
    await query("MATCH (n {tenant_id: $tenant}) DETACH DELETE n")
    await g.close()


async def _mirror(tenant: str, memory: uuid.UUID, entities, relations) -> bool:
    return await g.mirror_extraction(
        tenant_id=tenant,
        fleet_id=None,
        memory_id=memory,
        entities=entities,
        relations=relations,
    )


@live
async def test_live_one_memory_lands_typed(neo4j):
    tenant, query = neo4j
    assert await _mirror(tenant, MEMORY, _entities(), _relations())
    agents = await query(
        "MATCH (a:Agent {tenant_id: $tenant}) RETURN a.name AS name ORDER BY name"
    )
    assert [r["name"] for r in agents] == ["acme", "alice"]
    edges = await query(
        "MATCH (a:Entity {tenant_id: $tenant})-[r]->(b:Entity) "
        "RETURN a.name AS a, type(r) AS t, b.name AS b, r.weight AS w ORDER BY t"
    )
    assert [(e["a"], e["t"], e["b"], e["w"]) for e in edges] == [
        ("q3 report", "CREATED_BY", "alice", 1),
        ("atlas", "RELATED_TO", "acme", 1),
        ("alice", "WORKS_FOR", "acme", 1),
        ("alice", "WORKS_ON", "atlas", 1),
    ]
    mentions = await query(
        "MATCH (m:Memory {id: $m})-[r:MENTIONS]->(e) RETURN count(r) AS n",
        m=str(MEMORY),
    )
    assert mentions == [{"n": 4}]


@live
async def test_live_rerunning_a_memory_changes_nothing_and_a_second_memory_adds_evidence(
    neo4j,
):
    tenant, query = neo4j
    second = uuid.uuid4()
    edge = [g.GraphRelation(ALICE, "works_on", ATLAS)]
    assert await _mirror(tenant, MEMORY, _entities(), edge)
    assert await _mirror(tenant, MEMORY, _entities(), edge)
    assert await _mirror(tenant, second, _entities()[:3], edge)
    (row,) = await query(
        "MATCH (:Entity {tenant_id: $tenant})-[r:WORKS_ON]->() RETURN r.weight AS w, r.evidence AS ev"
    )
    assert row["w"] == 2
    assert set(row["ev"]) == {str(MEMORY), str(second)}
    nodes = await query("MATCH (e:Entity {tenant_id: $tenant}) RETURN count(e) AS n")
    assert nodes == [{"n": 4}]


@live
async def test_live_re_extraction_replaces_the_memorys_mentions(neo4j):
    tenant, query = neo4j
    assert await _mirror(tenant, MEMORY, _entities(), [])
    assert await _mirror(tenant, MEMORY, _entities()[:1], [])
    mentioned = await query(
        "MATCH (:Memory {id: $m})-[:MENTIONS]->(e) RETURN e.name AS name", m=str(MEMORY)
    )
    assert mentioned == [{"name": "alice"}]


@live
async def test_live_expand_walks_both_directions_by_hop_and_weight(neo4j):
    tenant, _query = neo4j
    assert await _mirror(tenant, MEMORY, _entities(), _relations())
    # alice -WORKS_ON-> atlas, alice -WORKS_FOR-> acme, report -CREATED_BY-> alice,
    # atlas -RELATED_TO-> acme
    one = await g.expand([ATLAS], tenant, None, 1)
    assert one == {ATLAS: (0, 1.0), ALICE: (1, 1.0), ACME: (1, 0.5)}
    two = await g.expand([ATLAS], tenant, None, 2)
    assert two == {**one, REPORT: (2, 1.0)}


@live
async def test_live_expand_stays_in_its_tenant_and_fleet(neo4j):
    tenant, query = neo4j
    assert await _mirror(tenant, MEMORY, _entities(), _relations())
    assert await g.expand([ATLAS], f"other-{tenant}", None, 2) == {ATLAS: (0, 1.0)}
    await query("MATCH (e:Entity {id: $id}) SET e.fleet_id = 'fleet-b'", id=str(ALICE))
    in_a = await g.expand([ATLAS], tenant, "fleet-a", 2)
    assert (
        ALICE not in in_a and REPORT not in in_a
    )  # alice is fleet-b; report is reached only through her
    assert ACME in in_a  # no fleet: visible to every fleet
    assert ALICE in await g.expand([ATLAS], tenant, "fleet-b", 2)


@live
async def test_live_an_edge_lives_while_any_of_its_evidence_does(neo4j):
    tenant, _query = neo4j
    second = uuid.uuid4()
    edge = [g.GraphRelation(ALICE, "works_on", ATLAS)]
    assert await _mirror(tenant, MEMORY, _entities(), edge)
    assert await _mirror(tenant, second, _entities(), edge)
    assert await g.mark_memories_deleted(tenant, [str(MEMORY)])
    assert ATLAS in await g.expand(
        [ALICE], tenant, None, 1
    )  # the second memory still asserts it
    assert await g.mark_memories_deleted(tenant, [str(second)])
    assert await g.expand([ALICE], tenant, None, 1) == {ALICE: (0, 1.0)}


@live
async def test_live_a_delete_in_another_tenant_changes_nothing(neo4j):
    tenant, _query = neo4j
    assert await _mirror(
        tenant, MEMORY, _entities(), [g.GraphRelation(ALICE, "works_on", ATLAS)]
    )
    assert await g.mark_memories_deleted(f"other-{tenant}", [str(MEMORY)])
    assert ATLAS in await g.expand([ALICE], tenant, None, 1)


@live
async def test_live_purges_remove_their_tenant_or_fleet(neo4j):
    tenant, query = neo4j
    assert await _mirror(tenant, MEMORY, _entities(), _relations())
    await query("MATCH (e:Entity {id: $id}) SET e.fleet_id = 'fleet-b'", id=str(ALICE))
    assert await g.purge(tenant, "fleet-b")
    names = await query(
        "MATCH (e:Entity {tenant_id: $tenant}) RETURN e.name AS name ORDER BY name"
    )
    assert [r["name"] for r in names] == ["acme", "atlas", "q3 report"]
    assert await g.purge(tenant)
    assert await query("MATCH (n {tenant_id: $tenant}) RETURN count(n) AS n") == [
        {"n": 0}
    ]


# ── the liveness sweep (core_api.services.neo4j_sweep) ───────────────────


class _LiveSet:
    """A stand-in for ``bulk_get_memories``: a row for each live id, else None."""

    def __init__(self, live: set[str]):
        self.live = live
        self.calls: list[tuple[str, list[str]]] = []

    async def bulk_get_memories(self, ids, tenant_id, **_kw):
        self.calls.append((tenant_id, list(ids)))
        return [{"id": i} if i in self.live else None for i in ids]


async def test_the_sweep_is_off_without_a_uri(monkeypatch):
    from core_api.services import neo4j_sweep

    monkeypatch.setattr(settings, "neo4j_uri", "")
    monkeypatch.setattr(
        neo4j_sweep,
        "get_storage_client",
        lambda: pytest.fail("storage asked while off"),
    )
    assert await neo4j_sweep.reconcile_once() == {
        "checked": 0,
        "marked": 0,
        "unmarked": 0,
    }


async def test_a_failed_sweep_round_does_not_stop_the_loop(monkeypatch):
    from core_api.services import neo4j_sweep

    rounds = []

    async def _round():
        rounds.append(1)
        raise ConnectionError("neo4j is down")

    async def _sleep(_s):
        if len(rounds) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(neo4j_sweep, "reconcile_once", _round)
    monkeypatch.setattr(neo4j_sweep.asyncio, "sleep", _sleep)
    with pytest.raises(asyncio.CancelledError):
        await neo4j_sweep.sweep_loop()
    assert len(rounds) == 2


@live
async def test_live_the_sweep_marks_and_unmarks_to_match_postgres(neo4j, monkeypatch):
    from core_api.services import neo4j_sweep

    tenant, _query = neo4j
    second = uuid.uuid4()
    edge = [g.GraphRelation(ALICE, "works_on", ATLAS)]
    assert await _mirror(tenant, MEMORY, _entities(), edge)
    assert await _mirror(tenant, second, _entities(), edge)
    # Both memories went by filter (no ids reached Neo4j): the sweep finds them.
    storage = _LiveSet(set())
    monkeypatch.setattr(neo4j_sweep, "get_storage_client", lambda: storage)
    counts = await neo4j_sweep.reconcile_once(page_size=1)
    assert (
        counts["marked"] >= 2 and counts["unmarked"] == 0
    )  # other tests' tenants may be swept too
    assert await g.expand([ALICE], tenant, None, 1) == {ALICE: (0, 1.0)}
    # One comes back (released from quarantine): its edge is walked again.
    storage.live = {str(second)}
    counts = await neo4j_sweep.reconcile_once(page_size=1)
    assert counts["unmarked"] >= 1
    assert ATLAS in await g.expand([ALICE], tenant, None, 1)
    # A round with nothing to change changes nothing.
    assert (await neo4j_sweep.reconcile_once())["unmarked"] == 0
    # Each memory was looked up in its own tenant.
    assert all(
        t == tenant
        for t, ids in storage.calls
        if str(MEMORY) in ids or str(second) in ids
    )
