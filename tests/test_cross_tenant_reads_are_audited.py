"""Every content read by a cross-tenant credential is in the log of the tenant it read.

A cross-tenant credential reads its home tenant and the tenants in its readable
set. core-api writes a ``cross_tenant_read`` audit event TO the tenant read
from, so that tenant's own audit log answers "who read from me". It did so for
``GET /memories`` without a ``tenant_id``, document search, the entity routes
and four MCP tools. These reads wrote nothing:

- reads pinned to one other tenant: ``GET /memories?tenant_id=``,
  ``GET /memories/{id}``, its contradictions and corrections, a correction by
  id, keystones, and the document get, query and list routes;
- reads across the readable set: REST ``/search`` and ``/recall`` (which always
  read the whole set, whichever tenant the body names), ``GET /memories/stats``,
  ``GET /documents/collections``, and ``caura_doc`` read, query and
  list_collections.

The tests record what ``audit_service.log_action`` is asked to write, so they
check the event a read leaves, not which helper wrote it.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import Request, Response

from core_api.auth import AuthContext
from core_api.config import settings
from core_api.routes import corrections as corrections_routes
from core_api.routes import documents as documents_routes
from core_api.routes import keystones as keystones_routes
from core_api.routes import memories as memories_routes
from core_api.services import audit_service
from tests._legacy_contracts import LEGACY_API_KEY_FIELD
from tests._mcp_test_helpers import stub_storage_client
from tests.conftest import new_tenant_id
from tests.test_cross_tenant_audit_surfaces import _memory_row_dict

HOME, SIBLING = "tenant-home", "tenant-sibling"
MEMORY_ID = UUID("00000000-0000-0000-0000-000000000001")
CORRECTION_ID = UUID("00000000-0000-0000-0000-000000000002")


@pytest.fixture
def audit(monkeypatch) -> list[dict]:
    """The audit events written during the test, in order."""
    events: list[dict] = []

    async def _record(**event) -> None:
        events.append(event)

    monkeypatch.setattr(audit_service, "log_action", _record)
    return events


def _cross_tenant_reads(events: list[dict]) -> list[tuple[str, str, int | None]]:
    """``(tenant logged to, surface, rows served from it)`` per cross-tenant read."""
    return [
        (
            e["tenant_id"],
            e["resource_type"],
            e["detail"]["result_count_from_this_tenant"],
        )
        for e in events
        if e["action"] == "cross_tenant_read"
    ]


def _cross_tenant_key() -> AuthContext:
    """A tenant-level cross-tenant credential: home plus one sibling."""
    return AuthContext(tenant_id=HOME, readable_tenant_ids=[HOME, SIBLING])


def _storage(monkeypatch, module, **returns) -> MagicMock:
    sc = MagicMock(name="storage_client")
    for name, value in returns.items():
        setattr(sc, name, AsyncMock(return_value=value))
    monkeypatch.setattr(module, "get_storage_client", lambda: sc)
    return sc


def _memory(tenant: str) -> dict:
    """A storage memory row with every field ``GET /memories/{id}`` serves."""
    return {
        **_memory_row_dict(tenant),
        "content_hash": "h",
        "subject_entity_id": None,
        "predicate": None,
        "object_value": None,
        "ts_valid_start": None,
        "ts_valid_end": None,
    }


def _doc(tenant: str) -> dict:
    return {
        "id": "00000000-0000-0000-0000-0000000000d1",
        "tenant_id": tenant,
        "collection": "things",
        "doc_id": "d1",
        "data": {},
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def _readable_memory_rows(monkeypatch) -> None:
    """Pass the by-id scope check and the receipt annotation unchanged."""
    monkeypatch.setattr(
        memories_routes, "authorize_memory_access", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(memories_routes, "schedule_exposure", MagicMock())
    monkeypatch.setattr(
        memories_routes,
        "annotate_memory_receipts",
        AsyncMock(side_effect=lambda items, **_: items),
    )


# ---------------------------------------------------------------------------
# One function per REST read: stub what it reads, then read ``tenant``
# ---------------------------------------------------------------------------


async def _list_memories(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(
        monkeypatch,
        memories_routes,
        list_memories_by_filters=[_memory(tenant), _memory(tenant)],
    )
    _readable_memory_rows(monkeypatch)
    # Called directly, so every query parameter is passed: an omitted one
    # would arrive as its ``Query(...)`` object, not its default.
    await memories_routes.list_memories(
        request=Request({"type": "http"}),
        response=Response(),
        tenant_id=tenant,
        fleet_id=None,
        agent_id=None,
        scope=None,
        written_by=None,
        memory_type=None,
        exclude_memory_types=None,
        created_after=None,
        created_before=None,
        status=None,
        visibility=None,
        run_id=None,
        baton_id=None,
        weight_min=None,
        weight_max=None,
        cursor=None,
        sort="created_at",
        order="desc",
        offset=0,
        limit=25,
        include_deleted=False,
        auth=auth,
    )


async def _memory_stats(
    monkeypatch, auth: AuthContext, tenant: str | None, by_tenant=None
) -> None:
    stats = {"total": 2, "by_type": {}, "by_agent": {}, "by_status": {}}
    if by_tenant is not None:
        stats["by_tenant"] = by_tenant
    _storage(monkeypatch, memories_routes, memory_stats_breakdown=stats)
    await memories_routes.memory_stats(
        tenant_id=tenant,
        fleet_id=None,
        agent_id=None,
        scope=None,
        memory_type=None,
        status=None,
        run_id=None,
        exclude_memory_types=None,
        created_after=None,
        created_before=None,
        include_deleted=False,
        auth=auth,
    )


async def _get_memory(monkeypatch, auth: AuthContext, tenant: str) -> None:
    detail = {
        "memory": _memory(tenant),
        "entity_links": [],
        "embedding_preview": None,
        "embedding_stats": None,
    }
    _storage(monkeypatch, memories_routes, get_memory_detail=detail)
    _readable_memory_rows(monkeypatch)
    await memories_routes.get_memory(memory_id=MEMORY_ID, tenant_id=tenant, auth=auth)


async def _get_contradictions(monkeypatch, auth: AuthContext, tenant: str) -> None:
    bundle = {"memory": _memory(tenant), "supersessors": [], "older": None}
    _storage(monkeypatch, memories_routes, get_memory_contradictions=bundle)
    _readable_memory_rows(monkeypatch)
    await memories_routes.get_contradictions(
        memory_id=MEMORY_ID, tenant_id=tenant, auth=auth
    )


def _readable_corrections(monkeypatch) -> None:
    monkeypatch.setattr(
        corrections_routes, "_readable_memory", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        corrections_routes, "redact_for_caller", lambda correction, **_: correction
    )


async def _get_correction(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(
        monkeypatch,
        corrections_routes,
        get_memory_correction={"memory_id": str(MEMORY_ID)},
    )
    _readable_corrections(monkeypatch)
    monkeypatch.setattr(
        corrections_routes,
        "refresh_correction",
        AsyncMock(side_effect=lambda _tenant, correction: correction),
    )
    await corrections_routes.get_correction(
        correction_id=CORRECTION_ID, tenant_id=tenant, auth=auth
    )


async def _list_memory_corrections(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(
        monkeypatch,
        corrections_routes,
        list_memory_corrections=[{"id": "c1"}, {"id": "c2"}],
    )
    _readable_corrections(monkeypatch)
    await corrections_routes.list_memory_corrections(
        memory_id=MEMORY_ID, tenant_id=tenant, limit=20, auth=auth
    )


async def _list_keystones(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(monkeypatch, keystones_routes, list_keystones=([{"id": "k1"}], False))
    monkeypatch.setattr(
        keystones_routes, "_principal", AsyncMock(return_value=(None, None))
    )
    await keystones_routes.list_keystones(
        response=Response(),
        tenant_id=tenant,
        fleet_id=None,
        agent_id=None,
        envelope=False,
        auth=auth,
    )


async def _get_document(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(monkeypatch, documents_routes, get_document=_doc(tenant))
    await documents_routes.get_document(
        doc_id="d1", tenant_id=tenant, collection="things", auth=auth
    )


async def _query_documents(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(
        monkeypatch, documents_routes, query_documents=[_doc(tenant), _doc(tenant)]
    )
    body = documents_routes.DocQueryRequest(tenant_id=tenant, collection="things")
    await documents_routes.query_documents(body=body, auth=auth)


async def _list_documents(monkeypatch, auth: AuthContext, tenant: str) -> None:
    _storage(monkeypatch, documents_routes, list_documents=[_doc(tenant)])
    await documents_routes.list_documents(
        tenant_id=tenant,
        collection="things",
        fleet_id=None,
        limit=50,
        offset=0,
        auth=auth,
    )


# (read, surface, rows it serves)
PINNED_READS = [
    pytest.param(
        _list_memories, "rest_memories_list", 2, id="GET /memories?tenant_id="
    ),
    pytest.param(
        _memory_stats, "rest_memories_stats", 2, id="GET /memories/stats?tenant_id="
    ),
    pytest.param(_get_memory, "rest_memory_get", 1, id="GET /memories/{id}"),
    pytest.param(
        _get_contradictions,
        "rest_memory_contradictions",
        1,
        id="GET /memories/{id}/contradictions",
    ),
    pytest.param(_get_correction, "rest_correction_get", 1, id="GET /corrections/{id}"),
    pytest.param(
        _list_memory_corrections,
        "rest_memory_corrections",
        2,
        id="GET /memories/{id}/corrections",
    ),
    pytest.param(_list_keystones, "rest_keystones_list", 1, id="GET /keystones"),
    pytest.param(_get_document, "rest_document_get", 1, id="GET /documents/{id}"),
    pytest.param(
        _query_documents, "rest_documents_query", 2, id="POST /documents/query"
    ),
    pytest.param(_list_documents, "rest_documents_list", 1, id="GET /documents"),
]


@pytest.mark.unit
@pytest.mark.parametrize(("read", "surface", "served"), PINNED_READS)
async def test_a_read_pinned_to_a_sibling_is_in_the_siblings_log(
    monkeypatch, audit, read, surface, served
):
    await read(monkeypatch, _cross_tenant_key(), SIBLING)

    assert _cross_tenant_reads(audit) == [(SIBLING, surface, served)]
    assert audit[0]["detail"]["home_tenant_id"] == HOME


@pytest.mark.unit
@pytest.mark.parametrize(("read", "surface", "served"), PINNED_READS)
async def test_a_read_of_the_home_tenant_is_not_a_cross_tenant_read(
    monkeypatch, audit, read, surface, served
):
    await read(monkeypatch, _cross_tenant_key(), HOME)

    assert _cross_tenant_reads(audit) == []


@pytest.mark.unit
async def test_stats_across_the_readable_set_are_in_each_source_tenants_log(
    monkeypatch, audit
):
    await _memory_stats(
        monkeypatch, _cross_tenant_key(), None, by_tenant={HOME: 1, SIBLING: 2}
    )

    assert _cross_tenant_reads(audit) == [(SIBLING, "rest_memories_stats", 2)]


@pytest.mark.unit
async def test_collections_across_the_readable_set_are_in_each_source_tenants_log(
    monkeypatch, audit
):
    """Counts merge by collection name, so no per-tenant count is reported."""
    collections = {"collections": [{"name": "things", "count": 3}]}
    _storage(monkeypatch, documents_routes, list_document_collections=collections)

    await documents_routes.list_collections(
        tenant_id=HOME, fleet_id=None, auth=_cross_tenant_key()
    )

    assert _cross_tenant_reads(audit) == [(SIBLING, "rest_documents_collections", None)]


@pytest.mark.unit
async def test_a_single_tenant_key_reads_nothing_cross_tenant(monkeypatch, audit):
    await _get_memory(
        monkeypatch, AuthContext(tenant_id=HOME, readable_tenant_ids=[HOME]), HOME
    )
    await audit_service.log_pinned_cross_tenant_read(
        AuthContext(tenant_id=HOME, readable_tenant_ids=[HOME]),
        SIBLING,
        surface="rest_memory_get",
    )
    await audit_service.log_widened_cross_tenant_read(
        AuthContext(tenant_id=HOME, readable_tenant_ids=[HOME]), surface="rest_search"
    )

    assert _cross_tenant_reads(audit) == []


@pytest.mark.unit
def test_rows_are_counted_by_tenant_whatever_their_shape():
    rows = [
        {"tenant_id": SIBLING},
        SimpleNamespace(tenant_id=SIBLING),
        {"tenant_id": HOME},
        {"id": "no-tenant"},
    ]

    assert audit_service.rows_per_tenant(rows) == {SIBLING: 2, HOME: 1}


# ---------------------------------------------------------------------------
# MCP caura_doc: the readable set widens read, query and list_collections
# ---------------------------------------------------------------------------


@pytest.fixture
def cross_tenant_mcp(mcp_env, monkeypatch):
    from core_api import mcp_server

    monkeypatch.setattr(mcp_server, "_get_tenant", lambda: HOME)
    monkeypatch.setattr(mcp_server, "_get_readable_tenants", lambda: [HOME, SIBLING])
    return mcp_server


@pytest.mark.unit
@pytest.mark.parametrize(
    ("op", "storage", "expected"),
    [
        pytest.param(
            {"op": "read", "collection": "things", "doc_id": "d1"},
            {"get_document": _doc(SIBLING)},
            [(SIBLING, "caura_doc_read", 1)],
            id="read",
        ),
        pytest.param(
            {"op": "query", "collection": "things"},
            {"query_documents": [_doc(SIBLING), _doc(HOME)]},
            [(SIBLING, "caura_doc_query", 1)],
            id="query",
        ),
        pytest.param(
            {"op": "list_collections"},
            {
                "list_document_collections": {
                    "collections": [{"name": "things", "count": 2}]
                }
            },
            [(SIBLING, "caura_doc_list_collections", None)],
            id="list_collections",
        ),
    ],
)
async def test_caura_doc_reads_across_the_readable_set_are_in_each_source_tenants_log(
    cross_tenant_mcp, monkeypatch, audit, op, storage, expected
):
    stub_storage_client(monkeypatch, **storage)

    await cross_tenant_mcp.caura_doc(**op, agent_id="a1")

    assert _cross_tenant_reads(audit) == expected


# ---------------------------------------------------------------------------
# REST search and recall, end to end through the gateway's identity headers
# ---------------------------------------------------------------------------

GATEWAY_SECRET = "test-gateway-secret"


@pytest.fixture
def via_gateway(monkeypatch):
    """Trust the gateway's identity headers, as core-api does behind it."""
    monkeypatch.setattr(settings, "is_standalone", False)
    monkeypatch.setattr(settings, LEGACY_API_KEY_FIELD, "")
    monkeypatch.setattr(settings, "gateway_shared_secret", GATEWAY_SECRET)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("route", "surface"),
    [("/api/v1/search", "rest_search"), ("/api/v1/recall", "rest_recall")],
)
async def test_a_search_reads_every_tenant_the_key_can_read(
    client, via_gateway, audit, route, surface
):
    """The body names the home tenant; the search still spans the readable set."""
    home, sibling = new_tenant_id(), new_tenant_id()
    resp = await client.post(
        route,
        headers={
            "X-Gateway-Secret": GATEWAY_SECRET,
            "X-Tenant-ID": home,
            "X-Readable-Tenant-IDs": f"{home},{sibling}",
        },
        json={"tenant_id": home, "query": "anything"},
    )

    assert resp.status_code == 200, resp.text
    # Nothing was found, so there is no count to report.
    assert _cross_tenant_reads(audit) == [(sibling, surface, None)]
