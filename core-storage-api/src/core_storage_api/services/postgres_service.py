"""PostgreSQL service -- all database queries for core tables.

Single point of DB access for the OSS core-storage-api.  Every query that
was previously spread across eight repository classes now lives here, grouped
by domain: memories, entities, agents, documents, fleet, audit, reports, tasks.

Session management uses a module-level ``async_sessionmaker`` backed by the
shared engine from ``core_storage_api.database.init.get_engine``.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import struct
from collections import OrderedDict, defaultdict
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Date,
    DateTime,
    Integer,
    String,
    Table,
    Text,
    and_,
    any_,
    bindparam,
    case,
    cast,
    delete,
    distinct,
    exists,
    false,
    func,
    literal,
    literal_column,
    null,
    or_,
    select,
    text,
    true,
    tuple_,
)
from sqlalchemy import column as sql_column
from sqlalchemy import table as sql_table
from sqlalchemy import update as sql_update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased, defer, load_only
from sqlalchemy.sql.dml import ReturningInsert
from sqlalchemy.sql.selectable import Select

from common import duplicate_memory, permanent_failure
from common.constants import (
    CONTRADICTED_STATUSES,
    CONTRADICTION_CANDIDATE_MAX,
    CONTRADICTION_SIMILARITY_THRESHOLD,
    DEFAULT_RELATION_TYPE_WEIGHT,
    ENCRYPTED_SETTING_PREFIXES,
    ENTITY_RESOLUTION_CANDIDATE_LIMIT,
    GRAPH_MAX_ENTITIES,
    GRAPH_MAX_EXPANDED_ENTITIES,
    GRAPH_MAX_HOPS,
    GRAPH_MAX_RELATIONS,
    HOLD_KEY,
    INGEST_DOCUMENTS_COLLECTION,
    LIVE_MEMORY_STATUSES,
    NODE_PRINCIPAL_TENANT,
    NON_EVIDENCE_SOURCE_URIS,
    PLACEHOLDER_AGENT_IDS,
    QUARANTINE_EXITS,
    QUARANTINE_REJECT_ACTION,
    QUARANTINE_REJECTED,
    QUARANTINE_RELEASE_ACTION,
    QUARANTINED_MEMORY_STATUS,
    RECALL_BOOST_SCALE,
    RELATION_TYPE_WEIGHTS,
    REPORT_RUNNING_STALE_AFTER,
    SEMANTIC_DEDUP_CANDIDATE_LIMIT,
    SEMANTIC_DEDUP_THRESHOLD,
    SESSION_ROLLBACK_ACTION,
    TYPE_DECAY_DAYS,
    VERIFIED_BOOST_DEFAULT_FACTORS,
    predicate_cluster,
)
from common.entity_naming import (
    canonical_match_key,
    has_identifier_or_qualifier,
    normalize_entity_name,
    same_identifier_signature,
)
from common.events.lifecycle_purge_request import MEMORY_RETENTION_MAX_DAYS, MEMORY_RETENTION_MIN_DAYS
from common.models import (
    Agent,
    AgentActivityDigest,
    AgentTombstone,
    AuditChainHead,
    AuditLog,
    BackgroundTaskLog,
    Base,
    BatonRecipient,
    CrystallizationReport,
    Document,
    Entity,
    FleetCommand,
    FleetNode,
    IdempotencyResponse,
    LifecycleAudit,
    Memory,
    MemoryConflict,
    MemoryEntityLink,
    MemoryProjection,
    ProjectionModel,
    Relation,
    RelationEvidence,
)
from common.models.capability_usage import CapabilityUsage
from common.models.entity import LINK_SOURCE_CALLER, LINK_SOURCE_EXTRACTION
from common.models.memory import (
    DEFAULT_VERIFICATION_STATUS,
    PENDING_EMBEDDING_SQL,
    PENDING_ENRICHMENT_SQL,
    PENDING_FANOUT_SQL,
    PENDING_WORK_SQL,
    STRANDED_EMBEDDING_SQL,
    VERIFIED_STATUSES,
    is_real_source_uri,
)
from common.models.memory_correction import (
    MAX_RECIPIENTS,
    NOTICE_STATES,
    MemoryCorrection,
    MemoryCorrectionRecipient,
)
from common.models.memory_exposure import MemoryExposure
from common.models.organization_settings import OrganizationSettings, OrganizationSettingsAudit
from common.models.recall_log import RecallCandidate, RecallEvent
from common.models.tenant_usage_counter import TenantUsageCounter
from common.models.usage_minutes import LlmUsageMinute, UsageFlushBatch, ValueUsageMinute
from common.models.value_metering import AgentSession, MemoryOrigin, MemoryReuse
from common.organization_settings_merge import diff_settings, merge_settings_update
from common.settings_version import SETTINGS_VERSION_KEY, version_of
from core_storage_api.observability import PhaseTimer, db_measure
from core_storage_api.request_bounds import bound_metadata_merge
from core_storage_api.schemas import MEMORY_LIST_FIELDS, orm_to_dict
from core_storage_api.services.audit_chain import (
    GENESIS_PREV_HASH,
    assert_pii_safe,
    canonical_created_at,
    canonical_event,
    compute_event_hash,
    scrub_pii,
)
from core_storage_api.services.corpus_counts import CorpusCountCache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Session factories (singletons)
# ---------------------------------------------------------------------------
#
# Two factories bound to two engines: writer (primary) and reader
# (replica when ``read_database_url`` is set, else the primary). The
# factories are lazy so tests can swap the underlying engines before
# the first request without touching service-module state.

_session_factory: async_sessionmaker[AsyncSession] | None = None
_read_session_factory: async_sessionmaker[AsyncSession] | None = None


def _get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        from core_storage_api.database.init import get_engine

        _session_factory = async_sessionmaker(
            get_engine(),
            expire_on_commit=False,
        )
    return _session_factory


def _get_read_session_factory() -> async_sessionmaker[AsyncSession]:
    global _read_session_factory
    if _read_session_factory is None:
        from core_storage_api.database.init import get_read_engine

        _read_session_factory = async_sessionmaker(
            get_read_engine(),
            expire_on_commit=False,
        )
    return _read_session_factory


def _ordered_link_rows(rows: list[dict]) -> list[dict]:
    """Dedup ``memory_entity_links`` rows by key and fix one global insert order.

    A statement carrying several pairs takes its row locks in the order it is
    given them. Two concurrent statements covering an overlapping set in
    different orders each take one key and then wait on the other's
    transaction — a cycle Postgres resolves by killing one of them, which
    reaches the caller as a 500 on an ordinary write rather than as anything
    about locking.

    ``ON CONFLICT`` does not help with that, which an earlier comment on
    ``memory_add_entity_links`` claimed it did. The clause decides what happens
    once the wait resolves, not whether there is a wait: an inserter whose key
    is held by an in-flight transaction blocks until that transaction ends,
    measured at the shape used here. Sorting is the whole mitigation, and it is
    the one ``evolve_service`` already applies to ``related_ids`` before its
    multi-row UPDATE.

    Sorted on the STRING form of each id so the order is the same for callers
    that pass ``UUID`` objects and callers that pass strings; a mixed batch
    would otherwise order by object identity and defeat the point.

    First occurrence of a repeated key wins — the row a single ``DO NOTHING``
    statement would have kept anyway, so deduping here changes no result.
    """
    by_key: dict[tuple[str, str], dict] = {}
    for row in rows:
        by_key.setdefault((str(row["memory_id"]), str(row["entity_id"])), row)
    return [by_key[key] for key in sorted(by_key)]


def _ordered_memory_lock_select(memory_ids: list[UUID], tenant_id: str) -> Select[Memory]:
    """``SELECT ... FOR UPDATE`` over ``memories``, locked in one global order.

    Same hazard as ``_ordered_link_rows`` one table up. A multi-row
    ``FOR UPDATE`` takes its row locks in the order the executor produces
    them, and ``WHERE id IN (...)`` fixes no order at all — so this statement
    and a concurrent link insert can take the same two parent memories in
    opposite orders and cycle. Measured: with the orders crossed, Postgres
    kills one side; with them agreed, the later writer only waits.

    ``ORDER BY id`` is the whole mitigation, and it has to be THIS key to be
    worth anything: the link path sorts on the string form of the id
    (``_ordered_link_rows``), and Postgres orders the ``uuid`` type by its 16
    bytes. Those two agree — checked over 500 random v4 ids, both against
    ``sorted(str(...))`` and against ``sorted(key=.int)`` — which is what makes
    the two paths agree rather than merely each being internally consistent.
    """
    return (
        select(Memory)
        .where(
            Memory.id.in_(memory_ids),
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
        )
        .order_by(Memory.id)
        .with_for_update()
    )


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """Transactional writer session; commits on success, rolls back on error."""
    factory = _get_session_factory()
    async with factory() as session:
        async with session.begin():
            yield session


@asynccontextmanager
async def get_read_session() -> AsyncIterator[AsyncSession]:
    """Reader session — no explicit transaction wrapper since these are
    query-only paths. Routes to the replica engine when
    ``settings.read_database_url`` is set; otherwise shares the primary
    pool (OSS standalone — unchanged behavior).

    Do NOT use for read-your-writes flows inside a single request; use
    :func:`get_session` for those so the read sees the same transaction
    scope as the write.
    """
    factory = _get_read_session_factory()
    async with factory() as session:
        yield session


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _normalized_object_sql(column):
    """SQL-side object normalisation for the RDF conflict compare (A35).

    ``memory_find_rdf_conflicts`` selects a conflict with
    ``Memory.object_value != object_value`` — raw string inequality. So
    "7,500 rpm" and "7500 RPM" read as two DIFFERENT values for one
    (subject, predicate) and the row is flagged as a contradiction it is not.
    A false conflict is not free: the loser carries a 0.5 ranking penalty, so
    a formatting difference quietly demotes a correct memory.

    Normalises SHAPE only — case, whitespace, thousands separators — and
    deliberately nothing semantic. "7500 rpm" and "7500 per minute" still
    compare as different, because unit synonymy is open-ended and getting it
    wrong in the other direction SUPPRESSES a real contradiction, which is the
    worse failure. Same conservative line as A65's predicate canonicaliser.

    Applied identically to the column and the bound parameter so the two can
    never drift apart. It does cost the index on ``object_value``, which is
    acceptable here: the query has already narrowed to one
    (tenant, subject_entity_id, predicate) before this predicate is evaluated.
    """
    return func.lower(func.regexp_replace(column, r"[\s,]", "", "g"))


def pending_work_count_stmt(filters: list[ColumnElement[bool]]) -> Select:
    """``(embedding, enrichment, fanout, stranded embedding)`` counts over ``filters``.

    lme-0929-m-03. ``PENDING_WORK_SQL`` is ANDed in verbatim so the query
    implies the predicate of the partial index ``ix_memories_pending_work``
    (built from the same constant) and the planner can serve it from that
    index, which holds only pending rows. Module-level so the plan can be
    checked against the exact statement the service runs. The stranded count
    (L-96) is a subset of the embedding one, so it needs no other rows.
    """
    return select(
        func.count().filter(text(PENDING_EMBEDDING_SQL)),
        func.count().filter(text(PENDING_ENRICHMENT_SQL)),
        func.count().filter(text(PENDING_FANOUT_SQL)),
        func.count().filter(text(STRANDED_EMBEDDING_SQL)),
    ).where(*filters, text(PENDING_WORK_SQL))


def derived_rows_where(tenant_id: str, parent_ids: Any) -> list[ColumnElement[bool]]:
    """Live rows of ``tenant_id`` derived from ``parent_ids``.

    B25 (M-52, M-53). Auto-chunk and atomic-fact children link to their parent
    only through ``metadata.parent_memory_id``. ``parent_ids`` is a list of id
    strings or a subquery selecting them. Implies the predicate of the partial
    index ``ix_memories_parent_memory_id`` (migration 058), keyed on the same
    expression, so the lookup reads derived rows only. Module-level so the plan
    can be checked against the exact predicate the service runs.
    """
    return [
        Memory.tenant_id == tenant_id,
        Memory.deleted_at.is_(None),
        Memory.metadata_["parent_memory_id"].astext.in_(parent_ids),
    ]


def session_rows_where(tenant_id: str, session_id: str) -> list[ColumnElement[bool]]:
    """Rows of ``tenant_id`` the broker wrote in ``session_id`` and hasn't deleted.

    g2.9. The broker stamps each memory it writes with ``metadata.session_id``;
    the rows derived from one carry only ``metadata.parent_memory_id``
    (``derived_rows_where``). Implies the predicate of the partial index
    ``ix_memories_session`` (migration 062), keyed on the same expression.
    Module-level so the plan can be checked against the exact predicate the
    service runs.
    """
    return [
        Memory.tenant_id == tenant_id,
        Memory.deleted_at.is_(None),
        Memory.metadata_["session_id"].astext == session_id,
    ]


def held_rows_where(tenant_id: str) -> list[ColumnElement[bool]]:
    """The held memories of ``tenant_id``: the review queue (g2.9).

    Implies the predicate of the partial index ``ix_memories_held`` (migration
    062), keyed on ``(tenant_id, created_at, id)``, so the queue and its count
    read held rows only. Module-level for the same plan check.

    A held write's auto-chunks are left out (g2.8): they are released or
    rejected with it, so the queue lists the write once.
    """
    return [
        Memory.tenant_id == tenant_id,
        Memory.deleted_at.is_(None),
        Memory.status == QUARANTINED_MEMORY_STATUS,
        Memory.metadata_["parent_memory_id"].astext.is_(None),
    ]


async def _change_derived_rows(
    session: AsyncSession, tenant_id: str, parent_id: str, derived: dict
) -> list[dict]:
    """Carry a parent PATCH to the live rows derived from it (B25, M-53).

    Runs inside ``memory_update``'s transaction, under the parent's row lock,
    so the children change exactly when the parent does. ``derived`` holds any
    of three changes:

    - ``soft_delete_children``: a content edit removes every child live when
      it lands, and the rows derived from those go with them, as on every
      delete. Returns the children it took (``id``, ``agent_id``) for core-api
      to audit. Not a list core-api read earlier: a child committed after that
      read, such as a late fan-out of the old text, would have survived, and a
      child another request deleted meanwhile would have been audited here.
    - ``visibility`` with ``wider``, the values wider than it: a child holding
      one of those is narrowed. The caller owns that order, and widening never
      cascades.
    - ``mirror_expires_at`` with ``expires_at``: every child gets the parent's
      ``expires_at``, ``None`` included.

    ``parent_id`` is compared as the string the children store, as in
    ``memory_find_children_by_parent_id``.
    """
    children = derived_rows_where(tenant_id, [parent_id])
    deleted: list[dict] = []
    if derived.get("soft_delete_children"):
        now = datetime.now(UTC)
        gone = {"deleted_at": now, "status": "deleted", "status_changed_at": now}
        taken = await session.execute(
            sql_update(Memory).where(*children).values(**gone).returning(Memory.id, Memory.agent_id)
        )
        deleted = [{"id": str(row.id), "agent_id": row.agent_id} for row in taken]
        if deleted:
            taken_ids = [child["id"] for child in deleted]
            await session.execute(
                sql_update(Memory).where(*derived_rows_where(tenant_id, taken_ids)).values(**gone)
            )
    if derived.get("visibility") is not None and derived.get("wider"):
        await session.execute(
            sql_update(Memory)
            .where(*children, Memory.visibility.in_(list(derived["wider"])))
            .values(visibility=derived["visibility"])
        )
    if derived.get("mirror_expires_at"):
        expires_at = derived.get("expires_at")
        await session.execute(
            sql_update(Memory)
            .where(*children, Memory.expires_at.is_distinct_from(expires_at))
            .values(expires_at=expires_at)
        )
    return deleted


def _fleet_scope_clause(
    model,
    fleet_ids: Sequence[str],
    *,
    strict: bool,
    include_org_visibility: bool = True,
):
    """The fleet predicate for a read, in one place (C27).

    Wire contract D4 (RATIFIED) defines a NULL ``fleet_id`` as tenant-shared BY
    DESIGN: a row written without a fleet is readable by every fleet in the
    tenant. That is the default here and stays the default — this is an opt-in
    strict mode, not a bug fix, and flipping the default would silently hide
    rows that tenants deliberately wrote as shared.

    ``strict=True`` drops ONLY the null-fleet disjunct. ``scope_org`` survives
    in both modes: it is an explicit visibility TIER a writer chose, not an
    accident of a missing fleet, so a tenant asking for fleet isolation is not
    asking to revoke it. Narrowing that too would make the switch mean two
    things at once.

    Centralised because A54 established what happens otherwise — the identical
    predicate lived in several queries, one was fixed, and the leak simply moved
    to the next copy. Every fleet-scoped read builds its clause here so "strict"
    cannot mean different things in different queries.
    """
    disjuncts = [model.fleet_id.in_(fleet_ids)]
    if not strict:
        disjuncts.append(model.fleet_id.is_(None))
    if include_org_visibility:
        disjuncts.append(model.visibility == "scope_org")
    return or_(*disjuncts)


# Every visibility a reader with no agent identity may see. ``scope_agent`` is
# private to its author; anything outside the three known values is unknown and
# therefore not shared (see ``_visibility_scope_clause``).
_SHARED_VISIBILITIES = ("scope_team", "scope_org")


def _visibility_scope_clause(
    caller_agent_id: str | None, caller_tenant_id: str | None = None
) -> ColumnElement[bool]:
    """The read visibility predicate, in one place — the sibling of
    ``_fleet_scope_clause`` above, and centralised for the reason its docstring
    gives.

    With an identity: ``scope_org``/``scope_team`` always, plus the caller's OWN
    ``scope_agent`` rows. Without one, every ``scope_agent`` row is dropped —
    a credential that authenticates no agent is entitled to none of them. The
    one exception is a signed-in person, who sees every scope: the readers
    that serve one skip this predicate (``include_scope_agent``, or
    ``exclude_scope_agent=False``) rather than pass it an identity.

    "Own" means the caller's agent id IN THE CALLER'S HOME TENANT
    (``caller_tenant_id``). ``agent_id`` is unique only per tenant
    (``uq_agents_tenant_agent``), so on a read whose tenant predicate is wider
    than the home tenant — ``readable_tenant_ids`` widening, or a pinned read of
    a sibling tenant — a bare ``agent_id`` match would hand back a SIBLING
    tenant's private rows written by a different agent that merely shares the
    name. ``caller_tenant_id=None`` with an identity means the caller did not
    say; every reader passes its request ``tenant_id`` then, which is the home
    tenant for every caller that does not pin a sibling.

    Spelled as an allow-list, NOT as ``!= "scope_agent" OR agent_id ==
    caller``. ``Memory.visibility`` is plain Text with no CHECK constraint, so
    the two forms differ on any value outside the three: the allow-list omits
    it, the negation admits it. Every reader here has to make the same choice,
    which is the argument for the predicate living in one place — a count that
    disagrees with the list it summarises is the bug this was extracted for.
    The no-identity arm is an allow-list for the same reason.

    (``Memory.visibility`` is NOT NULL with a server default, so the
    three-valued-logic NULL pitfall does not apply to either form.)
    """
    if not caller_agent_id:
        return Memory.visibility.in_(_SHARED_VISIBILITIES)
    own_rows = [
        Memory.visibility == "scope_agent",
        Memory.agent_id == caller_agent_id,
    ]
    if caller_tenant_id:
        own_rows.append(Memory.tenant_id == caller_tenant_id)
    return or_(
        Memory.visibility == "scope_org",
        Memory.visibility == "scope_team",
        and_(*own_rows),
    )


def _fts_guard_clause(query: str, ts_query: ColumnElement[Any]) -> ColumnElement[bool]:
    """``search_vector @@ ts_query``, or ``false()`` for a blank query.

    Why blank must be ``false()`` is told where the scorer builds it, in
    ``memory_scored_search``. Shared with ``memory_explain_filters`` so the
    explanation's admission and carve-out checks match the search's.
    """
    return Memory.search_vector.op("@@")(ts_query) if query and query.strip() else false()


def _successor_fts_clause(
    query: str,
    ts_query: ColumnElement[Any],
    *,
    tenant_id: str,
    readable_tenant_ids: list[str] | None,
) -> ColumnElement[bool]:
    """True when the row that superseded this one is ALSO a lexical match for the query.

    Path A marks the older row ``conflicted`` and points the newer row at it via
    ``supersedes_id``. The conflicted carve-out below exists for queries that name
    the older row specifically ("Wayne #0000" vs a successor about "Wayne #0704"):
    there the successor does not match and the older row must stay visible. When
    the successor matches the same query just as well, the query is about the
    shared subject, not the old row, and surfacing the old row serves a stale claim
    next to its correction. ``false()`` for a blank query, like ``_fts_guard_clause``.

    UNCORRELATED on purpose: ``(id, tenant_id) IN (superseded rows)``, not
    ``EXISTS (... WHERE successor.supersedes_id = memories.id)``. The two select the
    same rows, but a correlated subquery in a scan's filter is parallel-restricted,
    so Postgres runs the whole scan in one process. The scored search's ingredients
    CTE scores every row of the tenant, and the correlated form (#2373) took it
    from a parallel plan to a serial one: on a tenant of ~240k memories, the same
    ~4.2M buffer reads ran in 1.5 s with four workers and in about 6 s without
    them. ``test_scored_search_row_filters_parallel_safe`` holds this.

    ``supersedes_id IS NOT NULL`` keeps NULL out of the list, so ``NOT IN`` (the
    carve-out negates this clause) cannot go NULL. The tenant bound changes no
    result: the successor must share the row's tenant, and the row filters already
    limit that to the caller's tenants. It keeps the list to those tenants instead
    of every tenant's rows that match the query.
    """
    if not (query and query.strip()):
        return false()
    successor = aliased(Memory)
    superseded = select(successor.supersedes_id, successor.tenant_id).where(
        successor.supersedes_id.is_not(None),
        (
            successor.tenant_id.in_(readable_tenant_ids)
            if readable_tenant_ids
            else successor.tenant_id == tenant_id
        ),
        successor.deleted_at.is_(None),
        successor.status.notin_(("outdated", "conflicted", QUARANTINED_MEMORY_STATUS)),
        successor.search_vector.op("@@")(ts_query),
    )
    return tuple_(Memory.id, Memory.tenant_id).in_(superseded)


def _scored_search_row_filters(
    *,
    tenant_id: str,
    readable_tenant_ids: list[str] | None,
    fts_guard: ColumnElement[bool],
    fleet_ids: list[str] | None,
    strict_fleet_scoping: bool,
    caller_agent_id: str | None,
    caller_tenant_id: str | None,
    filter_agent_id: str | None,
    memory_type_filter: str | None,
    status_filter: str | None,
    history_query: bool,
    valid_at: datetime | None,
    verified_only: bool = False,
    baton_id: str | None = None,
    successor_fts: ColumnElement[bool] | None = None,
) -> list[tuple[str, ColumnElement[bool]]]:
    """The scored search's row-level filters, each named for what it removes.

    ONE builder for two consumers: ``memory_scored_search`` ANDs the
    predicates (names dropped, order kept, so the statement is unchanged), and
    ``memory_explain_filters`` (EC-06) evaluates each one against a single row
    to name the first filter that removed it. The explanation is only true
    while both read the same list, which is why the list lives here and not
    in either method. The names are the reason codes core-api reports; adding
    a filter means naming it.

    ``fts_guard`` is the query's ``search_vector @@ plainto_tsquery`` match
    (``false()`` for a blank query), built by the caller because the scorer
    also projects it. ``successor_fts`` (``_successor_fts_clause``) narrows the
    conflicted carve-out; omitted, the carve-out keeps its older, wider form.
    """
    row_filters: list[tuple[str, ColumnElement[bool]]] = [
        # Multi-tenant read predicate: when ``readable_tenant_ids``
        # is provided (cross-tenant agent key), reads widen across
        # the full set; otherwise we stay single-tenant for the
        # common case. Result rows still carry ``Memory.tenant_id``
        # so the caller can attribute each row to its source tenant.
        (
            "tenant_scope",
            (
                Memory.tenant_id.in_(readable_tenant_ids)
                if readable_tenant_ids
                else Memory.tenant_id == tenant_id
            ),
        ),
        ("deleted", Memory.deleted_at.is_(None)),
        ("held", Memory.status != QUARANTINED_MEMORY_STATUS),
        # CAURA-594: NULL-embedding rows are admitted only if they also
        # match the FTS query — otherwise they'd rank on `Memory.weight *
        # freshness * ...` alone and could fill top_k slots with rows
        # that have no relationship to the query. This is NOT only a
        # backfill window: the embed backfill is gated off by default and
        # has never run (oss-0924-m-05, measured 2026-09-26), so for an
        # un-embedded row this guard is the only relevance test it ever
        # faces. `search_vector @@ ts_query` is GIN-indexed, so the
        # extra predicate is free for rows that already had to scan
        # the tenant/fleet slice.
        # Other paths (find_semantic_duplicate, find_similar_candidates,
        # find_near_duplicate_pairs, compute_health_stats) keep their
        # NULL guards — vector-pure operations where a NULL operand has
        # no comparable semantics.
        #
        # THIS PREDICATE IS LOAD-BEARING FOR THE OTHER SERVICE, which is not
        # visible from here: core-api's ``passes_relevance_filter`` returns
        # True unconditionally for a NULL-embedding row, because the floor it
        # applies compares against ``vec_sim`` and these rows only carry the
        # 0.0 sentinel in ``memory_scored_search``. The guard below is
        # therefore the ONLY relevance test such a row ever faces end to end —
        # drop it and nothing downstream can judge what it admits. See that
        # function's docstring and tests/test_oss_0923_unembedded_relevance_floor.py.
        (
            "embedding_missing",
            or_(
                Memory.embedding.is_not(None),
                fts_guard,
            ),
        ),
    ]

    if fleet_ids:
        row_filters.append(
            ("fleet_scope", _fleet_scope_clause(Memory, fleet_ids, strict=strict_fleet_scoping))
        )

    row_filters.append(
        ("visibility_scope", _visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id))
    )

    if filter_agent_id:
        row_filters.append(("agent_filter", Memory.agent_id == filter_agent_id))
    if memory_type_filter:
        row_filters.append(("memory_type_filter", Memory.memory_type == memory_type_filter))
    if verified_only:
        row_filters.append(("verified_only", _verified_clause()))
    if baton_id:
        row_filters.append(("baton_id", _baton_clause(baton_id)))
    if status_filter:
        row_filters.append(("status_filter", Memory.status == status_filter))
    elif history_query:
        # A63 — a history question ("what was…", "did I switch…",
        # "how long have I been…") needs the superseded value: the
        # older side of an update is EXACTLY what the caller asked
        # for, so neither the exclusion below nor the status_penalty
        # applies. Ranking is pure relevance; present-state queries
        # keep both protections.
        pass
    else:
        # Exclude superseded memories from default search results. The
        # contradiction detector marks the older row ``outdated`` (RDF
        # path) or ``conflicted`` (semantic path) and points the newer
        # one at it via ``supersedes_id``. Surfacing both would dilute
        # ranking with stale claims agents shouldn't act on. Callers
        # that need to inspect superseded rows pass an explicit
        # ``status_filter`` to override.
        #
        # ``archived`` goes with them: it is not live (``LIVE_MEMORY_STATUSES``),
        # and it covers the sources the crystallizer merged, which would otherwise
        # come back alongside the merged row that replaced them.
        #
        # Carve-out: a ``conflicted`` row that is an EXACT lexical match
        # for the query is kept. ``conflicted`` (unlike ``outdated``) means
        # "a competing claim exists", not "definitively retracted" — and the
        # semantic contradiction path mismarks near-duplicate-but-distinct
        # entities (e.g. ``Wayne #0000`` vs ``Wayne #0704``), so a blanket
        # exclusion silently drops the very row the caller named. The
        # exact-match gate scopes the carve-out to rows the caller clearly
        # asked for; the scorer's status_penalty keeps a surfaced exact-match
        # conflicted row un-demoted, and load_and_serialize still injects its
        # supersedes successor so both sides are visible. ``outdated`` stays
        # fully excluded.
        #
        # The carve-out applies only while the row's successor does NOT match
        # the query too. ``plainto_tsquery`` matches every row containing all of
        # the query's words, so a present-state question about a subject ("which
        # REST version does billing-api expose?") matched the stale row in most
        # corrections and served it next to its successor (fleet-bench: the old
        # fact stayed in the top 5 for 88% of recognised and missed corrections).
        # A query that names the old row specifically still keeps it: its
        # successor does not match.
        carve_out = and_(Memory.status == "conflicted", fts_guard)
        if successor_fts is not None:
            carve_out = and_(carve_out, ~successor_fts)
        row_filters.append(
            (
                "status_superseded",
                or_(
                    Memory.status.notin_(("outdated", "conflicted", "archived")),
                    carve_out,
                ),
            )
        )
    if valid_at:
        # Hard filter on the START side, compared at DAY granularity.
        # Future-dated memories can't answer past questions — but strict
        # timestamp comparison also excludes same-day memories written a
        # few hours after the query was asked, which is too aggressive
        # for workflows where the question + its evidence share a day.
        # Both sides are UTC days, so same-day-later memories pass.
        row_filters.append(("temporal_valid_at", _started_by(valid_at)))
        # NOTE: the END side (`ts_valid_end >= valid_at`) is NO LONGER
        # a hard filter.  A past ts_valid_end now triggers the soft
        # ``currency_factor`` in ``memory_scored_search`` (default 0.5x) — so
        # an over-eager enrichment date can't silently hide a semantically
        # strong memory from historical-question queries.
    return row_filters


# Which rows of a field page ship their embedding (``memory_field_page``).
FIELD_PAGE_EMBEDDINGS = frozenset({"all", "unplaced", "none"})

# The most rows a windowed field signature reads: as many as a field shows.
FIELD_SIGNATURE_MAX_WINDOW = 50_000

# A memory row's version: PostgreSQL's ``xmin``, which every UPDATE of the row
# changes and a physical replica reports unchanged. ``memories`` has no column
# that moves exactly when the embedding does, so a saved field position names
# the row version it was computed from, and is skipped if the row has changed
# since (``projection_positions_save``). Any update counts, so a recall bump in
# between skips a position too; the memory is placed again on the next read.
_MEMORY_ROW_VERSION: ColumnElement[Any] = literal_column("memories.xmin::text").label("row_version")


def _encode_embedding_f32(embedding: Any) -> str | None:
    """A pgvector value as base64 little-endian float32, or None.

    Used by the field page read, which ships thousands of 1024-dim vectors per
    page; base64 float32 is about a quarter of the JSON-float encoding. Works
    whether pgvector hands back a numpy array or a plain sequence.
    """
    if embedding is None:
        return None
    if hasattr(embedding, "astype"):
        raw = embedding.astype("<f4").tobytes()
    else:
        values = [float(x) for x in embedding]
        raw = struct.pack(f"<{len(values)}f", *values)
    return base64.b64encode(raw).decode("ascii")


def _utc_day(column: Any) -> ColumnElement[Any]:
    """The UTC calendar day of a ``timestamptz`` column (L-146).

    A bare ``CAST(... AS DATE)`` takes the day in the session's ``TimeZone``,
    which nothing pins, while every day it is compared with here is a UTC one,
    so on a database set to another zone the two sides were a day apart near
    midnight. ``memory_daily_durable_counts`` reads ``timezone('UTC', ...)`` for
    the same reason.
    """
    return cast(func.timezone("UTC", column), Date)


def _utc_day_of(valid_at: datetime | str) -> date:
    """The UTC calendar day of ``valid_at``; a naive value means UTC (L-146).

    ``valid_at.date()`` took the day in the value's own offset, so 01:00 at
    +05:00 on 2 January was compared as 2 January though it is 1 January in UTC.
    """
    if isinstance(valid_at, datetime):
        if valid_at.tzinfo is not None:
            valid_at = valid_at.astimezone(UTC)
        return valid_at.date()
    return date.fromisoformat(str(valid_at)[:10])


def _started_by(valid_at: datetime | str) -> ColumnElement[bool]:
    """Undated, or valid from ``valid_at``'s UTC day or earlier.

    The start filter at DAY granularity, so a memory written later on the day a
    question was asked still answers it. One predicate for the scored search,
    the by-id load and the successor lookup, which compared to the second and
    so could not find a correction written later that day (L-43).
    """
    return or_(Memory.ts_valid_start.is_(None), _utc_day(Memory.ts_valid_start) <= _utc_day_of(valid_at))


def _verified_clause() -> ColumnElement[bool]:
    """``verified_only`` recall: rows someone or something checked.

    One predicate for the scored search, the by-id load and the successor
    lookup, so the three agree on what a verified row is. Served by
    ``ix_memories_verification`` (partial on ``<> 'unverified'``).
    """
    return Memory.verification_status.in_(VERIFIED_STATUSES)


def _baton_clause(baton_id: str) -> ColumnElement[bool]:
    """``baton_id`` reads: the memories a receiver linked to a handoff baton.

    One predicate for the list, the scored search, the by-id load and the
    successor lookup. A narrowing filter only: every caller ANDs it onto its
    visibility-scoped statement. Served by ``ix_memories_baton`` on
    ``(tenant_id, metadata ->> 'baton_id')``; the key is a literal, not a bound
    parameter, so the expression is the index's under a generic plan too.
    """
    return Memory.metadata_.op("->>")(literal_column("'baton_id'")) == baton_id


# ``tenant_suppression`` is created in raw SQL (migration 019) and has no ORM
# model; these two columns are all the scheduled-job lists read.
_TENANT_SUPPRESSION = sql_table(
    "tenant_suppression", sql_column("tenant_id"), sql_column("suppressed_at"), schema="public"
)


def _tenant_suppressed(tenant_id: Any) -> ColumnElement[bool]:
    """The tenant's org is deleted and waiting out its grace period (CAURA-694).

    Its requests are refused, so the scheduled jobs that read its content skip
    it too. Jobs that delete (purge, job retention) still run for it.
    """
    return exists().where(
        _TENANT_SUPPRESSION.c.tenant_id == tenant_id,
        _TENANT_SUPPRESSION.c.suppressed_at.is_not(None),
    )


# Rows per transaction when the purge sweeps the recall log and spent replays
# (``memory_purge_soft_deleted``). A recall event's candidates go with it, so a
# batch of events deletes several times this many rows in all.
_RETENTION_SWEEP_BATCH = 1_000

# Purge discovery's tenants with a recall event older than ``:days`` days.
# ``recall_event``'s only index is ``(tenant_id, ts)``, so a filter on ``ts``
# alone would read every event. This walks the index instead: each step reads
# the tenant id after the last one, and that tenant's ``min(ts)`` is one more
# probe. A scalar subquery rather than ``EXISTS``, which the planner may turn
# into a join that reads the whole table.
_TENANTS_WITH_RECALL_EVENTS_BEFORE = text(
    """
    WITH RECURSIVE walk(tenant_id) AS (
        (SELECT tenant_id FROM recall_event ORDER BY tenant_id LIMIT 1)
        UNION ALL
        SELECT (
            SELECT e.tenant_id FROM recall_event e
            WHERE e.tenant_id > walk.tenant_id
            ORDER BY e.tenant_id
            LIMIT 1
        )
        FROM walk
        WHERE walk.tenant_id IS NOT NULL
    )
    SELECT walk.tenant_id FROM walk
    WHERE walk.tenant_id IS NOT NULL
      AND (SELECT min(e.ts) FROM recall_event e WHERE e.tenant_id = walk.tenant_id)
          < now() - make_interval(days => CAST(:days AS integer))
    """
)


async def _clear_ingest_summaries(
    session: AsyncSession, tenant_id: str, run_ids: Iterable[str | None]
) -> None:
    """Drop the summary from the parent records of the ingest batches named.

    A batch's parent document (``INGEST_DOCUMENTS_COLLECTION``, ``doc_id`` =
    the batch's ``run_id``) keeps a summary built from the batch's first facts,
    and an embedding of it, and any tenant credential can read it. Once one of
    the batch's facts is deleted the summary may quote deleted text, so it and
    its embedding go. The rest of the record (counts, source, timestamps)
    stays. Rows written outside an ingest carry no such record, or no
    ``run_id``, and match nothing.
    """
    doc_ids = sorted({run_id for run_id in run_ids if run_id})
    if not doc_ids:
        return
    # ``data`` is ``json`` (see ``Document.data``), and ``-`` exists only on ``jsonb``.
    await session.execute(
        text(
            "UPDATE documents SET data = (data::jsonb - 'summary')::json, embedding = NULL, "
            "updated_at = now() "
            "WHERE tenant_id = :tenant_id AND collection = :collection "
            "AND doc_id = ANY(:doc_ids) AND (data ->> 'summary') IS NOT NULL"
        ),
        {"tenant_id": tenant_id, "collection": INGEST_DOCUMENTS_COLLECTION, "doc_ids": doc_ids},
    )


def _document_fleet_clause(collection: str | None, fleet_id: str) -> ColumnElement[bool]:
    """Fleet filter for document reads.

    Skills without a fleet are tenant-wide: the nightly Skill Factory mints
    them with ``fleet_id=NULL``, and a plugin node that filters by its own
    ``CAURA_FLEET_ID`` must still receive them (the same NULL-is-tenant-wide
    rule ``_fleet_scope_clause`` applies to memories). Other collections keep
    exact fleet matching; widening them is a separate decision.

    ``collection=None`` is a read that spans collections (a collection-less
    search, the collections listing): the caller's fleet, plus skills with no
    fleet. H-06: every fleet-filtered document read goes through here, so a
    tenant-wide skill is seen, and counted, on all of them.
    """
    if collection == "skills":
        return or_(Document.fleet_id == fleet_id, Document.fleet_id.is_(None))
    if collection is None:
        return or_(
            Document.fleet_id == fleet_id,
            and_(Document.collection == "skills", Document.fleet_id.is_(None)),
        )
    return Document.fleet_id == fleet_id


def _entity_compatible_groups(cluster_ids: list[UUID], names: dict[UUID, str]) -> list[list[UUID]]:
    """Partition a duplicate cluster into groups whose names are all mutually
    mergeable (``same_identifier_signature`` for every pair).

    Greedy and deterministic: members are visited longest name first (then by
    id), and each joins the first group it is compatible with. An unqualified
    name such as 'acme' therefore joins one qualified group rather than
    bridging two that must stay apart.
    """
    ordered = sorted(cluster_ids, key=lambda i: (-len(names.get(i, "")), str(i)))
    groups: list[list[UUID]] = []
    for uid in ordered:
        name = names.get(uid, "")
        for group in groups:
            if all(same_identifier_signature(name, names.get(other, "")) for other in group):
                group.append(uid)
                break
        else:
            groups.append([uid])
    return groups


# Visibilities the crystallizer may merge (see
# ``memory_find_near_duplicate_pairs``). ``scope_agent`` is private to its
# author and never becomes part of a shared crystal.
_CRYSTALLIZER_SHARED_VISIBILITIES = ("scope_team", "scope_org")

# Above this many rows, a fleet's dedup candidates find their neighbours
# through ``ix_memories_embedding_hnsw`` rather than by scoring every row of
# the fleet. Scoring costs ~10µs a row, so a fleet this size costs ~20ms a
# candidate and a 500-row batch stays well inside its statement timeout. See
# ``memory_find_near_duplicate_pairs``.
_DEDUP_EXACT_FLEET_MAX_ROWS = 2000

# Above this many entities of one type in a tenant, the nightly entity
# duplicate merge finds an entity's neighbours through
# ``ix_entities_name_embedding_hnsw`` rather than by scoring every entity of the
# type. Scoring costs ~7µs a row, so this is ~35ms an entity. See
# ``entity_resolve_duplicates``.
_ENTITY_DEDUP_EXACT_GROUP_MAX_ROWS = 5000


# The rows Forge may distil into skill candidates, which any credential of the
# tenant can read: shared, not deleted, not held for review. Not the live-status
# filter the crystallizer uses: an outdated or conflicted row is how a session
# that went wrong shows up, and its author shared it. ``{m}`` is the memories
# alias; binds ``:shared_visibilities`` (``_SHARED_VISIBILITIES``).
_FORGE_CORPUS_ROWS = (
    "{m}.visibility = ANY(:shared_visibilities) AND {m}.deleted_at IS NULL AND {m}.status <> 'quarantined'"
)


# The rows the expiry sweep archives: either column ends a row's life, and every
# live status is a candidate. ``memory_find_expired_still_active`` reports
# exactly these (L-148), so the hygiene report and the sweep cannot disagree.
# Binds ``:live_statuses``.
_EXPIRED_LIVE_ROWS = (
    "(ts_valid_end < NOW() OR expires_at < NOW()) AND status = ANY(:live_statuses) AND deleted_at IS NULL"
)


# The step ``memory_quality_metrics`` rounds its window's start down to, so
# reports in the same few minutes share one corpus count (Prism App Review v2
# N035). The counts themselves are kept by ``_CORPUS_COUNTS``.
_CORPUS_WINDOW_STEP = timedelta(minutes=5)
_CORPUS_COUNTS = CorpusCountCache()


def _scope_sql(
    tenant_id: str,
    fleet_id: str | None,
    table: str = "m",
) -> tuple[str, dict]:
    """Build a WHERE clause fragment for tenant + optional fleet scoping."""
    clause = f"{table}.tenant_id = :tenant_id"
    params: dict = {"tenant_id": tenant_id}
    if fleet_id is not None:
        clause += f" AND {table}.fleet_id = :fleet_id"
        params["fleet_id"] = fleet_id
    return clause, params


def _table(model: type[Base]) -> Table:
    """The mapped ``Table`` behind a declarative model.

    ``DeclarativeBase.__table__`` is annotated ``FromClause``, which has no
    ``.delete()`` and is not accepted by ``insert()`` / ``update()`` — but every
    mapped class here is table-mapped, so at runtime it is always a ``Table``.
    Going through here says that once, in one place, instead of at each of the
    seven core-statement sites that build DML from ``__table__`` directly.

    ``type[Base]`` rather than ``type[Any]`` so passing something that is not a
    mapped class is a type error here rather than an ``AttributeError`` at the
    call site. The cost is the ignore below — the one place where the
    ``FromClause``-is-really-a-``Table`` claim is made, which is the point of
    having a single helper.

    Nothing reported this until the services could see ``common/``: the models
    live in ``common.models``, so every ``__table__`` here was ``Any``.
    """
    return model.__table__  # type: ignore[return-value]


def _as_json_str(value: Any) -> str:
    """Normalise a JSONB bind to a JSON string for asyncpg's ``::jsonb`` cast.

    The session-trace upsert binds ``memory_ids`` / ``entity_ids`` /
    ``signals_summary`` as ``:param::jsonb``; asyncpg expects a JSON string,
    not a python list/dict. Callers may hand either (the HTTP body arrives as
    a python object after JSON-decode), so accept both and emit a string.
    """
    if isinstance(value, str):
        return value
    return json.dumps(value)


def _coerce_dt(value: Any) -> Any:
    """Parse an ISO-8601 string to ``datetime``; pass ``datetime`` through.

    Trace timestamps cross the wire as ISO strings (JSON has no datetime),
    so the upsert path coerces them back before binding.
    """
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    return value


def _relation_weight(relation_type: str, row_weight: float) -> float:
    """Compute effective weight for a relation edge."""
    type_w = RELATION_TYPE_WEIGHTS.get(
        relation_type.lower(),
        DEFAULT_RELATION_TYPE_WEIGHT,
    )
    return type_w * row_weight


# ---------------------------------------------------------------------------
# Union-Find helpers (entity-resolution clustering — Fix 2 Ph6)
# ---------------------------------------------------------------------------
#
# Ported byte-for-byte from
# ``core_api/pipeline/steps/entity_linking/resolve_entities.py`` so the
# duplicate-entity clustering keeps identical semantics now that the merge runs
# storage-side. core-storage-api must not import from ``core_api``.


def _entity_uf_find(parent: dict[UUID, UUID], x: UUID) -> UUID:
    while parent[x] != x:
        parent[x] = parent[parent[x]]  # path compression
        x = parent[x]
    return x


def _entity_uf_union(parent: dict[UUID, UUID], rank: dict[UUID, int], a: UUID, b: UUID) -> None:
    ra, rb = _entity_uf_find(parent, a), _entity_uf_find(parent, b)
    if ra == rb:
        return
    if rank[ra] < rank[rb]:
        ra, rb = rb, ra
    parent[rb] = ra
    if rank[ra] == rank[rb]:
        rank[ra] += 1


# How many candidate slots scored search reserves for full-text matches. The
# lexical scoring path needs this before the candidate LIMIT: a strong vector-only
# cohort can otherwise cut every lexical hit before core-api sees it. When
# keyword scoring is disabled, the reservation narrows to #687's transient
# NULL-embedding fallback.
#
# This also floors what the result layer can promote: core-api's
# ``FTS_RESERVED_RESULTS`` (currently 1) reserves result slots only among rows
# that already reached it. Keep this >= that constant. core-storage-api must not
# import core-api, so the coupling is documented here rather than enforced.
_FTS_RESERVED_CANDIDATES = 3

# ── ANN candidate pool (HNSW two-stage retrieval, PR2) ──────────────────────
# Side-arm LIMITs for the candidate pool built when ``ann_pool_size`` > 0.
# The ANN arm's size is the knob itself; these bound the supplementary arms
# that keep non-cosine admission contracts intact (FTS-matching rows incl.
# NULL-embedding ones, fresh rows, date-window rows). Constants rather than
# knobs: they shape pool COVERAGE, not ranking, and every admitted row still
# competes on the full score — oversizing them costs pool width, not rank.
_ANN_POOL_SIDE_ARM_LIMIT = 50
# ``hnsw.ef_search`` floor for the ANN arm. pgvector clamps the GUC to
# [1, 1000]; a value below the arm's LIMIT would cap a non-iterative scan
# below the requested pool, and tiny values hurt recall even with iterative
# scans picking up the slack.
_ANN_EF_SEARCH_FLOOR = 100
# Iterative index scans (hnsw.iterative_scan) shipped in pgvector 0.8.0 —
# the mechanism that lets a filtered ANN arm keep scanning until the LIMIT
# is satisfied instead of post-filtering a fixed ef_search batch. Below this
# version the GUC does not exist (SET fails), so the ANN pool declines
# entirely and the statement keeps its pre-pool shape, and the filtered
# lookups skip the SET (``_scan_past_other_tenants``).
_PGVECTOR_ITERATIVE_MIN = (0, 8)
# Process-wide probe cache: extversion cannot change under a running service
# (ALTER EXTENSION requires a restart window in every deployment shape we
# ship), so one successful probe answers for the process lifetime. ``None``
# means "not probed yet"; probe FAILURES do not populate it — a transient
# read error must not stick the process on the fallback path forever.
_pgvector_version: tuple[int, ...] | None = None
# Probe coalescing: without it, every search that arrives in the window
# between process start and the first probe completing sees ``None`` and
# issues its own ``pg_extension`` read — a thundering herd exactly when a
# big tenant with the knob on comes back after a deploy. The lock is
# REBUILT when the running event loop changes rather than created at import:
# an asyncio primitive binds to the loop that first awaits it, the test
# suite runs each test on a fresh loop, and a lock carried across loops
# raises "attached to a different loop". Production has one loop for the
# process lifetime, so the rebuild branch never fires there.
_probe_lock: asyncio.Lock | None = None
_probe_lock_loop: asyncio.AbstractEventLoop | None = None


def _get_probe_lock() -> asyncio.Lock:
    global _probe_lock, _probe_lock_loop
    loop = asyncio.get_running_loop()
    if _probe_lock is None or _probe_lock_loop is not loop:
        _probe_lock = asyncio.Lock()
        _probe_lock_loop = loop
    return _probe_lock


async def _iterative_scan_available() -> bool:
    """True when this DB's pgvector (>= 0.8) has ``hnsw.iterative_scan``.

    Gates the ANN candidate pool (asked only when ``ann_pool_size`` > 0) and
    the filtered nearest-neighbour lookups (``_scan_past_other_tenants``).
    The first caller runs one ``pg_extension`` lookup on a read session and
    caches the parsed version; concurrent first callers coalesce on the probe
    lock instead of each issuing their own lookup. An old pgvector is logged
    once, at WARNING: a tenant that asked for the pool silently gets the full
    scan instead, and a filtered lookup can come back short — on-call should
    be able to grep why.

    A probe FAILURE deliberately caches nothing (a transient read error must
    not stick the process on the fallback path), so callers queued behind a
    failing probe retry it one at a time under the lock — serial, not a herd.
    """
    global _pgvector_version
    if _pgvector_version is not None:
        return _pgvector_version >= _PGVECTOR_ITERATIVE_MIN

    async with _get_probe_lock():
        if _pgvector_version is not None:  # a queued waiter after the winner
            return _pgvector_version >= _PGVECTOR_ITERATIVE_MIN
        try:
            async with get_read_session() as session:
                raw = (
                    await session.execute(
                        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                    )
                ).scalar()
        except Exception:
            logger.warning(
                "pgvector version probe failed; no iterative scans for this call, "
                "so the ANN pool falls back to the full-scan candidate window "
                "(will re-probe)",
                exc_info=True,
            )
            return False
        parts: list[int] = []
        for piece in str(raw or "0").split("."):
            if not piece.isdigit():
                break
            parts.append(int(piece))
        _pgvector_version = tuple(parts) or (0,)
        if _pgvector_version >= _PGVECTOR_ITERATIVE_MIN:
            logger.info("pgvector %s supports iterative scans; ANN pool and filtered lookups use them", raw)
        else:
            logger.warning(
                "pgvector %s < 0.8 (no hnsw.iterative_scan): ann_pool_size keeps the "
                "full-scan candidate window, and a filtered ANN lookup can return "
                "fewer rows than its LIMIT. ALTER EXTENSION vector UPDATE to enable "
                "iterative scans.",
                raw,
            )
    return _pgvector_version >= _PGVECTOR_ITERATIVE_MIN


async def _scan_past_other_tenants(session: AsyncSession) -> None:
    """Let this transaction's filtered HNSW lookups scan until their LIMIT is met.

    Each HNSW index (memories, entities, documents) spans every tenant. A scan
    hands back one ``hnsw.ef_search`` batch, 40 rows by default, and the
    tenant, fleet and status filters run on that batch alone, so a caller
    whose rows sit behind 40 nearer rows of other tenants got fewer rows than
    the LIMIT, or none, and no error (M-61, 2026-10-01 audit).
    ``hnsw.iterative_scan`` keeps scanning until the LIMIT is met, bounded by
    ``hnsw.max_scan_tuples`` (20k by default); ``ef_search`` keeps its default.

    Callers keep their similarity threshold OUTSIDE the LIMITed scan. An
    iterative scan stops only once enough rows pass its WHERE clause, so with
    the threshold inside, a lookup with nothing above it (dedup's usual
    answer) would walk ``max_scan_tuples`` rows on every call.
    ``relaxed_order`` can return rows slightly out of distance order, so
    callers also re-sort what the scan returns.

    ``set_config(..., is_local => true)`` is SET LOCAL: it lasts until the
    session's transaction ends, so call this on the session that runs the
    lookup. Below pgvector 0.8 the GUC does not exist, and this does nothing.
    """
    if await _iterative_scan_available():
        await session.execute(select(func.set_config("hnsw.iterative_scan", "relaxed_order", True)))


def _saturate_rank(scaled_rank: Any) -> Any:
    """Map a scaled ``ts_rank_cd`` onto ``[0, 1)``, naming the rank ONCE.

    ``x / (1 + x)`` is the obvious way to write this and is what shipped until
    now. It is also a performance bug: ``x`` is not a bound value but the
    ``ts_rank_cd(search_vector, plainto_tsquery(...))`` expression itself, and
    SQLAlchemy inlines an expression at every site that names it, so writing it
    twice makes Postgres evaluate the ranking function twice. The
    algebraically identical

        x / (1 + x)  ==  1 - 1/(1 + x)

    names ``x`` once, halving the renders contributed by this factor.

    WHAT THIS DOES AND DOES NOT BUY. Compiling the real ``memory_scored_search``
    statement, ``ts_rank_cd(`` goes from **18 renders to 9** (and
    ``plainto_tsquery(`` 27 -> 18). NOT to 1: ``similarity`` names ``fts_score``
    in both branches of its CASE, ``score`` inlines ``similarity``, and both are
    output columns of the scored CTE — so four live references remain, times the
    UNION'd reserved branch. Getting to 1 means projecting ``similarity`` and
    ``vec_sim`` once in an inner derived table and computing ``score`` over
    that; it also needs a real optimisation barrier, because with references
    still live Postgres flattens a plain subquery and re-substitutes. That is a
    separate change to the hot path, with its own plan-shape review.

    Measured in isolation on a 31,446-memory corpus with genuine multi-term
    matches (scoring 2 renders vs 1, ordered and limited): **32-39% faster**
    across queries matching 1,875-11,505 rows — 92.0ms -> 56.4ms at 11,505,
    medians of 7 runs. Read that as the gain on the FTS scoring component
    alone; the full search also paid the pgvector distance more than once per
    row (two evaluations per scanned row at the default function cost; see the
    two-layer note in ``memory_scored_search``), so end-to-end it is smaller.

    NOT bit-identical, and the difference is real but negligible: the two forms
    disagree by at most one ULP (measured max ``|a - b|`` = 5.55e-17 over every
    matching row of that corpus). That is ~4 orders of magnitude below the
    tightest tolerance anything here asserts (1e-12) and far below any score
    gap that could reorder results.
    """
    return 1.0 - 1.0 / (1.0 + scaled_rank)


# Cached at import time so the per-row column-name filter on the bulk
# write hot path (100 items x ~25 columns) doesn't pay the cost of
# walking ``Memory.__table__.columns`` and ``__mapper__.column_attrs``
# on every call. Both sets are static for the lifetime of the process.
_MEMORY_VALID_FIELDS = frozenset(
    {c.key for c in Memory.__table__.columns} | {a.key for a in Memory.__mapper__.column_attrs}
)

# Columns a caller may never rewrite on an existing memory. All four are
# legitimately SET on insert, so ``_filter_memory_fields`` keeps using the full
# set above; it is the by-id patch that must not reach them.
#
#   id             identity — the reported defect (#1118)
#   tenant_id      scope
#   fleet_id       scope
#   search_vector  trigger-maintained, and the trigger is
#                  ``BEFORE INSERT OR UPDATE OF content, title`` (migration
#                  034), so a patch naming ONLY this column does not fire it:
#                  the caller's tsvector persists verbatim and the row leaves
#                  keyword recall with no content change to explain it.
#
# Same four classes ``_ENTITY_UPDATABLE_FIELDS`` below excludes by listing what
# it admits.
_MEMORY_IMMUTABLE_FIELDS = frozenset({"id", "tenant_id", "fleet_id", "search_vector"})

# Columns ``memory_update`` may write. A subtraction rather than the explicit
# list the entity set uses, because ``Memory`` has 34 columns and many writers
# (the public ``MemoryUpdate`` surface, core-worker's re-embed, governance
# remediation, enrichment, the TESTING-gated time-warp route): an allowlist
# assembled by inspection would be a guess, and a wrong guess silently drops a
# production write. Entity's is four columns and two callers, so it can be
# enumerated exactly. Both arrive at the same guarantee.
_MEMORY_UPDATABLE_FIELDS = _MEMORY_VALID_FIELDS - _MEMORY_IMMUTABLE_FIELDS

# Evidence contract v1 (EC-13): how a row's own changes move
# ``verification_status`` (``docs/plans/evidence-contract-v1.md``). The rules, in
# one place for every writer that changes a status, content or source:
#
# * ``conflicted`` makes the row ``disputed``: the contradiction pipeline (or a
#   transition) says another memory disagrees with it. ``verified_by`` and
#   ``verified_at`` stay, recording who had verified it.
# * Back to a live status (``_VERIFICATION_RESTORING_STATUSES``), a ``disputed``
#   row gets its undisputed state back, recomputed rather than stored:
#   ``human_verified`` when ``verified_by`` is set (only the verify operation
#   sets it), else what its own evidence says (``tool_observed`` or
#   ``unverified``). A row that is not ``disputed`` keeps its state.
# * ``outdated``, ``archived`` and every other status keep the state: the status
#   already says the row is old, and why it was believed stays true.
# * A content change drops a person's verification (they checked other text):
#   ``verified_by``/``verified_at`` clear and the state is recomputed from the
#   row's evidence, ``disputed`` excepted. A ``source_uri`` or ``tool_call_id``
#   change recomputes the same way and keeps a person's verification.
# * A write that names ``verification_status`` is the verify operation, which
#   knows what it wants; nothing here runs. Its undo (``verified_by`` set to
#   NULL, no state named) gets the row's evidence state, ``disputed`` excepted,
#   decided here in the same UPDATE so a dispute landing meanwhile is kept.
_VERIFICATION_RESTORING_STATUSES = frozenset({"active", "pending", "confirmed"})
_DISPUTING_STATUS = "conflicted"
_VERIFICATION_COLUMNS = ("verification_status", "verified_by", "verified_at")
# Sentinel: read the value from the row rather than from the write.
_FROM_ROW: Any = object()


def _verification_literal(value: str) -> ColumnElement[str]:
    return literal(value, String)


def _non_evidence_source_uri_sql(uri: Any) -> ColumnElement[bool]:
    """``uri`` (a lowercased, trimmed ``source_uri``) is in ``NON_EVIDENCE_SOURCE_URIS``."""
    return or_(
        uri.in_([v for v in NON_EVIDENCE_SOURCE_URIS if not v.endswith(":")]),
        *(uri.startswith(v) for v in NON_EVIDENCE_SOURCE_URIS if v.endswith(":")),
    )


def _real_source_uri_sql(source_uri: Any) -> ColumnElement[bool]:
    """``common.models.memory.is_real_source_uri`` over a column, in SQL."""
    uri = func.lower(func.btrim(func.coalesce(source_uri, "")))
    return and_(uri != "", ~_non_evidence_source_uri_sql(uri))


def automatic_verification_sql(
    *, source_uri: Any = _FROM_ROW, tool_call_id: Any = _FROM_ROW
) -> ColumnElement[str]:
    """``automatic_verification_status`` for the row, in SQL.

    A value passed for ``source_uri`` or ``tool_call_id`` is the one the same
    UPDATE writes, so the state follows the new evidence, not the old.
    """
    has_tool = (
        func.nullif(func.btrim(Memory.tool_call_id), "").is_not(None)
        if tool_call_id is _FROM_ROW
        else (true() if tool_call_id and str(tool_call_id).strip() else false())
    )
    has_source = (
        _real_source_uri_sql(Memory.source_uri)
        if source_uri is _FROM_ROW
        else (true() if is_real_source_uri(source_uri) else false())
    )
    return case(
        (or_(has_tool, has_source), _verification_literal("tool_observed")),
        else_=_verification_literal(DEFAULT_VERIFICATION_STATUS),
    )


def _undisputed_verification_sql(**evidence: Any) -> ColumnElement[str]:
    """The state a row holds when nothing disputes it: a person's, else its evidence's."""
    return case(
        (Memory.verified_by.is_not(None), _verification_literal("human_verified")),
        else_=automatic_verification_sql(**evidence),
    )


def verification_on_status_change(status: str) -> ColumnElement[str] | None:
    """The ``verification_status`` a move to ``status`` writes, or None to keep it."""
    if status == _DISPUTING_STATUS:
        return _verification_literal("disputed")
    if status in _VERIFICATION_RESTORING_STATUSES:
        return case(
            (Memory.verification_status == "disputed", _undisputed_verification_sql()),
            else_=Memory.verification_status,
        )
    return None


def _verification_writes(values: Mapping[str, Any]) -> dict[str, Any]:
    """The verification columns a by-id patch of ``values`` implies (see above)."""
    if "verification_status" in values:
        return {}
    if "verified_by" in values and values["verified_by"] is None:
        return {
            "verification_status": case(
                (Memory.verification_status == "disputed", _verification_literal("disputed")),
                else_=automatic_verification_sql(),
            )
        }
    if any(column in values for column in _VERIFICATION_COLUMNS):
        return {}
    status = values.get("status")
    content_changed = "content" in values
    evidence_changed = "source_uri" in values or "tool_call_id" in values
    if not content_changed and not evidence_changed:
        expr = verification_on_status_change(status) if status is not None else None
        return {} if expr is None else {"verification_status": expr}
    evidence = {
        "source_uri": values.get("source_uri", _FROM_ROW),
        "tool_call_id": values.get("tool_call_id", _FROM_ROW),
    }
    writes: dict[str, Any] = {}
    if content_changed:
        writes["verified_by"] = None
        writes["verified_at"] = None
        undisputed = automatic_verification_sql(**evidence)
    else:
        undisputed = _undisputed_verification_sql(**evidence)
    if status == _DISPUTING_STATUS:
        writes["verification_status"] = _verification_literal("disputed")
    elif status in _VERIFICATION_RESTORING_STATUSES:
        writes["verification_status"] = undisputed
    else:
        writes["verification_status"] = case(
            (Memory.verification_status == "disputed", _verification_literal("disputed")),
            else_=undisputed,
        )
    return writes


# oss-0814-l-08 — the C25 caller/platform metadata boundary, enforced where the
# ROW is. Mirrors ``core_api.services.system_metadata``; duplicated because this
# service does not import core-api, exactly as core-worker duplicates it. The
# root ``tests/`` package can import all three and asserts the copies agree.
_SYSTEM_NAMESPACE = "_system"
_CALLER_OWNED_KEY = "caller_owned"
_CALLER_OWNABLE_KEYS: frozenset[str] = frozenset({"summary", "tags"})

# The metadata a governance-dropped row keeps (``memory_drop``), at the top level
# and in ``_system``: its lineage, so the derived-row cascade and the graph purge
# still find it, and the verdicts that explain the drop. Nothing made from the
# text: summaries, tags, retrieval hints and atomic facts all are.
_DROPPED_ROW_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "parent_memory_id",
        "auto_chunked",
        "child_count",
        "source",
        "write_mode",
        "contains_pii",
        "pii_types",
        "pii_flagged_by",
        "business_relevance",
        "governance_llm_uncertain",
    }
)


def _dropped_row_metadata(metadata: dict | None) -> dict:
    """``metadata`` cut to ``_DROPPED_ROW_METADATA_KEYS``, ``_system`` included."""
    stored = metadata or {}
    kept = {k: v for k, v in stored.items() if k in _DROPPED_ROW_METADATA_KEYS}
    system = stored.get(_SYSTEM_NAMESPACE)
    if isinstance(system, dict):
        kept_system = {k: v for k, v in system.items() if k in _DROPPED_ROW_METADATA_KEYS}
        if kept_system:
            kept[_SYSTEM_NAMESPACE] = kept_system
    return kept


def _withhold_caller_owned_keys(metadata_patch: dict | None, stored: dict | None) -> dict | None:
    """Drop top-level ``summary``/``tags`` a PLATFORM patch must not mirror.

    C25 lets the platform write these two keys into ``_system`` always, and
    mirror them to the legacy top-level position only when the caller has not
    claimed them. Who has claimed what was decided in core-api from a snapshot
    taken at write time — which answers for that write and no other. A caller
    who claims ``summary`` through ``PATCH /memories/{id}`` afterwards is
    invisible to an enrichment already in flight, and core-worker cannot ask:
    it PATCHes this service directly and never reads the row.

    This service does read the row, under the lock the merge runs beneath, so it
    is the one place that can answer for every writer regardless of surface or
    deployment mode. A patch reaching here in the deferred deployment is the
    last chance to get it right.

    A patch that CARRIES the marker is a caller write (core-api attaches it to
    the caller's own metadata patch and to nothing else) and is applied
    untouched — otherwise a caller's first claim on a key would block their
    second, and ``summary`` would become permanently unwritable by anyone.

    Only the top-level mirror is withheld. The patch's ``_system`` half is left
    alone: the platform's value must still be recorded, because the whole point
    of the boundary is that the loser is preserved rather than discarded.

    Returns the patch unchanged (same object) whenever nothing is withheld, so
    the common path allocates nothing.
    """
    if not metadata_patch or not stored:
        return metadata_patch
    contested = _CALLER_OWNABLE_KEYS & metadata_patch.keys()
    if not contested:
        return metadata_patch
    patch_system = metadata_patch.get(_SYSTEM_NAMESPACE)
    if isinstance(patch_system, dict) and _CALLER_OWNED_KEY in patch_system:
        return metadata_patch  # caller's own write — see above
    stored_system = stored.get(_SYSTEM_NAMESPACE)
    if not isinstance(stored_system, dict):
        return metadata_patch
    owned = stored_system.get(_CALLER_OWNED_KEY)
    if not isinstance(owned, list):
        return metadata_patch
    withheld = contested & {k for k in owned if isinstance(k, str)}
    if not withheld:
        return metadata_patch
    return {k: v for k, v in metadata_patch.items() if k not in withheld}


# Columns ``entity_update`` may write. Deliberately a subset, not
# ``Entity.__table__.columns`` the way ``_MEMORY_VALID_FIELDS`` above is: the
# previous ``hasattr(entity, key)`` test admitted every mapped column, so a
# caller who satisfied the route's tenant predicate could still repoint the
# row's primary key. ``tenant_id`` and ``fleet_id`` are scope rather than
# content and no caller writes them; ``search_vector`` is trigger-maintained.
# Keys outside the set are dropped silently rather than rejected: this service
# validates request shape upstream in core-api, not here — the same contract
# ``_MEMORY_UPDATABLE_FIELDS`` above follows.
_ENTITY_UPDATABLE_FIELDS = frozenset({"canonical_name", "entity_type", "attributes", "name_embedding"})


def _merge_entity_attributes(stored: Any, incoming: Any) -> dict:
    """What an upsert does to an entity's ``attributes``: add, never remove (L-46).

    A key ``incoming`` names takes its value and every other stored key stays.
    ``_aliases`` is the union, stored order first: two writers' aliases are both
    true, and the last one to write no longer erases the other's. Both sides
    are read defensively, since ``stored`` is whatever the JSONB column holds.
    """
    merged = dict(stored) if isinstance(stored, dict) else {}
    added = incoming if isinstance(incoming, dict) else {}
    stored_aliases = merged.get("_aliases")
    aliases = list(stored_aliases) if isinstance(stored_aliases, list) else []
    for key, value in added.items():
        if key != "_aliases":
            merged[key] = value
    new_aliases = added.get("_aliases")
    for alias in new_aliases if isinstance(new_aliases, list) else []:
        if alias not in aliases:
            aliases.append(alias)
    if aliases:
        merged["_aliases"] = aliases
    return merged


def _like_escape(value: str) -> str:
    """``value`` as literal text inside a LIKE pattern built with ``escape="\\"``.

    Backslash first, or the escapes added for ``%`` and ``_`` would be escaped
    again.
    """
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def prior_ingest_where(
    tenant_id: str, doc_hash: str, *, fleet_id: str | None, agent_id: str
) -> list[ColumnElement[bool]]:
    """Live rows from the caller's prior ingests of content hashing to ``doc_hash``.

    The predicate of ``find_prior_ingest_by_doc_hash``. L-193: it implies the
    predicate of the partial index ``ix_memories_ingest_doc_hash`` (migration
    059) and matches its key, ``(tenant_id, metadata ->> 'doc_hash')``, so a
    preview reads that document's rows instead of filtering the tenant's.
    Module-level so the plan can be checked against the exact predicate the
    service runs.
    """
    fleet_match = Memory.fleet_id.is_(None) if fleet_id is None else Memory.fleet_id == fleet_id
    return [
        Memory.tenant_id == tenant_id,
        fleet_match,
        Memory.agent_id == agent_id,
        Memory.metadata_["doc_hash"].astext == doc_hash,
        Memory.metadata_["source"].astext == "ingest",
        Memory.deleted_at.is_(None),
    ]


# L-129. An entity whose ``attributes._aliases`` holds an alias matching
# ``:alias_pattern``. ``attributes`` is ``json``, and a value that is not an
# array is read as no aliases, as the search_vector trigger (migration 057) reads
# it, rather than making ``json_array_elements_text`` raise.
_ALIAS_ILIKE = (
    "EXISTS (SELECT 1 FROM json_array_elements_text("
    "CASE WHEN json_typeof(entities.attributes->'_aliases') = 'array' "
    "THEN entities.attributes->'_aliases' ELSE CAST('[]' AS json) END"
    ") AS a(alias) WHERE a.alias ILIKE :alias_pattern ESCAPE '\\')"
)

# M-64. One answer for "no such entity" and "that entity is another tenant's":
# this service authenticates no request, so a distinguishable refusal turns the
# route into an existence oracle over the whole entity id space
# (GHSA-wgvw-28pq-jc36). A constant rather than the string repeated at each
# raise, so two copies cannot drift apart and reintroduce the oracle.
_RELATION_REJECTED = "relation rejected: from_entity_id or to_entity_id does not exist"
# M-84. One message for every cause, as ``_RELATION_REJECTED`` is: which end, the
# evidence or the existing edge is not the caller's to know.
_RELATION_FLEET_REJECTED = "relation rejected: it reaches a fleet this writer may not write"


# Migration 037 added ``embedded_content_hash`` on 2026-08-16, and every writer
# has recorded provenance since. Dated a day later so a row written during the
# deploy itself is not held to a guarantee that was still rolling out.
#
# This is what separates a live defect from historical silence: before this
# instant a NULL means "written before provenance existed"; after it, on a row
# that HAS a hash to attest, it means a writer dropped it.
PROVENANCE_REQUIRED_FROM = datetime(2026, 8, 17, tzinfo=UTC)

# The same rule as SQL, for an operator to paste. These rows are reachable by
# no sweep and no endpoint, so whatever alerts on the count has to hand over a
# query or the number is unactionable.
#
# Built from the constant above rather than written out, and shipped in the
# coverage response rather than composed by the consumer. core-operations is a
# separate deployable with no import path into this module, so a literal there
# could not be kept honest by anything: the date would drift the first time
# this constant moved, and the alert would name a query that no longer matches
# what it counted. Deriving it here means there is one date in one place, and
# ``test_predicate_string_is_derived_from_the_constant`` fails if this string
# stops agreeing with the filter it describes.
MISSING_PROVENANCE_PREDICATE_SQL = (
    "embedding IS NOT NULL AND embedded_content_hash IS NULL "
    "AND content_hash IS NOT NULL "
    f"AND created_at >= '{PROVENANCE_REQUIRED_FROM.date().isoformat()}'"
)


class _CoverageCounts(NamedTuple):
    """The four embedding-coverage buckets, as FILTER'd count expressions.

    Built once and used by both coverage queries. They previously inlined the
    same predicates separately, under a docstring warning to "keep the three in
    sync" — a warning is not a mechanism, and the buckets disagreeing is
    precisely what sends someone hunting a phantom bug when the aggregate and
    the per-tenant route report different numbers for one tenant.
    """

    missing: ColumnElement[int]
    stale: ColumnElement[int]
    unknown: ColumnElement[int]
    missing_provenance: ColumnElement[int]


def _coverage_counts() -> _CoverageCounts:
    """The four buckets. See ``memory_embedding_coverage_by_tenant`` for meaning."""
    return _CoverageCounts(
        missing=func.count().filter(Memory.embedding.is_(None)),
        stale=func.count().filter(
            Memory.embedding.isnot(None),
            Memory.embedded_content_hash.isnot(None),
            # ``is_distinct_from``, NOT ``!=``. SQLAlchemy's ``!=`` compiles to
            # plain ``<>``, which yields NULL when ``content_hash`` is NULL (it
            # is a nullable column) — and ``COUNT(*) FILTER`` drops NULL. Such a
            # row has a KNOWN provenance hash, so it is not ``unknown``; it has
            # an embedding, so it is not ``missing``; and the NULL comparison
            # kept it out of ``stale``. It counted in ``total_active`` and in no
            # defect bucket at all — silently unaccounted for by the very
            # detector this column exists to provide.
            #
            # This also keeps the ORM in step with the migration's partial index
            # predicate, which uses IS DISTINCT FROM. The two encode one rule in
            # two languages and nothing checks they agree, so they must be read
            # together whenever either changes.
            Memory.embedded_content_hash.is_distinct_from(Memory.content_hash),
        ),
        unknown=func.count().filter(
            Memory.embedding.isnot(None),
            Memory.embedded_content_hash.is_(None),
        ),
        # A STRICT SUBSET of ``unknown``, and the only one of the four that
        # should ever be zero.
        #
        # ``unknown`` cannot be alerted on: it legitimately holds ~95,000
        # pre-037 rows that will never acquire provenance, so any threshold on
        # its level is either always breached or useless. That is why the
        # operations tick was told not to alert on it — on the premise that it
        # only ever drains. A defect that GROWS it falsifies that premise, and
        # in 2026-09 one did: 241 rows accumulated for over a week inside a
        # number nobody was watching, because the only signal was a level that
        # legitimately sat in the tens of thousands.
        #
        # These three extra terms carve out the population where NULL has no
        # innocent explanation, so the alertable quantity is an exact invariant
        # rather than a tuned threshold, and needs no stored history to compare
        # against:
        #   created_at        — after provenance existed, so not pre-037 silence
        #   content_hash NOT NULL — something to attest TO; a row without one
        #                     honestly records NULL, per core-worker's backfill
        #   embedding NOT NULL    — a vector exists, so something did embed it
        missing_provenance=func.count().filter(
            Memory.embedding.isnot(None),
            Memory.embedded_content_hash.is_(None),
            Memory.content_hash.isnot(None),
            Memory.created_at >= PROVENANCE_REQUIRED_FROM,
        ),
    )


# Links per entity that ``entity_get_memory_ids_by_entity_ids`` returns, newest
# memory first (L-195). Four times core-api's GRAPH_MAX_BOOSTED_MEMORIES, the 50
# memories its search callers keep, so a memory linked to several of the
# matched entities is still counted once for each.
MEMORY_LINKS_PER_ENTITY = 200


def _link_within_tenant(tenant_id: str) -> ColumnElement[bool]:
    """Confine a ``memory_entity_links`` row to ``tenant_id``, via both parents.

    ``memory_entity_links`` has no ``tenant_id``, so a link row carries no
    predicate of its own — but both parents do (``Memory.tenant_id``,
    ``Entity.tenant_id``). A row is visible to a tenant exactly when **both**
    ends belong to it, which is the same invariant the write side enforces
    (#1085, #1124): a link this tenant could not have created is a link it
    cannot read.

    Requiring both ends rather than only the one the caller named is what makes
    this safe on historical data. Rows predating those fixes can still straddle
    two tenants, and returning one would hand back the other tenant's memory or
    entity UUID — so the end the caller did *not* name has to be checked too,
    even though no new such row can be created.

    Correlated ``EXISTS`` rather than a JOIN so this composes into any query
    over ``MemoryEntityLink`` regardless of its select shape — the four readers
    variously select the ORM row, three columns, or a ``count()`` aggregate, and
    a join would change the grouping of the last one. Both subqueries are a
    primary-key lookup plus an indexed ``tenant_id``.

    Deliberately NOT ``_owned_link_endpoints`` (the write-side helper): that one
    takes the two id sets up front, which a read does not have — it learns the
    entity ids *from* the rows it is filtering. Fetching first and filtering in
    Python would also pull other tenants' rows into the process, which this
    avoids by keeping the predicate in SQL.
    """
    return and_(
        select(Memory.id)
        .where(Memory.id == MemoryEntityLink.memory_id, Memory.tenant_id == tenant_id)
        .exists(),
        select(Entity.id)
        .where(Entity.id == MemoryEntityLink.entity_id, Entity.tenant_id == tenant_id)
        .exists(),
    )


def _entity_reader_memory_clause(
    tenant_id: str,
    caller_agent_id: str,
    caller_tenant_id: str | None,
    caller_fleet_ids: Sequence[str] | None,
) -> ColumnElement[bool]:
    """A live memory in ``tenant_id`` that an AGENT reader may read.

    The SQL form of core-api's ``memory_access_allowed_for_agent``, for the
    entity readers that summarise memories instead of returning them (entity
    names on ``/entities`` and ``/graph``, and ``memory_count``). An entity is
    mined from memory text, so its name is memory-derived content: listing it,
    or counting the memories behind it, for a reader who may not open any of
    those memories discloses what ``GET /entities/{id}`` hides.

    ``_visibility_scope_clause`` decides ``scope_agent``; ``caller_fleet_ids``
    is the cross-fleet trust ladder, already resolved by core-api — ``None``
    when the reader may cross fleets (trust >= 2, or an unregistered
    identity), otherwise the fleets it may read, in which case ``scope_team``
    rows must be in one of them or fleet-less, and ``scope_org`` stays readable.
    """
    conds = [
        Memory.tenant_id == tenant_id,
        Memory.deleted_at.is_(None),
        Memory.status != QUARANTINED_MEMORY_STATUS,
        _visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id),
    ]
    if caller_fleet_ids is not None:
        conds.append(_fleet_scope_clause(Memory, caller_fleet_ids, strict=False))
    return and_(*conds)


def _entity_has_readable_memory(memory_clause: ColumnElement[bool]) -> ColumnElement[bool]:
    """``Entity`` has a memory matching ``memory_clause`` behind it: one linked to
    it, or one naming it as its subject.

    M-83: ``memories.subject_entity_id`` names an entity without a link. The
    write path sets it for an identifier subject (``CreatePendingSubject``) and
    writes none, and extraction, which might add one, is off with no provider.
    Judged by links alone, such an entity had no memory behind it and was listed
    for every agent, whatever that memory's visibility.
    ``ix_memories_subject_entity`` serves the subject lookup.
    """
    linked = (
        select(MemoryEntityLink.memory_id)
        .join(Memory, Memory.id == MemoryEntityLink.memory_id)
        .where(MemoryEntityLink.entity_id == Entity.id, memory_clause)
        .exists()
    )
    subject = select(Memory.id).where(Memory.subject_entity_id == Entity.id, memory_clause).exists()
    return or_(linked, subject)


def _entity_visible_to_agent(
    tenant_id: str,
    caller_agent_id: str,
    caller_tenant_id: str | None,
    caller_fleet_ids: Sequence[str] | None,
) -> ColumnElement[bool]:
    """``Entity`` is listable for an agent reader.

    Visible when it has NO memory behind it in the tenant at all, or at least
    one the reader may read (``_entity_reader_memory_clause``); a memory is
    behind it when linked to it or naming it as its subject (M-83). Hidden only
    when it has memories behind it and none is readable. An entity with none —
    a manual ``/entities/upsert``, say — was mined from no memory, so there is
    nothing private behind its name, and agents that build graphs by hand
    depend on seeing it. A soft-deleted memory still counts as one behind it
    (and is never readable), so an entity mined only from deleted content
    stays hidden.
    """
    return or_(
        ~_entity_has_readable_memory(Memory.tenant_id == tenant_id),
        _entity_has_readable_memory(
            _entity_reader_memory_clause(tenant_id, caller_agent_id, caller_tenant_id, caller_fleet_ids)
        ),
    )


def _entity_visible_to_tenant(tenant_id: str) -> ColumnElement[bool]:
    """``Entity`` is listable for a tenant / user / admin reader (M-92).

    ``_entity_visible_to_agent`` with every live memory readable: visible with
    no memory behind it, or with one that is not soft-deleted. An
    entity mined only from deleted content is hidden for the undo window, as it
    already was for agents, and comes back if the delete is undone; the
    retention purge then removes it with the memory.
    """
    return or_(
        ~_entity_has_readable_memory(Memory.tenant_id == tenant_id),
        _entity_has_readable_memory(
            and_(
                Memory.tenant_id == tenant_id,
                Memory.deleted_at.is_(None),
                Memory.status != QUARANTINED_MEMORY_STATUS,
            )
        ),
    )


def _relation_has_live_evidence() -> ColumnElement[bool]:
    """``Relation`` is not derived only from soft-deleted or held memories (M-92).

    Kept when it has no evidence at all (a caller's own edge, or one whose
    evidence a pre-#1775 hard delete set to NULL, which nothing can tell apart),
    or when any of its evidence is live: ``evidence_memory_id`` or any
    ``relation_evidence`` row. So an edge some live memory still asserts stays,
    even when its latest evidence is the deleted one.
    """
    live = and_(Memory.deleted_at.is_(None), Memory.status != QUARANTINED_MEMORY_STATUS)
    recorded = select(RelationEvidence.memory_id).where(RelationEvidence.relation_id == Relation.id)
    return or_(
        and_(Relation.evidence_memory_id.is_(None), ~recorded.exists()),
        select(Memory.id).where(Memory.id == Relation.evidence_memory_id, live).exists(),
        recorded.join(Memory, Memory.id == RelationEvidence.memory_id).where(live).exists(),
    )


# Columns ``fleet_upsert_node``'s ON CONFLICT DO UPDATE must not rewrite. The
# insert half of that statement still uses every key the caller sent; this is
# only the branch that lands on a row that already exists.
#
#   id                    identity — the reported defect (#1121)
#   tenant_id, node_name  the conflict key itself; rewriting either half would
#                         move the row out from under the constraint the
#                         statement just matched on
#
# Named rather than the inline ``k not in ("tenant_id", "node_name")`` tuple it
# replaces, so it reads like its two siblings above and a reviewer can see what
# the omission was. Column names, not model attribute names: the statement is
# built against ``_table(FleetNode)``, so ``values`` is keyed by column (which
# is why ``extra`` arrives as ``metadata``).
_FLEET_NODE_IMMUTABLE_FIELDS = frozenset({"id", "tenant_id", "node_name"})

# Columns the admin memory-list endpoint may sort by. Allowlisted so an
# unexpected ``sort`` value falls back to created_at instead of raising
# AttributeError (500) at ``getattr(Memory, sort)`` — the endpoint is callable
# independently of core-api's route-level regex guard.
_ADMIN_LIST_SORTABLE = frozenset(
    {
        "created_at",
        "weight",
        "memory_type",
        "agent_id",
        "status",
        "recall_count",
        "fleet_id",
        "tenant_id",
        "expires_at",
        "deleted_at",
    }
)


# ── Org hard-delete purge (CAURA-689) ──
#
# Tables wiped when an organization is permanently deleted. Ordered
# children-before-parents so the per-table DELETEs never trip a foreign
# key. Tables WITHOUT their own ``tenant_id`` column (``memory_entity_links``)
# are not listed — they're removed by the ON DELETE CASCADE from
# ``memories`` / ``entities``. ``relations`` and ``fleet_commands`` are
# listed explicitly (ahead of their parents) so their per-table counts are
# reported rather than hidden inside a cascade.
#: Every column ``value_record_origin`` writes, named so no caller key decides one.
_MEMORY_ORIGIN_COLUMNS: tuple[str, ...] = (
    "memory_id",
    "tenant_id",
    "session_id",
    "agent_id",
    "written_at",
    "origin_seconds",
    "origin_calls",
    "origin_tokens_in",
    "origin_tokens_out",
    "origin_turns",
    "origin_source",
)

_PURGE_TENANT_TABLES: tuple[str, ...] = (
    "relations",
    "fleet_commands",
    # Both ride the ON DELETE CASCADE from ``memories`` (all four foreign keys
    # are CASCADE and NOT NULL, verified on the model and in the database), so
    # unlisted they were still DELETED — this is a reporting gap, not surviving
    # data. Listed anyway, ahead of their parent, for the reason ``relations``
    # and ``fleet_commands`` above are: a cascade hides the row count, and the
    # per-table breakdown is a reported feature of both the purge and its
    # preview. Unlisted they also read as an oversight rather than a decision,
    # which is precisely what ``_RETAINED_TENANT_TABLES`` below exists to
    # prevent. Added by migration 036, after H-09 swept for exactly this.
    "memory_conflicts",
    "memory_derivations",
    # Value metering (migration 067): their own tenant_id, so listed ahead of
    # ``memories`` rather than left to its cascade, and reported by the purge.
    "memory_origins",
    "memory_reuse",
    # Correction propagation (migration 072): same reasoning as the two above.
    "memory_exposure",
    # Correction propagation (migration 073): recipients ahead of their record,
    # both ahead of ``memories``, for the same reasoning.
    "memory_correction_recipient",
    "memory_correction",
    # Handoff batons (migration 076): their own tenant_id and no parent here.
    "baton_recipient",
    # Saved field positions (migration 078): same reasoning as the value
    # metering tables above.
    "memory_projections",
    "memories",
    "entities",
    "agents",
    # Deleted agents' ids (migration 077): no foreign key, ids only.
    "agent_tombstones",
    # The tenant's saved field-layout fit (migration 078): numbers only.
    "projection_models",
    "fleet_nodes",
    "audit_log",
    # The tamper-evident chain head for ``audit_log`` (migration 025). Listed
    # right after it, and NOT retained: with the log rows gone the head points at
    # nothing, and leaving it behind would make a later chain verification fail
    # against a tenant that no longer exists.
    "audit_chain_head",
    "documents",
    # Every version's snapshot holds the tenant's keystone text (migration 061),
    # so the history goes with the documents it copies.
    "keystone_versions",
    # Install-bound rule fetch records (079) carry tenant and fleet ids.
    "keystone_fetches",
    "analysis_reports",
    "dedup_reviews",
    "background_task_log",
    "idempotency_responses",
    # ── H-09 (OSS #819): tenant-scoped tables added by later migrations that
    # this tuple never grew to include. None has an ON DELETE CASCADE path from
    # any table above, so their rows SURVIVED an org hard-delete — an endpoint
    # documented as permanently destroying the tenant's data reported success
    # while the content below was still queryable by tenant_id.
    #
    # Ordering is free among these: every one was verified to have no foreign key
    # at all, so none can trip another's DELETE. Derived from the live schema
    # rather than from the issue, which is how ``tenant_usage_counters`` (added
    # after the audit was written) turned up.
    #
    # ``recall_event`` carries the raw user query text (migration 027).
    # ``recall_candidate`` is NOT listed: it has no ``tenant_id`` of its own and
    # rides the ON DELETE CASCADE from ``recall_event``, the same way
    # ``memory_entity_links`` rides ``memories``.
    "recall_event",
    # ``goal_phrase``, ``memory_ids``, ``signals_summary`` (migration 021).
    "session_traces",
    # ``narrative`` is an LLM summary OF the tenant's memories (migration 029) —
    # derived content, but still the tenant's content.
    "agent_activity_digests",
    "forge_rejected_fingerprints",
    "capability_usage",
    "tenant_usage_counters",
    # Usage metering (migration 066): counts only, but keyed by the tenant and
    # its agents, so they go with it.
    "llm_usage_minutes",
    "background_model_work",
    "background_model_reservations",
    "background_model_budgets",
    "value_usage_minutes",
    # Value metering (migration 067); ``memory_origins`` and ``memory_reuse``
    # are listed ahead of ``memories`` above.
    "agent_sessions",
)

# Tenant-scoped and deliberately NOT purged, recorded here so their absence
# reads as a decision rather than the oversight H-09 was:
#
# ``tenant_suppression`` — the suppression flag itself. Wiping it would
# UN-suppress a tenant as part of deleting them, which is the opposite of what
# a purge is for; the row is a few bytes of policy, not tenant content.
#
# ``lifecycle_audit`` (``org_id``-keyed) — the operational audit trail,
# including the row recording the hard-delete being performed. See
# ``_PURGE_ORG_KEYED_TABLES``.
_RETAINED_TENANT_TABLES: tuple[str, ...] = (
    "tenant_suppression",
    "lifecycle_audit",
)
# OSS keys these by ``org_id``, which equals the tenant id in the
# single-key-per-tenant OSS model (CAURA-654). ``lifecycle_audit`` is
# deliberately NOT purged: it's the operational audit trail (including
# the hard-delete-org row itself), so wiping it would erase the record
# of the very deletion being performed.
_PURGE_ORG_KEYED_TABLES: tuple[str, ...] = (
    "organization_settings",
    "organization_settings_audit",
)

# ── Fleet-scoped hard-purge (test-tenant hygiene) ──
#
# The subset of ``_PURGE_TENANT_TABLES`` that carries its own ``fleet_id``
# column, so a single fleet's footprint can be permanently removed from a
# SHARED tenant without touching the rest of the tenant. Used by the
# OpenClaw fleet-tester to clean up its run-scoped ``nightly-<run_id>-fleet-NN``
# fleets at teardown (the dev tenant otherwise accumulates run data that
# confounds isolation/trust tests). Ordered children-before-parents so the
# per-table DELETEs never trip a foreign key.
#
# ``fleet_commands`` is intentionally NOT in this tuple — it has no
# ``fleet_id`` of its own (it's keyed by ``node_id``); ``purge_fleet_data``
# deletes it explicitly by the fleet's node ids before the nodes go, so its
# count is reported rather than hidden inside the ``fleet_nodes`` ON DELETE
# CASCADE. ``memory_entity_links`` (no ``fleet_id``) rides the CASCADE from
# ``memories`` / ``entities``. Tenant-wide tables (``audit_log``,
# ``background_task_log``, ``idempotency_responses``, ``organization_settings*``)
# are excluded — they're tenant config or the retained audit trail, not
# fleet-scoped run data.
_PURGE_FLEET_TABLES: tuple[str, ...] = (
    "relations",
    "keystone_fetches",
    # Carries its own ``fleet_id``, so once it joined the tenant purge it had
    # to join this one: a fleet teardown that skipped it would leave the
    # fleet's conflict rows behind in a SHARED tenant, which is the one thing
    # this tuple exists to prevent. ``memory_derivations`` is correctly absent
    # — it has no ``fleet_id``, so a fleet-scoped DELETE cannot address it and
    # it rides the CASCADE from ``memories`` the way ``memory_entity_links``
    # does. Caught by ``test_the_fleet_purge_covers_every_fleet_scoped_purged_table``.
    "memory_conflicts",
    "memories",
    "entities",
    "agents",
    "fleet_nodes",
    "documents",
    "analysis_reports",
    "dedup_reviews",
    # H-09 sibling, which the issue does not mention: of the tables added above,
    # exactly these three carry their own ``fleet_id``, so the fleet-scoped purge
    # was leaving them behind for the same reason the tenant one did. The rest
    # (``recall_event``, ``capability_usage``, ``audit_chain_head``,
    # ``tenant_usage_counters``) are tenant-wide with no ``fleet_id`` column and
    # so are correctly absent — removing them for one fleet would delete another
    # fleet's rows.
    "session_traces",
    "agent_activity_digests",
    "forge_rejected_fingerprints",
    # Usage metering (migration 066) carries ``fleet_id`` too.
    "llm_usage_minutes",
    "value_usage_minutes",
)


def _verify_audit_chain_rows(
    tenant_id: str,
    rows: list[AuditLog],
    head: AuditChainHead | None,
    limit: int,
    start_seq: int = 1,
    seed_prev: bytes | None = GENESIS_PREV_HASH,
) -> dict:
    """Walk pre-fetched chain rows and verify integrity (pure CPU, no I/O).

    Split out from :meth:`PostgresService.audit_verify_chain` so the SHA-256 /
    JSON-canonicalization loop — up to ``limit`` (≤ 500k) rows — can run via
    ``asyncio.to_thread`` instead of blocking the event loop. Operates only on
    already-loaded ORM attributes, so it's safe off the event loop.
    """
    if seed_prev is None:
        # Asked to resume from ``start_seq`` but row ``start_seq - 1`` is gone.
        # Reported rather than tolerated: verifying this window against genesis
        # would declare it sound while the rows it should have been anchored to
        # are missing, which is precisely the deletion a chain walk exists to
        # catch.
        return {
            "tenant_id": tenant_id,
            "valid": False,
            "verified_count": 0,
            "first_broken": {
                "seq": start_seq,
                "reason": "missing_predecessor",
            },
        }

    expected_prev = seed_prev
    expected_seq = start_seq
    for row in rows:
        reason: str | None = None
        if row.seq != expected_seq:
            reason = "seq_gap"
        elif row.prev_hash != expected_prev:
            reason = "prev_hash_mismatch"
        else:
            canon = canonical_event(
                tenant_id=row.tenant_id,
                seq=row.seq,
                agent_id=row.agent_id,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                detail=row.detail,
                created_at_iso=canonical_created_at(row.created_at),
            )
            if compute_event_hash(canon, row.prev_hash) != row.event_hash:
                reason = "event_hash_mismatch"
        if reason is not None:
            return {
                "tenant_id": tenant_id,
                "valid": False,
                # Rows verified in THIS window, not since genesis — with a
                # ``start_seq`` above 1 the two differ, and the caller already
                # knows how far the earlier windows got.
                "verified_count": expected_seq - start_seq,
                "first_broken": {
                    "seq": row.seq,
                    "id": str(row.id),
                    "reason": reason,
                    "created_at": row.created_at.astimezone(UTC).isoformat(),
                },
            }
        # ``event_hash`` is ``Mapped[bytes | None]`` — the column is nullable —
        # but a NULL one cannot reach here: the ``else`` branch above compares it
        # against ``compute_event_hash(...)``, which returns ``bytes``, so a NULL
        # row is reported ``event_hash_mismatch`` and returns before this line.
        assert row.event_hash is not None  # narrow for mypy after the branch above
        expected_prev = row.event_hash
        expected_seq += 1

    truncated = len(rows) >= limit
    head_seq, head_hash = (head.last_seq, head.last_hash) if head is not None else (0, GENESIS_PREV_HASH)
    if rows:
        last_seq, last_hash = rows[-1].seq, rows[-1].event_hash
    elif start_seq > 1:
        # An empty window above genesis is how a paginated walk terminates: the
        # caller followed ``next_seq`` one step past the final row. The chain
        # tail is therefore row ``start_seq - 1``, whose hash we are holding in
        # ``seed_prev`` — so ANCHOR the tail check to it rather than skipping
        # the check.
        #
        # Skipping the check here instead — the obvious reading of "past the
        # end" — is a hole, not a shortcut. ``truncated`` ALSO skips this
        # check, so a chain whose length is an exact multiple of ``limit`` ends
        # its last non-empty window truncated (check skipped) and its next
        # window empty (check skipped again) — no window runs it, and a walk
        # over a chain with rows DELETED off the tail reports ``valid: true``.
        # ``DELETE ... WHERE seq > 100000`` reaches that, 100_000 being the
        # default ``limit``, and a contiguous tail deletion raises no seq_gap,
        # so this check is the only thing that catches it.
        last_seq, last_hash = start_seq - 1, seed_prev
    else:
        last_seq, last_hash = 0, GENESIS_PREV_HASH
    if not truncated and (head_seq != last_seq or head_hash != last_hash):
        return {
            "tenant_id": tenant_id,
            "valid": False,
            "verified_count": len(rows),
            "first_broken": {
                "reason": "tail_truncated",
                "head_seq": head_seq,
                "chain_seq": last_seq,
            },
        }
    return {
        "tenant_id": tenant_id,
        "valid": True,
        "verified_count": len(rows),
        "head_seq": last_seq,
        "truncated": truncated,
        # The cursor for the next window, present only when there is one. The
        # caller previously had to infer it from ``head_seq``, which worked
        # only because the walk always started at genesis.
        #
        # ``last_seq`` is ``int | None`` because the COLUMN is nullable, but it
        # cannot be NULL here: the query filters ``seq IS NOT NULL``, and
        # ``truncated`` (``len(rows) >= limit``, with ``limit >= 1``) implies a
        # non-empty page. Narrowed rather than asserted so a future change that
        # breaks either of those produces no cursor instead of a crash.
        **({"next_seq": last_seq + 1} if truncated and last_seq is not None else {}),
    }


# ── agents join (shared by the memory read paths) ──
# Surfaces the author's human label and current trust level NULL-safe on memory
# responses, so a reader can weigh a row by who wrote it. The join is 1:0..1
# (agents has UNIQUE(tenant_id, agent_id)), so it never multiplies rows; a
# memory whose agent has no row simply yields NULL for both.
_AGENT_DISPLAY_JOIN = and_(
    Agent.tenant_id == Memory.tenant_id,
    Agent.agent_id == Memory.agent_id,
)
_AUTHOR_COLUMNS = (
    Agent.display_name.label("agent_display_name"),
    Agent.trust_level.label("agent_trust_level"),
)


def _attach_author(rows: Any) -> list[Memory]:
    """Attach the joined ``_AUTHOR_COLUMNS`` onto each ``Memory`` — non-mapped
    instance attributes that ``orm_to_dict`` serialises via getattr. ``rows``
    are ``(Memory, display_name, trust_level)`` tuples from the joined select."""
    out: list[Memory] = []
    for mem, agent_display_name, agent_trust_level in rows:
        mem.agent_display_name = agent_display_name
        mem.agent_trust_level = agent_trust_level
        out.append(mem)
    return out


def _without_vectors(*, keep_embedding: bool = False) -> tuple[Any, ...]:
    """Loader options that leave a memory's two large columns out of a select.

    ``embedding`` is 1024 floats that Postgres renders as text and pgvector parses
    back into a list, and ``search_vector`` is the row's tsvector. A read whose rows
    are serialised with ``MEMORY_LIST_FIELDS``, or dictified without them, never
    touches either (L-188, L-189, L-194). Reading a deferred column later raises
    rather than loading it, as these rows are read after their session closes.
    ``keep_embedding`` keeps the vector for a caller that reads it.
    """
    if keep_embedding:
        return (defer(Memory.search_vector),)
    return (defer(Memory.embedding), defer(Memory.search_vector))


def _recorded_winners(
    loser_ids: Sequence[UUID],
    tenant_id: str,
    *where: ColumnElement[bool],
    readable_tenant_ids: list[str] | None = None,
) -> list[Select]:
    """Select ``(Memory, successor_of)``: the memory that beat each demoted memory
    in ``loser_ids``, as only its ``memory_conflicts`` record names it (M-34).

    ``supersedes_id`` is one column, so a contradiction wires its winner to one
    loser only, and its other losers are named only by their records (#1815), on
    either side: the older memory loses whichever one detection ran for. The
    winner is the record's other side when it is the newer, as ``_pick_older``
    decides it: created later, or on a tie the greater id. A dismissed record
    names no winner, and a pair an edge also joins is left to the
    ``supersedes_id`` lookups. ``where`` holds the winner to the caller's scope.

    ``readable_tenant_ids`` widens the loser and its record from ``tenant_id``
    to that set, for a search that read it (L-43); a record and its loser are
    always in one tenant.
    """
    loser = aliased(Memory)
    tenant_match = (
        [MemoryConflict.tenant_id.in_(readable_tenant_ids), loser.tenant_id == MemoryConflict.tenant_id]
        if readable_tenant_ids
        else [MemoryConflict.tenant_id == tenant_id, loser.tenant_id == tenant_id]
    )
    return [
        select(Memory, loser.id.label("successor_of"))
        .join(MemoryConflict, winner_side == Memory.id)
        .join(loser, loser.id == loser_side)
        .where(
            *tenant_match,
            MemoryConflict.review_status != "dismissed",
            loser_side.in_(loser_ids),
            loser.deleted_at.is_(None),
            loser.status.in_(CONTRADICTED_STATUSES),
            or_(
                Memory.created_at > loser.created_at,
                and_(Memory.created_at == loser.created_at, Memory.id > loser.id),
            ),
            Memory.supersedes_id.is_distinct_from(loser.id),
            *where,
        )
        for loser_side, winner_side in (
            (MemoryConflict.old_memory_id, MemoryConflict.new_memory_id),
            (MemoryConflict.new_memory_id, MemoryConflict.old_memory_id),
        )
    ]


# ═══════════════════════════════════════════════════════════════════════════
# PostgresService
# ═══════════════════════════════════════════════════════════════════════════


# Migration 040's partial unique index. Named here because ``memory_add`` has to
# tell it apart from ``ix_memories_attempt_unique``, which can raise the same
# IntegrityError and means something different.
_INDEX_MEMORIES_LIVE_CONTENT_HASH = "uq_memories_live_content_hash"


class DuplicateContentHashError(ValueError):
    """A live row already holds this ``(tenant, fleet, agent, content_hash)``.

    Its own class, for the same reason ``BulkValidationError`` is: the route maps
    exactly this to 409 and lets anything else from inside the session keep
    surfacing as a 500. A bare ``except ValueError`` around the call would
    relabel a genuine server fault as a client error.

    Subclasses ``ValueError`` so the 409 convention the entities routes already
    use (``except ValueError -> HTTPException(409)``) keeps working unchanged.

    Carries the structured half of the answer alongside the message (C29). The
    message stays exactly what it was — ``str(exc)`` is what the router used to
    send and what core-api still reads when it is talking to an older storage —
    while ``fields`` holds what the sentence could not: which row won, what
    state that row is in, and why the write was refused.
    """

    def __init__(self, message: str, fields: dict | None = None) -> None:
        super().__init__(message)
        self.fields: dict = fields or {}


class SettingsChangedError(Exception):
    """A live write was decided under organization settings that have since changed (g2.8).

    core-api decided not to hold the write from settings it had cached, and the
    settings row no longer matches them, so the decision may be wrong: see
    ``common/settings_version.py``. Answered 409 by ``app``, and core-api decides
    again. Nothing was written.

    Not a ``ValueError``, unlike ``DuplicateContentHashError``: the entities
    routes map ``ValueError`` to their own 409, and this is not a duplicate.
    """


class DocumentStatusChangedError(Exception):
    """A document write named the statuses it may replace, and the stored document
    was in none of them, or missing where it had to exist (L-24).

    Answered 409 ``DOCUMENT_STATUS_CHANGED`` by ``app``. Nothing was written: the
    caller decided on a status another writer has since moved.
    """


class MemoryContentChangedError(Exception):
    """A memory PATCH named the text it was computed from (``expected_content``),
    and the row holds other text: a later edit replaced it (O16).

    Answered 409 ``MEMORY_CONTENT_CHANGED`` by ``app``. Nothing was written: the
    patch describes text the row no longer holds.
    """


class ConflictReviewConflictError(Exception):
    """The pair is unavailable or its state no longer supports the decision."""


def _fleet_scope(column, fleet_id: str | None):
    """Fleet predicate matching an index that groups on ``COALESCE(fleet_id, '')``.

    Every unique index here that spans a nullable ``fleet_id`` groups it that
    way — ``uq_memories_live_content_hash``, ``ix_memories_attempt_unique``,
    ``uq_entities_tenant_type_name_fleet`` — so every lookup that has to agree
    with one of them needs THIS predicate rather than a falsiness branch. One
    function for all three tables so a caller cannot half-remember the rule; see
    :func:`_content_hash_fleet_scope` for the full argument and the reproduction.
    """
    return func.coalesce(column, "") == (fleet_id or "")


def _content_hash_fleet_scope(fleet_id: str | None):
    """Fleet predicate matching ``uq_memories_live_content_hash``'s grouping.

    NOT ``fleet_id == x`` / ``IS NULL`` chosen on falsiness, which is what every
    dedup lookup here used to do. The index keys on ``COALESCE(fleet_id, '')``,
    so a NULL and an empty string are the SAME group to it — while a
    falsiness-branching lookup filters ``IS NULL`` for a caller who passed ``''``
    and therefore cannot see a row stored as ``''``.

    That divergence is reachable, not theoretical: ``fleet_id`` is
    ``str | None`` with no empty-string normalisation anywhere on the write path,
    so ``POST /memories`` with ``fleet_id: ""`` stores a literal ``''``.
    Reproduced before this was written — two such writes got the index's 409, but
    the winner lookup missed the live row and reported "no longer live; retry the
    write", which is advice that can only 409 again.

    One helper rather than the predicate written out three times, so the gate
    (``memory_find_by_content_hash``), its sibling
    (``memory_find_duplicate_hash``) and the winner lookup cannot drift apart
    from each other or from the constraint they all describe.

    Also index-friendly: equality on the same ``COALESCE`` expression the index
    is built over remains usable by the planner.
    """
    return _fleet_scope(Memory.fleet_id, fleet_id)


def _divergent_keys(key_sets: list[frozenset[str]]) -> list[str]:
    """The keys not set by every one of *key_sets*, sorted. For messages only.

    Callers detect divergence with a short-circuiting ``any`` and call this only
    once they have found some, so the cost lands on the failure path.

    Compares each set against the first rather than computing
    ``union - intersection`` over all of them. The two agree — a key missing
    from some set necessarily differs from the first set's membership in at
    least one set, so the symmetric differences against the first cover exactly
    the keys absent from the intersection (checked over 20,000 randomised
    batches). And ``set().union(...) - set().intersection(...)`` is a trap
    worth naming: ``set().intersection(*key_sets)`` starts from an EMPTY set
    and so always returns empty, which reports every key as divergent — naming
    the whole row instead of the one column that differs.
    """
    first = key_sets[0]
    return sorted({k for ks in key_sets for k in first.symmetric_difference(ks)})


class BulkValidationError(ValueError):
    """A bulk batch violated its input contract before any DB work started.

    Distinct from a bare ``ValueError`` so the bulk route can map exactly these
    to 422 and let anything unexpected from inside the session keep surfacing
    as a 500. Catching plain ``ValueError`` around the whole call would mean a
    future in-session failure got mislabelled as a client error — the inverse
    of the bug that motivated the 422 in the first place. Subclasses
    ``ValueError`` so existing callers that catch it broadly still work.
    """


class BulkRowShapeError(permanent_failure.PermanentWriteFailure):
    """A bulk batch's MAPPED rows disagreed on which columns they set.

    Raised only after the items have been checked and found uniform, so the
    divergence was introduced between the request and the statement. That is
    what makes it a server fault rather than the 422 ``BulkValidationError``
    answers, and the two must stay distinct: a validation failure is fixed by
    changing the request, and this one is not fixed by anything the caller can
    do. It does not subclass ``BulkValidationError`` for exactly that reason.

    Which matters because of what the answer costs. A batch whose rows disagree
    fails identically on every attempt, so any answer that invites a retry
    invites an infinite one — core-api's bulk route maps storage 5xx to "504,
    retry with the same ``X-Bulk-Attempt-Id``", and ``upstream_http_error_handler``
    maps every unhandled upstream 5xx to "503, retry". A compliant client obeys
    either one forever. Raising a distinct class is what lets storage mark the
    answer permanent instead.

    Inherits ``fields`` from the shared base rather than redeclaring
    ``DuplicateContentHashError``'s ``__init__``, so the divergent column names
    reach the wire as data. Writing that ``__init__`` out a second time here
    does more than duplicate three lines — ``scripts/tenant_scope_gate.py``
    resolves functions by bare name and refuses to run on a module defining one
    twice, so it silently took the tenancy invariant offline until the base was
    factored out.
    """


class PointerNotInTenantError(permanent_failure.PermanentWriteFailure):
    """A write named a pointer column value that is not a row of its tenant.

    ``subject_entity_id`` / ``supersedes_id`` / ``evidence_memory_id`` are
    foreign keys with no tenant pairing: the FK only asks that the row exist in
    SOME tenant. Unchecked, an unknown UUID raised ``ForeignKeyViolationError``
    (an unhandled 500 that core-api answers "503, retry" — forever, and an
    existence test for UUIDs), while another tenant's UUID was accepted and
    persisted a cross-tenant edge. Both now get this one answer, a 422 naming
    the field and nothing about the row — the same "absent and not yours are
    indistinguishable" rule ``POST /memories/conflicts`` follows.

    Not a ``ValueError``: several routes map a bare ``ValueError`` to their own
    status, and this answer has to be the same on every path, so it is handled
    app-wide instead (``app.py``).

    Built by ``_pointer_rejected`` rather than a constructor of its own: a
    second ``__init__`` in this module takes ``scripts/tenant_scope_gate.py``
    offline (see ``BulkRowShapeError``).
    """


def _pointer_rejected(field: str) -> PointerNotInTenantError:
    return PointerNotInTenantError(f"{field} does not name a row in this tenant", {"field": field})


# The pointer columns a write may carry, and the table each one names. Checked
# by ``_assert_pointers_in_tenant`` before every write that can set them.
_ENTITY_POINTER_FIELDS = ("subject_entity_id",)
_MEMORY_POINTER_FIELDS = ("supersedes_id", "evidence_memory_id")


# How long a consumer's claim on an ``in_progress`` lifecycle audit row is
# honoured before another delivery may take it. Sized well past any single-org
# lifecycle op -- the Pub/Sub client extends the 60s ack deadline while a
# handler is alive, so a redelivery generally means the consumer died rather
# than that it is slow -- and short enough that a died-mid-run row is picked up
# again the same hour instead of being parked indefinitely.
LIFECYCLE_CLAIM_LEASE_MINUTES = 60


class Unscoped:
    """Marker for a call that deliberately spans every tenant.

    A tenant-scope parameter typed ``str | None = None`` has the wrong
    default: the value that means "no filter" is also the value you get by
    forgetting the argument. GHSA-xw4x-jwf5-8m9h was that shape one layer
    up — a request that named a tenant it was entitled to while addressing
    a row belonging to another — and the fix for it left the storage-side
    parameter defaulted to the unscoped behaviour it had just closed.

    Typing the parameter ``str | Unscoped`` with no default moves both
    failure modes to where they can be caught. Omitting it is a
    ``TypeError`` at the call site rather than a silent cross-tenant
    statement, and passing ``None`` is a mypy error rather than an accidental
    opt-out, so widening the scope has to be spelled: ``tenant_id=UNSCOPED``.
    That spelling is greppable and reviewable, which ``=None`` never was.

    Deliberately not an ``Enum`` or ``object()``: a named class gives the
    annotation a name that says what it means at every call site, and
    ``isinstance`` narrows it for the type checker without a cast.
    """

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSCOPED"


UNSCOPED = Unscoped()
"""The only ``Unscoped`` instance. Compare with ``isinstance``, not ``is``."""


def _node_ids_bound_to(owner_principal: str, tenant_id: str | Unscoped) -> Select:
    """Ids of the nodes one credential is bound to: the only nodes it may act as (M-85)."""
    stmt = select(FleetNode.id).where(FleetNode.owner_principal == owner_principal)
    if not isinstance(tenant_id, Unscoped):
        stmt = stmt.where(FleetNode.tenant_id == tenant_id)
    return stmt


# ``background_task_log.status``. A row is written ``failed`` (the work raised)
# or ``cancelled`` (a shutdown stopped it); both are OPEN until something
# handles them. A sweep that re-ran the work marks it ``rerun``, and one that
# found nothing left to do (the memory is gone) marks it ``skipped``. The re-run
# reports its own outcome as a fresh row, so a handled row never reopens.
TASK_OPEN_STATUSES = ("failed", "cancelled")
TASK_RERUN = "rerun"
TASK_SKIPPED = "skipped"
TASK_HANDLED_STATUSES = frozenset({TASK_RERUN, TASK_SKIPPED})


class PostgresService:
    """Single point of DB access for all core tables.

    Every public method acquires its own session via ``get_session()``.
    Callers never need to manage sessions or transactions.
    """

    # ══════════════════════════════════════════════════════════════════════
    #  MEMORIES
    # ══════════════════════════════════════════════════════════════════════

    # ------------------------------------------------------------------
    # A) Core CRUD
    # ------------------------------------------------------------------

    async def memory_get_by_id_for_tenant(
        self,
        memory_id: UUID,
        tenant_id: str,
        *,
        include_held: bool = False,
    ) -> Memory | None:
        """Fetch one memory by id within one tenant, or None.

        A held memory (``QUARANTINED_MEMORY_STATUS``) is None too, unless
        ``include_held``: only a person reviewing it may read one, and core-api
        is what knows the caller is a person.

        There was an unscoped sibling, ``memory_get_by_id``, that took an id
        alone and returned whatever it matched. It is gone: it was the
        single-row form of GHSA-wgvw-28pq-jc36's primitive, and the route above
        reached it whenever ``tenant_id`` was omitted from the query string.

        The predicate is in the statement rather than in Python after the fetch.
        The previous version did ``session.get`` and then compared
        ``memory.tenant_id != tenant_id`` — correct, but it let another tenant's
        row cross the database boundary first, and the protection was a
        comparison a later edit could drop with no test failing.
        """
        # Wrap the full session block so db_ms includes connection-pool
        # wait time — a saturated pool shows up as slow "DB" here, which
        # is exactly how we want to see it in Cloud Logging.
        from core_storage_api.config import settings as _role_settings

        # The primary, except on a reader. Callers come to the writer for this
        # GET when they need their own fresh write back (``read=False``), or an
        # authorisation decision on the row, and the read pool lags behind it.
        # A hybrid service is the writer as well, on the same URL, so it cannot
        # tell those callers from the rest and reads the primary for all of
        # them. Only a reader, which serves no writer traffic, reads its pool.
        session_factory = get_read_session if _role_settings.core_storage_role == "reader" else get_session
        with db_measure():
            async with session_factory() as session:
                stmt = select(Memory).where(
                    Memory.id == memory_id,
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                )
                if not include_held:
                    stmt = stmt.where(Memory.status != QUARANTINED_MEMORY_STATUS)
                return (await session.execute(stmt)).scalar_one_or_none()

    @staticmethod
    def _filter_fields(model_cls, data: dict) -> dict:
        valid = {c.key for c in model_cls.__table__.columns}
        return {k: v for k, v in data.items() if k in valid}

    @staticmethod
    def _filter_memory_fields(data: dict) -> dict:
        out = {k: v for k, v in data.items() if k in _MEMORY_VALID_FIELDS}
        # Stamp embedding provenance on insert. Both single (``memory_add``)
        # and bulk (``memory_add_all``) go through here, so the two cannot
        # drift apart — the reason this lives in the shared mapper rather
        # than in each caller.
        #
        # Only when the row is inserted WITH a vector: a row created with
        # ``embedding=None`` (deferred mode, or a failed inline embed) gets
        # its provenance later, from whichever path supplies the vector.
        # Writing a hash now would describe an embedding that does not exist.
        #
        # An explicit ``embedded_content_hash`` from the caller wins — a
        # re-embed path that knows exactly which text it encoded is a better
        # authority than this inference.
        if (
            out.get("embedding") is not None
            and out.get("content_hash")
            and not out.get("embedded_content_hash")
        ):
            out["embedded_content_hash"] = out["content_hash"]
        # The key must exist even when the stamp does not apply, because
        # ``memory_add_all`` feeds these dicts to a multi-values INSERT and
        # SQLAlchemy derives ONE column list for the whole statement. A batch
        # mixing stamped and unstamped rows is not a batch with a missing
        # value — it is two different statements, and which one you get
        # depends on row order:
        #
        #   row 0 stamped, a later row not -> CompileError at execute time
        #       ("explicitly rendered as a boundparameter"), the statement
        #       never reaches Postgres, the whole batch fails.
        #   row 0 unstamped, a later row stamped -> compiles, and the column
        #       is dropped from the INSERT entirely, with no warning. The
        #       stamped row's provenance is silently written NULL.
        #
        # Both were live: deferred deployments embed only ``write_mode=
        # "strong"`` items (``memory_service`` bulk path), so a mixed batch
        # hits one or the other purely on ordering. The second is the worse
        # one — a NULL here reads as "written before migration 037" to
        # ``memory_quality_metrics``, a bucket nothing re-embeds, so the row
        # leaves the staleness detector's reach permanently.
        #
        # ``None`` is exactly what omission meant: the column is nullable
        # with no default, so an explicit NULL and an absent key persist
        # identically on the single-row path.
        #
        # It is not free, and the cost is worth stating because it is paid on
        # every write rather than only on the mixed batches that used to fail.
        # A fully-deferred batch previously omitted this column from the
        # statement entirely; now it always carries it, which measures at
        # roughly +8% on multi-values statement construction and one extra bind
        # parameter per row (100 of asyncpg's ~32k ceiling, at the bulk path's
        # 100-item cap). That buys uniformity unconditionally, which is the only
        # form of it that cannot be defeated by row ordering.
        out.setdefault("embedded_content_hash", None)
        return out

    @staticmethod
    async def _assert_pointers_in_tenant(
        session: AsyncSession, tenant_id: str, rows: Iterable[Mapping]
    ) -> None:
        """Refuse the write unless every pointer value in ``rows`` is a row of ``tenant_id``.

        One indexed ``id IN (...) AND tenant_id = :t`` lookup per target table,
        whatever the batch size, and nothing at all when no row sets a pointer
        — the common case. Soft-deleted targets still count: the FK only ever
        asked for existence, and a supersession or evidence edge to a row that
        was later deleted is history, not a fault. ``None`` means "no pointer".

        Raises ``PointerNotInTenantError`` naming the first offending field.
        """
        wanted: dict[str, set[UUID]] = {}
        for row in rows:
            for field in (*_ENTITY_POINTER_FIELDS, *_MEMORY_POINTER_FIELDS):
                raw = row.get(field)
                if raw is None:
                    continue
                try:
                    wanted.setdefault(field, set()).add(raw if isinstance(raw, UUID) else UUID(str(raw)))
                except (ValueError, TypeError, AttributeError):
                    raise _pointer_rejected(field) from None
        if not wanted:
            return
        for fields, model in ((_ENTITY_POINTER_FIELDS, Entity), (_MEMORY_POINTER_FIELDS, Memory)):
            ids = set().union(*(wanted.get(f, set()) for f in fields))
            if not ids:
                continue
            found = set(
                (
                    await session.execute(
                        select(model.id).where(model.id.in_(ids), model.tenant_id == tenant_id)
                    )
                ).scalars()
            )
            for field in fields:
                if wanted.get(field, set()) - found:
                    raise _pointer_rejected(field)

    @staticmethod
    async def _assert_settings_unchanged(
        session: AsyncSession, tenant_id: str, rows: Iterable[Mapping]
    ) -> None:
        """Refuse the write if any row was decided under settings other than the current ones.

        A row claims the settings it was decided under by carrying
        ``SETTINGS_VERSION_KEY``; core-api sets it on a write it let go live
        after a hold decision (g2.8). Rows without it are not checked, and a
        batch where none has it reads nothing.

        Read in the inserting transaction, on its connection, by primary key: the
        primary's answer for one more statement, with no request between the
        services and no connection of its own.

        Not locked: a settings change that commits between this read and the
        insert's commit ran concurrently with the write, and the write may be
        ordered before it. A write sent after the change committed reads it
        here. Locking the row ``FOR SHARE`` would serialize them, at the price of
        every live write taking a lock on one row per tenant.

        Keyed on the memory's tenant, because core-api resolves the settings a
        write is decided under by the write's ``tenant_id``.
        """
        claimed = {row[SETTINGS_VERSION_KEY] for row in rows if SETTINGS_VERSION_KEY in row}
        if not claimed:
            return
        updated_at = (
            await session.execute(
                select(OrganizationSettings.updated_at).where(OrganizationSettings.org_id == tenant_id)
            )
        ).scalar_one_or_none()
        if claimed != {version_of(updated_at)}:
            raise SettingsChangedError(
                "the organization settings changed after this write was decided; decide it again"
            )

    async def memory_assert_pointers_in_tenant(self, tenant_id: str, rows: Iterable[Mapping]) -> None:
        """``_assert_pointers_in_tenant`` for a route that must refuse a whole
        batch before writing any of it (``/batch-update-status``). Writer
        session: a pointer to a row committed a moment ago must not be refused
        for replica lag."""
        async with get_session() as session:
            await self._assert_pointers_in_tenant(session, tenant_id, rows)

    async def memory_add(self, data: dict) -> Memory:
        try:
            async with get_session() as session:
                await self._assert_pointers_in_tenant(session, data["tenant_id"], [data])
                await self._assert_settings_unchanged(session, data["tenant_id"], [data])
                memory = Memory(**self._filter_memory_fields(data))
                session.add(memory)
                await session.flush()
                return memory
        except IntegrityError as exc:
            # Migration 040 gave ``(tenant, fleet, agent, content_hash)`` a
            # partial unique index, so this insert can now be REJECTED where
            # before it silently duplicated. Unhandled that is a 500 for what is
            # squarely the 409 the dedup contract already promises —
            # ``CheckExactDuplicate`` raises exactly that when it sees the row up
            # front. This is the same outcome for the case that gate cannot see:
            # it looked, found nothing, and a concurrent writer won the race.
            #
            # Matched on the index NAME, not on IntegrityError broadly:
            # ``ix_memories_attempt_unique`` can also fire here, and that one
            # means "this attempt id already committed", which is a different
            # answer. Relabelling it as duplicate content would tell the caller
            # the wrong thing about their own retry.
            if _INDEX_MEMORIES_LIVE_CONTENT_HASH not in str(exc.orig):
                raise
            # The try wraps the WHOLE ``async with``, not just the flush, so by
            # the time this runs the failed session has unwound and rolled back.
            # That is required, not tidiness: ``get_session`` holds an explicit
            # ``session.begin()``, so rolling back inside it and then querying
            # raises "Can't operate on closed transaction inside context
            # manager" — which would turn every duplicate insert into the 500
            # this handler exists to prevent. The lookup below therefore opens a
            # fresh session of its own.
            raise await self._describe_content_hash_winner(data) from exc

    async def _describe_content_hash_winner(self, data: dict) -> DuplicateContentHashError:
        """The 409 naming the row that already holds this content.

        Re-SELECTed rather than omitted, and it is the whole reason this raises a
        message instead of a bare flag: ``CheckExactDuplicate``'s 409 says
        ``Duplicate memory exists: <id>``, and an agent that gets a 409 without an
        id cannot find the row it is supposed to use instead. Same
        re-SELECT-the-winner shape as ``entity_add``'s dedup race.

        Opens its OWN session, and takes no session parameter so it cannot be
        handed the failed one: the caller reaches here only after an
        ``IntegrityError`` has unwound ``get_session``'s ``session.begin()``, and
        a query on that session raises ``InvalidRequestError`` rather than
        answering.

        Ordered ``(created_at, id)`` so the id handed back is the same row
        ``memory_find_by_content_hash`` returns — a 409 pointing at a different
        row than the lookup would give is worse than no id at all.
        """
        # ``status`` rides along because the prose form could not carry it, and
        # "you duplicated an archived row" is a different situation from "you
        # duplicated a live one" — see ``common.duplicate_memory``.
        stmt = select(Memory.id, Memory.status).where(
            Memory.tenant_id == data["tenant_id"],
            Memory.content_hash == data.get("content_hash"),
            Memory.agent_id == data["agent_id"],
            Memory.deleted_at.is_(None),
        )
        # Same ``COALESCE`` grouping as the index — see
        # ``_content_hash_fleet_scope``. The previous form branched on falsiness
        # and so could not find a winner stored with ``fleet_id = ''``.
        stmt = stmt.where(_content_hash_fleet_scope(data.get("fleet_id")))
        async with get_session() as session:
            winner = (
                await session.execute(stmt.order_by(Memory.created_at.asc(), Memory.id.asc()).limit(1))
            ).first()
        if winner is None:
            # The winner was soft-deleted between the conflict and this read, so
            # the content is free again. Reported honestly rather than retried
            # here: a retry inside the failed transaction's handler is a loop
            # waiting to happen, and the caller's own retry will now succeed.
            return DuplicateContentHashError(
                duplicate_memory.NOT_LIVE_MESSAGE,
                duplicate_memory.duplicate_fields(reason=duplicate_memory.REASON_RACE_NOT_LIVE),
            )
        return DuplicateContentHashError(
            duplicate_memory.exact_message(winner.id),
            duplicate_memory.duplicate_fields(
                reason=duplicate_memory.REASON_EXACT,
                existing_id=winner.id,
                existing_status=winner.status,
            ),
        )

    async def memory_add_all(self, items: list[dict]) -> list[dict]:
        """Insert with per-attempt idempotency (CAURA-602).

        Every item must carry a non-empty ``client_request_id``. Callers
        on the bulk-write path derive it from the ``X-Bulk-Attempt-Id``
        header and the item's own content hash
        (``f"{attempt_id}:{content_hash[:16]}"`` — positional indices were
        H-08: a retry carrying only the failed items shifted every survivor
        onto another item's key, and this method's ``ON CONFLICT DO NOTHING``
        then answered ``was_inserted=False`` with the FOREIGN row's id);
        server-internal callers (auto-chunk, atomic-facts) generate a
        UUID per item. Partial unique
        ``ix_memories_attempt_unique`` makes a retry of the same logical
        attempt deterministic: rows already committed by a prior call
        are detected via ``ON CONFLICT DO NOTHING`` and returned with
        ``was_inserted=False`` and the canonical row id, instead of
        being silently re-inserted or vanishing because the response
        was lost mid-flight.

        Returns one entry per input item, **in input order**:

            ``{client_request_id, id, was_inserted}``

        ``id`` is ``None`` only in the pathological case where the
        item was neither inserted nor found on a follow-up read — e.g.
        a concurrent soft-delete between INSERT and SELECT, or the
        unresolved row drifted out of scope. The caller surfaces those
        as per-item errors.
        """
        if not items:
            return []

        for d in items:
            if not d.get("client_request_id"):
                # Required at this layer so the partial-unique guarantee
                # holds for every row. Routing the rejection here, rather
                # than at the FastAPI route, also catches in-process
                # callers (auto-chunk via ``sc.create_memories``) that
                # forgot to mint an id.
                raise BulkValidationError("memory_add_all: every item must carry client_request_id")

        # All callers send a single-tenant, single-fleet batch (the
        # bulk endpoint is tenant-and-fleet-scoped on the way in). Pin
        # the post-conflict re-query to BOTH dimensions so an attacker
        # who learned a foreign ``client_request_id`` can't read
        # across tenants OR fleets by sneaking it into an items list,
        # and so the re-query window matches the unique index's scope
        # ``(tenant_id, COALESCE(fleet_id, ''), client_request_id)``
        # exactly. Validating up-front keeps the invariant explicit
        # instead of relying on the upstream schema.
        tenant_id = items[0]["tenant_id"]
        fleet_id = items[0].get("fleet_id")
        if any(d.get("tenant_id") != tenant_id for d in items):
            raise BulkValidationError("memory_add_all: all items must share the same tenant_id")
        if any(d.get("fleet_id") != fleet_id for d in items):
            raise BulkValidationError("memory_add_all: all items must share the same fleet_id")

        # A multi-values INSERT compiles ONE column list for the whole
        # statement, so every row must set the same columns. A batch that
        # disagrees is not a batch with a missing value — it is two different
        # statements, and which one you get depends on row order:
        #
        #   row 0 sets the column, a later row does not -> CompileError at
        #       execute time; the statement never reaches Postgres and the
        #       whole batch fails.
        #   row 0 does not, a later row does -> compiles, and SQLAlchemy drops
        #       the column from the INSERT entirely, with no warning. That
        #       row's value is silently discarded.
        #
        # Checked in two places because the two causes need opposite answers,
        # and telling them apart requires looking at both lists. Guessing is
        # what makes an answer wrong here: a caller told "permanent" about
        # something it could fix will stop trying, and a caller told "retry"
        # about something it cannot fix will never stop.
        #
        # Cause 1 — the ITEMS disagree. Caller-fixable, so it belongs with the
        # tenant_id/fleet_id contract checks above and answers the same 422.
        # Reachable today: the route hands ``request.json()`` straight here, and
        # ``_filter_memory_fields`` passes each item's own subset of valid
        # columns through, so two items differing on any optional column
        # (``title``, ``run_id``, ``source_uri``, ``predicate``…) land here.
        # core-api's own writers build fixed-key dict literals and never do,
        # but they are not the only door.
        #
        # Intersected with ``_MEMORY_VALID_FIELDS`` rather than comparing raw
        # keys, because the mapper drops everything else: two items differing
        # only on an unrecognised key produce identical rows, and rejecting
        # those would be a 422 for a batch that would have written correctly.
        item_keys = [frozenset(d.keys() & _MEMORY_VALID_FIELDS) for d in items]
        if any(ks != item_keys[0] for ks in item_keys[1:]):
            raise BulkValidationError(
                "memory_add_all: all items must set the same fields "
                f"({', '.join(_divergent_keys(item_keys))} differ); a bulk "
                "insert writes one column list for the whole batch"
            )

        rows = [self._filter_memory_fields(d) for d in items]
        # Cause 2 — the items agreed and the MAPPER diverged. Nothing the
        # caller sent explains it and re-sending cannot help, so this is a
        # server fault and answers a permanent 5xx rather than a 422. That is
        # the incident this guard exists for: ``_filter_memory_fields`` used to
        # invent ``embedded_content_hash`` only for rows carrying a vector, and
        # a deferred deployment embeds only ``write_mode="strong"`` items — so
        # any mixed batch diverged here and surfaced three services away as a
        # gateway 504 that named neither the batch nor the column.
        row_keys = [frozenset(r) for r in rows]
        if any(ks != row_keys[0] for ks in row_keys[1:]):
            raise BulkRowShapeError(
                "memory_add_all: mapped rows disagree on which columns they set",
                {"columns": _divergent_keys(row_keys)},
            )
        # One INSERT gives every row the same ``now()``, so ``created_at`` ties
        # and anything ordering by it (contradiction direction above all:
        # ``_pick_older`` then falls back to random UUID order and marks the
        # NEWER fact stale about half the time) sees no order. Stamp each row
        # strictly after the previous one, in batch order, when the caller set
        # no timestamp. Every row gets the column, so the batch's column list
        # stays uniform; a 1000-row batch spans one millisecond.
        #
        # An explicit None for ``created_at`` or ``weight`` means "not given"
        # here too (L-97). The single-row write already treats it so: the ORM
        # leaves a None out of its INSERT and the server default applies. This
        # INSERT rendered it as NULL, which both columns accept, since migration
        # 001 created them nullable (Eldad chose not to tighten them,
        # 2026-10-11). A NULL weight made the row's search score NULL. Each None
        # gets what an absent key gets, in its place, so the list stays uniform:
        # the stamp above, or the column's own ``DEFAULT``.
        for i, mapped in enumerate(rows):
            if mapped.get("created_at") is None:
                mapped["created_at"] = func.now() + timedelta(microseconds=i)
            if "weight" in mapped and mapped["weight"] is None:
                mapped["weight"] = literal_column("DEFAULT")

        async with get_session() as session:
            # Before the INSERT: one foreign or unknown pointer would otherwise
            # abort the whole multi-row statement with an FK violation (a 500),
            # or — for another tenant's id — land a cross-tenant edge.
            await self._assert_pointers_in_tenant(session, tenant_id, items)
            # Before the INSERT too, and in its transaction: see the helper.
            await self._assert_settings_unchanged(session, tenant_id, items)
            # The conflict target must mirror ``ix_memories_attempt_unique``
            # *expression-for-expression* — the planner only treats the
            # ON CONFLICT and the partial-unique index as matched if every
            # element is byte-equivalent, including the ``COALESCE`` over
            # nullable ``fleet_id``. Stripping the COALESCE here would
            # silently fall back to "no inferred constraint" and double-
            # insert on retry for fleetless attempts.
            stmt = (
                pg_insert(Memory)
                .values(rows)
                .on_conflict_do_nothing(
                    # ``text("COALESCE(fleet_id, '')")`` matches migration
                    # 007's CREATE INDEX SQL character-for-character.
                    # ``func.coalesce(Memory.fleet_id, "")`` works today
                    # via Postgres conflict-inference normalisation
                    # (which strips table qualifiers), but pinning the
                    # raw text removes the dependency on that
                    # normalisation behaviour across SQLAlchemy + asyncpg
                    # versions. A future renderer change that emits
                    # ``coalesce(memories.fleet_id, '')`` *would* still
                    # match today, but if the planner ever returns "no
                    # unique constraint matches the ON CONFLICT
                    # specification" the silent-create class re-emerges
                    # as a 500-on-every-retry. The model-level Index in
                    # ``common/models/memory.py`` uses the same text()
                    # form for the same reason.
                    index_elements=[
                        Memory.tenant_id,
                        text("COALESCE(fleet_id, '')"),
                        Memory.client_request_id,
                    ],
                    index_where=text("deleted_at IS NULL AND client_request_id IS NOT NULL"),
                )
                .returning(Memory.id, Memory.client_request_id)
            )
            try:
                result = await session.execute(stmt)
            except IntegrityError as exc:
                # ON CONFLICT arbitrates ONE index, and this statement's is
                # ``ix_memories_attempt_unique``. A violation of migration 040's
                # ``uq_memories_live_content_hash`` therefore is NOT swallowed —
                # it aborts the whole multi-row INSERT, taking the batch's
                # unrelated items with it. Unhandled that is a 500, which is
                # exactly the outcome the single-row path above stopped
                # producing; leaving the bulk path behind would mean the same
                # duplicate answers 409 or 500 depending only on which endpoint
                # the caller used.
                #
                # A second arbiter is not available (a statement names one), and
                # per-row upserts would trade the batch's single roundtrip for N.
                # So the batch fails as a unit and says so — which is honest,
                # because nothing was written.
                #
                # Same index-name match as ``memory_add``: the attempt-idempotency
                # index means "this attempt already committed", a different answer
                # that must keep its own handling.
                if _INDEX_MEMORIES_LIVE_CONTENT_HASH not in str(exc.orig):
                    raise
                # Raw driver text to the log, never to the caller — it carries
                # the constraint name and the offending values.
                logger.info(
                    "Bulk insert rejected by the live content_hash constraint: %s",
                    exc.orig,
                )
                raise DuplicateContentHashError(
                    "bulk insert rejected: an item's content already exists for "
                    "this agent; nothing in this batch was written",
                    # No id: the constraint aborts the batch without telling us
                    # WHICH item lost, and re-deriving it would mean re-running
                    # the whole batch's hashes against the table. The reason is
                    # still worth sending — it is the difference between "retry
                    # this batch" and "your payload was malformed".
                    duplicate_memory.duplicate_fields(reason=duplicate_memory.REASON_EXACT),
                ) from exc
            inserted: dict[str, UUID] = {row.client_request_id: row.id for row in result.all()}

            # Items the conflict swallowed already exist — committed by a
            # prior attempt with the same ``X-Bulk-Attempt-Id``. Re-read
            # their canonical ids in the same session so the caller can
            # surface ``duplicate_attempt`` instead of dropping them.
            unresolved = [d["client_request_id"] for d in items if d["client_request_id"] not in inserted]
            existing: dict[str, UUID] = {}
            if unresolved:
                # Chunk the IN-list to keep the parameter count well below
                # asyncpg's 32k bind-arg ceiling. 500 mirrors the bulk
                # batch ceiling so a single-batch retry is one query;
                # larger calls (auto-chunk) split cleanly.
                # Must group ``fleet_id`` the way the ARBITER does — this
                # lookup exists to find the rows that index swallowed, so a
                # different grouping asks a different question. It branched on
                # NULL-ness while the ON CONFLICT above groups on
                # ``COALESCE(fleet_id, '')``, and the two disagree exactly where
                # the index says "duplicate": a caller passing ``""`` against a
                # row stored NULL (or the reverse) conflicts in the index and
                # then misses here, so the item fell through to the ``id: None``
                # branch below and was reported as a per-item error for a write
                # that had in fact already committed.
                fleet_predicate = _fleet_scope(Memory.fleet_id, fleet_id)
                for chunk_start in range(0, len(unresolved), 500):
                    chunk = unresolved[chunk_start : chunk_start + 500]
                    result = await session.execute(
                        select(Memory.id, Memory.client_request_id).where(
                            Memory.tenant_id == tenant_id,
                            fleet_predicate,
                            Memory.client_request_id.in_(chunk),
                            Memory.deleted_at.is_(None),
                        )
                    )
                    for row in result.all():
                        existing[row.client_request_id] = row.id

        out: list[dict] = []
        for d in items:
            crid = d["client_request_id"]
            if crid in inserted:
                out.append({"client_request_id": crid, "id": str(inserted[crid]), "was_inserted": True})
            elif crid in existing:
                out.append({"client_request_id": crid, "id": str(existing[crid]), "was_inserted": False})
            else:
                # Soft-delete or schema-skew edge case: the row was neither
                # newly inserted nor visible on the follow-up read. ``id``
                # is None so the core-api layer surfaces this as a
                # per-item error rather than fabricating an id.
                out.append({"client_request_id": crid, "id": None, "was_inserted": False})
        return out

    async def memory_update(
        self,
        memory_id: UUID,
        tenant_id: str,
        patch: dict,
        *,
        derived_deleted: list[dict] | None = None,
        expected_content: str | None = None,
    ) -> bool:
        """Apply arbitrary field updates to a memory.

        Two patch shapes are supported in the same request:

        * Plain ORM column keys (``memory_type``, ``weight``, ``status``,
          ``ts_valid_*``, …) — applied as a single ``UPDATE ... SET``.
        * The synthetic key ``metadata_patch`` — a dict that is merged
          into the existing ``metadata`` JSONB column atomically with
          ``COALESCE(metadata, '{}'::jsonb) || :patch``. Used by the
          async-enrich worker (CAURA-595) to add ``summary`` / ``tags`` /
          ``contains_pii`` / ``pii_types`` / ``retrieval_hint`` /
          ``llm_ms`` without clobbering keys an earlier write set.

        * The synthetic key ``derived`` — the same PATCH carried to the
          rows derived from this one (B25, M-53; see
          ``_change_derived_rows``). It runs under this row's lock, in this
          transaction, so the parent and its children change together or not
          at all. The children it deletes are appended to ``derived_deleted``
          when the caller passes a list.

        ``expected_content``, when given, is the text the patch was computed
        from, and the row must still hold it (O16, O19): the worker's
        enrichment, which an edit may have overtaken. Checked under the row's
        lock, so that edit cannot land between the check and the write, and
        answered with ``MemoryContentChangedError`` (409) when it fails.

        Other top-level keys whose names don't match a ``Memory`` column
        are silently dropped — callers validate upstream.

        Every statement is scoped to ``tenant_id`` (the row's home
        tenant): a ``memory_id`` owned by a different tenant matches no
        row, so the existence check returns ``False`` (→ 404) and neither
        UPDATE can touch a foreign tenant's row.

        Returns ``True`` when the row exists and is live (the patch was
        applied or was a no-op due to all-unknown keys); ``False`` when
        the row is absent or soft-deleted, which the route turns into
        404. Both UPDATE branches run inside a single
        ``SELECT ... FOR UPDATE`` snapshot so a concurrent
        ``memory_soft_delete_by_ids`` can't commit between them and leave
        the row in a torn state (status updated, metadata not, or vice
        versa) — the bare per-statement ``deleted_at IS NULL`` guard
        wasn't enough on its own under READ COMMITTED.
        """
        metadata_patch = patch.get("metadata_patch") if isinstance(patch, dict) else None
        derived = patch.get("derived") if isinstance(patch, dict) else None
        if not isinstance(derived, dict):
            derived = None
        # Map JSON keys to model columns. ``_MEMORY_UPDATABLE_FIELDS`` rather
        # than ``hasattr(Memory, key)``, which was true of ``id`` — see the
        # constant. The synthetic ``metadata_patch`` key needs no explicit
        # exclusion here: it is not a column, so the set already drops it, and
        # the JSONB-merge statement below is what consumes it.
        values: dict = {key: val for key, val in patch.items() if key in _MEMORY_UPDATABLE_FIELDS}
        # Embedding provenance, derived here rather than at every call site.
        # A patch that rewrites ``content`` carries the new ``content_hash``
        # and the re-embedded vector together (see ``update_memory``), so the
        # hash in THIS patch is by construction the text the vector was
        # computed from. Stamping it keeps the row self-describing.
        #
        # Both keys must be present. Embedding without content_hash cannot be
        # attributed, and content_hash without embedding means the text moved
        # while the vector did not — precisely the stale state, which must
        # keep its OLD provenance so the mismatch stays visible. Overwriting
        # it there would forge freshness.
        #
        # ``embedding = None`` (a failed re-embed, per caura#775) clears
        # provenance too: the row is genuinely unembedded, and leaving a hash
        # behind would describe a vector that no longer exists.
        # An explicit ``embedded_content_hash`` in the same patch WINS over this
        # derivation, matching ``_filter_memory_fields`` on the insert path. A
        # caller that names the hash knows which text it encoded; this branch is
        # only an inference from "content and embedding moved together".
        #
        # Latent today — core-worker's PATCH sends ``embedded_content_hash``
        # without ``content_hash``, so no caller currently hits all three — but
        # the failure it prevents is the bad direction: overriding a caller's
        # hash with the row's new one would stamp a genuinely stale write as
        # freshly embedded, which is precisely what this column exists to catch.
        if "embedding" in values and "content_hash" in values and "embedded_content_hash" not in values:
            values["embedded_content_hash"] = (
                values["content_hash"] if values["embedding"] is not None else None
            )
        # 09/02 M-55: this generic patch path also accepts ``status`` (the
        # docstring lists it), so it is the SECOND way a status can change and
        # has to stamp the transition time too — otherwise a contradiction
        # applied through here would still be invisible to the outcome window.
        # An explicit ``status_changed_at`` in the patch wins, so a caller
        # replaying a known transition can supply the real time.
        if "status" in values and "status_changed_at" not in values:
            values["status_changed_at"] = datetime.now(UTC)
        # EC-13: a status, content or source change moves the verification state.
        values.update(_verification_writes(values))
        async with get_session() as session:
            # Existence check FIRST — runs even on empty / all-unknown-
            # keys patches so a PATCH on an absent or soft-deleted row
            # consistently returns 404 regardless of body shape. Pre-
            # this-change the no-op paths (empty body, all-unknown
            # keys) short-circuited with ``return True`` and the route
            # answered 200, so a deleted row could absorb a "successful"
            # no-op PATCH that depended only on whether the body
            # carried recognised columns.
            #
            # ``SELECT ... FOR UPDATE`` locks the row so the two UPDATE
            # branches below run inside one snapshot: a concurrent soft
            # DELETE blocks until this transaction commits or rolls
            # back, eliminating the column-set-but-not-metadata torn
            # state under READ COMMITTED.
            #
            # ``id, deleted_at`` come back as a tuple so "row absent"
            # (None tuple) and "row exists, deleted_at IS NULL" (live)
            # are distinguishable — ``scalar_one_or_none`` on
            # ``deleted_at`` alone would collapse both into None.
            #
            # ``metadata_`` joins the projection for oss-0814-l-08 (see
            # ``_withhold_caller_owned_keys``). Free: the row is being read and
            # locked either way, and doing it HERE rather than in a second
            # statement is what makes the read-then-merge atomic — the decision
            # about which keys a platform patch may mirror is taken under the
            # same ``FOR UPDATE`` that the merge itself runs beneath.
            #
            # ``holds_content`` is compared in SQL, so the row's text is not
            # shipped back on every PATCH to answer a question only the
            # worker's enrichment asks.
            holds_content = true() if expected_content is None else Memory.content == expected_content
            row = (
                await session.execute(
                    select(
                        Memory.id, Memory.deleted_at, Memory.metadata_, holds_content.label("holds_content")
                    )
                    .where(Memory.id == memory_id, Memory.tenant_id == tenant_id)
                    .with_for_update()
                )
            ).first()
            if row is None:
                return False  # row truly absent — caller → 404
            if row.deleted_at is not None:
                return False  # soft-deleted — caller → 404, no UPDATE runs
            if not row.holds_content:
                raise MemoryContentChangedError(
                    f"memory {memory_id} no longer holds the text this patch was computed from"
                )
            # After the existence check, so a patch on an absent row stays a 404
            # rather than being judged on its pointers.
            await self._assert_pointers_in_tenant(session, tenant_id, [values])
            if derived:
                deleted = await _change_derived_rows(session, tenant_id, str(memory_id), derived)
                if derived_deleted is not None:
                    derived_deleted.extend(deleted)

            metadata_patch = _withhold_caller_owned_keys(metadata_patch, row.metadata_)
            if metadata_patch:
                # The row lock makes the resulting size check atomic with the merge.
                bound_metadata_merge(values.get("metadata_", row.metadata_), metadata_patch)

            # No-op patches on a live row are valid: existence check
            # already passed, so report success without burning UPDATEs.
            # Worth the SELECT roundtrip cost (rate-limited PATCH route
            # bounds it) for the consistent 404-on-absent contract.
            if not patch or (not values and not metadata_patch):
                return True

            # ``deleted_at IS NULL`` predicate stays on each UPDATE
            # even though the FOR UPDATE lock above already gates this
            # path; it's belt-and-suspenders against a future change
            # that splits the lock and the UPDATEs into separate
            # sessions.
            if values:
                await session.execute(
                    sql_update(Memory)
                    .where(
                        Memory.id == memory_id,
                        Memory.tenant_id == tenant_id,
                        Memory.deleted_at.is_(None),
                    )
                    .values(**values)
                )
                if "embedding" in values:
                    await self._drop_projections(session, tenant_id=tenant_id, memory_id=memory_id)
            if metadata_patch:
                # Single-statement JSONB merge — concurrent merges are
                # last-writer-wins per key but never corrupt the doc.
                # ``::jsonb`` cast on the bind keeps the parameter typed
                # so empty dicts merge cleanly instead of failing the
                # ``||`` operator.
                #
                # ``metadata::jsonb`` cast on the column handles the
                # CAURA-595 drift: migration 001 creates the column as
                # ``json`` (lowercase), and a database ``create_all``
                # built from the old JSONB model may still hold
                # ``jsonb``. Without the explicit cast,
                # ``COALESCE(metadata, '{}'::jsonb)`` raises
                # ``CannotCoerceError: COALESCE could not convert type
                # jsonb to json`` on every migrated installation.
                # The cast is a no-op when the column is already
                # ``jsonb`` and a one-time conversion when it isn't —
                # cheap either way relative to the network round-trip.
                #
                # ``deleted_at IS NULL`` guard mirrors the column-set
                # branch above so a PATCH never resurrects a deleted
                # row via the metadata-merge path either.
                if "_system" in metadata_patch:
                    # B7 x C25 — ``||`` is a SHALLOW merge: a patch carrying the
                    # ``_system`` namespace would REPLACE the stored sub-object,
                    # clobbering sibling platform keys (write_latency_ms,
                    # write_mode, …) whenever the worker clears a *_pending
                    # flag. Deep-merge that one level: top-level keys merge as
                    # before, then ``_system`` is re-set to old||new.
                    await session.execute(
                        text(
                            "UPDATE memories "
                            "SET metadata = jsonb_set("
                            "  COALESCE(metadata::jsonb, '{}'::jsonb) || (:patch)::jsonb, "
                            "  '{_system}', "
                            "  COALESCE(metadata::jsonb -> '_system', '{}'::jsonb) "
                            "    || COALESCE((:patch)::jsonb -> '_system', '{}'::jsonb)"
                            ") "
                            "WHERE id = :id AND tenant_id = :tenant_id AND deleted_at IS NULL"
                        ).bindparams(patch=json.dumps(metadata_patch), id=memory_id, tenant_id=tenant_id),
                    )
                else:
                    await session.execute(
                        text(
                            "UPDATE memories "
                            "SET metadata = COALESCE(metadata::jsonb, '{}'::jsonb) || (:patch)::jsonb "
                            "WHERE id = :id AND tenant_id = :tenant_id AND deleted_at IS NULL"
                        ).bindparams(patch=json.dumps(metadata_patch), id=memory_id, tenant_id=tenant_id),
                    )
        return True

    async def memory_set_subject_entity_if_null(
        self, memory_id: UUID, tenant_id: str, subject_entity_id: UUID, content: str | None = None
    ) -> bool:
        """A63 — write-back of the extraction-derived subject entity.

        One conditional UPDATE, guarded by ``subject_entity_id IS NULL``:
        the write-time triple path (``EmitMemoryTriple``, CAURA-123) is
        the higher-fidelity source when it fired — its value came from a
        deterministic predicate match on the original text — so this
        async write-back must never clobber it. The guard also makes
        concurrent deliveries race-safe without a read-modify-write.

        ``content``, when given, is the text the subject was extracted from,
        and the row must still hold it (M-39). A content edit clears the
        subject, and an extraction of the old text that finishes after the edit
        must not put it back. A check before this call cannot close that
        window, so the condition is part of the UPDATE.

        Returns ``True`` when the row was updated; ``False`` when the row
        is absent, soft-deleted, belongs to another tenant, already
        carries a subject, or no longer holds ``content`` — callers log the
        distinction but treat all ``False`` cases as a benign skip.
        """
        # The entity must be one of ``tenant_id``'s — a condition of the UPDATE,
        # not a refusal: an unknown id used to be an FK violation (500) and
        # another tenant's id was written, and "not written" is already this
        # method's answer for everything else that should not happen.
        stmt = (
            sql_update(Memory)
            .where(
                Memory.id == memory_id,
                Memory.tenant_id == tenant_id,
                Memory.deleted_at.is_(None),
                Memory.subject_entity_id.is_(None),
                select(Entity.id)
                .where(Entity.id == subject_entity_id, Entity.tenant_id == tenant_id)
                .exists(),
            )
            .values(subject_entity_id=subject_entity_id)
        )
        if content is not None:
            stmt = stmt.where(Memory.content == content)
        async with get_session() as session:
            result = await session.execute(stmt)
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def memory_set_predicate_if_null(
        self,
        memory_id: UUID,
        tenant_id: str,
        predicate: str,
        object_value: str,
        content: str | None = None,
    ) -> bool:
        """A65 — write-back of the extraction-derived predicate and object.

        The sibling of ``memory_set_subject_entity_if_null`` (A63), and it
        exists for the reason that one's docstring already names: the
        write-time triple path (``EmitMemoryTriple``, CAURA-123) only fires on
        narrow phrase regexes, so ``predicate`` and ``object_value`` are NULL on
        nearly every row. A63 filled in the subject and left those two behind —
        which means the deterministic RDF contradiction path still cannot fire,
        because it keys on (subject, predicate) and only one of the three
        columns was ever populated.

        Guarded by ``predicate IS NULL``, same as A63's guard and for the same
        reason: when the regex path DID fire, its value came from a
        deterministic match on the original text and is the higher-fidelity
        source, so this async write-back must never clobber it. The guard also
        makes concurrent deliveries race-safe without a read-modify-write.

        Both columns are set together. A predicate without an object names an
        attribute with no value, which the RDF comparison reads as a claim that
        nothing can conflict with — worse than leaving the row untouched.

        ``content`` is the subject write-back's condition, for the same reason
        (M-39): when given, the row must still hold the text the predicate was
        extracted from.

        Returns ``True`` when the row was updated; ``False`` when it is absent,
        soft-deleted, foreign-tenant, already carries a predicate, or no longer
        holds ``content`` — all of which callers treat as a benign skip.
        """
        stmt = (
            sql_update(Memory)
            .where(
                Memory.id == memory_id,
                Memory.tenant_id == tenant_id,
                Memory.deleted_at.is_(None),
                Memory.predicate.is_(None),
            )
            .values(predicate=predicate, object_value=object_value)
        )
        if content is not None:
            stmt = stmt.where(Memory.content == content)
        async with get_session() as session:
            result = await session.execute(stmt)
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def memory_update_status(
        self,
        memory_id: UUID,
        status: str,
        *,
        tenant_id: str,
        supersedes_id: UUID | None = None,
        unset_supersedes: bool = False,
        expected_supersedes_id: UUID | None = None,
        release_hold: bool = False,
    ) -> bool:
        """Update a memory's ``status`` and optionally (re)set ``supersedes_id``.

        Args:
            memory_id: Target row.
            status: New status value.
            tenant_id: Home tenant of the target memory. REQUIRED — the WHERE
                clause is scoped to ``Memory.tenant_id == tenant_id`` so a
                caller in tenant B can never flip the status of tenant A's
                memory by id (cross-tenant write guard).
            supersedes_id: If provided, set ``supersedes_id`` to this UUID.
                Ignored when ``unset_supersedes`` is True. UNCONDITIONAL:
                this overwrites a pointer the row already carries, orphaning
                whatever it used to reference. There is no implicit
                ``WHERE supersedes_id IS NULL`` here — for "first writer owns
                the chain" semantics call ``memory_set_supersedes_if_null``.
            unset_supersedes: If True, clear ``supersedes_id`` to NULL.
                Takes precedence over ``supersedes_id``.
            expected_supersedes_id: Optional CAS gate — only update if the
                row's current ``supersedes_id`` matches this value. Used by
                the contradiction-retraction path so a concurrent writer
                that already cleared / changed the pointer doesn't get
                clobbered. It cannot express "expect NULL": ``None`` means
                "no gate", so a caller whose precondition is an empty
                pointer needs ``memory_set_supersedes_if_null`` instead.
            release_hold: Move a held memory out of quarantine. The row must
                be ``QUARANTINED_MEMORY_STATUS`` and ``status`` one of
                ``QUARANTINE_EXITS``. Without it a held row never matches, so no
                other writer (contradiction detection, the near-duplicate
                merge, the crystallizer, a caller's transition) can move one.
                Its held auto-chunks move with it. A reject
                (``QUARANTINE_REJECTED``) also soft-deletes them, so the write
                a person turned down is out of every read, search and recall
                included.

        Returns:
            True if the row was updated, False if the ``expected_supersedes_id``
            CAS check failed, the tenant didn't match, the row id doesn't
            exist, or the row is held and ``release_hold`` wasn't given (or
            isn't held and it was). Existing callers ignore the return value —
            adding it is backward-compatible.

        Raises:
            ValueError: ``status`` is the held status (a memory is held when
                it is written, never by an update), or ``release_hold`` names a
                status a held memory can't become.
        """
        if status == QUARANTINED_MEMORY_STATUS:
            raise ValueError("a memory is held when it is written, never by a status update")
        if release_hold and status not in QUARANTINE_EXITS:
            raise ValueError(f"a held memory becomes one of {', '.join(QUARANTINE_EXITS)}, not {status}")
        # 09/02 M-55: stamp WHEN the status changed. A contradiction is a flip
        # on an existing row, and that event previously had no timestamp — so
        # the outcome-inference window had to use ``created_at`` and dropped
        # evidence for any memory older than the scan window.
        values: dict[str, Any] = {
            "status": status,
            "status_changed_at": datetime.now(UTC),
        }
        # EC-13: ``conflicted`` disputes the row; a live status undoes that.
        if (verification := verification_on_status_change(status)) is not None:
            values["verification_status"] = verification
        rejected = release_hold and status == QUARANTINE_REJECTED
        if rejected:
            values["deleted_at"] = values["status_changed_at"]
        if unset_supersedes:
            values["supersedes_id"] = None
        elif supersedes_id is not None:
            values["supersedes_id"] = supersedes_id

        async with get_session() as session:
            await self._assert_pointers_in_tenant(
                session, tenant_id, [{"supersedes_id": values.get("supersedes_id")}]
            )
            stmt = sql_update(Memory).where(
                Memory.id == memory_id,
                Memory.tenant_id == tenant_id,
                # A soft-deleted row is gone as far as every read path is
                # concerned, and its sibling ``memory_update`` has always said
                # so. Without this, a delete racing a supersession flip let the
                # flip land on the deleted row — rewriting ``status`` and
                # ``supersedes_id``, and so the lineage, of a memory nothing
                # can read back.
                #
                # It also makes the caller's contract true rather than
                # aspirational: ``routers/memories.py`` states that this
                # "returns False when the target row doesn't exist (or was
                # already deleted); surface as 404". It did not — a deleted row
                # matched, updated, and returned True, so the route answered
                # 200 for a write the caller is told is impossible.
                Memory.deleted_at.is_(None),
                # A held row moves only by release or reject, and only a held
                # row moves that way.
                (Memory.status == QUARANTINED_MEMORY_STATUS)
                if release_hold
                else (Memory.status != QUARANTINED_MEMORY_STATUS),
            )
            if expected_supersedes_id is not None:
                stmt = stmt.where(Memory.supersedes_id == expected_supersedes_id)
            stmt = stmt.values(**values)
            result = await session.execute(stmt)
            moved = (result.rowcount or 0) > 0  # type: ignore[attr-defined]
            if moved and release_hold:
                # g2.8 — a held write's auto-chunks are held with it, cut from
                # its content, so they leave quarantine with it, the same way
                # and in the same transaction.
                chunks = (
                    sql_update(Memory)
                    .where(
                        *derived_rows_where(tenant_id, [str(memory_id)]),
                        Memory.status == QUARANTINED_MEMORY_STATUS,
                    )
                    .values(status=status, status_changed_at=values["status_changed_at"])
                )
                if rejected:
                    chunks = chunks.values(deleted_at=values["status_changed_at"])
                await session.execute(chunks)
            return moved

    async def memory_list_held(
        self,
        tenant_id: str,
        *,
        session_id: str | None = None,
        limit: int = 50,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> tuple[list[Memory], int]:
        """The held memories of ``tenant_id``, newest first, and how many (g2.9).

        The review queue, and the one read that returns held rows in bulk: every
        other read leaves them out, so only a person reviewing them sees them.
        ``session_id`` narrows both to what one broker session had held. Returns
        up to ``limit`` rows (the caller widens it by one to find the next page)
        after the ``(created_at, id)`` cursor; the count ignores the cursor.
        Read-only (reader replica).
        """
        where = held_rows_where(tenant_id)
        if session_id is not None:
            where.append(Memory.metadata_["session_id"].astext == session_id)
        page = select(Memory).where(*where)
        if cursor_ts is not None and cursor_id is not None:
            page = page.where(tuple_(Memory.created_at, Memory.id) < tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]
        page = page.order_by(Memory.created_at.desc(), Memory.id.desc()).limit(limit)
        async with get_read_session() as session:
            rows = list((await session.execute(page)).scalars().all())
            total = (
                await session.execute(select(func.count()).select_from(Memory).where(*where))
            ).scalar_one()
        return rows, total

    async def memory_hold_counts(self, tenant_id: str, *, since: datetime, until: datetime) -> dict[str, Any]:
        """What was held in ``[since, until)``, and what people decided in it (g4.3).

        - ``held``: the memories written in the window that were held, by the
          hold's ``reason`` (``below_trust``, ``write_gate``), whatever became of
          them: a release or reject leaves the hold in ``_system``, and a reject
          only soft-deletes. A held write's auto-chunks are left out, as the
          review queue leaves them out (``held_rows_where``).
        - ``released`` and ``rejected``: the ``quarantine.release`` and
          ``quarantine.reject`` audit rows in the window, and ``rolled_back``
          the held memories a ``session.rollback`` rejected in it. A decision
          can be on a memory held before the window. A rollback also audits
          each auto-chunk it rejects with its write; those rows are left out by
          looking up their memory, which the rollback soft-deleted, not removed.

        The numbers a tenant's weekly pilot report takes from here. Read-only
        (reader replica).
        """
        reason = Memory.metadata_[(_SYSTEM_NAMESPACE, HOLD_KEY, "reason")].astext
        held = (
            select(reason, func.count())
            .where(
                Memory.tenant_id == tenant_id,
                Memory.created_at >= since,
                Memory.created_at < until,
                reason.is_not(None),
                Memory.metadata_["parent_memory_id"].astext.is_(None),
            )
            .group_by(reason)
        )
        decided = (
            select(AuditLog.action, func.count())
            .where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.created_at >= since,
                AuditLog.created_at < until,
                or_(
                    AuditLog.action.in_((QUARANTINE_RELEASE_ACTION, QUARANTINE_REJECT_ACTION)),
                    and_(
                        AuditLog.action == SESSION_ROLLBACK_ACTION,
                        AuditLog.detail["new_status"].astext == QUARANTINE_REJECTED,
                        ~select(Memory.id)
                        .where(
                            Memory.id == AuditLog.resource_id,
                            Memory.tenant_id == AuditLog.tenant_id,
                            Memory.metadata_["parent_memory_id"].astext.is_not(None),
                        )
                        .exists(),
                    ),
                ),
            )
            .group_by(AuditLog.action)
        )
        async with get_read_session() as session:
            by_reason: dict[str, int] = dict((await session.execute(held)).tuples().all())
            by_action: dict[str, int] = dict((await session.execute(decided)).tuples().all())
        return {
            "held": by_reason,
            "released": by_action.get(QUARANTINE_RELEASE_ACTION, 0),
            "rejected": by_action.get(QUARANTINE_REJECT_ACTION, 0),
            "rolled_back": by_action.get(SESSION_ROLLBACK_ACTION, 0),
        }

    async def memory_rollback_session(self, tenant_id: str, session_id: str) -> dict[str, list[str]]:
        """Undo what the broker wrote in one session (g2.9). Returns the ids changed.

        - Its live memories become ``outdated``, and so do the live rows derived
          from them (atomic facts, auto-chunks, and theirs), which carry no
          session id of their own.
        - What those had superseded or contradicted becomes ``active`` again
          (``restored``). A near-duplicate merge or a contradiction verdict
          outdated it for the session's write, so undoing the write alone would
          leave neither version live. As when an edit or a contradiction
          retracts a supersession, only from a status a supersession sets
          (``CONTRADICTED_STATUSES``), and never a deleted row, one the session
          wrote, or one a live row still supersedes or contradicts. The
          rolled-back row keeps its ``supersedes_id``, and its conflict records
          stay, as the record of what it replaced.
        - Its held memories are rejected: ``cancelled`` and soft-deleted, as
          a person's reject leaves them (``QUARANTINE_REJECTED``), since a
          rolled-back session's write is not released.
        - What it wrote that is already out of play (outdated, cancelled,
          archived, deleted) stays as it is, so a second rollback changes
          nothing.

        One transaction: a rollback lands whole or not at all.
        """
        now = datetime.now(UTC)
        live = Memory.status.in_(LIVE_MEMORY_STATUSES)
        async with get_session() as session:

            async def move(
                where: list[ColumnElement[bool]], status: str, *, delete: bool = False
            ) -> list[str]:
                update = sql_update(Memory).where(*where).values(status=status, status_changed_at=now)
                if delete:
                    update = update.values(deleted_at=now)
                result = await session.execute(update.returning(Memory.id))
                return [str(memory_id) for memory_id in result.scalars().all()]

            outdated = await move([*session_rows_where(tenant_id, session_id), live], "outdated")
            parents = outdated
            # Each pass takes the live rows derived from the last, and a row
            # changes once, so this ends at the deepest generation.
            while parents:
                parents = await move([*derived_rows_where(tenant_id, parents), live], "outdated")
                outdated.extend(parents)
            restored: list[str] = []
            if outdated:
                rolled_back = [UUID(memory_id) for memory_id in outdated]
                successor, standing, winner = aliased(Memory), aliased(Memory), aliased(Memory)
                # After the pass above, so a rolled-back row no longer stands.
                restored = await move(
                    [
                        Memory.tenant_id == tenant_id,
                        Memory.deleted_at.is_(None),
                        Memory.status.in_(CONTRADICTED_STATUSES),
                        # What a rolled-back row held down: the row its
                        # ``supersedes_id`` names, and a contradiction's further
                        # losers, which no edge names (M-34), only their
                        # ``memory_conflicts`` record, written whatever the flag.
                        or_(
                            Memory.id.in_(
                                select(successor.supersedes_id).where(
                                    successor.tenant_id == tenant_id, successor.id.in_(rolled_back)
                                )
                            ),
                            Memory.id.in_(
                                select(MemoryConflict.old_memory_id).where(
                                    MemoryConflict.tenant_id == tenant_id,
                                    MemoryConflict.new_memory_id.in_(rolled_back),
                                )
                            ),
                        ),
                        # The session's own rows, rolled back now or before.
                        Memory.id.notin_(rolled_back),
                        Memory.metadata_["session_id"].astext.is_distinct_from(session_id),
                        # Not while a live memory still supersedes it, or still
                        # contradicts it without an edge.
                        ~select(standing.id)
                        .where(
                            standing.tenant_id == tenant_id,
                            standing.supersedes_id == Memory.id,
                            standing.deleted_at.is_(None),
                            standing.status.in_(LIVE_MEMORY_STATUSES),
                        )
                        .exists(),
                        ~select(MemoryConflict.id)
                        .join(winner, winner.id == MemoryConflict.new_memory_id)
                        .where(
                            MemoryConflict.tenant_id == tenant_id,
                            MemoryConflict.old_memory_id == Memory.id,
                            winner.deleted_at.is_(None),
                            winner.status.in_(LIVE_MEMORY_STATUSES),
                        )
                        .exists(),
                    ],
                    "active",
                )
            cancelled = await move(
                [*session_rows_where(tenant_id, session_id), Memory.status == QUARANTINED_MEMORY_STATUS],
                QUARANTINE_REJECTED,
                delete=True,
            )
            # And the auto-chunks held with them (g2.8), which carry no session
            # id of their own. One pass: a held row has no other derived rows,
            # since nothing fans out of it until it is released.
            if cancelled:
                cancelled += await move(
                    [*derived_rows_where(tenant_id, cancelled), Memory.status == QUARANTINED_MEMORY_STATUS],
                    QUARANTINE_REJECTED,
                    delete=True,
                )
        return {"outdated": outdated, "restored": restored, "cancelled": cancelled}

    async def memory_set_supersedes_if_null(
        self,
        memory_id: UUID,
        supersedes_id: UUID,
        *,
        tenant_id: str,
    ) -> bool:
        """Set ``supersedes_id`` only if the row does not already carry one.

        The "first detection to land owns the chain" compare-and-set. It is a
        NAMED method rather than a clause inlined at each call site because it
        previously existed only inline in ``PATCH /memories/{id}/status``,
        while ``POST /memories/batch-update-status`` — the route the
        contradiction detector actually uses — set the pointer
        unconditionally through ``memory_update_status``. Six comments in
        ``core_api.services.contradiction_detector`` cited a storage CAS
        ``WHERE supersedes_id IS NULL`` as the backstop for guards they
        therefore omitted; on the batch path that backstop was not there
        (09/22 M-01). One method both routes call is what keeps the two from
        drifting apart again.

        Distinct from ``memory_update_status``'s ``expected_supersedes_id``
        gate, which cannot express this: ``None`` there means "no gate at
        all", not "expect NULL".

        The pointer is written on its own so a losing CAS costs only the
        chain edge, never the status flip the same caller asked for — the
        semantics ``PATCH /memories/{id}/status`` has always had.

        Returns True when the pointer was written; False when the row is
        absent, soft-deleted, held, foreign-tenant, or already points somewhere.
        A False is not an error: it means another writer got there first and
        owns the edge, which is exactly what the CAS is for.
        """
        # The target must be a memory of ``tenant_id`` — a condition of the
        # UPDATE, as in ``memory_set_subject_entity_if_null``, so a foreign or
        # unknown id is one more "not written". (The status routes refuse such
        # a pointer with a 422 before reaching here.)
        target = aliased(Memory)
        async with get_session() as session:
            result = await session.execute(
                sql_update(Memory)
                .where(
                    Memory.id == memory_id,
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    # A held row moves only by a person's release, which then
                    # replays the link (L-19: the merge's own route reaches
                    # here without the status write that used to refuse one).
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                    Memory.supersedes_id.is_(None),
                    select(target.id)
                    .where(target.id == supersedes_id, target.tenant_id == tenant_id)
                    .exists(),
                )
                .values(supersedes_id=supersedes_id)
            )
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def memory_update_embedding(
        self,
        memory_id: UUID,
        tenant_id: str,
        embedding: list[float],
        embedded_content_hash: str | None = None,
    ) -> bool:
        # ``tenant_id`` scopes the write to the row's home tenant: a
        # memory_id from another tenant matches no row, so a stale or
        # spoofed worker payload can never overwrite a foreign embedding.
        # Returns whether a row matched so the route can surface a 404 on
        # a no-op (mirrors memory_update / memory_update_status) instead of
        # a silent 200 that lets callers over-count successful writes.
        #
        # ``deleted_at IS NULL`` as on those two (L-42): a re-embed that reads
        # the content, embeds it, and writes back can lose a race with a
        # delete, and the vector must not land on the tombstone while the
        # caller counts a success.
        #
        # ``embedded_content_hash`` is the hash of the text the CALLER
        # embedded, and is deliberately a parameter rather than being read
        # off the row here. Copying the row's current ``content_hash`` would
        # be wrong in exactly the case this column exists to catch: the
        # worker fetches content, embeds it, then writes back, and a content
        # PATCH landing inside that window means the row it writes has moved
        # on. Reading the hash at write time would stamp the NEW hash onto a
        # vector computed from the OLD text — recording the row as freshly
        # embedded at the precise moment it became stale.
        #
        # Left NULL when the caller does not supply it: unknown provenance is
        # honest, a wrong hash is not.
        async with get_session() as session:
            values: dict = {"embedding": embedding}
            if embedded_content_hash is not None:
                values["embedded_content_hash"] = embedded_content_hash
            result = await session.execute(
                sql_update(Memory)
                .where(Memory.id == memory_id, Memory.tenant_id == tenant_id, Memory.deleted_at.is_(None))
                .values(**values)
            )
            updated = (result.rowcount or 0) > 0  # type: ignore[attr-defined]
            if updated:
                await self._drop_projections(session, tenant_id=tenant_id, memory_id=memory_id)
            return updated

    @staticmethod
    async def _drop_projections(session: AsyncSession, *, tenant_id: str, memory_id: UUID) -> None:
        """Forget a memory's saved field positions, in the caller's transaction.

        A position was computed from the vector the memory had then; once the
        vector changes, the field must place it again rather than show it where
        its old embedding put it.
        """
        await session.execute(
            delete(MemoryProjection).where(
                MemoryProjection.tenant_id == tenant_id, MemoryProjection.memory_id == memory_id
            )
        )

    # ------------------------------------------------------------------
    # B) Content hash / dedup
    # ------------------------------------------------------------------

    @staticmethod
    def _warn_duplicate_content_hash(
        *,
        tenant_id: str,
        fleet_id: str | None,
        agent_id: str | None,
        content_hash: str,
        kept_id: UUID,
        path: str,
        excluded_self: bool = False,
    ) -> None:
        """Report live rows that violate the uniqueness the schema never enforced.

        H-04: shared by both dedup gates deliberately. They hit the same anomaly,
        and a warning emitted from only one of them would undercount the duplicate
        population — which is the number the partial unique index decision rests
        on. One call site for the message also means the two cannot drift.
        """
        logger.warning(
            "duplicate live rows share a content_hash — dedup returns the oldest",
            extra={
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "content_hash": content_hash[:12],
                "kept_memory_id": str(kept_id),
                # Which gate saw it, so the two are separable in a log query.
                "dedup_path": path,
                # True → the count excludes the row being updated, so the real
                # group is one larger than what this gate could see.
                "excluded_self": excluded_self,
            },
        )

    async def memory_find_by_content_hash(
        self,
        tenant_id: str,
        content_hash: str,
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> Memory | None:
        # ``agent_id`` scopes the dedup match: two different agents writing
        # identical content in the same fleet should both succeed (they are
        # independent observations). Omitted → legacy tenant+fleet+content
        # scope, which silently collides cross-agent.
        async with get_session() as session:
            stmt = select(Memory).where(
                Memory.tenant_id == tenant_id,
                Memory.content_hash == content_hash,
                Memory.deleted_at.is_(None),
            )
            # ``COALESCE`` grouping, matching the unique index rather than
            # branching on falsiness — see ``_content_hash_fleet_scope``. All
            # three content-hash lookups get it: a gate that disagrees with the
            # constraint hands the write path a clean "no duplicate" and lets the
            # INSERT be rejected instead, which is the mismatch this PR's index
            # would otherwise make load-bearing.
            stmt = stmt.where(_content_hash_fleet_scope(fleet_id))
            if agent_id is not None:
                stmt = stmt.where(Memory.agent_id == agent_id)
            # H-04: oldest-first + LIMIT 2, not ``scalar_one_or_none()``.
            #
            # Nothing in the schema enforces one live row per
            # (tenant, fleet, agent, content_hash) — ``ix_memories_content_hash``
            # is a NON-unique index on (tenant_id, content_hash) — and several
            # paths mint duplicates without any concurrency at all (auto-chunk
            # children carry a content_hash and skip the dedup lookup entirely).
            # ``scalar_one_or_none()`` raises ``MultipleResultsFound`` on two live
            # rows, which surfaces as a storage 500 → a FAILED pipeline step →
            # "Memory write pipeline failed unexpectedly". Permanently: every
            # subsequent write of that content 500s instead of 409ing, and no code
            # path heals it short of deleting a row by hand.
            #
            # Returning a row instead means duplicates degrade to the 409 the
            # contract always intended. Oldest first so it is the row that
            # legitimately won that contract.
            #
            # ``id`` breaks ties, and ties are the COMMON case here, not an edge:
            # ``created_at`` is ``server_default=now()``, which Postgres fixes for
            # the whole transaction, and the auto-chunk path inserts all its
            # children in one ``create_memories`` call — so duplicates minted that
            # way share ``created_at`` exactly. On a tie ``ORDER BY created_at``
            # alone leaves the pick to the plan, which would defeat the stability
            # this ordering exists to provide. Ordering by ``id`` is not
            # chronological, but among rows of the same instant there is no
            # chronology to preserve — only a stable answer to give.
            stmt = stmt.order_by(Memory.created_at.asc(), Memory.id.asc()).limit(2)
            rows = (await session.execute(stmt)).scalars().all()
            if len(rows) > 1:
                self._warn_duplicate_content_hash(
                    tenant_id=tenant_id,
                    fleet_id=fleet_id,
                    agent_id=agent_id,
                    content_hash=content_hash,
                    kept_id=rows[0].id,
                    path="find_by_content_hash",
                )
            return rows[0] if rows else None

    async def memory_find_duplicate_hash(
        self,
        tenant_id: str,
        content_hash: str,
        fleet_id: str | None = None,
        exclude_id: UUID | None = None,
        agent_id: str | None = None,
    ) -> UUID | None:
        async with get_session() as session:
            stmt = select(Memory.id).where(
                Memory.tenant_id == tenant_id,
                Memory.content_hash == content_hash,
                Memory.deleted_at.is_(None),
            )
            # ``COALESCE`` grouping, matching the unique index rather than
            # branching on falsiness — see ``_content_hash_fleet_scope``. All
            # three content-hash lookups get it: a gate that disagrees with the
            # constraint hands the write path a clean "no duplicate" and lets the
            # INSERT be rejected instead, which is the mismatch this PR's index
            # would otherwise make load-bearing.
            stmt = stmt.where(_content_hash_fleet_scope(fleet_id))
            if agent_id is not None:
                stmt = stmt.where(Memory.agent_id == agent_id)
            if exclude_id is not None:
                stmt = stmt.where(Memory.id != exclude_id)
            # Same H-04 wedge as ``memory_find_by_content_hash`` above: this is the
            # UPDATE path's dedup gate, and two live rows sharing a hash made every
            # content update to that value 500 rather than 409. Caller only needs
            # "is there one, and which", so the oldest is as good an answer as any
            # and a stable one.
            #
            # LIMIT 2 rather than 1 for the same reason as the read path: one extra
            # row is what makes the anomaly observable. Reporting from only one of
            # the two affected gates would undercount the duplicate population that
            # the unique index decision depends on.
            rows = (
                (await session.execute(stmt.order_by(Memory.created_at.asc(), Memory.id.asc()).limit(2)))
                .scalars()
                .all()
            )
            if len(rows) > 1:
                self._warn_duplicate_content_hash(
                    tenant_id=tenant_id,
                    fleet_id=fleet_id,
                    agent_id=agent_id,
                    content_hash=content_hash,
                    kept_id=rows[0],
                    path="find_duplicate_hash",
                    # This gate excludes the row being updated, so >1 here means at
                    # least two OTHER rows already share the hash.
                    excluded_self=exclude_id is not None,
                )
            return rows[0] if rows else None

    async def memory_find_embedding_by_content_hash(
        self,
        tenant_id: str,
        content_hash: str,
    ) -> list[float] | None:
        async with get_session() as session:
            stmt = (
                select(Memory.embedding)
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.content_hash == content_hash,
                    Memory.embedding.isnot(None),
                    Memory.deleted_at.is_(None),
                )
                .limit(1)
            )
            return (await session.execute(stmt)).scalar_one_or_none()

    async def memory_find_semantic_duplicate(
        self,
        tenant_id: str,
        fleet_id: str | None,
        embedding: list[float],
        exclude_id: UUID | None = None,
        visibility: str | None = None,
        min_similarity: float | None = None,
        agent_id: str | None = None,
    ) -> tuple[Memory, float] | None:
        """Find the closest memory above ``min_similarity``.

        ``min_similarity`` (A1 #16): cosine-similarity cutoff applied
        in SQL. Defaults to ``SEMANTIC_DEDUP_THRESHOLD`` (0.95) for
        back-compat with single-tier callers; A1 #16's tier-dispatching
        pipeline step passes ``SEMANTIC_DEDUP_JUDGE_THRESHOLD`` (0.85)
        so candidates in the judge band become visible.

        ``agent_id`` (CAURA-721): pins the write's owner, so a candidate
        belonging to a DIFFERENT agent in the same fleet cannot refuse
        it. Without it this lookup dedups on ``(tenant, fleet)`` while
        the exact-hash gate beside it dedups on
        ``(tenant, fleet, agent, content_hash)`` — see
        ``uq_memories_live_content_hash``, whose own comment gives the
        rule both gates are meant to share: "two agents recording
        identical content are two independent observations". Only the
        semantic tier disagreed, so an exact cross-agent duplicate was
        admitted while a mere paraphrase of it was refused.

        The refusal was not a deduplication: reads can be narrowed with
        ``filter_agent_id``, so the refused agent could not retrieve the
        row that replaced its write — for ``scope_agent`` candidates the
        409 also returned the id of a row the caller cannot read.

        Same fix, same reason, as A54 on
        ``memory_find_entity_overlap_candidates`` below; that one is
        gated on the ``scope_agent`` tier only because visibility there
        selects a chain to link INTO, whereas a write gate has to be no
        wider than the narrowest scope a reader may ask for.

        Defaults to ``None`` — meaning "do not pin" — so existing
        callers keep the pre-CAURA-721 behaviour until they pass it, and
        a core-api newer than its storage degrades to over-rejection
        rather than failing.

        Returns ``(memory, similarity)`` or ``None``. The similarity
        field is what callers use to decide auto-reject vs judge-dispatch
        vs accept (see ``check_semantic_duplicate.py``).
        """
        threshold = min_similarity if min_similarity is not None else SEMANTIC_DEDUP_THRESHOLD
        async with get_session() as session:
            distance = Memory.embedding.cosine_distance(embedding)
            nearest = (
                select(Memory.id, distance.label("distance"))
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status.in_(("active", "confirmed", "pending")),
                    Memory.embedding.is_not(None),
                )
                .order_by(distance)
                .limit(SEMANTIC_DEDUP_CANDIDATE_LIMIT)
            )

            # The exact-hash gate's grouping, not a falsiness branch: a row
            # stored with ``fleet_id = ''`` matched neither ``== ''`` (never
            # asked) nor ``IS NULL``, so a paraphrase of it was admitted while
            # an identical write 409'd. See ``_content_hash_fleet_scope``.
            nearest = nearest.where(_fleet_scope(Memory.fleet_id, fleet_id))
            if visibility:
                nearest = nearest.where(Memory.visibility == visibility)
            if exclude_id is not None:
                nearest = nearest.where(Memory.id != exclude_id)
            # CAURA-721. Plain equality, not ``_content_hash_fleet_scope``'s
            # COALESCE dance: ``Memory.agent_id`` is ``nullable=False``, so
            # there is no NULL-vs-empty-string group to reconcile the way
            # ``fleet_id`` needs. Falsy (``""``) is treated as absent, which
            # matches every other optional predicate here — an unowned write
            # has no owner to pin.
            if agent_id:
                nearest = nearest.where(Memory.agent_id == agent_id)

            # The threshold applies to the nearest rows, outside the scan; see
            # ``_scan_past_other_tenants``.
            found = nearest.subquery()
            similarity = (1.0 - found.c.distance).label("similarity")
            stmt = (
                select(Memory, similarity)
                .join(found, Memory.id == found.c.id)
                .where((1.0 - found.c.distance) >= threshold)
                .order_by(found.c.distance)
            )
            await _scan_past_other_tenants(session)
            result = await session.execute(stmt)
            row = result.first()
            if row is None:
                return None
            return row.Memory, float(row.similarity)

    async def memory_conflicts_list(
        self,
        tenant_id: str,
        review_status: str | None = None,
        limit: int = 50,
        offset: int = 0,
        memory_id: UUID | None = None,
    ) -> list[MemoryConflict]:
        """D11 — the review queue for one tenant.

        Tenant scoping is not a filter here, it is the boundary: a conflict row
        names two memory ids and their contents are reachable from it, so an
        unscoped read would hand one tenant another's memories. Ordered oldest
        first — a review queue is worked front to back, and newest-first would
        leave the oldest unreviewed rows permanently at the bottom.

        ``memory_id`` narrows it to the records naming that memory on either side
        (M-102): a dismissal reverts a loser only when no other standing record
        still demotes it. Both columns are indexed.
        """
        from common.models.memory_conflict import REVIEW_STATUSES

        if review_status is not None and review_status not in REVIEW_STATUSES:
            raise ValueError(f"review_status {review_status!r} must be one of {REVIEW_STATUSES}")
        async with get_session() as session:
            stmt = select(MemoryConflict).where(MemoryConflict.tenant_id == tenant_id)
            if review_status:
                stmt = stmt.where(MemoryConflict.review_status == review_status)
            if memory_id is not None:
                stmt = stmt.where(
                    or_(
                        MemoryConflict.new_memory_id == memory_id,
                        MemoryConflict.old_memory_id == memory_id,
                    )
                )
            stmt = (
                stmt.order_by(MemoryConflict.created_at.asc())
                .limit(max(1, min(limit, 200)))
                .offset(max(0, offset))
            )
            return list((await session.execute(stmt)).scalars().all())

    async def memory_conflict_get(self, conflict_id: UUID, tenant_id: str) -> MemoryConflict | None:
        """One conflict row, scoped to its tenant. ``None`` when absent OR owned
        by another tenant — the caller cannot distinguish the two, which is the
        point: a bare 404 leaks nothing about what exists elsewhere."""
        async with get_session() as session:
            stmt = select(MemoryConflict).where(
                MemoryConflict.id == conflict_id,
                MemoryConflict.tenant_id == tenant_id,
            )
            return (await session.execute(stmt)).scalar_one_or_none()

    async def memory_conflict_resolve(
        self,
        conflict_id: UUID,
        tenant_id: str,
        review_status: str,
        resolution_action: str | None = None,
        resolution_note: str | None = None,
        resolved_by: str | None = None,
    ) -> bool:
        """Apply supported resolved effects and record the review atomically.

        CAS on ``review_status = 'pending'``. Two reviewers opening the same
        queue is the normal case, not the edge case: without the compare the
        second write silently overwrites the first's decision and the audit trail
        records only the loser's disappearance. The False return is what lets the
        route answer 409 instead of pretending it worked.
        """
        from common.models.memory_conflict import ACTIONS, REVIEW_STATUSES

        if review_status not in REVIEW_STATUSES or review_status == "pending":
            raise ValueError(
                f"review_status {review_status!r} must be a terminal state "
                f"({[s for s in REVIEW_STATUSES if s != 'pending']})"
            )
        if resolution_action is not None and resolution_action not in ACTIONS:
            raise ValueError(f"resolution_action {resolution_action!r} must be one of {ACTIONS}")
        async with get_session() as session:
            review_values: dict[str, Any] = {}
            if review_status == "resolved":
                lookup = select(MemoryConflict).where(
                    MemoryConflict.id == conflict_id,
                    MemoryConflict.tenant_id == tenant_id,
                    MemoryConflict.review_status == "pending",
                )
                proposal = (await session.execute(lookup)).scalar_one_or_none()
                if proposal is None:
                    return False
                pair_ids = {proposal.new_memory_id, proposal.old_memory_id}
                # Parents first, globally ordered: deletion takes the same
                # parent-before-conflict order before cascading to this record.
                pair = list(
                    (await session.execute(_ordered_memory_lock_select(list(pair_ids), tenant_id)))
                    .scalars()
                    .all()
                )
                conflict = (
                    await session.execute(lookup.with_for_update().execution_options(populate_existing=True))
                ).scalar_one_or_none()
                if conflict is None:
                    return False
                if (
                    len(pair_ids) != 2
                    or len(pair) != 2
                    or pair_ids != {conflict.new_memory_id, conflict.old_memory_id}
                    or await session.scalar(select(_tenant_suppressed(tenant_id)))
                ):
                    raise ConflictReviewConflictError("Conflict pair is unavailable or changed")
                chosen = resolution_action if resolution_action is not None else conflict.action
                if chosen not in {"replace", "supersede", "mark_disputed", "no_op"}:
                    raise ValueError(
                        "This action requires additional resolution input; review remains pending"
                    )
                resolution_action = chosen
                live = {"active", "pending", "confirmed"}
                if any(row.status not in live | set(CONTRADICTED_STATUSES) for row in pair):
                    raise ConflictReviewConflictError("Conflict pair is unavailable or changed")
                left, right = pair
                for row, other in ((left, right), (right, left)):
                    if row.supersedes_id not in (None, other.id):
                        raise ConflictReviewConflictError("Conflict chain has changed")
                holder = await session.scalar(
                    select(Memory.id)
                    .where(
                        Memory.tenant_id == tenant_id,
                        Memory.deleted_at.is_(None),
                        Memory.id.not_in(pair_ids),
                        Memory.supersedes_id.in_(pair_ids),
                    )
                    .limit(1)
                )
                if holder is not None:
                    raise ConflictReviewConflictError("Another chain still holds this pair")
                others = (
                    (
                        await session.execute(
                            select(MemoryConflict).where(
                                MemoryConflict.tenant_id == tenant_id,
                                MemoryConflict.id != conflict_id,
                                MemoryConflict.review_status != "dismissed",
                                or_(
                                    MemoryConflict.new_memory_id.in_(pair_ids),
                                    MemoryConflict.old_memory_id.in_(pair_ids),
                                ),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for other_record in others:
                    if other_record.metadata_ is not None and not isinstance(other_record.metadata_, dict):
                        raise ConflictReviewConflictError("Conflict provenance is unavailable")
                    extra = other_record.metadata_ or {}
                    applied = extra.get("effect_applied") is not False
                    if (
                        other_record.review_status == "resolved"
                        and type(extra.get("review_effect_applied")) is bool
                    ):
                        applied = extra["review_effect_applied"]
                    if applied:
                        raise ConflictReviewConflictError("Another verdict still holds this pair")
                # Detection's direction: creation time, then UUID for a tie or
                # missing time. The triggering id can itself be the older one.
                if (
                    left.created_at is not None
                    and right.created_at is not None
                    and left.created_at != right.created_at
                ):
                    loser, winner = (left, right) if left.created_at < right.created_at else (right, left)
                else:
                    loser, winner = (left, right) if str(left.id) < str(right.id) else (right, left)
                if chosen != "mark_disputed" and winner.status not in live:
                    raise ConflictReviewConflictError("The winning memory has changed state")
                if conflict.metadata_ is not None and not isinstance(conflict.metadata_, dict):
                    raise ConflictReviewConflictError("Conflict provenance is unavailable")
                metadata = dict(conflict.metadata_ or {})
                if (
                    chosen == "no_op"
                    and loser.status in CONTRADICTED_STATUSES
                    and (
                        metadata.get("effect_applied") is False
                        or (
                            loser.status_changed_at is not None
                            and conflict.created_at is not None
                            and loser.status_changed_at > conflict.created_at
                        )
                    )
                ):
                    raise ConflictReviewConflictError("The retired memory has changed state")
                for row in pair:
                    edge: UUID | None
                    if chosen == "mark_disputed":
                        status, edge = "conflicted", None
                    elif chosen in {"replace", "supersede"}:
                        status = (
                            winner.status
                            if row.id == winner.id
                            else ("conflicted" if chosen == "replace" else "outdated")
                        )
                        edge = loser.id if row.id == winner.id else None
                    else:
                        status = "active" if row.status in CONTRADICTED_STATUSES else row.status
                        edge = None
                    values: dict[str, Any] = {"status": status, "supersedes_id": edge}
                    if status != row.status:
                        values["status_changed_at"] = datetime.now(UTC)
                    if (status != row.status or status == "conflicted") and (
                        verification := verification_on_status_change(status)
                    ) is not None:
                        values["verification_status"] = verification
                    changed = await session.execute(
                        sql_update(Memory)
                        .where(
                            Memory.id == row.id,
                            Memory.tenant_id == tenant_id,
                            Memory.deleted_at.is_(None),
                            Memory.status == row.status,
                            Memory.supersedes_id.is_(None)
                            if row.supersedes_id is None
                            else Memory.supersedes_id == row.supersedes_id,
                        )
                        .values(**values)
                    )
                    if (changed.rowcount or 0) != 1:  # type: ignore[attr-defined]
                        raise ConflictReviewConflictError("Conflict pair changed during review")
                # Preserve detector provenance; record the human effect apart.
                metadata.update(
                    review_effect_applied=chosen != "no_op",
                    review_winner_id=str(winner.id),
                    review_loser_id=str(loser.id),
                )
                review_values["metadata_"] = metadata
            stmt = (
                sql_update(MemoryConflict)
                .where(
                    MemoryConflict.id == conflict_id,
                    MemoryConflict.tenant_id == tenant_id,
                    MemoryConflict.review_status == "pending",
                )
                .values(
                    review_status=review_status,
                    resolution_action=resolution_action,
                    resolution_note=resolution_note,
                    resolved_by=resolved_by,
                    resolved_at=func.now(),
                    **review_values,
                )
            )
            result = await session.execute(stmt)
            if review_status == "resolved" and not result.rowcount:  # type: ignore[attr-defined]
                raise ConflictReviewConflictError("Conflict was reviewed concurrently")
            await session.commit()
            # ``rowcount`` lives on CursorResult; the async ``execute`` is typed
            # as Result. Same ignore the sibling CAS updates in this file use.
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def memory_conflict_record(self, payload: dict) -> MemoryConflict:
        """Insert an A55 ``memory_conflicts`` classification record.

        Required: ``tenant_id``, ``new_memory_id``, ``old_memory_id``,
        ``relationship``. Optional: ``fleet_id``, ``relationship_confidence``,
        ``diagnosis``, ``diagnosis_confidence``, ``evidence_strength``,
        ``action``, ``audit_reason``, ``created_by``, ``metadata``.

        Enum-like fields are validated against the model vocab so a bad value is a
        400 (ValueError) rather than a DB CHECK violation at flush. This records
        the classification only — the memory-row effect (``status`` /
        ``supersedes_id``) is applied separately and is unchanged.

        A pair that already has a pending record, in either direction, gets that
        record back instead of a second one. Each detection run de-duplicates its
        own pairs, but the semantic and entity-overlap passes, and detection run
        for each memory of a pair, all record it again. Review then refuses to
        resolve any of them while another counts as applied ("Another verdict
        still holds this pair"). Only a record that agrees on ``effect_applied``
        absorbs one: a dispute says detection changed nothing, an applied verdict
        says it did, and dismissal undoes a verdict only when its record says it
        was applied. A reviewed record absorbs nothing, since detection applying
        the verdict again is a new decision.
        """
        from common.models.memory_conflict import (
            ACTIONS,
            DIAGNOSES,
            EVIDENCE_STRENGTHS,
            RELATIONSHIPS,
        )

        relationship = payload.get("relationship")
        if relationship not in RELATIONSHIPS:
            raise ValueError(f"unknown relationship: {relationship!r}")
        diagnosis = payload.get("diagnosis")
        if diagnosis is not None and diagnosis not in DIAGNOSES:
            raise ValueError(f"unknown diagnosis: {diagnosis!r}")
        evidence = payload.get("evidence_strength")
        if evidence is not None and evidence not in EVIDENCE_STRENGTHS:
            raise ValueError(f"unknown evidence_strength: {evidence!r}")
        action = payload.get("action")
        if action is not None and action not in ACTIONS:
            raise ValueError(f"unknown action: {action!r}")

        def _conf(key: str) -> float | None:
            v = payload.get(key)
            return float(v) if v is not None else None

        def _applied(metadata: object) -> bool | None:
            # Review's reading: no metadata is an applied verdict. Provenance it
            # cannot read matches nothing.
            if metadata is not None and not isinstance(metadata, dict):
                return None
            return (metadata or {}).get("effect_applied") is not False

        tenant_id = payload["tenant_id"]
        new_id = UUID(str(payload["new_memory_id"]))
        old_id = UUID(str(payload["old_memory_id"]))
        applied = _applied(payload.get("metadata"))
        async with get_session() as session:
            # Parents first, in the order review and deletion take them. Two
            # detections recording one pair at once queue here; without it both
            # read "no record" below and both insert.
            await session.execute(_ordered_memory_lock_select([new_id, old_id], tenant_id))
            held = (
                await session.execute(
                    select(MemoryConflict)
                    .where(
                        MemoryConflict.tenant_id == tenant_id,
                        MemoryConflict.review_status == "pending",
                        tuple_(MemoryConflict.new_memory_id, MemoryConflict.old_memory_id).in_(
                            [(new_id, old_id), (old_id, new_id)]
                        ),
                    )
                    .order_by(MemoryConflict.created_at, MemoryConflict.id)
                )
            ).scalars()
            for existing in held:
                if applied is not None and _applied(existing.metadata_) == applied:
                    logger.info(
                        "memory_conflicts: pair %s/%s is already pending as %s; not recorded again",
                        new_id,
                        old_id,
                        existing.id,
                    )
                    return existing
            row = MemoryConflict(
                tenant_id=tenant_id,
                fleet_id=payload.get("fleet_id"),
                new_memory_id=new_id,
                old_memory_id=old_id,
                relationship=relationship,
                relationship_confidence=_conf("relationship_confidence"),
                diagnosis=diagnosis,
                diagnosis_confidence=_conf("diagnosis_confidence"),
                evidence_strength=evidence,
                action=action,
                audit_reason=payload.get("audit_reason"),
                created_by=payload.get("created_by"),
                metadata_=payload.get("metadata"),
            )
            session.add(row)
            await session.flush()
            return row

    async def memory_bulk_find_by_content_hashes(
        self,
        tenant_id: str,
        hashes: list[str],
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict[str, dict]:
        """Map ``content_hash → {id, client_request_id}`` for existing rows.

        ``client_request_id`` is included so the upstream bulk-write
        path can distinguish the two duplicate states (CAURA-602):
        a content match whose stored ``client_request_id`` equals the
        current request's per-item id is the caller's *own* retry
        (``duplicate_attempt``); any other match is a different
        attempt's content (``duplicate_content``). NULL on legacy rows
        written before the column existed.

        ``agent_id`` scopes the dedup lookup so cross-agent writes of
        identical content no longer collide (Stage 5 / friction §2.8).
        """
        async with get_session() as session:
            stmt = select(Memory.content_hash, Memory.id, Memory.client_request_id).where(
                Memory.tenant_id == tenant_id,
                Memory.content_hash.in_(hashes),
                Memory.deleted_at.is_(None),
            )
            # ``COALESCE`` grouping, matching the unique index rather than
            # branching on falsiness — see ``_content_hash_fleet_scope``. All
            # three content-hash lookups get it: a gate that disagrees with the
            # constraint hands the write path a clean "no duplicate" and lets the
            # INSERT be rejected instead, which is the mismatch this PR's index
            # would otherwise make load-bearing.
            stmt = stmt.where(_content_hash_fleet_scope(fleet_id))
            if agent_id is not None:
                stmt = stmt.where(Memory.agent_id == agent_id)
            # H-04 sibling: the dict comprehension below keeps ONE row per hash,
            # so on a pre-existing duplicate group it silently picks a winner.
            # Unordered, that winner is whatever the plan happened to emit last —
            # so the batch lookup could disagree with
            # ``memory_find_by_content_hash``, which returns the OLDEST after
            # #839, and two dedup paths would point callers at different rows for
            # the same content.
            #
            # Ascending + first-wins rather than descending + last-wins, because
            # ``id`` has to break the tie and ties are the common case here:
            # ``created_at`` is ``server_default=now()``, fixed for a whole
            # transaction, and the auto-chunk path inserts all its children in
            # one call — so duplicates minted that way share ``created_at``
            # exactly. Same ordering, same reason, as #839.
            stmt = stmt.order_by(Memory.created_at.asc(), Memory.id.asc())
            rows = (await session.execute(stmt)).all()
            out: dict[str, dict] = {}
            duplicated: list[str] = []
            for row in rows:
                if row[0] in out:
                    # First extra row for this hash — the group is a duplicate.
                    if len(duplicated) == 0 or duplicated[-1] != row[0]:
                        duplicated.append(row[0])
                    continue
                assert row[0] is not None  # narrow for mypy: ``IN (hashes)`` never matches NULL
                out[row[0]] = {"id": row[1], "client_request_id": row[2]}
            # Warn, for the reason ``_warn_duplicate_content_hash``'s own
            # docstring gives: it is shared by both dedup gates deliberately,
            # because a warning from only one of them undercounts the duplicate
            # population — and that population is the number the partial unique
            # index decision rests on. Before the ordering above this path could
            # not report a group honestly (it did not know which row it kept);
            # now that it does, staying silent would be the remaining half of the
            # H-04 blind spot rather than a cosmetic gap.
            for content_hash in duplicated:
                self._warn_duplicate_content_hash(
                    tenant_id=tenant_id,
                    fleet_id=fleet_id,
                    agent_id=agent_id,
                    content_hash=content_hash,
                    kept_id=out[content_hash]["id"],
                    path="bulk_find_by_content_hashes",
                )
            return out

    # ------------------------------------------------------------------
    # C) Scored search (CTE-based)
    # ------------------------------------------------------------------

    async def memory_scored_search(
        self,
        tenant_id: str,
        embedding: list[float],
        query: str,
        *,
        fleet_ids: list[str] | None = None,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        filter_agent_id: str | None = None,
        memory_type_filter: str | None = None,
        status_filter: str | None = None,
        valid_at: datetime | None = None,
        boosted_memory_ids: set[UUID] | None = None,
        memory_boost_factor: dict[UUID, float] | None = None,
        search_params: dict,
        temporal_window: timedelta | None = None,
        recall_boost_enabled: bool = True,
        top_k: int = 10,
        date_range_start: str | None = None,
        date_range_end: str | None = None,
        readable_tenant_ids: list[str] | None = None,
        history_query: bool = False,
        strict_fleet_scoping: bool = False,
        verified_only: bool = False,
        baton_id: str | None = None,
    ) -> list[SimpleNamespace]:
        """Execute the full CTE-based scored search, then load the hits' entity links.

        Returns a list of SimpleNamespace objects with attributes:
        Memory, score, similarity, vec_sim, entity_links.
        """
        boosted_memory_ids = boosted_memory_ids or set()
        memory_boost_factor = memory_boost_factor or {}
        sp = search_params

        # ``valid_at`` is compared with timestamptz columns in multiple parts
        # of this query. Normalize it once so every bind observes the public
        # contract that a naive value means UTC.
        if valid_at is not None and valid_at.tzinfo is None:
            valid_at = valid_at.replace(tzinfo=UTC)
        valid_at_ts: ColumnElement[Any] | None = (
            literal(valid_at, type_=DateTime(timezone=True)) if valid_at is not None else None
        )

        _fts_weight = sp["fts_weight"]
        _freshness_floor = sp["freshness_floor"]
        _freshness_decay_days = sp["freshness_decay_days"]
        _recall_boost_cap = sp["recall_boost_cap"]
        _recall_decay_window_days = sp["recall_decay_window_days"]
        _similarity_blend = sp["similarity_blend"]
        # NB: no ``_top_k`` here. Unlike every local above, the candidate-window
        # LIMIT is not resolved from ``search_params`` — see the ``else`` branch
        # that applies it.
        # A49: 0 = off (candidate pool by boosted score, below); >0 = select the pool by
        # semantic relevance (``similarity``) at this size so boost-demoted-but-strong
        # matches survive the LIMIT into ranking/rerank. Arrives via search_params.
        _candidate_pool_size = int(sp.get("candidate_pool_size", 0) or 0)
        # A50 unified: which ranking formula computes `score`. 0 = legacy multiplicative
        # boost stack; 1 = unified relevance-dominant additive formula (see below).
        _score_formula = int(sp.get("score_formula", 0) or 0)
        # A41: which counter feeds recall_boost. 0 = ``recall_count`` (bumped on
        # RETURN by TrackRecalls — the returned→boosted→returned loop, current
        # behaviour and byte-identical SQL). 1 = the confirmed-use counter
        # (``metadata._system.recall_used_count``, bumped by evolve outcome
        # reports) — the boost then compounds only retrievals an agent actually
        # acted on; a value other than 1 fails closed to 0.
        _recall_boost_source = int(sp.get("recall_boost_source", 0) or 0)
        # HNSW two-stage retrieval (PR2): 0 = off (full-scan candidate window,
        # unchanged); >0 = admit candidates through index-served pool arms and
        # run the scoring formula over that pool only. Gated below on a
        # pgvector >= 0.8 probe — the shape silently stays full-scan on older
        # extensions so an on-prem box that predates iterative scans keeps
        # byte-identical behaviour.
        _ann_pool_size = int(sp.get("ann_pool_size", 0) or 0)
        # Reference clock for freshness and temporal_boost. 0 = now() (default);
        # 1 = the request's ``valid_at`` when one was sent. The knob alone changes
        # nothing (no valid_at → now()) and valid_at alone changes nothing new
        # (knob off → now()); only the conjunction retargets the clock, so no
        # caller that exists today moves.
        _freshness_reference = int(sp.get("freshness_reference", 0) or 0)
        # EC-19: multiply the score by a bounded factor for the row's
        # ``verification_status``. Anything but 1 is off, and off adds nothing to
        # the statement — no column, no CASE, no factor — so the default SQL stays
        # byte-identical (test_verified_boost_statement pins that).
        _verified_boost = int(sp.get("verified_boost", 0) or 0) == 1
        ref_ts: ColumnElement[Any]
        anchor_to_valid_at = False
        if _freshness_reference == 1 and valid_at_ts is not None:
            anchor_to_valid_at = True
            ref_ts = valid_at_ts
        else:
            ref_ts = func.now()
        use_ann_pool = _ann_pool_size > 0 and await _iterative_scan_available()
        if use_ann_pool and _candidate_pool_size > 0:
            # The two pool selectors are mutually exclusive by design —
            # core-api's profile validation rejects the combination up front;
            # if a payload carries both anyway (skew, hand-built params), the
            # ANN pool wins and A49's similarity-ordered window is ignored:
            # the pool already admits by relevance, so layering the A49
            # ORDER BY on top would only narrow it for no benefit.
            logger.info(
                "memory_scored_search: ann_pool_size=%d supersedes candidate_pool_size=%d",
                _ann_pool_size,
                _candidate_pool_size,
            )
            _candidate_pool_size = 0

        # -- Scoring expressions --
        #
        # Two-layer build. The per-row primitives that are expensive to
        # evaluate — the pgvector cosine distance and ``ts_rank_cd`` — are
        # projected exactly ONCE into a fenced ``ingredients`` CTE, and every
        # derived factor (similarity, freshness, boosts, penalties, score) is
        # computed in the branch layer above it from those columns. This is the
        # inner-projection work ``_saturate_rank``'s note promised: before it,
        # SQLAlchemy inlined the ``vec_sim`` CASE at every site that named it
        # and the compiled statement carried SIX cosine renders (three per
        # UNION branch). Renders are not evaluations: the planner postpones
        # expensive non-sort-key columns above the Sort/Limit, so the scan
        # evaluated the distance TWICE per candidate row at the default
        # ``cosine_distance`` cost (once at COST 100, migration 044).
        # Re-measured 2026-09-17 on a standalone rig (pgvector 0.8.1, PG 16.12,
        # 50k rows x 1024-dim, M4 Pro): this change alone takes the serial
        # scored select from ~196 ms to ~157 ms, and the materialised CTE does
        # not parallelise, so two-worker wall-clock went 123 -> 156 ms. The
        # order-of-magnitude win is the ANN candidate pool below (~5 ms), not
        # this dedup. An earlier "427ms -> 90ms" figure for this change did not
        # reproduce. The ratchet in test_fts_score_single_render pins the
        # render counts in both directions.
        #
        # CAURA-594: pgvector's `<=>` is strict — NULL in → NULL out. A
        # bare `1 - cosine_distance` would therefore propagate NULL up
        # through the similarity blend into `score`, and PostgreSQL's
        # default `ORDER BY score DESC` sorts NULLS FIRST — putting
        # every unembedded row at the TOP of results. The CASE forces
        # a numeric value (0.0) and also short-circuits so
        # cosine_distance isn't even evaluated for NULL rows.
        # `has_embedding` below is the authoritative NULL-vs-orthogonal
        # signal for callers — `vec_sim == 0.0` is ambiguous with a
        # genuinely orthogonal embedding.
        vec_sim = case(
            (
                Memory.embedding.is_not(None),
                1.0 - Memory.embedding.cosine_distance(embedding),
            ),
            else_=0.0,
        ).label("vec_sim")
        has_embedding = Memory.embedding.is_not(None).label("has_embedding")

        ts_query = func.plainto_tsquery("english", query)
        raw_keyword_rank = func.ts_rank_cd(Memory.search_vector, ts_query)
        # #687: scale the rank before saturating, so `fts_score` lands on the same
        # scale as `vec_sim` and the blend below weights keyword relevance by
        # `_fts_weight` in effect rather than only in name. The derivation and the
        # tsvector fact it rests on live with the value, at
        # ``core_api.constants.FTS_RANK_SCALE``.
        #
        # Defaults to 1.0 — the pre-#687 formula — when the key is absent, so a
        # storage revision that rolls out ahead of core-api keeps today's ranking
        # until core-api starts sending the scale. Deploys are not atomic across
        # the two services, and the safe direction for the gap is "unchanged".
        _fts_rank_scale = float(sp.get("fts_rank_scale", 1.0) or 1.0)
        scaled_keyword_rank = _fts_rank_scale * raw_keyword_rank
        fts_score = _saturate_rank(scaled_keyword_rank).label("fts_score")

        # CAURA-594 admission guard + exact-lexical-match gate share ONE
        # expression. `plainto_tsquery('english', '')` (and any whitespace-only
        # or stop-word-only input it normalises down to empty) returns the
        # empty `tsquery`, which `@@`-matches every non-NULL `tsvector` — that
        # would silently re-admit every NULL-embedding row when callers pass
        # `query=""` or `query="   "` (e.g. entity-only / vector-only search
        # modes), bringing back the displacement-by-weight bug. Gate on the
        # Python-side query string so the operator is only emitted when there's
        # actual text to match.
        #
        # ``_fts_guard`` is used in WHERE clauses (admission, the conflicted
        # carve-out, and its projection below); the ``fts_match`` COLUMN it
        # projects is what the derived layer reads for the status-penalty gate
        # and the FTS-reserve filter — the exact-lexical-match signal and the
        # fts-match signal are the same expression, so one column serves both.
        _fts_guard = _fts_guard_clause(query, ts_query)
        fts_match = _fts_guard.label("fts_match")

        # Row-level filters, built once and applied to BOTH the ingredients
        # CTE and — when the ANN candidate pool is active — every pool arm.
        # An arm that filtered less would admit rows the caller must not see
        # (the boosted-id arm especially: entity expansion knows nothing about
        # visibility), and an arm that filtered more would waste its LIMIT on
        # rows the scorer then discards. One list keeps every consumer in
        # lockstep; drift here is the same cross-tenant leak risk the
        # ENTITY_LOOKUP short-circuit documents.
        row_filters: list[Any] = [
            predicate
            for _, predicate in _scored_search_row_filters(
                tenant_id=tenant_id,
                readable_tenant_ids=readable_tenant_ids,
                fts_guard=_fts_guard,
                successor_fts=_successor_fts_clause(
                    query, ts_query, tenant_id=tenant_id, readable_tenant_ids=readable_tenant_ids
                ),
                fleet_ids=fleet_ids,
                strict_fleet_scoping=strict_fleet_scoping,
                caller_agent_id=caller_agent_id,
                caller_tenant_id=caller_tenant_id,
                filter_agent_id=filter_agent_id,
                memory_type_filter=memory_type_filter,
                status_filter=status_filter,
                history_query=history_query,
                valid_at=valid_at,
                verified_only=verified_only,
                baton_id=baton_id,
            )
        ]

        # NOTE: date_range_start/end no longer produces a hard WHERE filter;
        # the multiplier ``date_range_boost`` below handles it softly.

        # -- Layer 0: the ``ingredients`` CTE --
        # Row filters are identical to the pre-split statement; only the select
        # list changed. Raw row fields ride along so the derived layer never
        # touches ``memories`` again before the final top_k join.
        ingredient_cols: list[Any] = [
            Memory.id.label("mem_id"),
            vec_sim,
            has_embedding,
            fts_score,
            fts_match,
            Memory.created_at.label("created_at"),
            Memory.ts_valid_start.label("ts_valid_start"),
            Memory.ts_valid_end.label("ts_valid_end"),
            Memory.memory_type.label("memory_type"),
            Memory.weight.label("weight"),
            Memory.status.label("status"),
            Memory.recall_count.label("recall_count"),
            Memory.last_recalled_at.label("last_recalled_at"),
        ]
        if _recall_boost_source == 1:
            # A41 — the confirmed-use counter, extracted only when a tenant has
            # flipped ``recall_boost_source``: conditional so the DEFAULT
            # statement stays byte-identical (the compiled-text ratchets in
            # test_fts_score_single_render / test_ann_pool_statement pin that).
            # Written exclusively by ``evolve_apply_weights(mark_used=True)`` as
            # an int and a ``to_jsonb(now())`` ISO string, so the casts see
            # NULL-or-well-typed values; COALESCE covers rows never confirmed.
            ingredient_cols.append(
                func.coalesce(
                    cast(Memory.metadata_[("_system", "recall_used_count")].astext, Integer),
                    0,
                ).label("recall_used_count")
            )
            ingredient_cols.append(
                func.coalesce(
                    cast(
                        Memory.metadata_[("_system", "recall_used_at")].astext,
                        DateTime(timezone=True),
                    ),
                    Memory.created_at,
                ).label("recall_used_at")
            )
        if _verified_boost:
            ingredient_cols.append(Memory.verification_status.label("verification_status"))
        ingredients_stmt = select(*ingredient_cols).where(*row_filters)

        if use_ann_pool:
            # -- ANN candidate pool (HNSW two-stage retrieval, PR2) --
            # Restrict the ingredients CTE to a bounded, index-served candidate
            # pool instead of scanning the whole tenant slice. Each admission
            # signal gets its own arm on its own index, because the scoring
            # formula can elevate rows above their pure-cosine rank and a
            # single ANN cut would silently drop them:
            #
            #   ann     — top-N by cosine via ix_memories_embedding_hnsw; the
            #             relevance workhorse. Explicit ``embedding IS NOT
            #             NULL`` keeps the scan pure-ANN (`<=>` on NULL sorts
            #             NULLS LAST but wastes scan budget).
            #   fts     — GIN-served lexical matches, ordered by raw rank
            #             (monotonic with the saturated fts_score, one render
            #             cheaper). Carries the CAURA-594/679 contract: an
            #             FTS-matching row with a NULL embedding stays
            #             discoverable during the deferred-embed window.
            #   recency — newest rows via ix_memories_tenant_created_active,
            #             covering freshness/temporal elevation (legacy
            #             formula multiplies by freshness and temporal_boost).
            #   date    — only when the caller extracted a hard date window:
            #             rows whose temporal anchor falls inside it, so
            #             date_range_boost has candidates to boost.
            #   boosted — the entity-expansion ids, verbatim: they are already
            #             ≤ GRAPH_MAX_BOOSTED_MEMORIES and exact by
            #             construction, and they MUST pass row_filters here
            #             because graph expansion knows nothing about
            #             visibility.
            #
            # Every arm applies the full ``row_filters`` so pool admission can
            # never widen visibility, and UNION (not UNION ALL) dedups ids.
            # Rows the pool misses are the two-stage trade-off: bounded,
            # measured, and gated by the offline harness — see
            # docs/plans/hnsw-two-stage-retrieval.md for the parity analysis.
            #
            # Each arm is wrapped in its own subquery so its ORDER BY/LIMIT
            # binds before the union — same construction as the scored-CTE
            # union below.
            ann_arm = (
                select(Memory.id, literal("ann").label("arm"))
                .where(*row_filters)
                .where(Memory.embedding.is_not(None))
                .order_by(Memory.embedding.cosine_distance(embedding))
                .limit(_ann_pool_size)
            )
            arm_selects = [select(ann_arm.subquery())]

            if query and query.strip():
                fts_arm = (
                    select(Memory.id, literal("fts").label("arm"))
                    .where(*row_filters)
                    .where(_fts_guard)
                    .order_by(raw_keyword_rank.desc(), Memory.created_at.desc())
                    .limit(_ANN_POOL_SIDE_ARM_LIMIT)
                )
                arm_selects.append(select(fts_arm.subquery()))

            recency_arm = (
                select(Memory.id, literal("recency").label("arm"))
                .where(*row_filters)
                .order_by(Memory.created_at.desc())
                .limit(_ANN_POOL_SIDE_ARM_LIMIT)
            )
            arm_selects.append(select(recency_arm.subquery()))

            if date_range_start and date_range_end:
                # Parsed again in the date_range_boost block below,
                # deliberately: the boost runs whether or not the pool is
                # active, and threading parsed dates between the two blocks
                # couples them for the price of two date.fromisoformat calls.
                _arm_start = date.fromisoformat(date_range_start)
                _arm_end = date.fromisoformat(date_range_end)
                _arm_anchor = func.coalesce(_utc_day(Memory.ts_valid_start), _utc_day(Memory.created_at))
                date_arm = (
                    select(Memory.id, literal("date").label("arm"))
                    .where(*row_filters)
                    .where(and_(_arm_anchor >= _arm_start, _arm_anchor <= _arm_end))
                    .order_by(Memory.created_at.desc())
                    .limit(_ANN_POOL_SIDE_ARM_LIMIT)
                )
                arm_selects.append(select(date_arm.subquery()))

            if boosted_memory_ids:
                boosted_arm = (
                    select(Memory.id, literal("boosted").label("arm"))
                    .where(*row_filters)
                    .where(Memory.id.in_(list(boosted_memory_ids)))
                )
                arm_selects.append(select(boosted_arm.subquery()))

            # D12 arm provenance: every arm tags its rows, UNION ALL keeps the
            # duplicates, and the GROUP BY collapses them into one row per id
            # with the set of admitting arms ("ann+fts", "boosted", ...). The
            # dedup the old plain UNION did now happens here; the aggregate runs
            # over at most (pool + 3 x side arm + boosted) rows, so provenance
            # is effectively free — and it is what turns a shadow-mode
            # divergence from "the pool missed it" into "WHICH signal's arm
            # missed it".
            arm_union = arm_selects[0].union_all(*arm_selects[1:]).subquery("candidate_arms")
            pool_cte = (
                select(
                    arm_union.c.id,
                    func.string_agg(arm_union.c.arm.distinct(), "+").label("arms"),
                )
                .group_by(arm_union.c.id)
                .cte("candidate_pool")
            )
            ingredients_stmt = ingredients_stmt.where(Memory.id.in_(select(pool_cte.c.id)))

        # ``AS MATERIALIZED`` is a deliberate optimisation fence. With the
        # FTS-reserved branch present the CTE is referenced twice and
        # PostgreSQL materialises it anyway; but on blank-query paths
        # (entity-only / vector-only search) only the main branch remains, a
        # single-reference CTE is inlined back into its consumer, and inlining
        # substitutes the defining expression at every column reference —
        # putting the repeated cosine evaluations straight back.
        #
        # The modifier is the documented PostgreSQL 12+ contract for exactly
        # this ("MATERIALIZED ... prevents folding into the parent query"),
        # unlike the earlier ``.offset(0)`` draft of this fence, which leaned
        # on the incidental planner rule that a set limitOffset disqualifies a
        # subquery from pull-up. PG < 12 would reject the syntax, but the
        # schema already floors on 12+ (pgvector, HNSW). SQLAlchemy 2.0 has no
        # ``materialized=`` argument on ``cte()``; ``CTE.prefix_with`` is the
        # documented way to emit the modifier and renders
        # ``WITH ingredients AS MATERIALIZED (...)``.
        #
        # Guarded twice: test_fts_score_single_render pins the compiled text
        # (modifier present, one ``<=>`` render), and
        # test_scored_search_materialized_plan pins the PLAN — EXPLAIN must
        # show the CTE as its own node on the single-branch statement, so a
        # future PostgreSQL/SQLAlchemy behaviour change surfaces in CI rather
        # than as a silent hot-path regression (six renders in the text, two
        # distance evaluations per scanned row at the default function cost).
        ing = ingredients_stmt.cte("ingredients").prefix_with("MATERIALIZED")

        # -- Layer 1: derived factors over ingredient columns --
        # Everything below is CASE/arithmetic over already-computed columns, so
        # SQLAlchemy re-rendering an expression at another naming site costs a
        # few flops per row, not another 1024-dim distance or rank call.
        #
        # CAURA-679: NULL-embedding rows fall back to `fts_score` alone
        # rather than the `(1 - w) * 0 + w * fts_score` haircut that
        # the unconditional blend would apply. The haircut multiplies
        # the FTS signal by `fts_weight` (≤1), so an FTS-matching but
        # unembedded row could rank below noise-floor-cosine embedded
        # rows (vec_sim ~0.15-0.20 from high-dim sphere clustering),
        # which then drop it past the `LIMIT top_k * overfetch_factor`
        # cutoff. This protects the FTS-fallback contract for both the
        # CAURA-594 deferred-embed window and any case where the embed
        # worker fails permanently — the row stays discoverable rather
        # than silently undiscoverable.
        similarity = case(
            (
                ing.c.has_embedding,
                (1.0 - _fts_weight) * ing.c.vec_sim + _fts_weight * ing.c.fts_score,
            ),
            else_=ing.c.fts_score,
        ).label("similarity")

        anchor: ColumnElement[Any]
        if anchor_to_valid_at:
            # Event-time anchor: a backfilled row is as old as the event it
            # records, not as old as its ingest. Only reachable when the tenant
            # opted in AND the request said as-of when — see the knob's contract
            # in ``common.constants``.
            anchor = func.coalesce(ing.c.ts_valid_start, ing.c.created_at)
        else:
            # ``greatest`` is the guard for tenants whose ts_valid_start is a
            # validity-window start rather than event time: such a row must
            # never rank as older than its ingest.
            anchor = func.greatest(
                ing.c.created_at,
                func.coalesce(ing.c.ts_valid_start, ing.c.created_at),
            )
        age_days = func.extract("epoch", ref_ts - anchor) / 86400.0

        type_decay = case(
            *[(ing.c.memory_type == mt, float(days)) for mt, days in TYPE_DECAY_DAYS.items()],
            else_=float(_freshness_decay_days),
        ).label("type_decay_days")

        freshness = case(
            (
                and_(
                    ing.c.ts_valid_end.is_not(None),
                    # Against the reference clock, not the wall clock: a row
                    # whose validity ended AFTER the question's as-of time was
                    # still current when the question was asked.
                    ing.c.ts_valid_end < ref_ts,
                ),
                _freshness_floor,
            ),
            # An open window keeps the row current only while it closes within
            # the row's decay horizon, as a near deadline does. Any caller can
            # set a window years out, so one that closes later counts for
            # nothing: the row ages like a row with no window.
            (
                and_(
                    ing.c.ts_valid_end.is_not(None),
                    func.extract("epoch", ing.c.ts_valid_end - ref_ts) / 86400.0 <= type_decay,
                ),
                1.0,
            ),
            (
                age_days < type_decay,
                # Clamp age to >= 0 so a FUTURE anchor (e.g. an enrichment-set
                # ts_valid_start dated in the future, with ts_valid_end NULL)
                # cannot drive age_days negative and inflate freshness above
                # 1.0. Without this, freshness = 1 - (neg/decay)*(1-floor) can
                # reach several x, letting a low-similarity memory dominate the
                # ranking for any query (A43). A memory is never "fresher than now".
                1.0 - (func.greatest(0.0, age_days) / type_decay) * (1.0 - _freshness_floor),
            ),
            else_=_freshness_floor,
        ).label("freshness")

        if recall_boost_enabled:
            # A41 — ``recall_boost_source`` switches WHICH counter the boost
            # reads, never the boost's shape: cap, window, scale and the
            # saturation curve are identical under both sources, so the boost
            # still compounds correct repeat retrievals (the property the A50
            # live replay validated) — under source=1 only CONFIRMED ones
            # (evolve outcome reports), which breaks the returned→boosted→
            # returned loop because merely being returned no longer moves the
            # counter the score reads. A never-confirmed row has count 0 →
            # boost exactly 1.0, whatever its recall_count says.
            boost_count: ColumnElement[Any]
            boost_anchor: ColumnElement[Any]
            if _recall_boost_source == 1:
                boost_count = ing.c.recall_used_count
                boost_anchor = ing.c.recall_used_at  # already coalesced to created_at
            else:
                boost_count = ing.c.recall_count
                boost_anchor = func.coalesce(ing.c.last_recalled_at, ing.c.created_at)
            days_since_recall = (
                func.extract(
                    "epoch",
                    func.now() - boost_anchor,
                )
                / 86400.0
            )
            recency_factor = func.greatest(0.0, 1.0 - days_since_recall / _recall_decay_window_days)
            recall_boost_expr = (
                1.0
                + (_recall_boost_cap - 1.0)
                * recency_factor
                * boost_count
                / (boost_count + RECALL_BOOST_SCALE)
            ).label("recall_boost")
        else:
            recall_boost_expr = literal_column("1.0").label("recall_boost")

        base_score = (_similarity_blend * similarity + (1.0 - _similarity_blend) * ing.c.weight).label(
            "base_score"
        )

        if temporal_window is not None:
            # "Last month" is a window ending at the reference clock. Under the
            # default that is now() against created_at, unchanged; anchored to
            # valid_at it is the question's as-of time against the row's event
            # time, so a corpus ingested in one sitting still has a "last month".
            cutoff = ref_ts - temporal_window
            window_ts = anchor if anchor_to_valid_at else ing.c.created_at
            temporal_boost = case(
                (window_ts >= cutoff, 1.3),
                else_=1.0,
            ).label("temporal_boost")
        else:
            temporal_boost = literal_column("1.0").label("temporal_boost")

        # Soft date-range boost: multiplies the score for memories whose
        # anchor date falls inside the query-extracted window.  Pairs with
        # tighter padding in ``_extract_temporal_date_range`` — replaces
        # the old hard WHERE filter so semantically strong out-of-range
        # memories remain retrievable.
        if date_range_start and date_range_end:
            from core_storage_api.config import settings as _storage_settings

            temporal_anchor = func.coalesce(_utc_day(ing.c.ts_valid_start), _utc_day(ing.c.created_at))
            _start_dt = date.fromisoformat(date_range_start)
            _end_dt = date.fromisoformat(date_range_end)
            date_range_boost = case(
                (
                    and_(
                        temporal_anchor >= _start_dt,
                        temporal_anchor <= _end_dt,
                    ),
                    _storage_settings.date_range_boost_factor,
                ),
                else_=1.0,
            ).label("date_range_boost")
        else:
            date_range_boost = literal_column("1.0").label("date_range_boost")

        # Status demotion. ``outdated`` is always demoted (a definitively
        # superseded fact). ``conflicted`` is demoted EXCEPT when the row is an
        # exact lexical match for the query: a conflicted memory carries a
        # competing claim, not a retraction, and when it is the exact thing the
        # caller asked for it must not be buried beneath unrelated near-duplicate
        # siblings (different entities that merely share a name prefix). The
        # competing successor is still surfaced via load_and_serialize's
        # supersedes-chain injection, so the caller sees both sides.
        #
        # Why an FTS match is the right gate: at corpus scale a conflicted row's
        # blended relevance (vec+fts) sits only marginally above its near-dup
        # siblings, so the 0.5 multiplier reliably sinks it below them even when
        # it is the single best match — the exact-match signal is what
        # distinguishes "the row the caller wants" from "a sibling about a
        # different entity". Empty/stopword-only queries degrade ts_query to the
        # empty tsquery (matches nothing here), so the gate is inert for
        # vector-only / entity-only callers and conflicted stays demoted.
        # The gate reads the ``fts_match`` ingredient column — the same
        # expression the admission guard projected, evaluated once.
        # A63 — ``history_query``: the caller detected a past-state /
        # change / duration question ("what was…", "did I switch…",
        # "how long have I been…"). Such queries NEED the superseded
        # value — the demotion below is what makes a correctly-working
        # contradiction judge amnesiac about history. Lifting it here is
        # scoped to the one query where stale is signal, not noise;
        # present-state queries keep the full demotion.
        status_penalty: Any
        if history_query:
            status_penalty = literal_column("1.0").label("status_penalty")
        else:
            status_penalty = case(
                (ing.c.status == "outdated", 0.5),
                (and_(ing.c.status == "conflicted", ~ing.c.fts_match), 0.5),
                else_=1.0,
            ).label("status_penalty")

        # Soft currency factor: memories whose ts_valid_end is in the past
        # relative to valid_at are down-weighted instead of excluded.
        # Pairs with the removal of the `ts_valid_end >= valid_at` WHERE
        # clause above — one bad enrichment date no longer blanks a memory.
        if valid_at_ts is not None:
            from core_storage_api.config import settings as _storage_settings_cf

            currency_factor = case(
                (
                    and_(
                        ing.c.ts_valid_end.is_not(None),
                        ing.c.ts_valid_end < valid_at_ts,
                    ),
                    _storage_settings_cf.expired_currency_factor,
                ),
                else_=1.0,
            ).label("currency_factor")
        else:
            currency_factor = literal_column("1.0").label("currency_factor")

        # Entity/graph boost — always defined (1.0 when no boosted ids) so both
        # scoring formulas below can reference it uniformly.
        if boosted_memory_ids and memory_boost_factor:
            boost_tiers: dict[float, list[UUID]] = {}
            for mid, factor in memory_boost_factor.items():
                boost_tiers.setdefault(factor, []).append(mid)
            whens = [
                (ing.c.mem_id.in_(mids), factor) for factor, mids in sorted(boost_tiers.items(), reverse=True)
            ]
            entity_boost = case(*whens, else_=1.0).label("entity_boost")
        else:
            entity_boost = literal_column("1.0").label("entity_boost")

        # EC-19 verification boost — only when the tenant turned it on. One
        # bounded multiplier applied LAST under either formula, like
        # ``status_penalty``: it can reorder rows whose scores sit within a few
        # percent, never lift an unrelated row over a relevant one.
        verification_boost: Any = None
        if _verified_boost:
            # One literal read per key: test_sql_flags_match_how_storage_reads_each_knob
            # holds the ``SEARCH_KNOBS`` sql flags to the reads it can see here.
            _vf = VERIFIED_BOOST_DEFAULT_FACTORS
            verification_boost = case(
                (
                    ing.c.verification_status == "human_verified",
                    float(sp.get("verified_boost_human", _vf["verified_boost_human"])),
                ),
                (
                    ing.c.verification_status == "tool_observed",
                    float(sp.get("verified_boost_tool", _vf["verified_boost_tool"])),
                ),
                (
                    ing.c.verification_status == "corroborated",
                    float(sp.get("verified_boost_corroborated", _vf["verified_boost_corroborated"])),
                ),
                (
                    ing.c.verification_status == "disputed",
                    float(sp.get("verified_boost_disputed", _vf["verified_boost_disputed"])),
                ),
                else_=1.0,
            ).label("verification_boost")

        if _score_formula == 1:
            # -- A50 UNIFIED formula: relevance-dominant, bounded additive, query-gated --
            # score = similarity (dominant) + small ADDITIVE, GATED nudges, then x status.
            # A nudge can reorder within a relevance band but never override a real
            # relevance gap. Drops the 0.15·weight floor (A46) and popularity
            # recall_boost (A41). Weights are small so |Σ nudges| stays well below the
            # similarity spread; tune via the offline calibration harness before default-on.
            # Freshness is GATED to temporal queries (temporal_window set) — an always-on
            # recency term is what hurt non-temporal recall in the legacy stack.
            _V2_W_FRESH = 0.10  # recency nudge (gated to temporal queries)
            _V2_W_DATE = 0.10  # date-window nudge (date_range_boost is 1.0 off-query -> term 0)
            _V2_W_ENTITY = 0.10  # entity/graph nudge (entity_boost is 1.0 when absent -> term 0)
            _V2_W_STALE = 0.20  # staleness penalty (currency_factor is 1.0 when current -> term 0)
            _recency_gate = 1.0 if temporal_window is not None else 0.0
            score = (
                similarity
                + _V2_W_FRESH * _recency_gate * (freshness - _freshness_floor)
                + _V2_W_DATE * (date_range_boost - 1.0)
                + _V2_W_ENTITY * (entity_boost - 1.0)
                - _V2_W_STALE * (1.0 - currency_factor)
            ) * status_penalty
            if verification_boost is not None:
                score = score * verification_boost
            score = score.label("score")
        else:
            # -- LEGACY formula: multiplicative boost stack (unchanged) --
            score = (
                base_score
                * freshness
                * entity_boost
                * recall_boost_expr
                * temporal_boost
                * date_range_boost
                * currency_factor
                * status_penalty
            )
            if verification_boost is not None:
                score = score * verification_boost
            score = score.label("score")

        # -- Branch layer: candidate selection over the scored ingredients --
        # The select list is the same column contract the outer query and
        # ``SearchDiagnostic.all_candidates`` have consumed since CAURA-722:
        # every factor ``score`` is built from is named here, and naming one is
        # now free — each is a CASE/arithmetic over ingredient columns, with
        # the heavy primitives already paid exactly once in the CTE below the
        # fence. (CAURA-722 originally priced the ``fts_score`` projection at
        # one extra ``ts_rank_cd`` render; the two-layer split retired that
        # cost, and the ratchet constants in test_fts_score_single_render
        # moved down with it.)
        #
        # Both union branches derive from this statement, so they stay
        # column-compatible. Dedup behaviour is unchanged too: the factors are
        # deterministic per ``mem_id``, so rows that collapsed before still
        # collapse.
        scored_stmt = select(
            ing.c.mem_id,
            score,
            similarity,
            ing.c.vec_sim,
            ing.c.fts_match,
            ing.c.has_embedding,
            status_penalty,
            ing.c.fts_score,
            freshness,
            entity_boost,
            recall_boost_expr,
            temporal_boost,
        )
        if verification_boost is not None:
            scored_stmt = scored_stmt.add_columns(verification_boost)

        if _candidate_pool_size > 0:
            # A49: select the candidate POOL by semantic relevance (``similarity``)
            # rather than the boost-distorted ``score``, so boost-demoted-but-strong
            # matches survive the LIMIT and reach the ranking/rerank (A50) stage. The
            # outer query below still orders the surfaced pool by ``score`` and
            # PostFilterResults trims to the caller's top_k — so with A49 alone this
            # only *widens/relevance-selects the pool*, it does not reorder the final
            # result; the reorder is A50. Off (0) by default → unchanged behaviour.
            main_stmt = scored_stmt.order_by(similarity.desc(), ing.c.created_at.desc()).limit(
                _candidate_pool_size
            )
        else:
            # The LIMIT is the ``top_k`` PARAMETER, deliberately — never a
            # ``top_k`` inside ``search_params``. It used to be
            # ``sp.get("top_k", top_k)``, and core-api's pipeline builder put the
            # caller's unmultiplied top_k in there while passing the overfetched
            # value as the parameter, so this LIMIT was the unmultiplied one and
            # SEARCH_OVERFETCH_FACTOR was inert on the active search path —
            # measured at LIMIT 3 for top_k=3, factor=2, leaving PostFilterResults
            # with no headroom to drop a sub-threshold row without starving the
            # result set. Ignoring a nested one is also the skew-safe direction:
            # an older core-api that still sends it gets the wider window it
            # always meant to ask for.
            main_stmt = scored_stmt.order_by(score.desc(), ing.c.created_at.desc()).limit(top_k)

        # Reserve candidate slots for full-text matches.
        #
        # A lexical hit can score below enough strong vector-only candidates to
        # miss the LIMIT above. That is fatal because core-api can only reserve
        # rows storage returns. With lexical scoring enabled, reserve any FTS match;
        # otherwise preserve #687's narrower NULL-embedding fallback only.
        #
        # The dedicated branch is separately capped and the outer ORDER BY keeps
        # every row at its true score, so this changes candidate admission rather
        # than the ranking formula. Its filter reads the ``fts_match`` /
        # ``has_embedding`` ingredient columns — over the materialised CTE, not
        # a second GIN probe of ``memories``.
        if _FTS_RESERVED_CANDIDATES > 0 and query and query.strip():
            reserve_filter = (
                ing.c.fts_match if _fts_weight > 0.0 else and_(~ing.c.has_embedding, ing.c.fts_match)
            )
            reserved_stmt = (
                scored_stmt.where(reserve_filter)
                .order_by(ing.c.fts_score.desc(), ing.c.created_at.desc())
                .limit(_FTS_RESERVED_CANDIDATES)
            )
            # Each operand is wrapped in its own subquery so its ORDER BY/LIMIT is
            # applied BEFORE the union, not hoisted to the compound statement — the
            # main branch must stay byte-identical to the un-reserved query.
            scored_cte = select(main_stmt.subquery()).union(select(reserved_stmt.subquery())).cte("scored")
        else:
            scored_cte = main_stmt.cte("scored")

        # -- Outer query: JOIN Memory; entity links follow in a keyed query --
        # M-112: one row per memory, without the two large columns the route
        # drops (it serialises ``MEMORY_LIST_FIELDS``). A LEFT JOIN on the links
        # repeated each memory's row, vector and tsvector included, once per link.
        # ``pool_arms`` (D12 provenance) exists only in ann-mode; the default
        # path selects a typed NULL so the row shape is identical either way
        # and the route serialises one contract.
        pool_arms_col = pool_cte.c.arms.label("pool_arms") if use_ann_pool else null().label("pool_arms")
        verification_cols = [scored_cte.c.verification_boost] if verification_boost is not None else []
        stmt = (
            select(
                Memory,
                scored_cte.c.score,
                scored_cte.c.similarity,
                scored_cte.c.vec_sim,
                scored_cte.c.fts_match,
                scored_cte.c.has_embedding,
                scored_cte.c.status_penalty,
                # CAURA-722 — see the CTE select list above.
                scored_cte.c.fts_score,
                scored_cte.c.freshness,
                scored_cte.c.entity_boost,
                scored_cte.c.recall_boost,
                scored_cte.c.temporal_boost,
                pool_arms_col,
                *verification_cols,
                *_AUTHOR_COLUMNS,
            )
            .join(scored_cte, Memory.id == scored_cte.c.mem_id)
            .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
            .order_by(scored_cte.c.score.desc(), Memory.created_at.desc())
            .options(*_without_vectors())
        )
        if use_ann_pool:
            stmt = stmt.outerjoin(pool_cte, Memory.id == pool_cte.c.id)

        # db_ms captures only pool wait + SQL round-trip; materialise rows
        # inside the session (they hold lazy-load handles), then drop the
        # Python-side grouping outside the measured block so OrderedDict
        # work doesn't inflate the DB timing signal.
        from core_storage_api.config import settings as _search_settings

        _statement_timeout_ms = _search_settings.scored_search_statement_timeout_ms
        with db_measure():
            async with get_read_session() as session:
                if _statement_timeout_ms:
                    # Cap this search's transaction, with the same SET LOCAL
                    # mechanism as the ANN GUCs below, so a search whose caller
                    # has given up stops instead of running on. The route maps
                    # the cancellation to 504. See
                    # Settings.scored_search_statement_timeout_ms.
                    await session.execute(
                        select(func.set_config("statement_timeout", f"{_statement_timeout_ms}ms", True))
                    )
                if use_ann_pool:
                    # Pin the ANN arm's scan behaviour for THIS statement only.
                    # ``set_config(..., is_local => true)`` is SET LOCAL —
                    # scoped to the transaction the session's autobegin opened
                    # with this first execute, and reset at commit/rollback on
                    # session close, so nothing leaks to the next checkout of
                    # the pooled connection.
                    #
                    # This RELIES on the reader engine being transactional:
                    # ``_build_engine`` sets no ``isolation_level``, so the
                    # session autobegins one transaction spanning all of its
                    # executes. Were the reader engine ever flipped to
                    # AUTOCOMMIT (per-statement transactions), SET LOCAL would
                    # evaporate before the main statement and the pool would
                    # silently lose its scan guarantees — two tests pin this:
                    # test_ann_pool_behavior::test_read_session_preserves_set_local_across_executes
                    # (the session property itself) and
                    # ::test_real_search_path_has_gucs_live_at_statement_time
                    # (this very code path, observed mid-flight).
                    #
                    # ``ef_search`` must be >= the arm's LIMIT for a one-pass
                    # scan (pgvector clamps the GUC to [1, 1000]);
                    # ``iterative_scan=relaxed_order`` keeps the scan walking
                    # past ef_search until the LIMIT is satisfied when the
                    # row_filters discard candidates — the multi-tenant case,
                    # where a small tenant's rows are sparse in a shared
                    # index. Bounded by pgvector's hnsw.max_scan_tuples
                    # (default 20k), so a pathological filter degrades to an
                    # under-filled pool, never an unbounded crawl.
                    #
                    # Set via set_config() rather than SET LOCAL because
                    # utility statements can't take bind parameters.
                    _ef_search = min(max(_ann_pool_size, _ANN_EF_SEARCH_FLOOR), 1000)
                    await session.execute(select(func.set_config("hnsw.ef_search", str(_ef_search), True)))
                    await session.execute(
                        select(func.set_config("hnsw.iterative_scan", "relaxed_order", True))
                    )
                result = await session.execute(stmt)
                rows = result.all()
                hit_ids = [row.Memory.id for row in rows]
                links_stmt = select(MemoryEntityLink).where(MemoryEntityLink.memory_id.in_(hit_ids))
                links = (await session.execute(links_stmt)).scalars().all() if hit_ids else []

        grouped: OrderedDict[UUID, SimpleNamespace] = OrderedDict()
        for row in rows:
            mid = row.Memory.id
            if mid not in grouped:
                row.Memory.agent_display_name = row.agent_display_name
                row.Memory.agent_trust_level = row.agent_trust_level
                grouped[mid] = SimpleNamespace(
                    Memory=row.Memory,
                    score=row.score,
                    similarity=row.similarity,
                    vec_sim=row.vec_sim,
                    fts_match=row.fts_match,
                    has_embedding=row.has_embedding,
                    status_penalty=row.status_penalty,
                    # CAURA-722 — see the CTE select list above.
                    fts_score=row.fts_score,
                    freshness=row.freshness,
                    entity_boost=row.entity_boost,
                    recall_boost=row.recall_boost,
                    temporal_boost=row.temporal_boost,
                    # EC-19: None while the boost is off — not applied, not 1.0.
                    verification_boost=getattr(row, "verification_boost", None),
                    pool_arms=row.pool_arms,
                    entity_links=[],
                )
        for link in links:
            grouped[link.memory_id].entity_links.append({"entity_id": link.entity_id, "role": link.role})
        if use_ann_pool and len(grouped) < top_k:
            # The pool admitted fewer distinct rows than the caller asked for —
            # either the tenant slice is simply small (benign) or the arms are
            # under-sized for this workload. Ops greps this against the shadow
            # compare lines to tell which.
            logger.info(
                "ann_pool: pooled search under-filled (%d rows < top_k=%d, tenant=%s)",
                len(grouped),
                top_k,
                tenant_id,
            )
        return list(grouped.values())

    # ------------------------------------------------------------------
    # C-1b) Explain which scored-search filter removes one memory (EC-06)
    # ------------------------------------------------------------------

    async def memory_explain_filters(
        self,
        memory_id: UUID,
        tenant_id: str,
        query: str,
        *,
        fleet_ids: list[str] | None = None,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        filter_agent_id: str | None = None,
        memory_type_filter: str | None = None,
        status_filter: str | None = None,
        valid_at: datetime | None = None,
        readable_tenant_ids: list[str] | None = None,
        history_query: bool = False,
        strict_fleet_scoping: bool = False,
        verified_only: bool = False,
        baton_id: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate every scored-search row filter against ONE memory.

        Takes the same filter arguments ``memory_scored_search`` does and builds
        its predicates with the same ``_scored_search_row_filters``, then
        projects each predicate as a boolean column over the single row instead
        of AND-ing them into a WHERE. The answer is therefore what the search
        itself would have decided for this row, filter by filter, in the order
        the search applies them.

        The row is looked up by id ALONE, deliberately: the tenant predicate is
        one of the checks being explained. Callers outside the admin surface
        must not repeat a cross-tenant row's fields back (core-api collapses a
        failed ``tenant_scope`` into "not found").

        ``COALESCE(..., false)`` because a predicate can be NULL (``fleet_id IN
        (...)`` on a NULL fleet), and a WHERE drops NULL exactly as it drops
        false, so false is what the search saw.
        """
        if valid_at is not None and valid_at.tzinfo is None:
            valid_at = valid_at.replace(tzinfo=UTC)
        ts_query = func.plainto_tsquery("english", query)
        named = _scored_search_row_filters(
            tenant_id=tenant_id,
            readable_tenant_ids=readable_tenant_ids,
            fts_guard=_fts_guard_clause(query, ts_query),
            successor_fts=_successor_fts_clause(
                query, ts_query, tenant_id=tenant_id, readable_tenant_ids=readable_tenant_ids
            ),
            fleet_ids=fleet_ids,
            strict_fleet_scoping=strict_fleet_scoping,
            caller_agent_id=caller_agent_id,
            caller_tenant_id=caller_tenant_id,
            filter_agent_id=filter_agent_id,
            memory_type_filter=memory_type_filter,
            status_filter=status_filter,
            history_query=history_query,
            valid_at=valid_at,
            verified_only=verified_only,
            baton_id=baton_id,
        )
        check_cols = [func.coalesce(pred, false()).label(f"chk_{i}") for i, (_, pred) in enumerate(named)]
        stmt = select(
            Memory.tenant_id,
            Memory.fleet_id,
            Memory.agent_id,
            Memory.visibility,
            Memory.status,
            Memory.memory_type,
            Memory.verification_status,
            Memory.deleted_at,
            Memory.ts_valid_start,
            Memory.embedding.is_not(None).label("has_embedding"),
            *check_cols,
        ).where(Memory.id == memory_id)
        async with get_read_session() as session:
            row = (await session.execute(stmt)).first()
        if row is None:
            return {"exists": False, "checks": []}
        m = row._mapping
        return {
            "exists": True,
            "checks": [{"filter": name, "passed": bool(m[f"chk_{i}"])} for i, (name, _) in enumerate(named)],
            "memory": {
                "tenant_id": m["tenant_id"],
                "fleet_id": m["fleet_id"],
                "agent_id": m["agent_id"],
                "visibility": m["visibility"],
                "status": m["status"],
                "memory_type": m["memory_type"],
                "verification_status": m["verification_status"],
                "deleted": m["deleted_at"] is not None,
                "ts_valid_start": m["ts_valid_start"].isoformat() if m["ts_valid_start"] else None,
                "has_embedding": bool(m["has_embedding"]),
            },
        }

    # ------------------------------------------------------------------
    # C-2) Load specific memories by ID (ENTITY_LOOKUP short-circuit)
    # ------------------------------------------------------------------

    async def memory_load_by_ids(
        self,
        memory_ids: list[UUID],
        tenant_id: str,
        *,
        fleet_ids: list[str] | None = None,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        filter_agent_id: str | None = None,
        memory_type_filter: str | None = None,
        status_filter: str | None = None,
        valid_at: datetime | None = None,
        readable_tenant_ids: list[str] | None = None,
        strict_fleet_scoping: bool = False,
        verified_only: bool = False,
        baton_id: str | None = None,
        query: str | None = None,
    ) -> list[Memory]:
        """Load memories by ID with visibility/fleet/agent filters applied.

        Used by the ENTITY_LOOKUP short-circuit in ``ClassifyQuery._collect_memories``,
        which already chose the specific memory IDs based on entity graph
        expansion and just needs them loaded — no vector cosine, no FTS,
        no freshness scoring.

        No server-side ``top_k`` LIMIT: the caller has already capped the
        ID set at ``GRAPH_MAX_BOOSTED_MEMORIES`` (=50) and will apply the
        user-facing ``top_k`` AFTER sorting by hop-distance boost. A SQL
        LIMIT here would return an arbitrary subset (no ORDER BY in this
        query) and silently discard high-boost rows before the sort.

        CAURA-687: the short-circuit previously POSTed to ``/memories/
        scored-search`` with a ``memory_ids`` key + ``entity_lookup: True``
        flag the route never read, so storage hard-indexed ``body["embedding"]``
        and 500'd. The broad except at classify_query.py:123 swallowed it,
        and the path silently fell through to keyword/semantic.

        Filter semantics MUST match ``memory_scored_search`` exactly so the
        short-circuit and the scored-search fallthrough surface identical
        rows when given the same filter args. Any drift is a cross-tenant
        leak risk — keep these two WHERE-clause blocks in sync.
        """
        if not memory_ids:
            return []
        async with get_read_session() as session:
            stmt = (
                select(Memory, *_AUTHOR_COLUMNS)
                .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
                .options(*_without_vectors())
                .where(
                    Memory.id.in_(memory_ids),
                    Memory.tenant_id.in_(readable_tenant_ids)
                    if readable_tenant_ids
                    else Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
            )
            if fleet_ids:
                stmt = stmt.where(_fleet_scope_clause(Memory, fleet_ids, strict=strict_fleet_scoping))
            stmt = stmt.where(_visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id))
            if filter_agent_id:
                stmt = stmt.where(Memory.agent_id == filter_agent_id)
            if memory_type_filter:
                stmt = stmt.where(Memory.memory_type == memory_type_filter)
            if verified_only:
                stmt = stmt.where(_verified_clause())
            if baton_id:
                stmt = stmt.where(_baton_clause(baton_id))
            if status_filter:
                stmt = stmt.where(Memory.status == status_filter)
            elif query and query.strip():
                # Same rule as the scored path's ``status_superseded`` filter, so
                # the short-circuit and the fallthrough agree: ``outdated`` and
                # ``archived`` are excluded, and a ``conflicted`` row is kept only
                # when it is a lexical match for the query AND the row that
                # superseded it is not. Keeping every conflicted row here (the previous rule,
                # below) served the stale side of most corrections whenever the
                # query happened to take this route: a present-state question
                # names the subject both rows share, so every row is "about the
                # entity". A query that names the old row specifically (Wayne
                # #0000 vs a successor about #0704) still gets it.
                ts_query = func.plainto_tsquery("english", query)
                stmt = stmt.where(
                    or_(
                        Memory.status.notin_(("outdated", "conflicted", "archived")),
                        and_(
                            Memory.status == "conflicted",
                            _fts_guard_clause(query, ts_query),
                            ~_successor_fts_clause(
                                query, ts_query, tenant_id=tenant_id, readable_tenant_ids=readable_tenant_ids
                            ),
                        ),
                    )
                )
            else:
                # No query text (a core-api older than the query forwarding, or a
                # caller with none): the previous rule. These ids are scoped to
                # the entities the query resolved to, so ``conflicted`` rows are
                # kept and only ``outdated`` and ``archived`` (shelved, or merged
                # into a crystallized row) are excluded; load_and_serialize still
                # injects the supersedes successor so both sides remain visible.
                stmt = stmt.where(Memory.status.notin_(("outdated", "archived")))
            if valid_at:
                # Day-granular, as scored_search compares (same-day-later
                # memories pass). End side is intentionally NOT a hard filter —
                # see scored_search currency_factor.
                stmt = stmt.where(_started_by(valid_at))
            return _attach_author((await session.execute(stmt)).all())

    # ------------------------------------------------------------------
    # D-0) Supersedes chain: find successor memories
    # ------------------------------------------------------------------

    async def memory_find_by_supersedes_id(
        self,
        tenant_id: str,
        supersedes_id: UUID,
    ) -> list[Memory]:
        """Rows whose ``supersedes_id`` points AT the given memory.

        A53 — retraction-shaped, deliberately NOT ``memory_find_successors``.
        That one is search-shaped: it filters ``status IN (active, confirmed)``
        and applies fleet/visibility/agent scoping, because its job is to show a
        caller the correction they are allowed to see. Retraction has the
        opposite need — it must find the row that OWNS the chain edge whatever
        state that row is in, or the edge is silently left dangling and the
        flipped verdict can never be undone.

        Tenant-scoped (the one filter that is a boundary, not a preference) and
        excludes soft-deleted rows. Returns every match so the caller can refuse
        to act on an ambiguous chain rather than picking one arbitrarily.
        """
        async with get_session() as session:
            stmt = select(Memory).where(
                Memory.tenant_id == tenant_id,
                Memory.supersedes_id == supersedes_id,
                Memory.deleted_at.is_(None),
            )
            return list((await session.execute(stmt)).scalars().all())

    async def memory_find_children_by_parent_id(
        self,
        tenant_id: str,
        parent_id: str,
    ) -> list[Memory]:
        """Live rows derived from ``parent_id`` via ``metadata.parent_memory_id``.

        H-10. Governance remediation lands on the PARENT — the row the enriched
        event names — but on a deferred deployment the auto-chunk children were
        already committed before any verdict existed. Without this the drop
        reached one row and left N carrying the same content live and
        team-visible, permanently: children are never enriched, so nothing
        revisits them.

        Filtered on the JSON key rather than a column because that is where the
        link lives — ``parent_memory_id`` has only ever been written into child
        metadata. A column would be better and is not what production rows
        carry, so the fix has to read what is actually there. Migration 058
        indexes the key (``derived_rows_where``).

        Tenant-scoped, which is the filter that is a boundary rather than a
        preference; ``deleted_at IS NULL`` because a row already gone needs no
        second remediation. No visibility or status scoping: remediation must
        reach every derived row whatever state it is in, the same reasoning
        ``memory_find_by_supersedes_id`` above records for retraction.
        """
        async with get_session() as session:
            stmt = select(Memory).where(*derived_rows_where(tenant_id, [parent_id]))
            return list((await session.execute(stmt)).scalars().all())

    async def memory_find_successors(
        self,
        supersedes_ids: list[UUID],
        tenant_id: str,
        *,
        fleet_ids: list[str] | None = None,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        filter_agent_id: str | None = None,
        memory_type_filter: str | None = None,
        valid_at: datetime | None = None,
        strict_fleet_scoping: bool = False,
        readable_tenant_ids: list[str] | None = None,
        verified_only: bool = False,
        baton_id: str | None = None,
    ) -> list[tuple[Memory, UUID]]:
        """Find the active/confirmed memories that replaced the given ones, each
        with the id of the one it replaced.

        A chain edge's winner names its loser in ``supersedes_id``. A
        contradiction's further losers have no edge, so the winner their
        ``memory_conflicts`` record names is found too (M-34), in the same scope.

        Visible as the scored search's rows are (L-43): in every readable
        tenant, valid from ``valid_at``'s day or earlier, and with no hard
        filter on ``ts_valid_end``, which scored search only discounts. The
        stale rows that search returns are corrected only if their successors
        are found by the same rules; a stricter lookup found none, and the
        stale claim surfaced as if no correction existed. On the replica, as
        the search it serves (L-190).
        """
        scope: list[ColumnElement[bool]] = [
            (
                Memory.tenant_id.in_(readable_tenant_ids)
                if readable_tenant_ids
                else Memory.tenant_id == tenant_id
            ),
            Memory.status.in_(("active", "confirmed")),
            Memory.deleted_at.is_(None),
            _visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id),
        ]
        if fleet_ids:
            scope.append(_fleet_scope_clause(Memory, fleet_ids, strict=strict_fleet_scoping))
        if filter_agent_id:
            scope.append(Memory.agent_id == filter_agent_id)
        if memory_type_filter:
            scope.append(Memory.memory_type == memory_type_filter)
        if verified_only:
            scope.append(_verified_clause())
        if baton_id:
            scope.append(_baton_clause(baton_id))
        if valid_at:
            scope.append(_started_by(valid_at))
        async with get_read_session() as session:
            edges = await session.execute(
                select(Memory, *_AUTHOR_COLUMNS)
                .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
                .options(*_without_vectors())
                .where(Memory.supersedes_id.in_(supersedes_ids), *scope)
            )
            found: list[tuple[Memory, UUID]] = [
                (m, m.supersedes_id) for m in _attach_author(edges.all()) if m.supersedes_id
            ]
            winners = _recorded_winners(
                supersedes_ids, tenant_id, *scope, readable_tenant_ids=readable_tenant_ids
            )
            for stmt in winners:
                named = (
                    stmt.add_columns(*_AUTHOR_COLUMNS)
                    .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
                    .options(*_without_vectors())
                )
                rows = (await session.execute(named)).all()
                memories = _attach_author((row[0], *row[2:]) for row in rows)
                found.extend(zip(memories, (row[1] for row in rows), strict=True))
        return found

    # ------------------------------------------------------------------
    # D) Contradiction detection
    # ------------------------------------------------------------------

    async def memory_find_entity_overlap_candidates(
        self,
        memory_id: UUID,
        tenant_id: str,
        fleet_id: str | None = None,
        visibility: str = "scope_team",
        limit: int = CONTRADICTION_CANDIDATE_MAX,
        include_supersedes: bool = False,
        agent_id: str | None = None,
    ) -> list[Memory]:
        """Find active memories sharing entities with the given memory by entity name.

        Joins through Entity.canonical_name to find overlap. Candidates are
        scoped to the memory's fleet, and a memory with no fleet (``None`` or
        ``''``) meets fleet-less rows only, as in the RDF and semantic finders
        (L-147). ``visibility`` scopes candidates to the writer's visibility
        tier so a scope_org write can't be linked into a scope_team chain (and
        vice versa).

        ``include_supersedes`` (A4 #11): when True, also return the
        ``conflicted`` row that ``memory_id``'s chain points at — i.e.
        the candidate Path A retracted FOR this memory. Path C uses
        this to re-judge Path A's verdict (A4 #13).

        Filter direction: a row M is included via this branch iff
        ``M.status == 'conflicted'`` AND
        ``memory_id``'s ``supersedes_id`` field equals ``M.id``. This
        matches Path A's chain shape — the *newer/active* row carries
        ``supersedes_id`` pointing back at the *older/conflicted* row;
        the conflicted row itself has ``supersedes_id=NULL``.

        The original A4 #11 (PR #185) used ``Memory.supersedes_id ==
        memory_id`` instead, which was structurally inverted — it
        looked for "conflicted rows pointing at me" but Path A leaves
        the conflicted row's ``supersedes_id`` as NULL. That filter
        matched zero production rows. See
        ``flow-debug-contradiction-chain-shape`` memory for the
        investigation that surfaced it.

        Default ``False`` preserves the back-compat behaviour for every
        existing caller.
        """
        from core_storage_api.config import settings as _overlap_settings

        _statement_timeout_ms = _overlap_settings.entity_overlap_statement_timeout_ms
        async with get_session() as session:
            if _statement_timeout_ms:
                # SET LOCAL on this transaction, as scored search does, so a
                # query whose caller has given up stops instead of holding a
                # read-pool backend. The route maps the cancellation to 504.
                # See Settings.entity_overlap_statement_timeout_ms.
                await session.execute(
                    select(func.set_config("statement_timeout", f"{_statement_timeout_ms}ms", True))
                )
            # Scope the seed as well as the candidates: a foreign seed must
            # not reveal entity-name overlap or a supersedes chain.
            new_mel = MemoryEntityLink.__table__.alias("new_mel")
            new_ent = Entity.__table__.alias("new_ent")
            seed_memory = Memory.__table__.alias("seed_memory")
            new_entity_names = (
                select(func.lower(new_ent.c.canonical_name))
                .select_from(
                    new_mel.join(new_ent, new_mel.c.entity_id == new_ent.c.id).join(
                        seed_memory, new_mel.c.memory_id == seed_memory.c.id
                    )
                )
                .where(seed_memory.c.id == memory_id, seed_memory.c.tenant_id == tenant_id)
                .subquery()
            )

            # Find other memories whose entities share canonical names
            other_mel = MemoryEntityLink.__table__.alias("other_mel")
            other_ent = Entity.__table__.alias("other_ent")

            if include_supersedes:
                # Subquery: the supersedes_id field on the query target
                # memory itself. If non-NULL, it points at the row Path A
                # marked conflicted on this memory's behalf.
                target_supersedes = (
                    select(seed_memory.c.supersedes_id)
                    .where(seed_memory.c.id == memory_id, seed_memory.c.tenant_id == tenant_id)
                    .scalar_subquery()
                )
                status_filter = or_(
                    Memory.status.in_(("active", "confirmed", "pending")),
                    and_(
                        Memory.status == "conflicted",
                        Memory.id == target_supersedes,
                    ),
                )
            else:
                status_filter = Memory.status.in_(("active", "confirmed", "pending"))

            stmt = (
                select(
                    Memory,
                    func.count(func.distinct(other_ent.c.canonical_name)).label("shared"),
                )
                .select_from(
                    Memory.__table__.join(other_mel, other_mel.c.memory_id == Memory.id).join(
                        other_ent, other_mel.c.entity_id == other_ent.c.id
                    )
                )
                .where(
                    func.lower(other_ent.c.canonical_name).in_(select(new_entity_names)),
                    # Where the plan starts rests on this. Without it, finding
                    # the seed's names meant scanning every tenant's entities
                    # (no index leads with the name), so on a large table the
                    # planner walked this tenant's memories and all their links
                    # instead: on 2026-11-18, 90k memories and 282k links for 31
                    # matching rows, 23s on the read pool. With it, an index
                    # leading with tenant_id (ix_entities_tenant_id, or
                    # uq_entities_tenant_type_name_fleet where 001's is absent)
                    # finds the names, and the plan starts from them.
                    #
                    # It drops no legitimate match: every writer of
                    # memory_entity_links requires the memory and the entity to
                    # share a tenant (_owned_link_endpoints, and the
                    # entity-resolution insert's own tenant predicates), so a
                    # link that crosses tenants is historical data, and one is
                    # not a reason to call two memories related.
                    other_ent.c.tenant_id == tenant_id,
                    Memory.tenant_id == tenant_id,
                    Memory.id != memory_id,
                    Memory.deleted_at.is_(None),
                    status_filter,
                    Memory.visibility == visibility,
                    # A54 — ``scope_agent`` means "private to SOME agent", not
                    # "private to THIS agent": the tier predicate alone still
                    # matches a DIFFERENT agent's private rows, which
                    # contradiction then marks outdated/conflicted — a status
                    # write into a row the writer cannot read. Wet-proven, not
                    # theoretical. Pin the owner for that tier.
                    *([Memory.agent_id == agent_id] if visibility == "scope_agent" and agent_id else []),
                    # L-147 — the same fleet grouping as the RDF and semantic
                    # finders. A memory with no fleet used to meet every fleet's
                    # rows here, and Path C then demoted and linked rows of fleets
                    # its writer may not read (M-124).
                    _fleet_scope(Memory.fleet_id, fleet_id),
                )
                .group_by(Memory.id)
                .order_by(func.count(func.distinct(other_ent.c.canonical_name)).desc())
                .limit(limit)
                .options(*_without_vectors())
            )

            result = await session.execute(stmt)
            return [row.Memory for row in result.all()]

    async def memory_find_rdf_conflicts(
        self,
        tenant_id: str,
        subject_entity_id: UUID,
        predicate: str,
        object_value: str,
        memory_id: UUID,
        fleet_id: str | None = None,
        visibility: str | None = None,
        agent_id: str | None = None,
    ) -> list[Memory]:
        async with get_session() as session:
            stmt = (
                select(Memory)
                .options(*_without_vectors())
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status.in_(("active", "confirmed", "pending")),
                    Memory.subject_entity_id == subject_entity_id,
                    # A36 — match every spelling of the SAME attribute, not just
                    # the one this write happened to use. ``status`` and
                    # ``current_status`` are two members of
                    # ``SINGLE_VALUE_PREDICATES`` naming one attribute, and exact
                    # equality meant a subject holding one of each was never
                    # compared: no conflict raised, both rows live, both
                    # unpenalised. Expanded here rather than at write time so
                    # ALREADY-STORED rows are covered and the predicate a caller
                    # reads back is still the one its writer chose. A predicate in
                    # no cluster yields a single-member IN — the same query as the
                    # equality it replaces.
                    func.lower(Memory.predicate).in_(sorted(predicate_cluster(predicate))),
                    # A35 — compare NORMALISED forms. Raw inequality made
                    # "7,500 rpm" and "7500 RPM" look like competing values for the
                    # same attribute and flagged a contradiction that was only a
                    # formatting difference.
                    _normalized_object_sql(Memory.object_value)
                    != _normalized_object_sql(literal(object_value)),
                    Memory.id != memory_id,
                )
            )
            # ``COALESCE`` grouping, as in the dedup gates: NULL and ``''`` are
            # one fleet scope, so a row stored with ``''`` is a candidate for
            # its own peers instead of for nobody.
            stmt = stmt.where(_fleet_scope(Memory.fleet_id, fleet_id))
            # A54 — scope candidates to the writer's visibility tier, mirroring
            # ``memory_find_similar_candidates``. Without this the RDF path could
            # select another agent's ``scope_agent`` row as a conflict candidate
            # and then mark it outdated/conflicted — a write into a row the
            # writer cannot even read, and an inference channel about its
            # contents. Optional so a storage instance running ahead of core-api
            # keeps working; core-api always sends it.
            if visibility:
                stmt = stmt.where(Memory.visibility == visibility)
                # ``visibility == 'scope_agent'`` alone does NOT isolate agents:
                # it only says "private to SOME agent", so two different agents'
                # private rows still match each other. Pin the owner too.
                if visibility == "scope_agent" and agent_id:
                    stmt = stmt.where(Memory.agent_id == agent_id)

            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def memory_find_similar_candidates(
        self,
        tenant_id: str,
        fleet_id: str | None,
        embedding: list[float],
        memory_id: UUID,
        visibility: str = "scope_team",
        threshold: float = CONTRADICTION_SIMILARITY_THRESHOLD,
        limit: int = CONTRADICTION_CANDIDATE_MAX,
        agent_id: str | None = None,
    ) -> list[Memory]:
        async with get_session() as session:
            distance = Memory.embedding.cosine_distance(embedding)
            nearest = (
                select(Memory.id, distance.label("distance"))
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status.in_(("active", "confirmed", "pending")),
                    Memory.embedding.is_not(None),
                    Memory.id != memory_id,
                )
                .order_by(distance)
                .limit(limit)
            )

            # Same fleet grouping as ``memory_find_rdf_conflicts`` above.
            nearest = nearest.where(_fleet_scope(Memory.fleet_id, fleet_id))

            nearest = nearest.where(Memory.visibility == visibility)
            # A54 — ``scope_agent`` means "private to SOME agent", not "private
            # to THIS agent": the tier predicate alone still matches a DIFFERENT
            # agent's private rows, which contradiction then marks
            # outdated/conflicted — a status write into a row the writer cannot
            # read. Wet-proven, not theoretical. Pin the owner for that tier.
            if visibility == "scope_agent" and agent_id:
                nearest = nearest.where(Memory.agent_id == agent_id)

            # The threshold applies to the nearest rows, outside the scan; see
            # ``_scan_past_other_tenants``.
            found = nearest.subquery()
            stmt = (
                select(Memory)
                .join(found, Memory.id == found.c.id)
                .where((1.0 - found.c.distance) >= threshold)
                .order_by(found.c.distance)
                .options(*_without_vectors())
            )
            await _scan_past_other_tenants(session)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    # ------------------------------------------------------------------
    # E) Lifecycle batch
    # ------------------------------------------------------------------

    async def memory_archive_expired(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        batch_size: int = 500,
    ) -> int:
        """Archive rows whose validity has run out, on the next lifecycle tick.

        TWO columns end a row's life and they are not the same thing.
        ``ts_valid_end`` closes a temporal-validity interval — the fact stopped
        being true. ``expires_at`` is a caller-supplied retention hint — keep
        this until then. Both land a row in ``outdated``.

        ``expires_at`` was accepted, stored and returned for the whole life of
        the product and enforced by nothing: this sweep existed and filtered
        the OTHER column, which is why the gap read as "never enforced" rather
        than "enforced late" (caura#1637).

        This is archival on the next tick, NOT a hard retention control. A row
        stays visible for up to one tick past its ``expires_at``, and callers
        needing a tighter guarantee are asking for a read-time filter, which
        this deliberately is not.

        Every LIVE status is a candidate (``LIVE_MEMORY_STATUSES``), not only
        ``active``. Enrichment writes rows straight in as ``confirmed`` or
        ``pending``, and those are served by recall exactly like ``active``
        ones; a sweep that tested ``status = 'active'`` literally left them
        past their expiry forever — the same literal-``active`` mistake
        ``memory_count_active`` documents. ``archived`` and the contradiction
        outcomes are not live, so a second tick still finds nothing to do.

        The one status writer that leaves ``status_changed_at`` alone (L-142,
        Eldad 2026-10-11). The contradiction signal counts ``outdated`` rows by
        that column, and an expired row is not a contradiction: stamped, every
        expiry would read as a fresh contradiction on the row's run.
        """
        async with get_session() as session:
            params: dict = {
                "tenant_id": tenant_id,
                "batch_size": batch_size,
                "live_statuses": list(LIVE_MEMORY_STATUSES),
            }
            fleet_clause = ""
            if fleet_id:
                fleet_clause = "AND fleet_id = :fleet_id"
                params["fleet_id"] = fleet_id

            result = await session.execute(
                text(f"""
                UPDATE memories SET status = 'outdated'
                WHERE id IN (
                    SELECT id FROM memories
                    WHERE tenant_id = :tenant_id
                      {fleet_clause}
                      AND {_EXPIRED_LIVE_ROWS}
                    LIMIT :batch_size
                )
                RETURNING id
            """),
                params,
            )
            return len(result.all())

    async def memory_archive_stale(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        stale_days: int = 90,
        max_weight: float = 0.3,
        batch_size: int = 500,
    ) -> int:
        async with get_session() as session:
            params: dict = {
                "tenant_id": tenant_id,
                "stale_days": stale_days,
                "max_weight": max_weight,
                "batch_size": batch_size,
            }
            fleet_clause = ""
            if fleet_id:
                fleet_clause = "AND fleet_id = :fleet_id"
                params["fleet_id"] = fleet_id

            result = await session.execute(
                text(f"""
                UPDATE memories SET status = 'archived', status_changed_at = NOW()
                WHERE id IN (
                    SELECT id FROM memories
                    WHERE tenant_id = :tenant_id
                      {fleet_clause}
                      AND created_at < NOW() - INTERVAL '1 day' * :stale_days
                      AND recall_count = 0
                      AND weight < :max_weight
                      AND status = 'active'
                      AND deleted_at IS NULL
                    LIMIT :batch_size
                )
                RETURNING id
            """),
                params,
            )
            return len(result.all())

    async def memory_purge_soft_deleted(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        retention_days: int = MEMORY_RETENTION_MAX_DAYS,
        batch_size: int = 500,
    ) -> int:
        """Hard-delete soft-deleted memories whose ``deleted_at`` is older
        than ``retention_days``. Soft-deletes (CAURA-656) keeps rows
        addressable for a grace period before they're physically removed,
        so a misclick or buggy client can be undone for ``retention_days``
        days. After that window the row is gone for good — including its
        embedding, and its entity links (cascaded by their FK to ``memories.id``).

        The graph mined from the batch goes with it, in the same transaction
        and BEFORE the rows: relations whose evidence is a purged memory, and
        the entities those memories alone kept alive — the
        ``memory_purge_entity_artifacts`` sequence over the whole batch. The
        FKs alone would not do it. ``relations.evidence_memory_id`` is ``ON
        DELETE SET NULL``, which leaves the triple in place with no evidence,
        and a relation with no evidence reads as "nothing memory-derived here"
        to every agent (``filter_relations_by_evidence_visibility``) — so a
        triple mined from a deleted private memory would surface to its
        author's peers exactly because the memory was deleted. Entities have no
        FK to memories at all and would simply stay listed. Done at hard-delete
        time, not at soft delete, so the undo window keeps the graph intact.

        The tenant's recall log and spent replays go too, tenant-wide whatever
        ``fleet_id`` says, and whether or not a memory is due: recall events
        older than ``retention_days`` (their candidates cascade), whose query
        text would otherwise outlive the memories it found, and idempotency
        responses past ``expires_at``, which replay already treats as absent
        (``idempotency_get``). They go after the memories commit, at most
        ``_RETENTION_SWEEP_BATCH`` events or responses per transaction, until a
        batch comes back short: a large backlog (the first run, or a tenant that
        logs every search) is cleared in small commits that keep their progress,
        and a failure there cannot undo the memory purge. The count returned is
        of memories only.
        """
        purged = 0
        async with get_session() as session:
            stmt = (
                select(Memory.id)
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_not(None),
                    Memory.deleted_at < func.now() - timedelta(days=retention_days),
                )
                .limit(batch_size)
            )
            if fleet_id:
                stmt = stmt.where(Memory.fleet_id == fleet_id)
            ids = list((await session.execute(stmt)).scalars().all())
            if ids:
                await self._delete_entity_artifacts(
                    tenant_id,
                    ids,
                    eligibility=Memory.deleted_at.is_not(None),
                    session=session,
                    memories_going=True,
                )
                result = await session.execute(
                    delete(Memory)
                    .where(Memory.tenant_id == tenant_id, Memory.id.in_(ids))
                    .returning(Memory.id)
                )
                purged = len(result.all())
        # The key picks a batch, and the DELETE repeats the predicate, so a row
        # changed meanwhile (a replay key reclaimed) is checked again, not taken.
        sweeps: tuple[tuple[Any, Any, ColumnElement[bool]], ...] = (
            (
                RecallEvent,
                RecallEvent.id,
                and_(
                    RecallEvent.tenant_id == tenant_id,
                    RecallEvent.ts < func.now() - timedelta(days=retention_days),
                ),
            ),
            (
                IdempotencyResponse,
                IdempotencyResponse.idempotency_key,
                and_(
                    IdempotencyResponse.tenant_id == tenant_id, IdempotencyResponse.expires_at <= func.now()
                ),
            ),
        )
        for table, key, expired in sweeps:
            swept = _RETENTION_SWEEP_BATCH
            while swept == _RETENTION_SWEEP_BATCH:
                batch = select(key).where(expired).limit(_RETENTION_SWEEP_BATCH)
                async with get_session() as session:
                    deleted = await session.execute(
                        delete(table)
                        .where(expired, key.in_(batch))
                        .execution_options(synchronize_session=False)
                    )
                swept = deleted.rowcount or 0  # type: ignore[attr-defined]
        return purged

    async def purge_tenant_data(self, tenant_id: str) -> dict[str, int]:
        """Permanently delete EVERY row scoped to ``tenant_id`` across the
        OSS schema — the hard side of organization deletion (CAURA-689).

        Runs in one transaction, children-before-parents, so a foreign key
        never blocks a delete and a mid-purge failure rolls back cleanly.
        Tables without their own ``tenant_id`` (``memory_entity_links``)
        are removed by the CASCADE from ``memories`` / ``entities``;
        ``organization_settings*`` are keyed by ``org_id`` (== tenant id in
        OSS). ``lifecycle_audit`` is intentionally retained as the audit
        trail. Returns per-table deleted counts.

        Idempotent: re-running on an already-purged tenant deletes nothing
        and returns zeros, so a retried org hard-delete is safe.

        The enterprise ``enterprise.*`` rows (org, tenants, keys, …) are
        purged separately by platform-storage-api; this owns the OSS
        ``public.*`` schema only.
        """
        counts: dict[str, int] = {}
        async with get_session() as session:
            # One DELETE per table in the declared children-before-parents
            # order (so a foreign key never blocks a delete) and one rowcount
            # per table (the per-table breakdown is a reported feature). The
            # two groups differ only in the scoping column: most tables carry
            # ``tenant_id``; ``organization_settings*`` carry ``org_id``.
            for tables, column in (
                (_PURGE_TENANT_TABLES, "tenant_id"),
                (_PURGE_ORG_KEYED_TABLES, "org_id"),
            ):
                for table_name in tables:
                    # Schema-qualify (public.) so an irreversible hard-delete
                    # can't be redirected by a non-default search_path.
                    result = await session.execute(
                        text(f"DELETE FROM public.{table_name} WHERE {column} = :tid"),
                        {"tid": tenant_id},
                    )
                    counts[table_name] = result.rowcount  # type: ignore[attr-defined]
        return counts

    async def count_tenant_data(self, tenant_id: str) -> dict[str, int]:
        """Per-table row count for a ``tenant_id`` across the OSS schema
        (CAURA-696). Mirrors ``purge_tenant_data``'s table set + column
        layout so the preview is an accurate forecast of what the
        purge would delete — adding a new table to the purge list
        means adding it here too (one source of truth would be nice
        but the two ops have different read/write modes, so we
        accept the parallel constants and call out the invariant in
        comments on both).

        Cheap, read-only: one ``SELECT count(*)`` per table, all
        keyed off the same indexed ``tenant_id`` / ``org_id``
        columns. Reports zeros for tables with no rows so the caller
        gets the full breakdown without a follow-up round-trip.
        """
        counts: dict[str, int] = {}
        async with get_read_session() as session:
            for tables, column in (
                (_PURGE_TENANT_TABLES, "tenant_id"),
                (_PURGE_ORG_KEYED_TABLES, "org_id"),
            ):
                for table_name in tables:
                    # Schema-qualify (``public.``) for the same reason
                    # ``purge_tenant_data`` does — a non-default
                    # ``search_path`` could otherwise target the wrong
                    # rows / mask drift between preview and purge.
                    result = await session.execute(
                        text(f"SELECT count(*) FROM public.{table_name} WHERE {column} = :tid"),
                        {"tid": tenant_id},
                    )
                    counts[table_name] = int(result.scalar() or 0)
        return counts

    async def purge_fleet_data(self, tenant_id: str, fleet_id: str) -> dict[str, int]:
        """Permanently delete every row scoped to ``(tenant_id, fleet_id)``
        across the fleet-scoped OSS tables — the per-fleet analogue of
        ``purge_tenant_data`` for test-tenant hygiene (run-scoped fleet
        cleanup). Returns per-table deleted counts.

        Runs in one transaction, children-before-parents, so a foreign key
        never blocks a delete and a mid-purge failure rolls back cleanly.
        ``fleet_commands`` has no ``fleet_id`` of its own, so it's deleted by
        the fleet's ``node_id``s first (and counted) before the nodes go;
        ``memory_entity_links`` rides the ON DELETE CASCADE from ``memories`` /
        ``entities``. ``audit_log`` and the tenant-wide settings tables are
        intentionally untouched.

        Idempotent: re-running on an already-purged fleet deletes nothing and
        returns zeros, so a retried teardown is safe.
        """
        counts: dict[str, int] = {}
        async with get_session() as session:
            # ``fleet_commands`` is keyed by ``node_id`` (FK to fleet_nodes),
            # not ``fleet_id`` — resolve the fleet's node ids and delete its
            # commands first so the count is explicit rather than hidden in
            # the fleet_nodes CASCADE below.
            node_ids = list(
                (
                    await session.execute(
                        select(FleetNode.id).where(
                            FleetNode.tenant_id == tenant_id,
                            FleetNode.fleet_id == fleet_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            if node_ids:
                cmd_result = await session.execute(
                    _table(FleetCommand).delete().where(FleetCommand.node_id.in_(node_ids))
                )
                counts["fleet_commands"] = cmd_result.rowcount  # type: ignore[attr-defined]
            else:
                counts["fleet_commands"] = 0

            for table_name in _PURGE_FLEET_TABLES:
                # Schema-qualify (``public.``) so an irreversible hard-delete
                # can't be redirected by a non-default search_path — same
                # defence as ``purge_tenant_data``.
                result = await session.execute(
                    text(f"DELETE FROM public.{table_name} WHERE tenant_id = :tid AND fleet_id = :fid"),
                    {"tid": tenant_id, "fid": fleet_id},
                )
                counts[table_name] = result.rowcount  # type: ignore[attr-defined]
        return counts

    async def set_tenant_suppression(
        self,
        tenant_id: str,
        *,
        action: str,
        updated_by: str | None = None,
        occurred_at: datetime | None = None,
    ) -> dict:
        """Upsert one row in ``public.tenant_suppression`` (CAURA-694).

        ``action='suppress'`` sets ``suppressed_at = now()``;
        ``action='restore'`` clears it. Returns the resulting row so the
        consumer can log the post-state without an extra round-trip.

        Idempotent: a duplicate ``suppress`` keeps the original
        ``suppressed_at`` (we DO NOT overwrite — the first suppression
        time is the meaningful one) but still bumps ``updated_at`` /
        ``updated_by``. A duplicate ``restore`` is a no-op-shaped
        update that still leaves the row in the ``live`` state.

        Last writer wins BY EVENT TIME, not by arrival. ``occurred_at`` is
        when the publisher made the decision; it is stored in
        ``updated_at`` (``now()`` when the caller has none), and an upsert
        whose time is OLDER than the stored one changes nothing. Pub/Sub
        delivers at least once and in no particular order, so without this
        a redelivered or dead-letter-replayed ``restore`` landing after a
        newer ``suppress`` un-suppressed the org. An equal time applies, so
        a plain redelivery of the latest event stays idempotent. A skipped
        upsert returns the stored row with ``applied=False``.
        """
        if action not in {"suppress", "restore"}:
            raise ValueError(f"unknown suppression action: {action!r}")
        params = {"tid": tenant_id, "who": updated_by, "at": occurred_at}
        async with get_session() as session:
            if action == "suppress":
                # ON CONFLICT: keep the original suppressed_at (first one
                # wins) so we record WHEN the suppression actually began,
                # not the latest re-publish of the same decision.
                result = await session.execute(
                    text("""
                        INSERT INTO public.tenant_suppression
                            (tenant_id, suppressed_at, updated_at, updated_by)
                        VALUES (:tid, now(), COALESCE(CAST(:at AS timestamptz), now()), :who)
                        ON CONFLICT (tenant_id) DO UPDATE
                          SET suppressed_at = COALESCE(
                                public.tenant_suppression.suppressed_at,
                                EXCLUDED.suppressed_at
                              ),
                              updated_at = EXCLUDED.updated_at,
                              updated_by = EXCLUDED.updated_by
                          WHERE public.tenant_suppression.updated_at <= EXCLUDED.updated_at
                        RETURNING tenant_id, suppressed_at, updated_at, updated_by
                    """),
                    params,
                )
            else:  # restore
                result = await session.execute(
                    text("""
                        INSERT INTO public.tenant_suppression
                            (tenant_id, suppressed_at, updated_at, updated_by)
                        VALUES (:tid, NULL, COALESCE(CAST(:at AS timestamptz), now()), :who)
                        ON CONFLICT (tenant_id) DO UPDATE
                          SET suppressed_at = NULL,
                              updated_at = EXCLUDED.updated_at,
                              updated_by = EXCLUDED.updated_by
                          WHERE public.tenant_suppression.updated_at <= EXCLUDED.updated_at
                        RETURNING tenant_id, suppressed_at, updated_at, updated_by
                    """),
                    params,
                )
            row = result.mappings().one_or_none()
            if row is not None:
                return {**dict(row), "applied": True}
            # The WHERE refused a stale event: report what is stored.
            current = await session.execute(
                text(
                    "SELECT tenant_id, suppressed_at, updated_at, updated_by "
                    "FROM public.tenant_suppression WHERE tenant_id = :tid"
                ),
                {"tid": tenant_id},
            )
            return {**dict(current.mappings().one()), "applied": False}

    async def is_tenant_suppressed(self, tenant_id: str) -> bool:
        """Boundary-guard primitive used by core-api auth (CAURA-694).

        Returns ``True`` iff a row exists with ``suppressed_at IS NOT
        NULL``. A missing row (never touched by the lifecycle) is the
        same as "live" — that's the standalone-OSS and pre-CAURA-694
        deployment shape. Hot path: one indexed PK lookup per
        authenticated request.

        Read from the primary, where a suppression lands: a replica that has not
        caught up would keep a just-suppressed tenant working for as long as it
        lags. One indexed row, so the read split loses little.
        """
        async with get_session() as session:
            result = await session.execute(
                text(
                    "SELECT 1 FROM public.tenant_suppression "
                    "WHERE tenant_id = :tid AND suppressed_at IS NOT NULL"
                ),
                {"tid": tenant_id},
            )
            return result.first() is not None

    async def memory_count_active(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        status: str | None = None,
        exclude_scope_agent: bool = False,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
    ) -> int:
        """Count live (non-deleted) memories for a tenant, optionally a fleet.

        ``status=None`` counts the whole live set (``LIVE_MEMORY_STATUSES``),
        matching what the sibling dedup/successor queries treat as live. It
        used to test ``status == "active"`` literally, which silently returned
        0 for tenants whose rows enrichment had promoted to ``confirmed`` /
        ``pending``. Pass an explicit ``status`` to count exactly that one.

        ``exclude_scope_agent`` turns on visibility scoping and
        ``caller_agent_id`` is the identity applied within it — together,
        ``_visibility_scope_clause``, the same predicate the list route builds.
        ``caller_tenant_id`` is the identity's home tenant (M-94): on a count of
        a sibling tenant, the sibling's same-named agent's private rows are not
        the caller's. It defaults to ``tenant_id``, as on the list route.

        TWO parameters rather than one, because this counter has three states
        where the list route has two: unscoped is real here (the
        auto-crystallize spend gate counts the whole corpus, private rows
        included). A lone ``caller_agent_id: str | None`` cannot carry three,
        and not just in Python — this is reached over HTTP via
        ``/count-active``, where an absent optional query param and an explicit
        null are the same value, so "don't scope" and "scope with no identity"
        would collapse into each other on the wire.
        """
        status_filter = (
            Memory.status == status if status is not None else Memory.status.in_(LIVE_MEMORY_STATUSES)
        )
        async with get_read_session() as session:
            stmt = (
                select(func.count())
                .select_from(Memory)
                .where(
                    Memory.tenant_id == tenant_id,
                    status_filter,
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
            )
            if fleet_id:
                stmt = stmt.where(Memory.fleet_id == fleet_id)
            if exclude_scope_agent:
                stmt = stmt.where(_visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id))
            result = await session.execute(stmt)
            return result.scalar() or 0

    async def memory_embedding_coverage_for_tenant(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> tuple[int, int, int, int, int]:
        """``(total_active, missing, stale, unknown_provenance, missing_provenance)``.

        The per-tenant twin of ``memory_embedding_coverage_by_tenant``, and the
        single source for ``GET /embedding-coverage``. Without the provenance
        counts that route omits the keys entirely, and a caller comparing it
        against ``/embedding-coverage-all`` reads "no stale rows" where the
        aggregate says otherwise — absence looking like zero.

        All four counts in ONE statement, mirroring the aggregate. The route
        previously issued three sequential queries; besides the extra round
        trips on an ops-polled endpoint, separate statements cannot see a
        consistent snapshot, so a concurrent write could make the buckets fail
        to add up to the total it is reported against.

        Same population predicate and the same ``is_distinct_from`` NULL
        handling as the aggregate; keep the two in step.
        """
        counts = _coverage_counts()
        async with get_read_session() as session:
            stmt = (
                select(
                    func.count(),
                    counts.missing,
                    counts.stale,
                    counts.unknown,
                    counts.missing_provenance,
                )
                .select_from(Memory)
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.status.in_(LIVE_MEMORY_STATUSES),
                    Memory.deleted_at.is_(None),
                )
            )
            if fleet_id:
                stmt = stmt.where(Memory.fleet_id == fleet_id)
            row = (await session.execute(stmt)).one()
        return (
            int(row[0] or 0),
            int(row[1] or 0),
            int(row[2] or 0),
            int(row[3] or 0),
            int(row[4] or 0),
        )

    async def memory_embedding_coverage_by_tenant(self) -> list[dict]:
        """Embedding coverage for EVERY tenant, in one pass.

        The per-tenant pair above answers "how is this tenant doing"; this
        answers "where are the unembedded rows", which is the question an
        operator actually has and previously could only reach by opening an
        AlloyDB Auth Proxy session and running the count by hand — both storage
        services are internal-ingress, and no metric carried the number.

        Deliberately ONE statement with a FILTER'd count rather than a loop over
        a per-tenant count: the loop is N round-trips
        against the same pool that serves live traffic, and it cannot produce a
        consistent snapshot — tenants counted early and late see different
        states, so the totals need not add up.

        Same population predicate as the per-tenant pair (``LIVE_MEMORY_STATUSES``,
        not soft-deleted). Keep the three in sync: a divergence here is what makes
        the aggregate disagree with ``/embedding-coverage`` for the same tenant and
        sends someone hunting a phantom bug.

        Returns rows worst-first so the head of the list is the actionable part.
        Counts only — no memory content crosses this boundary.

        Three distinct states, deliberately not collapsed:

        * ``missing`` — no vector at all. The NULL-embedding sweep is built
          to repair these, but it is gated on ``embed_backfill_enabled``
          (False by default, its Pub/Sub topic Terraform-provisioned) and has
          never run (oss-0924-m-05, ``docs/unembedded-rows/``), so today
          nothing drains this count on its own. The manual repair is the
          standalone ``backfill_embeddings`` CLI — or, under per-tenant
          embedding overrides, ``core_worker.cli backfill-embeddings``
          (the standalone one embeds with the process-level provider; see its
          docstring). Provision the topic and flip the flag and "the nightly
          sweep repairs these" is true.
        * ``stale`` — a vector computed from DIFFERENT text than the row now
          holds (``embedded_content_hash`` disagrees with ``content_hash``).
          Non-NULL, so no NULL-based sweep can see it; recall silently ranks
          the row against text it no longer has.
        * ``unknown_provenance`` — embedded, but written before migration 037,
          so there is no hash to compare. NOT stale: it is undetermined.
          Reporting it as stale would flag the entire historical corpus as
          damaged; reporting it as fresh would assert a correctness nobody
          verified. It drains as rows are rewritten or re-embedded.
        """
        counts = _coverage_counts()
        async with get_read_session() as session:
            stmt = (
                select(
                    Memory.tenant_id,
                    func.count().label("total_active"),
                    counts.missing.label("missing_embeddings"),
                    counts.stale.label("stale_embeddings"),
                    counts.unknown.label("unknown_provenance"),
                    counts.missing_provenance.label("missing_provenance"),
                )
                .select_from(Memory)
                .where(
                    Memory.status.in_(LIVE_MEMORY_STATUSES),
                    Memory.deleted_at.is_(None),
                )
                .group_by(Memory.tenant_id)
                # Worst-first on what is actionable TODAY: a stale row is
                # actively wrong, a missing one is merely absent, so stale
                # leads. Unknown is not ranked — it is a measurement gap, not
                # a defect, and letting it sort the list would bury real
                # damage under untriaged history.
                .order_by((counts.stale + counts.missing).desc())
            )
            rows = (await session.execute(stmt)).all()
        return [
            {
                "tenant_id": row.tenant_id,
                "total_active": int(row.total_active or 0),
                "missing_embeddings": int(row.missing_embeddings or 0),
                "stale_embeddings": int(row.stale_embeddings or 0),
                "unknown_provenance": int(row.unknown_provenance or 0),
                "missing_provenance": int(row.missing_provenance or 0),
                "coverage_pct": (
                    round((row.total_active - row.missing_embeddings) / row.total_active * 100, 1)
                    if row.total_active
                    else 0.0
                ),
            }
            for row in rows
        ]

    async def memory_entity_coverage_count(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> int:
        """Count distinct memories that have at least one entity link.

        Ports the crystallizer ``_compute_health`` cross-table COUNT; the
        coverage pct is computed caller-side against total memories. The query
        is a fully static string (no f-string interpolation) — fleet stays
        optional via ``CAST(:fleet_id AS text) IS NULL``. The CAST is required
        so asyncpg can type the bound NULL; a bare ``:fleet_id IS NULL`` raises
        "could not determine data type of parameter" (CAURA-595 cast gotcha).
        """
        params: dict = {"tenant_id": tenant_id, "fleet_id": fleet_id}
        async with get_read_session() as session:
            result = await session.execute(
                text(
                    """
                    SELECT COUNT(DISTINCT mel.memory_id)
                    FROM memory_entity_links mel
                    JOIN memories m ON m.id = mel.memory_id
                    WHERE m.tenant_id = :tenant_id
                      AND (
                          CAST(:fleet_id AS text) IS NULL
                          OR m.fleet_id = CAST(:fleet_id AS text)
                      )
                      AND m.deleted_at IS NULL
                      AND m.status <> 'quarantined'
                    """
                ),
                params,
            )
            return result.scalar() or 0

    async def memory_audit_usage_stats(self, tenant_id: str) -> dict:
        """Agent-activity + peak-hours from ``audit_log`` (crystallizer usage).

        Ports the two ``_compute_usage`` audit_log queries. The
        ``search_write_ratio`` query is intentionally NOT ported — its
        ``usage_counters`` table does not exist in the OSS schema.

        Tweaks vs the source query, all scoping to memory-attributed activity
        without changing real totals: ``agent_id IS NOT NULL`` drops the
        meaningless null-agent group, the ``searches`` FILTER is scoped to
        ``resource_type = 'memory'`` for symmetry with ``writes``, and
        ``peak_hours`` is likewise scoped to ``resource_type = 'memory'`` so
        non-memory events (entity extraction, etc.) can't distort the top hours.
        """
        async with get_read_session() as session:
            agents = await session.execute(
                text(
                    """
                    SELECT a.agent_id,
                           COUNT(*) FILTER (
                               WHERE a.action = 'create' AND a.resource_type = 'memory'
                           ) AS writes,
                           COUNT(*) FILTER (
                               WHERE a.action = 'search' AND a.resource_type = 'memory'
                           ) AS searches
                    FROM audit_log a
                    WHERE a.tenant_id = :tenant_id AND a.agent_id IS NOT NULL
                    GROUP BY a.agent_id
                    ORDER BY writes DESC
                    LIMIT 20
                    """
                ),
                {"tenant_id": tenant_id},
            )
            agent_activity = [
                {"agent_id": row[0], "writes": row[1], "searches": row[2]} for row in agents.all()
            ]
            hours = await session.execute(
                text(
                    """
                    SELECT EXTRACT(hour FROM a.created_at)::int AS hr, COUNT(*) AS cnt
                    FROM audit_log a
                    WHERE a.tenant_id = :tenant_id AND a.resource_type = 'memory'
                    GROUP BY hr
                    ORDER BY cnt DESC
                    LIMIT 3
                    """
                ),
                {"tenant_id": tenant_id},
            )
            peak_hours = [{"hour": row[0], "count": row[1]} for row in hours.all()]
        return {"agent_activity": agent_activity, "peak_hours": peak_hours}

    async def memory_count_all(self) -> int:
        # Exclude soft-deleted rows so the public counter matches the live,
        # queryable footprint — same predicate every other count in this
        # file uses. Without the filter, tombstoned tenant clean-ups inflate
        # the number by an order of magnitude on busy environments.
        async with get_read_session() as session:
            result = await session.scalar(
                select(func.count())
                .select_from(Memory)
                .where(Memory.deleted_at.is_(None), Memory.status != QUARANTINED_MEMORY_STATUS)
            )
            return result or 0

    async def memory_distinct_agent_count(self) -> int:
        """Count distinct agent identities across all memories in all tenants.

        Powers the public Agents counter — reflects actual agent *activity*
        (wrote at least one memory) rather than provisioned API keys. Agents
        whose memories have all been soft-deleted are excluded so the count
        tracks live activity, not historical churn.
        """
        # Pure read — route via the read pool (matches the sibling
        # ``memory_distinct_tenant_count`` below). The write pool was
        # the original choice when ``get_read_session`` didn't exist;
        # leaving public-stats COUNT(DISTINCT) calls on the write
        # pool wastes a write connection on every landing-page hit.
        async with get_read_session() as session:
            result = await session.scalar(
                select(func.count(func.distinct(Memory.agent_id))).where(
                    Memory.agent_id.isnot(None),
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
            )
            return result or 0

    async def memory_distinct_tenant_count(self) -> int:
        """Count distinct tenants that own at least one live memory.

        Powers the public Tenants counter so it reflects real activity
        instead of the previous hardcoded ``1`` returned by ``/api/v1/stats``.
        Mirrors ``memory_distinct_agent_count`` — soft-deleted rows excluded
        so a tenant whose memories were all tombstoned no longer inflates
        the count.
        """
        async with get_read_session() as session:
            result = await session.scalar(
                select(func.count(func.distinct(Memory.tenant_id))).where(
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
            )
            return result or 0

    # ------------------------------------------------------------------
    # F) Crystallizer hygiene
    # ------------------------------------------------------------------

    async def memory_list_null_embedding_rows(
        self,
        *,
        limit: int,
        after: UUID | None = None,
        tenant_id: str | None = None,
    ) -> tuple[list[tuple[UUID, str]], int]:
        """Page through memories whose ``embedding IS NULL``.

        Returns ``(rows, total_remaining)``. Each row carries only the
        identifiers the caller needs to address a follow-up fetch
        (``id, tenant_id``). The raw ``content`` and ``content_hash``
        are NOT included — the worker uses ``GET /memories/{id}`` per
        row to retrieve them. This keeps the listing endpoint's
        response small + deterministic and avoids leaking full memory
        content via what is essentially an unauthenticated id scan
        (the storage API has no auth middleware; see Spec I in
        ``local_emb_res/specs/``). Cursor-style on ``id`` for stable
        resumability under the consumer's concurrent writes flipping
        rows from NULL to non-NULL.

        ``deleted_at`` rows are excluded — re-embedding them is wasted
        work since they're already filtered out of every read path.

        ``total_remaining`` is an exact ``COUNT(*)`` of *all* rows still
        matching the embedding-NULL + deleted-at + (optional) tenant
        filter — i.e. it uses ``base_filters``, not ``page_filters``. The
        cursor (``after``) is paging-only state; including it in the
        count would shrink the reported total as the backfill walks
        forward, which is the wrong number for the caller to drive
        progress UI / completion logging on. Acceptable on tables up to
        a few million rows; revisit with ``pg_class.reltuples`` if it
        shows up in operator profiles.
        """
        async with get_session() as session:
            base_filters: list[ColumnElement[bool]] = [
                Memory.embedding.is_(None),
                Memory.deleted_at.is_(None),
            ]
            if tenant_id is not None:
                base_filters.append(Memory.tenant_id == tenant_id)

            page_filters = list(base_filters)
            if after is not None:
                page_filters.append(Memory.id > after)

            stmt = (
                select(
                    Memory.id,
                    Memory.tenant_id,
                )
                .where(*page_filters)
                .order_by(Memory.id)
                .limit(limit)
            )
            rows = (await session.execute(stmt)).all()

            total_remaining = (
                await session.execute(select(func.count()).select_from(Memory).where(*base_filters))
            ).scalar_one()

            return (
                [(r[0], r[1]) for r in rows],
                int(total_remaining),
            )

    async def memory_find_near_duplicate_pairs(
        self,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        offset: int = 0,
        threshold: float = 0.95,
        neighbor_limit: int = 5,
    ) -> list[tuple]:
        """One batch of the crystallizer's dedup sweep: candidates AND their
        near neighbours, resolved in a single statement.

        Returns ``(candidate_id, neighbour_id, similarity)`` ordered
        candidate-by-candidate, each candidate's neighbours nearest-first.
        The join is a LEFT one, so a candidate with no neighbour above
        ``threshold`` still yields one row with NULLs — that is how the caller
        recovers the full swept set to stamp ``last_dedup_checked_at`` on, which
        is not the same set as "rows that turned out to have a duplicate".

        Audit oss-0814-m-37. This was two queries behind two endpoints, and
        core-api drove them in a serial N+1: fetch a page of ``(id, embedding)``
        candidates, then issue one neighbour POST **per candidate**, each body
        carrying that candidate's embedding straight back up. At the shipped
        ``CRYSTALLIZER_DEDUP_BATCH_SIZE`` of 500 that is 501 HTTP round-trips
        and ~22 MB of vector JSON per batch (a 1024-dim pgvector serialises to
        ~22 KB, down once as the candidate and up again as the query), for a
        similarity that pgvector was computing server-side the whole time — the
        vector was never read by core-api, only relayed. The correlated
        ``LATERAL`` expresses the same per-candidate top-K the loop did, so the
        ANN index is still probed once per candidate; what goes away is the
        round-trip and the relay, not the work.

        M-61 lives here now, in both halves. LIVE rows only on BOTH sides of the
        join, which is what closes the reported loop: a crystallized fact stays
        >=0.95 similar to the sources it was merged from — that is what made
        them a cluster — and those sources are ARCHIVED by the run that created
        it. Offering them again re-formed the cluster {F, S1, S2} on the next
        sweep, re-sent it to the LLM, and then archived F, because the archive
        step takes every cluster member and does not care that one of them is
        the crystal produced an hour earlier. Filtering one side would not have
        been enough: a pair is (candidate, neighbour), so a row excluded from
        one end still reaches a cluster through the other.

        Deliberately ``LIVE_MEMORY_STATUSES`` rather than ``!= 'archived'``:
        ``outdated`` and ``conflicted`` are no better as merge inputs, and naming
        the live set means a status added later is excluded by default rather
        than silently admitted.

        ``deleted_at IS NULL`` alone was never the filter that mattered:
        soft-deletion is not the state crystallization puts its sources into.

        The ``id`` tie-breakers make an order Postgres never promised
        deterministic rather than changing one it did. Candidates tie on
        ``created_at`` (a bulk insert shares one transaction's clock) and
        neighbours tie on distance. The candidate page needs its own: the outer
        ``c.id`` key only orders rows already selected, so with ``created_at``
        alone under ``LIMIT``/``OFFSET`` a page boundary inside a tie could offer
        one row twice and skip another until a later sweep (L-44). ``created_at
        DESC, id DESC`` is the order ``ix_memories_tenant_created_active`` keeps.
        Under a neighbour tie, which pairs survive ``CRYSTALLIZER_MAX_DEDUP_PAIRS``
        was whatever the executor happened to emit. Similarity is symmetric, so a
        tie never changed a pair's recorded score, only which pairs made the cap.

        Only team- and org-visible rows take part, and a pair never spans
        fleets. The crystal that a cluster becomes is written as a team-visible
        memory, so a private (``scope_agent``) source would have been
        republished to every reader of that fleet, and the source archived. An
        allow-list rather than ``!= 'scope_agent'``, so a visibility added later
        is excluded until someone decides otherwise. Pairs are kept inside one
        fleet (``NULL`` pairs only with ``NULL``) because the nightly run passes
        no fleet and the crystal would otherwise be readable across fleets.

        The batch is capped by ``statement_timeout``
        (``Settings.near_duplicates_statement_timeout_ms``), so it stops once
        its caller has given up instead of running on; the route answers 504.
        """
        from core_storage_api.config import settings as _dedup_settings

        async with get_session() as session:
            if _dedup_settings.near_duplicates_statement_timeout_ms:
                await session.execute(
                    select(
                        func.set_config(
                            "statement_timeout",
                            f"{_dedup_settings.near_duplicates_statement_timeout_ms}ms",
                            True,
                        )
                    )
                )
            cand_scope, params = _scope_sql(tenant_id, fleet_id)
            nb_scope, _ = _scope_sql(tenant_id, fleet_id, table="n")
            nb_tenant, _ = _scope_sql(tenant_id, None, table="n")
            fleet_rows_scope, _ = _scope_sql(tenant_id, None, table="s")
            # The threshold applies to each candidate's nearest neighbours,
            # outside the scan: Postgres never pushes a WHERE into a subquery
            # with a LIMIT. See ``_scan_past_other_tenants``.
            #
            # The neighbours come from three branches, and each candidate runs
            # exactly one: each is gated on the candidate alone, so Postgres
            # checks the gate once per candidate and skips the other two.
            #
            # * A fleet of up to ``_DEDUP_EXACT_FLEET_MAX_ROWS`` rows scores the
            #   whole fleet. ``n.fleet_id = c.fleet_id`` is an index condition
            #   on ``ix_memories_tenant_fleet``; the ``IS NOT DISTINCT FROM`` it
            #   replaced was not, and read every live shared row of the tenant
            #   for each candidate (~0.57s on a 231k-row prod tenant).
            # * A larger fleet walks ``ix_memories_embedding_hnsw`` nearest
            #   first. Scoring the whole fleet costs ~10µs a row: 1.15s a
            #   candidate in a 91k-row prod fleet, so a 500-row batch outran its
            #   statement timeout and the sweep checked 225 rows a night. Through
            #   the index the same candidates took 2.5ms and found the same 11
            #   pairs (2026-12-01). The planner can't tell which fleet a
            #   candidate is in, so it costs every fleet as an average one (59
            #   rows) and would pick the fleet index here too. ``n.fleet_id ||
            #   ''`` keeps that index from serving the match. The scope is the
            #   tenant alone for the same reason: a caller's fleet is the
            #   candidate's fleet anyway.
            # * No fleet: ``n.fleet_id IS NULL``.
            #
            # ``large_fleets`` counts each candidate fleet's rows, up to one
            # past the limit, from ``ix_memories_tenant_fleet``: every row, as
            # the exact branch reads them, not only the live shared ones.
            nb_filters = """
                              AND n.embedding IS NOT NULL
                              AND n.deleted_at IS NULL
                              AND n.status = ANY(:live_statuses)
                              AND n.visibility = ANY(:shared_visibilities)
                              AND n.id != c.id"""
            nb_live = nb_scope + nb_filters
            nb_live_any_fleet = nb_tenant + nb_filters
            await _scan_past_other_tenants(session)
            result = await session.execute(
                text(f"""
                WITH candidates AS (
                    SELECT m.id, m.embedding, m.created_at, m.fleet_id
                    FROM memories m
                    WHERE {cand_scope}
                      AND m.embedding IS NOT NULL
                      AND m.deleted_at IS NULL
                      AND m.status = ANY(:live_statuses)
                      AND m.visibility = ANY(:shared_visibilities)
                      AND m.last_dedup_checked_at IS NULL
                    ORDER BY m.created_at DESC, m.id DESC
                    LIMIT :batch_size OFFSET :batch_offset
                ),
                large_fleets AS (
                    SELECT f.fleet_id
                    FROM (SELECT DISTINCT fleet_id FROM candidates WHERE fleet_id IS NOT NULL) f
                    WHERE (
                        SELECT count(*)
                        FROM (
                            SELECT 1
                            FROM memories s
                            WHERE {fleet_rows_scope}
                              AND s.fleet_id = f.fleet_id
                            LIMIT :exact_fleet_max_rows + 1
                        ) fleet_rows
                    ) > :exact_fleet_max_rows
                )
                SELECT c.id AS candidate_id,
                       nb.id AS neighbor_id,
                       nb.similarity AS similarity
                FROM candidates c
                LEFT JOIN large_fleets lf ON lf.fleet_id = c.fleet_id
                LEFT JOIN LATERAL (
                    SELECT nearest.id, nearest.similarity
                    FROM (
                        (
                            SELECT n.id AS id,
                                   1 - (n.embedding <=> c.embedding) AS similarity
                            FROM memories n
                            WHERE {nb_live}
                              AND lf.fleet_id IS NULL
                              AND n.fleet_id = c.fleet_id
                            ORDER BY n.embedding <=> c.embedding
                            LIMIT :k
                        )
                        UNION ALL
                        (
                            SELECT n.id AS id,
                                   1 - (n.embedding <=> c.embedding) AS similarity
                            FROM memories n
                            WHERE {nb_live_any_fleet}
                              AND lf.fleet_id IS NOT NULL
                              AND (n.fleet_id || '') = c.fleet_id
                            ORDER BY n.embedding <=> c.embedding
                            LIMIT :k
                        )
                        UNION ALL
                        (
                            SELECT n.id AS id,
                                   1 - (n.embedding <=> c.embedding) AS similarity
                            FROM memories n
                            WHERE {nb_live}
                              AND c.fleet_id IS NULL
                              AND n.fleet_id IS NULL
                            ORDER BY n.embedding <=> c.embedding
                            LIMIT :k
                        )
                    ) nearest
                    WHERE nearest.similarity >= :threshold
                ) nb ON TRUE
                ORDER BY c.created_at DESC, c.id DESC, nb.similarity DESC NULLS LAST, nb.id
            """),
                {
                    **params,
                    "batch_size": batch_size,
                    "batch_offset": offset,
                    "threshold": threshold,
                    "k": neighbor_limit,
                    "exact_fleet_max_rows": _DEDUP_EXACT_FLEET_MAX_ROWS,
                    "live_statuses": list(LIVE_MEMORY_STATUSES),
                    "shared_visibilities": list(_CRYSTALLIZER_SHARED_VISIBILITIES),
                },
            )
            return result.all()  # type: ignore[return-value]

    async def memory_mark_dedup_checked(
        self,
        memory_ids: list[UUID],
        tenant_id: str,
    ) -> None:
        if not memory_ids:
            return
        # ``tenant_id`` bounds the bulk stamp to the caller's tenant: any
        # id in the list that belongs to another tenant is silently
        # skipped rather than having its dedup-checked timestamp moved.
        async with get_session() as session:
            await session.execute(
                sql_update(Memory)
                .where(Memory.id.in_(memory_ids), Memory.tenant_id == tenant_id)
                .values(last_dedup_checked_at=func.now())
            )

    async def memory_reset_dedup_checked(self, tenant_id: str, *, limit: int) -> int:
        """Return up to ``limit`` of the tenant's settled rows to the dedup sweep (M-38).

        ``last_dedup_checked_at`` means "settled under the crystallizer policy in
        force when it was written", and ``memory_mark_dedup_checked`` only ever
        sets it. When the policy changes (cluster floor, dedup threshold,
        auto-crystallize), core-api calls this so the next sweep revisits rows the
        old policy settled. Only rows the sweep can pick up are touched: live,
        shared and not deleted. One bounded transaction per call, so no request
        outlives its client's timeout however large the tenant: the caller repeats
        it until a call clears fewer than ``limit``. Returns how many rows it
        cleared.
        """
        async with get_session() as session:
            batch = (
                select(Memory.id)
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.last_dedup_checked_at.is_not(None),
                    Memory.deleted_at.is_(None),
                    Memory.status.in_(LIVE_MEMORY_STATUSES),
                    Memory.visibility.in_(_CRYSTALLIZER_SHARED_VISIBILITIES),
                )
                .limit(limit)
            )
            result = await session.execute(
                sql_update(Memory)
                .where(Memory.tenant_id == tenant_id, Memory.id.in_(batch))
                .values(last_dedup_checked_at=None)
                .execution_options(synchronize_session=False)
            )
        return result.rowcount or 0  # type: ignore[attr-defined]

    async def memory_find_expired_still_active(
        self,
        tenant_id: str,
        fleet_id: str | None,
    ) -> list[tuple]:
        """Up to 100 rows the next expiry sweep archives, longest-expired first.

        The sweep's own predicate (L-148). This tested ``ts_valid_end`` and
        ``status = 'active'`` alone, so a row ending on ``expires_at``, or live
        as ``confirmed``/``pending``, was archived without ever being reported.
        """
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            params["live_statuses"] = list(LIVE_MEMORY_STATUSES)
            result = await session.execute(
                text(f"""
                SELECT m.id
                FROM memories m
                WHERE {scope}
                  AND {_EXPIRED_LIVE_ROWS}
                ORDER BY LEAST(m.ts_valid_end, m.expires_at), m.id
                LIMIT 100
            """),
                params,
            )
            return result.all()  # type: ignore[return-value]

    async def memory_find_stale_count(
        self,
        tenant_id: str,
        fleet_id: str | None,
        stale_days: int,
        max_weight: float,
    ) -> list[tuple]:
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            scope += " AND m.status <> 'quarantined'"
            params["stale_days"] = stale_days
            params["max_weight"] = max_weight
            result = await session.execute(
                text(f"""
                SELECT m.id
                FROM memories m
                WHERE {scope}
                  AND m.created_at < NOW() - INTERVAL '1 day' * :stale_days
                  AND m.recall_count = 0
                  AND m.weight < :max_weight
                  AND m.deleted_at IS NULL
                LIMIT 100
            """),
                params,
            )
            return result.all()  # type: ignore[return-value]

    async def memory_find_short_content(
        self,
        tenant_id: str,
        fleet_id: str | None,
        min_chars: int,
    ) -> list[tuple]:
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            scope += " AND m.status <> 'quarantined'"
            params["min_chars"] = min_chars
            result = await session.execute(
                text(f"""
                SELECT m.id
                FROM memories m
                WHERE {scope}
                  AND LENGTH(m.content) < :min_chars
                  AND m.deleted_at IS NULL
                LIMIT 100
            """),
                params,
            )
            return result.all()  # type: ignore[return-value]

    async def memory_compute_health_stats(
        self,
        tenant_id: str,
        fleet_id: str | None,
    ) -> dict:
        async with get_read_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            scope += " AND m.status <> 'quarantined'"

            r = await session.execute(
                text(f"""
                SELECT COUNT(*) FROM memories m WHERE {scope} AND m.deleted_at IS NULL
            """),
                params,
            )
            total = r.scalar() or 0

            r = await session.execute(
                text(f"""
                SELECT COUNT(*) FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL AND m.embedding IS NOT NULL
            """),
                params,
            )
            with_embedding = r.scalar() or 0
            embedding_pct = round(with_embedding / total * 100, 1) if total > 0 else 0.0

            r = await session.execute(
                text(f"""
                SELECT m.memory_type, COUNT(*) AS cnt
                FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL
                GROUP BY m.memory_type
                ORDER BY cnt DESC
            """),
                params,
            )
            type_dist = {row[0]: row[1] for row in r.all()}

            r = await session.execute(
                text(f"""
                SELECT m.status, COUNT(*) AS cnt
                FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL
                GROUP BY m.status
                ORDER BY cnt DESC
            """),
                params,
            )
            status_dist = {row[0]: row[1] for row in r.all()}

            r = await session.execute(
                text(f"""
                SELECT AVG(m.weight),
                       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY m.weight),
                       PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY m.weight)
                FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL
            """),
                params,
            )
            wrow = r.one()
            weight_stats = {
                "avg": round(float(wrow[0]), 3) if wrow[0] is not None else None,
                "p50": round(float(wrow[1]), 3) if wrow[1] is not None else None,
                "p90": round(float(wrow[2]), 3) if wrow[2] is not None else None,
            }

            r = await session.execute(
                text(f"""
                SELECT COUNT(*) FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL AND m.status IN ('outdated', 'conflicted')
            """),
                params,
            )
            contradiction_count = r.scalar() or 0

            r = await session.execute(
                text(f"""
                SELECT COUNT(*) FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL AND m.metadata->>'contains_pii' = 'true'
            """),
                params,
            )
            pii_count = r.scalar() or 0

            r = await session.execute(
                text(f"""
                SELECT AVG(m.recall_count) FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL
            """),
                params,
            )
            avg_recall = r.scalar()
            avg_recall = round(float(avg_recall), 2) if avg_recall is not None else 0.0

            # ``total`` is duplicated under both keys for compatibility:
            # ``total_memories`` was the original field; ``total`` matches the
            # core-api stats response shape so callers that hit this endpoint
            # directly (or via storage_client.get_memory_stats fallback) don't
            # need to know about the rename.
            return {
                "total": total,
                "total_memories": total,
                "embedding_coverage_pct": embedding_pct,
                "type_distribution": type_dist,
                "status_distribution": status_dist,
                "weight_stats": weight_stats,
                "contradiction_count": contradiction_count,
                "pii_count": pii_count,
                "avg_recall_count": avg_recall,
            }

    # ------------------------------------------------------------------
    # G) Recall tracking
    # ------------------------------------------------------------------

    async def memory_increment_recall(
        self,
        memory_ids: list[UUID],
        *,
        tenant_id: str,
    ) -> int:
        """Bump recall stats for ids owned by ``tenant_id``; return rows updated."""
        if not memory_ids:
            return 0
        async with get_session() as session:
            result = await session.execute(
                sql_update(Memory)
                .where(
                    Memory.id.in_(memory_ids),
                    Memory.tenant_id == tenant_id,
                )
                .values(
                    recall_count=Memory.recall_count + 1,
                    last_recalled_at=func.now(),
                )
            )
            # Real rowcount, not the input count — stale/deleted ids that match
            # no row must not inflate the reported "updated" total.
            return result.rowcount or 0  # type: ignore[attr-defined]

    async def recall_log_write(self, event: dict, candidates: list[dict]) -> str:
        """Persist one ``recall_event`` + N ``recall_candidate`` rows, ONE txn.

        Ports the fire-and-forget write that used to live in core-api's
        ``log_recall_event._persist`` (a direct ``async_session`` insert that
        regressed the storage-boundary rule). The ``event`` dict carries the
        row's own ``tenant_id`` (``recall_event`` is tenant-scoped by that
        column); each candidate is stamped with the freshly-assigned
        ``recall_event_id`` so the two inserts share one transaction. Returns
        the new ``recall_event.id`` as a string.

        ``event``/``candidates`` keys must be valid model columns — the router
        validates ``tenant_id``/``source`` presence up front; any unexpected
        key would raise a clean ``TypeError`` from the model constructor here.
        """
        async with get_session() as session:
            ev = RecallEvent(**event)
            session.add(ev)
            # flush assigns ev.id (server_default gen_random_uuid()) before the
            # candidate rows reference it — both still inside the single
            # ``get_session`` transaction that commits on context exit.
            await session.flush()
            for c in candidates:
                session.add(RecallCandidate(recall_event_id=ev.id, **c))
            return str(ev.id)

    # ------------------------------------------------------------------
    # G2) Doc-hash idempotency (ingest write-path gate)
    # ------------------------------------------------------------------

    async def find_prior_ingest_by_doc_hash(
        self, tenant_id: str, doc_hash: str, *, fleet_id: str | None, agent_id: str
    ) -> list[Memory]:
        """Return the caller's memories from its prior ingests of identical content.

        Non-deleted rows of this tenant, fleet and agent whose metadata carries
        the same ``doc_hash`` and was tagged ``source="ingest"``.

        L-74 / L-31: scoped to the caller's agent and fleet, as commit's own
        pre-dedup is. ``doc_hash`` is whatever the committing caller sent, so a
        tenant-wide lookup served a peer's forged facts to every agent as the
        cached extraction, along with the peer's ``run_id``.

        M-47: every live row across those runs, newest first and one per fact,
        so ``rows[0]`` comes from the newest run (preview checks that run's
        parent). Keeping only the newest run served a re-ingest's complement,
        the facts an earlier partial run had not stored, as the whole document.

        L-192: the two vector columns are never loaded; the router serialises
        ``MEMORY_LIST_FIELDS``, which omits them.

        Runs on ``get_session`` (the WRITER), NOT ``get_read_session``: this is
        a write-path idempotency gate — replica lag would miss a just-committed
        prior ingest and re-ingest the same document. ``metadata_->>'key'`` text
        extraction matches the source's ``.astext`` filter.

        L-193: ``ix_memories_ingest_doc_hash`` serves the lookup (see
        ``prior_ingest_where``). Before it, every preview filtered all of the
        tenant's live rows on the primary.
        """
        async with get_session() as session:
            stmt = (
                select(Memory)
                .options(*_without_vectors())
                .where(*prior_ingest_where(tenant_id, doc_hash, fleet_id=fleet_id, agent_id=agent_id))
                .order_by(Memory.created_at.desc())
            )
            rows: list[Memory] = list((await session.execute(stmt)).scalars().all())
        seen: set[str] = set()
        union: list[Memory] = []
        for row in rows:
            if row.content not in seen:
                seen.add(row.content)
                union.append(row)
        return union

    # ------------------------------------------------------------------
    # G3) Capability-usage analytics flush (cross-tenant, RLS-free)
    # ------------------------------------------------------------------

    async def capability_usage_insert(self, rows: list[dict]) -> int:
        """Bulk-append adoption-counter rows to ``capability_usage``, ONE txn.

        Ports core-api's ``capability_usage._default_flush``. This table is
        intentionally CROSS-TENANT / RLS-free (migration 023): one flush batch
        carries many tenants' counters, so NO per-tenant scoping is applied —
        each row carries its own ``tenant_id`` grouping dimension. Append-only
        (no unique constraint, no upsert); consumers SUM at query time. Returns
        the number of rows inserted.
        """
        if not rows:
            return 0
        async with get_session() as session:
            session.add_all([CapabilityUsage(**r) for r in rows])
        return len(rows)

    async def tenant_usage_increment(self, rows: list[dict]) -> int:
        """Atomically add to ``tenant_usage_counters``, ONE txn. Returns rows touched.

        Each row is ``{tenant_id, operation, period_start, count}``. Upserts on
        ``uq_tenant_usage_counters_key`` and ADDS to the existing count, which
        is what makes this safe for many concurrent core-api instances metering
        the same tenant: the addition happens in the database, not read-then-write
        in a worker.

        Cross-tenant and RLS-free by design (migration 039), like
        ``capability_usage_insert`` above — one batch carries many tenants'
        counters and each row names its own ``tenant_id``.

        Deliberately NOT append-only: this backs plan limits, so the read has to
        be a single row per period rather than a SUM over an unbounded history.
        """
        if not rows:
            return 0
        async with get_session() as session:
            for r in rows:
                stmt = pg_insert(TenantUsageCounter).values(
                    tenant_id=r["tenant_id"],
                    operation=r["operation"],
                    period_start=r["period_start"],
                    count=r.get("count", 1),
                )
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[
                            TenantUsageCounter.tenant_id,
                            TenantUsageCounter.operation,
                            TenantUsageCounter.period_start,
                        ],
                        set_={
                            # ``+`` on the COLUMN, not on a value read earlier:
                            # two instances incrementing the same period both
                            # land, where a read-modify-write would lose one.
                            "count": TenantUsageCounter.count + stmt.excluded.count,
                            "updated_at": text("now()"),
                        },
                    )
                )
        return len(rows)

    # ── Usage metering (migration 066) ──────────────────────────────────────

    #: Flush ids older than this are pruned; a writer re-sends a lost batch
    #: within seconds, so a day of history is far more than dedupe needs.
    USAGE_BATCH_RETENTION_HOURS = 24

    @staticmethod
    def _in_key_order(rows: list[dict], dims: tuple[str, ...]) -> list[dict]:
        """A flush's rows in their unique key's order, the same for every writer.

        Several instances flush a tenant's same minute rows at once, and an
        upserted row stays locked until its flush commits. Each in its own
        order, two flushes could each wait on a row the other held, and
        Postgres failed one with "deadlock detected" (prod, 2026-11).
        ``astimezone(UTC)`` compares the instant asyncpg sends, whether
        ``minute`` is naive or not.
        """
        return sorted(rows, key=lambda r: (r["minute"].astimezone(UTC), *(r[d] for d in dims)))

    async def usage_flush(
        self, tenant_id: str, batch_id: UUID, llm_rows: list[dict], value_rows: list[dict]
    ) -> bool:
        """Add one tenant's flush of per-minute totals, ONCE. Returns False for a re-sent batch.

        Every row is written under ``tenant_id``: the rows carry no tenant of
        their own, so a flush cannot reach another tenant's totals.

        One transaction: the batch id is claimed first, and the totals are
        added only when the claim is new, so a writer that re-sends a batch
        whose reply it lost is counted once. Additive upserts on the minute
        keys, so several instances flushing the same minute all land.

        A tenant whose settings say ``observability.usage_metering_enabled:
        false`` is skipped here, in one place for every writer — core-worker
        holds no settings of its own. ``organization_settings`` is keyed by the
        tenant id, as ``resolve_config`` reads it.
        """
        async with get_session() as session:
            off = await session.execute(
                select(OrganizationSettings.org_id).where(
                    OrganizationSettings.org_id == tenant_id,
                    OrganizationSettings.settings["observability"]["usage_metering_enabled"]
                    .as_boolean()
                    .is_(False),
                )
            )
            if off.scalar_one_or_none() is not None:
                llm_rows, value_rows = [], []
            claimed = await session.execute(
                pg_insert(UsageFlushBatch)
                .values(batch_id=batch_id)
                .on_conflict_do_nothing(index_elements=[UsageFlushBatch.batch_id])
                .returning(UsageFlushBatch.batch_id)
            )
            if claimed.scalar_one_or_none() is None:
                return False
            # Every column named, none taken from the caller's keys: the row
            # dimensions are inserted, and only the counts are ever updated.
            for r in self._in_key_order(
                llm_rows, ("agent_id", "fleet_id", "operation", "kind", "provider", "model")
            ):
                llm = pg_insert(LlmUsageMinute).values(
                    minute=r["minute"],
                    tenant_id=tenant_id,
                    agent_id=r["agent_id"],
                    fleet_id=r["fleet_id"],
                    operation=r["operation"],
                    kind=r["kind"],
                    provider=r["provider"],
                    model=r["model"],
                    calls=r["calls"],
                    failures=r["failures"],
                    tokens_in=r["tokens_in"],
                    tokens_out=r["tokens_out"],
                    tokens_reasoning=r["tokens_reasoning"],
                )
                await session.execute(
                    llm.on_conflict_do_update(
                        index_elements=[
                            LlmUsageMinute.minute,
                            LlmUsageMinute.tenant_id,
                            LlmUsageMinute.agent_id,
                            LlmUsageMinute.fleet_id,
                            LlmUsageMinute.operation,
                            LlmUsageMinute.kind,
                            LlmUsageMinute.provider,
                            LlmUsageMinute.model,
                        ],
                        set_={
                            "calls": LlmUsageMinute.calls + llm.excluded.calls,
                            "failures": LlmUsageMinute.failures + llm.excluded.failures,
                            "tokens_in": LlmUsageMinute.tokens_in + llm.excluded.tokens_in,
                            "tokens_out": LlmUsageMinute.tokens_out + llm.excluded.tokens_out,
                            "tokens_reasoning": LlmUsageMinute.tokens_reasoning
                            + llm.excluded.tokens_reasoning,
                        },
                    )
                )
            for r in self._in_key_order(value_rows, ("agent_id", "fleet_id", "operation", "metric")):
                val = pg_insert(ValueUsageMinute).values(
                    minute=r["minute"],
                    tenant_id=tenant_id,
                    agent_id=r["agent_id"],
                    fleet_id=r["fleet_id"],
                    operation=r["operation"],
                    metric=r["metric"],
                    quantity=r["quantity"],
                )
                await session.execute(
                    val.on_conflict_do_update(
                        index_elements=[
                            ValueUsageMinute.minute,
                            ValueUsageMinute.tenant_id,
                            ValueUsageMinute.agent_id,
                            ValueUsageMinute.fleet_id,
                            ValueUsageMinute.operation,
                            ValueUsageMinute.metric,
                        ],
                        set_={"quantity": ValueUsageMinute.quantity + val.excluded.quantity},
                    )
                )
            await session.execute(
                delete(UsageFlushBatch).where(
                    UsageFlushBatch.received_at
                    < func.now() - text(f"interval '{self.USAGE_BATCH_RETENTION_HOURS} hours'")
                )
            )
        return True

    async def usage_query(
        self,
        tenant_id: str,
        *,
        start: datetime,
        end: datetime,
        group_by: list[str],
    ) -> dict:
        """One tenant's totals in ``[start, end)``, grouped by the given dimensions.

        ``group_by`` takes ``day`` and any of the row dimensions; the model
        totals ignore ``metric`` and the savings totals ignore the model-only
        dimensions (``kind``, ``provider``, ``model``).
        """

        def dims(model: Any, allowed: tuple[str, ...]) -> list[Any]:
            out = []
            for name in group_by:
                if name == "day":
                    out.append(func.date_trunc("day", model.minute).label("day"))
                elif name in allowed:
                    out.append(getattr(model, name).label(name))
            return out

        def rows(result: Any) -> list[dict]:
            out = []
            for row in result.mappings():
                d = dict(row)
                if isinstance(d.get("day"), datetime):
                    d["day"] = d["day"].date().isoformat()
                out.append({k: (int(v) if isinstance(v, Decimal) else v) for k, v in d.items()})
            return out

        llm_dims = dims(LlmUsageMinute, ("agent_id", "fleet_id", "operation", "kind", "provider", "model"))
        value_dims = dims(ValueUsageMinute, ("agent_id", "fleet_id", "operation", "metric"))
        # A report over minutes already flushed: the replica is fine (L-190).
        async with get_read_session() as session:
            llm = await session.execute(
                select(
                    *llm_dims,
                    *[
                        func.coalesce(func.sum(getattr(LlmUsageMinute, c)), 0).label(c)
                        for c in ("calls", "failures", "tokens_in", "tokens_out", "tokens_reasoning")
                    ],
                )
                .where(
                    LlmUsageMinute.tenant_id == tenant_id,
                    LlmUsageMinute.minute >= start,
                    LlmUsageMinute.minute < end,
                )
                .group_by(*llm_dims)
                # An ungrouped SUM over no rows is one row of zeros; say "nothing" instead.
                .having(func.count() > 0)
            )
            # Savings are always broken out by metric: summing different measures is meaningless.
            metric_dims = (
                value_dims
                if any(d.key == "metric" for d in value_dims)
                else [*value_dims, ValueUsageMinute.metric.label("metric")]
            )
            value = await session.execute(
                select(*metric_dims, func.coalesce(func.sum(ValueUsageMinute.quantity), 0).label("quantity"))
                .where(
                    ValueUsageMinute.tenant_id == tenant_id,
                    ValueUsageMinute.minute >= start,
                    ValueUsageMinute.minute < end,
                )
                .group_by(*metric_dims)
            )
            return {"model_calls": rows(llm), "savings": rows(value)}

    # ── Value metering (migration 067) ──────────────────────────────────────

    async def value_touch_sessions(self, tenant_id: str, rows: list[dict]) -> int:
        """Record agent sessions seen in one tenant: first and last seen, calls added.

        Additive and order-free, so several core-api instances touching one
        session all land: the earliest first sighting and the latest last one
        win, calls add, and an agent or source already known is kept.
        """
        if not rows:
            return 0
        async with get_session() as session:
            for r in rows:
                stmt = pg_insert(AgentSession).values(
                    tenant_id=tenant_id,
                    session_id=r["session_id"],
                    agent_id=r.get("agent_id") or "",
                    source=r.get("source") or "",
                    first_seen=r["first_seen"],
                    last_seen=r["last_seen"],
                    calls=r.get("calls", 0),
                )
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[AgentSession.tenant_id, AgentSession.session_id],
                        set_={
                            "first_seen": func.least(AgentSession.first_seen, stmt.excluded.first_seen),
                            "last_seen": func.greatest(AgentSession.last_seen, stmt.excluded.last_seen),
                            "calls": AgentSession.calls + stmt.excluded.calls,
                            "agent_id": func.coalesce(
                                func.nullif(AgentSession.agent_id, ""), stmt.excluded.agent_id
                            ),
                            "source": func.coalesce(
                                func.nullif(AgentSession.source, ""), stmt.excluded.source
                            ),
                        },
                    )
                )
        return len(rows)

    async def value_record_origin(self, tenant_id: str, row: dict) -> dict | None:
        """Record the work behind one memory, once. Returns what was stored, or None if it already was.

        ``origin_seconds`` runs from the later of the session's first sighting
        and its previous recorded write to this one; with neither known it is
        NULL rather than a guess. Reported tokens and turns are stored as sent.
        """
        written_at = row["written_at"]
        async with get_session() as session:
            # The session is known from this write at the latest.
            await session.execute(
                pg_insert(AgentSession)
                .values(
                    tenant_id=tenant_id,
                    session_id=row["session_id"],
                    agent_id=row.get("agent_id") or "",
                    source=row.get("session_source") or "",
                    first_seen=written_at,
                    last_seen=written_at,
                    calls=0,
                )
                .on_conflict_do_nothing(index_elements=[AgentSession.tenant_id, AgentSession.session_id])
            )
            started = await session.scalar(
                select(AgentSession.first_seen).where(
                    AgentSession.tenant_id == tenant_id, AgentSession.session_id == row["session_id"]
                )
            )
            previous = await session.scalar(
                select(func.max(MemoryOrigin.written_at)).where(
                    MemoryOrigin.tenant_id == tenant_id,
                    MemoryOrigin.session_id == row["session_id"],
                    MemoryOrigin.written_at < written_at,
                )
            )
            since = max(t for t in (started, previous) if t is not None) if (started or previous) else None
            seconds = max(0, int((written_at - since).total_seconds())) if since is not None else None
            values = {
                "memory_id": row["memory_id"],
                "tenant_id": tenant_id,
                "session_id": row["session_id"],
                "agent_id": row.get("agent_id") or "",
                "written_at": written_at,
                "origin_seconds": seconds,
                "origin_calls": row.get("origin_calls"),
                "origin_tokens_in": row.get("origin_tokens_in"),
                "origin_tokens_out": row.get("origin_tokens_out"),
                "origin_turns": row.get("origin_turns"),
                "origin_source": row.get("origin_source"),
            }
            inserted = await session.scalar(
                pg_insert(MemoryOrigin)
                .values(**{k: values[k] for k in _MEMORY_ORIGIN_COLUMNS})
                .on_conflict_do_nothing(index_elements=[MemoryOrigin.memory_id])
                .returning(MemoryOrigin.memory_id)
            )
        return values if inserted is not None else None

    async def value_record_reuse(
        self,
        tenant_id: str,
        *,
        session_id: str,
        reader_agent_id: str,
        memory_ids: list[str],
        recalled_at: datetime,
    ) -> int:
        """Record the first time this session recalls each memory written in another session.

        The writer's session is the memory's recorded origin, else the
        broker's ``metadata.session_id``; a memory written by this same
        session is not a reuse. Insert-or-ignore on (tenant, session, memory)
        is the "once per session" rule. Returns the reuses newly recorded.
        """
        ids = [UUID(m) for m in dict.fromkeys(memory_ids)]
        if not ids:
            return 0
        async with get_session() as session:
            found = await session.execute(
                select(
                    Memory.id,
                    Memory.agent_id,
                    func.coalesce(MemoryOrigin.session_id, Memory.metadata_["session_id"].astext, "").label(
                        "writer_session"
                    ),
                )
                .outerjoin(MemoryOrigin, MemoryOrigin.memory_id == Memory.id)
                .where(Memory.tenant_id == tenant_id, Memory.id.in_(ids))
            )
            rows = [
                {
                    "tenant_id": tenant_id,
                    "session_id": session_id,
                    "memory_id": mid,
                    "reader_agent_id": reader_agent_id or "",
                    "writer_agent_id": agent or "",
                    "writer_session_id": writer_session or "",
                    "first_recalled_at": recalled_at,
                }
                for mid, agent, writer_session in found.all()
                if writer_session != session_id
            ]
            if not rows:
                return 0
            inserted = await session.execute(
                pg_insert(MemoryReuse)
                .values(rows)
                .on_conflict_do_nothing(
                    index_elements=[MemoryReuse.tenant_id, MemoryReuse.session_id, MemoryReuse.memory_id]
                )
                .returning(MemoryReuse.memory_id)
            )
            return len(inserted.all())

    async def value_record_outcome(
        self, tenant_id: str, *, session_id: str, memory_ids: list[str], outcome: str
    ) -> int:
        """Mark this session's reuse of the named memories with what it reported.

        Only reuse rows the session has: a memory it never recalled from
        another session cannot be confirmed by naming it. The latest report
        wins. Returns the rows marked.
        """
        ids = [UUID(m) for m in dict.fromkeys(memory_ids)]
        if not ids:
            return 0
        async with get_session() as session:
            marked = await session.execute(
                sql_update(MemoryReuse)
                .where(
                    MemoryReuse.tenant_id == tenant_id,
                    MemoryReuse.session_id == session_id,
                    MemoryReuse.memory_id.in_(ids),
                )
                .values(outcome=outcome, outcome_at=func.now())
                .returning(MemoryReuse.memory_id)
            )
            return len(marked.all())

    # ------------------------------------------------------------------
    # Memory exposure (migration 072): which agents a memory was handed to
    # ------------------------------------------------------------------

    async def exposure_record(
        self,
        tenant_id: str,
        *,
        agent_id: str,
        memory_ids: list[str],
        seen_at: datetime,
        trace_id: str | None,
    ) -> int:
        """Count one read of each memory by ``agent_id``: insert, or bump the row.

        One statement. The rows come from ``memories`` itself, filtered to this
        tenant, so an id that names no memory of the tenant (deleted since,
        another tenant's, made up) writes nothing rather than failing the batch
        on the foreign key. Ids are sorted so two concurrent reads of the same
        memories take the row locks in one order. ``first_seen`` keeps the
        earliest read, ``last_seen`` the latest, ``last_trace_id`` the latest
        that carried one. Returns the rows written.
        """
        ids = sorted({UUID(m) for m in memory_ids})
        if not ids:
            return 0
        source = select(
            Memory.tenant_id,
            Memory.id,
            literal(agent_id, Text),
            literal(seen_at, DateTime(timezone=True)),
            literal(seen_at, DateTime(timezone=True)),
            literal(1, BigInteger),
            literal(trace_id, Text),
        ).where(Memory.tenant_id == tenant_id, Memory.id.in_(ids))
        insert = pg_insert(MemoryExposure).from_select(
            ["tenant_id", "memory_id", "agent_id", "first_seen", "last_seen", "count", "last_trace_id"],
            source,
        )
        upsert = insert.on_conflict_do_update(
            index_elements=[MemoryExposure.tenant_id, MemoryExposure.memory_id, MemoryExposure.agent_id],
            set_={
                "first_seen": func.least(MemoryExposure.first_seen, insert.excluded.first_seen),
                "last_seen": func.greatest(MemoryExposure.last_seen, insert.excluded.last_seen),
                "count": MemoryExposure.count + 1,
                "last_trace_id": func.coalesce(insert.excluded.last_trace_id, MemoryExposure.last_trace_id),
            },
        ).returning(MemoryExposure.memory_id)
        async with get_session() as session:
            written = await session.execute(upsert)
            return len(written.all())

    async def exposure_for_memory(self, tenant_id: str, memory_id: str) -> list[dict]:
        """Every agent ``memory_id`` was handed to in this tenant, latest read first."""
        async with get_read_session() as session:
            rows = await session.execute(
                select(
                    MemoryExposure.agent_id,
                    # Labelled: ``Row.count`` is the tuple method.
                    MemoryExposure.count.label("reads"),
                    MemoryExposure.first_seen,
                    MemoryExposure.last_seen,
                    MemoryExposure.last_trace_id,
                )
                .where(MemoryExposure.tenant_id == tenant_id, MemoryExposure.memory_id == UUID(memory_id))
                .order_by(MemoryExposure.last_seen.desc(), MemoryExposure.agent_id)
            )
            return [
                {
                    "agent_id": r.agent_id,
                    "count": int(r.reads),
                    "first_seen": r.first_seen.isoformat(),
                    "last_seen": r.last_seen.isoformat(),
                    "last_trace_id": r.last_trace_id,
                }
                for r in rows.all()
            ]

    # ------------------------------------------------------------------
    # Memory corrections (migration 073): who to tell about a correction
    # ------------------------------------------------------------------

    async def correction_record(
        self,
        tenant_id: str,
        *,
        event_id: str,
        memory_id: str,
        kind: str,
        actor_kind: str,
        actor_id: str | None,
        corrected_at: datetime,
        old_summary: str | None,
        new_summary: str | None,
        detail: dict,
    ) -> dict | None:
        """Record one correction and the agents to tell; ``None`` when the memory is gone.

        The recipients are the ``memory_exposure`` rows of the memory whose
        ``first_seen`` is before ``corrected_at`` (the agent read the old
        version), less the correcting agent, latest read first, at most
        ``MAX_RECIPIENTS``; ``truncated`` counts the rest. One transaction.

        Idempotent on ``event_id``: a redelivered event returns the record the
        first delivery wrote (``created`` False) and writes nothing.
        """
        mid = UUID(memory_id)
        async with get_session() as session:
            exists = await session.execute(
                select(Memory.id).where(Memory.tenant_id == tenant_id, Memory.id == mid)
            )
            if exists.scalar_one_or_none() is None:
                return None
            inserted = await session.execute(
                pg_insert(MemoryCorrection)
                .values(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    memory_id=mid,
                    event_id=UUID(event_id),
                    kind=kind,
                    actor_kind=actor_kind,
                    actor_id=actor_id,
                    corrected_at=corrected_at,
                    old_summary=old_summary,
                    new_summary=new_summary,
                    detail=detail,
                )
                .on_conflict_do_nothing(index_elements=[MemoryCorrection.event_id])
                .returning(MemoryCorrection.id)
            )
            correction_id = inserted.scalar_one_or_none()
            if correction_id is None:
                existing = await session.execute(
                    select(MemoryCorrection.id).where(MemoryCorrection.event_id == UUID(event_id))
                )
                return {"id": str(existing.scalar_one()), "created": False}

            readers = [
                MemoryExposure.tenant_id == tenant_id,
                MemoryExposure.memory_id == mid,
                MemoryExposure.first_seen < corrected_at,
            ]
            if actor_kind == "agent" and actor_id:
                readers.append(MemoryExposure.agent_id != actor_id)
            total = (
                await session.execute(select(func.count()).select_from(MemoryExposure).where(*readers))
            ).scalar_one()
            listed = (
                await session.execute(
                    select(
                        MemoryExposure.agent_id,
                        MemoryExposure.count.label("reads"),
                        MemoryExposure.first_seen,
                        MemoryExposure.last_seen,
                        MemoryExposure.last_trace_id,
                    )
                    .where(*readers)
                    .order_by(MemoryExposure.last_seen.desc(), MemoryExposure.agent_id)
                    .limit(MAX_RECIPIENTS)
                )
            ).all()
            if listed:
                await session.execute(
                    pg_insert(MemoryCorrectionRecipient).values(
                        [
                            {
                                "correction_id": correction_id,
                                "agent_id": r.agent_id,
                                "tenant_id": tenant_id,
                                "reads": int(r.reads),
                                "first_seen": r.first_seen,
                                "last_seen": r.last_seen,
                                "last_trace_id": r.last_trace_id,
                            }
                            for r in listed
                        ]
                    )
                )
            truncated = max(0, int(total) - len(listed))
            if truncated:
                await session.execute(
                    sql_update(MemoryCorrection)
                    .where(MemoryCorrection.id == correction_id)
                    .values(truncated=truncated)
                )
            return {
                "id": str(correction_id),
                "created": True,
                "recipients": len(listed),
                "truncated": truncated,
            }

    @staticmethod
    def _correction_out(c: MemoryCorrection, recipients: list[MemoryCorrectionRecipient]) -> dict:
        return {
            "id": str(c.id),
            "tenant_id": c.tenant_id,
            "memory_id": str(c.memory_id),
            "event_id": str(c.event_id),
            "kind": c.kind,
            "actor": {"kind": c.actor_kind, "id": c.actor_id},
            "corrected_at": c.corrected_at.isoformat(),
            "old_summary": c.old_summary,
            "new_summary": c.new_summary,
            "detail": c.detail or {},
            "status": c.status,
            "created_at": c.created_at.isoformat(),
            "sent_at": _iso(c.sent_at),
            "sent_by": c.sent_by,
            "bus_checked_at": _iso(c.bus_checked_at),
            "recipients": [
                {
                    "agent_id": r.agent_id,
                    "reads": int(r.reads),
                    "first_seen": r.first_seen.isoformat(),
                    "last_seen": r.last_seen.isoformat(),
                    "last_trace_id": r.last_trace_id,
                    "channel": r.channel,
                    "notice_state": r.notice_state,
                    "confirmed_at": _iso(r.confirmed_at),
                    "notified_at": _iso(r.notified_at),
                    "next_attempt_at": _iso(r.next_attempt_at),
                    "attempts": int(r.attempts or 0),
                    "bus_message_id": r.bus_message_id,
                    "bus_delivery_id": r.bus_delivery_id,
                }
                for r in recipients
            ],
            "counts": {
                "recipients": len(recipients),
                "truncated": int(c.truncated),
                "readers": len(recipients) + int(c.truncated),
                **{state: sum(1 for r in recipients if r.notice_state == state) for state in NOTICE_STATES},
            },
        }

    async def _corrections_with_recipients(
        self, session: AsyncSession, corrections: list[MemoryCorrection]
    ) -> list[dict]:
        if not corrections:
            return []
        rows = await session.execute(
            select(MemoryCorrectionRecipient)
            .where(MemoryCorrectionRecipient.correction_id.in_([c.id for c in corrections]))
            .order_by(MemoryCorrectionRecipient.last_seen.desc(), MemoryCorrectionRecipient.agent_id)
        )
        by_correction: dict[UUID, list[MemoryCorrectionRecipient]] = {}
        for r in rows.scalars().all():
            by_correction.setdefault(r.correction_id, []).append(r)
        return [self._correction_out(c, by_correction.get(c.id, [])) for c in corrections]

    async def correction_get(self, tenant_id: str, correction_id: str) -> dict | None:
        """One correction of this tenant with its recipients; ``None`` when it is not the tenant's."""
        async with get_read_session() as session:
            found = await session.execute(
                select(MemoryCorrection).where(
                    MemoryCorrection.tenant_id == tenant_id, MemoryCorrection.id == UUID(correction_id)
                )
            )
            correction = found.scalar_one_or_none()
            if correction is None:
                return None
            return (await self._corrections_with_recipients(session, [correction]))[0]

    async def corrections_for_memory(self, tenant_id: str, memory_id: str, *, limit: int = 20) -> list[dict]:
        """The memory's corrections in this tenant, newest first, each with its recipients."""
        async with get_read_session() as session:
            found = await session.execute(
                select(MemoryCorrection)
                .where(MemoryCorrection.tenant_id == tenant_id, MemoryCorrection.memory_id == UUID(memory_id))
                .order_by(MemoryCorrection.corrected_at.desc(), MemoryCorrection.id)
                .limit(limit)
            )
            return await self._corrections_with_recipients(session, list(found.scalars().all()))

    async def _correction_in_session(
        self, session: AsyncSession, tenant_id: str, correction_id: UUID
    ) -> dict | None:
        found = await session.execute(
            select(MemoryCorrection).where(
                MemoryCorrection.tenant_id == tenant_id, MemoryCorrection.id == correction_id
            )
        )
        correction = found.scalar_one_or_none()
        if correction is None:
            return None
        return (await self._corrections_with_recipients(session, [correction]))[0]

    async def correction_begin_send(self, tenant_id: str, correction_id: str, *, sent_by: str) -> dict | None:
        """Move a ``preview`` correction to ``sending`` and return it; ``None`` when it is not the tenant's.

        Idempotent: a correction already past ``preview`` is returned as it is,
        with its first ``sent_at`` and ``sent_by``.
        """
        cid = UUID(correction_id)
        async with get_session() as session:
            await session.execute(
                sql_update(MemoryCorrection)
                .where(
                    MemoryCorrection.tenant_id == tenant_id,
                    MemoryCorrection.id == cid,
                    MemoryCorrection.status == "preview",
                )
                .values(status="sending", sent_at=func.now(), sent_by=sent_by)
            )
            return await self._correction_in_session(session, tenant_id, cid)

    async def correction_apply_states(
        self,
        tenant_id: str,
        correction_id: str,
        *,
        recipients: list[dict],
        status: str | None,
        bus_checked_at: datetime | None,
    ) -> dict | None:
        """Write the send/bus outcome of each recipient and the record's status; return the record.

        Each entry of ``recipients`` carries a recipient's whole delivery state
        (``agent_id``, ``notice_state``, ``channel``, ``confirmed_at``,
        ``notified_at``, ``next_attempt_at``, ``attempts``, ``bus_message_id``,
        ``bus_delivery_id``). A recipient already ``confirmed`` keeps that state:
        an agent's own confirm may land between the caller's read and this
        write. ``status`` only moves forward from ``preview``; ``None`` keeps it.
        ``None`` when the correction is not the tenant's.
        """
        cid = UUID(correction_id)
        async with get_session() as session:
            owned = await session.execute(
                select(MemoryCorrection.id).where(
                    MemoryCorrection.tenant_id == tenant_id, MemoryCorrection.id == cid
                )
            )
            if owned.scalar_one_or_none() is None:
                return None
            for r in recipients:
                state = r["notice_state"]
                stmt = sql_update(MemoryCorrectionRecipient).where(
                    MemoryCorrectionRecipient.tenant_id == tenant_id,
                    MemoryCorrectionRecipient.correction_id == cid,
                    MemoryCorrectionRecipient.agent_id == r["agent_id"],
                )
                if state != "confirmed":
                    stmt = stmt.where(MemoryCorrectionRecipient.notice_state != "confirmed")
                await session.execute(
                    stmt.values(
                        notice_state=state,
                        channel=r.get("channel"),
                        confirmed_at=r.get("confirmed_at"),
                        notified_at=r.get("notified_at"),
                        next_attempt_at=r.get("next_attempt_at"),
                        attempts=int(r.get("attempts") or 0),
                        bus_message_id=r.get("bus_message_id"),
                        bus_delivery_id=r.get("bus_delivery_id"),
                    )
                )
            if status is not None or bus_checked_at is not None:
                stmt_c = sql_update(MemoryCorrection).where(
                    MemoryCorrection.tenant_id == tenant_id, MemoryCorrection.id == cid
                )
                if status is not None:
                    stmt_c = stmt_c.where(MemoryCorrection.status != "preview").values(status=status)
                if bus_checked_at is not None:
                    stmt_c = stmt_c.values(bus_checked_at=bus_checked_at)
                await session.execute(stmt_c)
            return await self._correction_in_session(session, tenant_id, cid)

    async def correction_confirm(self, tenant_id: str, correction_id: str, *, agent_id: str) -> dict | None:
        """Mark ``agent_id``'s notice ``confirmed`` and return the record.

        ``None`` when the correction is not the tenant's or the agent is not a
        recipient. Idempotent: a second confirm keeps the first ``confirmed_at``.
        """
        cid = UUID(correction_id)
        async with get_session() as session:
            confirmed = await session.execute(
                sql_update(MemoryCorrectionRecipient)
                .where(
                    MemoryCorrectionRecipient.tenant_id == tenant_id,
                    MemoryCorrectionRecipient.correction_id == cid,
                    MemoryCorrectionRecipient.agent_id == agent_id,
                )
                .values(
                    notice_state="confirmed",
                    confirmed_at=func.coalesce(MemoryCorrectionRecipient.confirmed_at, func.now()),
                    next_attempt_at=None,
                )
                .returning(MemoryCorrectionRecipient.agent_id)
            )
            if confirmed.scalar_one_or_none() is None:
                return None
            return await self._correction_in_session(session, tenant_id, cid)

    async def correction_notices_for_agent(
        self, tenant_id: str, agent_id: str, *, limit: int = 3, max_age_days: int = 7
    ) -> list[dict]:
        """Corrections this agent still has to hear about on its next recall, newest first.

        The guaranteed path (CP-13): the agent is a recipient of a correction
        that has been sent (any status past ``preview``: ``sending`` while a
        peer still waits on the bus, ``closed`` once every peer confirmed or
        failed, and a failed one is exactly who this is for) younger than
        ``max_age_days``, and its notice is not ``confirmed``, whatever the
        channel. A bus message is only the fast path: the bus accepts a notice
        for any agent in the agents table, and a row there (e.g. written by a
        tenant-key search naming ``caller_agent_id``) does not mean anyone
        listens on the bus for it. One probe of
        ``ix_memory_correction_recipient_agent`` (migration 074), at most 50
        rows per correction. On the replica like every recall read: a notice
        confirmed a moment ago can show once more under lag.

        A summary that quotes a memory deleted since (soft-deleted, or purged:
        a conflict review's other memory) is ``None``. The notice is still
        owed, since a delete is itself a correction, but shows none of the
        deleted text. That check is one more primary-key read, only when there
        are notices.
        """
        r, c = MemoryCorrectionRecipient, MemoryCorrection
        async with get_read_session() as session:
            rows = await session.execute(
                select(
                    c.id,
                    c.memory_id,
                    c.kind,
                    c.detail,
                    c.old_summary,
                    c.new_summary,
                    c.corrected_at,
                    r.notice_state,
                    r.notified_at,
                )
                .select_from(r)
                .join(c, c.id == r.correction_id)
                .where(
                    r.tenant_id == tenant_id,
                    r.agent_id == agent_id,
                    r.notice_state != "confirmed",
                    c.status != "preview",
                    c.corrected_at > func.now() - timedelta(days=max_age_days),
                )
                .order_by(c.corrected_at.desc(), c.id)
                .limit(limit)
            )
            found = [(row, *self._notice_quotes(row.kind, row.memory_id, row.detail)) for row in rows.all()]
            quoted = {m for _, old, new in found for m in (old, new) if m is not None}
            live: set[UUID] = set()
            if quoted:
                live = set(
                    (
                        await session.execute(
                            select(Memory.id).where(
                                Memory.tenant_id == tenant_id,
                                Memory.id.in_(list(quoted)),
                                Memory.deleted_at.is_(None),
                                Memory.status != "deleted",
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
            return [
                {
                    "correction_id": str(row.id),
                    "memory_id": str(row.memory_id),
                    "old_summary": row.old_summary if old is None or old in live else None,
                    "new_summary": row.new_summary if new is None or new in live else None,
                    "corrected_at": row.corrected_at.isoformat(),
                    "notice_state": row.notice_state,
                    "notified_at": _iso(row.notified_at),
                }
                for row, old, new in found
            ]

    @staticmethod
    def _notice_quotes(kind: str, memory_id: UUID, detail: dict | None) -> tuple[UUID | None, UUID | None]:
        """The memories a correction's old and new summaries quote; ``None`` for a summary that quotes none.

        An edit quotes the corrected memory before and after. A conflict review
        quotes the pair: the corrected memory, then the other one
        (``related_memory_id``). An id there that doesn't parse reads as the nil
        UUID, which no memory has, so that text is withheld too. A status change
        and an unverify carry statuses, not text.
        """
        if kind == "content_edit":
            return memory_id, memory_id
        if kind == "conflict_resolve":
            try:
                related = UUID(str((detail or {}).get("related_memory_id")))
            except ValueError:
                related = UUID(int=0)
            return memory_id, related
        return None, None

    async def correction_notices_delivered(
        self, tenant_id: str, agent_id: str, correction_ids: list[str]
    ) -> int:
        """A recall just handed ``agent_id`` these notices: mark each ``delivered``; the rows changed.

        The recall channel's "the agent has seen it", as a bus claim is for the
        bus. Only a notice not yet past delivery moves (``pending`` / ``sent``
        / ``unreachable``, the last for rows written before ``unreachable`` was
        retired), on either channel: a bus ``sent`` the agent never claimed is
        seen once a recall shows it. ``confirmed``, ``late`` and ``failed``
        never move. ``notified_at`` keeps the first time (a bus send already
        set it). Idempotent: a repeat matches nothing.
        """
        r = MemoryCorrectionRecipient
        async with get_session() as session:
            result = await session.execute(
                sql_update(r)
                .where(
                    r.tenant_id == tenant_id,
                    r.agent_id == agent_id,
                    r.correction_id.in_([UUID(c) for c in correction_ids]),
                    r.notice_state.in_(("pending", "sent", "unreachable")),
                )
                .values(notice_state="delivered", notified_at=func.coalesce(r.notified_at, func.now()))
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def baton_recipients_record(
        self,
        tenant_id: str,
        baton_id: str,
        *,
        from_agent: str,
        goal: str,
        created_at: datetime,
        recipients: list[dict],
    ) -> int:
        """The bus sent a baton: one ``delivered`` row per receiver; the rows written.

        Handoff batons, D4. Idempotent: a retried send (same baton, same
        receiver) keeps the row it wrote first, and its state.
        """
        if not recipients:
            return 0
        bid = UUID(baton_id)
        async with get_session() as session:
            result = await session.execute(
                pg_insert(BatonRecipient)
                .values(
                    [
                        {
                            "tenant_id": tenant_id,
                            "baton_id": bid,
                            "agent_id": r["agent_id"],
                            "from_agent": from_agent,
                            "goal": goal,
                            "created_at": created_at,
                            "message_id": r.get("message_id"),
                        }
                        for r in recipients
                    ]
                )
                .on_conflict_do_nothing(index_elements=["tenant_id", "baton_id", "agent_id"])
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def baton_recipients_for_baton(self, tenant_id: str, baton_id: str) -> list[dict]:
        """Every receiver row of one baton, by agent: what the bus's status read merges in.

        ``from_agent`` lets core-api check that a writer tagging a memory with
        this baton is its sender or one of its receivers.
        """
        r = BatonRecipient
        async with get_read_session() as session:
            rows = await session.execute(
                select(r.agent_id, r.from_agent, r.state, r.accepted_at, r.accepted_via)
                .where(r.tenant_id == tenant_id, r.baton_id == UUID(baton_id))
                .order_by(r.agent_id)
            )
            return [
                {
                    "agent_id": row.agent_id,
                    "from_agent": row.from_agent,
                    "state": row.state,
                    "accepted_at": _iso(row.accepted_at),
                    "accepted_via": row.accepted_via,
                }
                for row in rows.all()
            ]

    async def baton_notices_for_agent(
        self, tenant_id: str, agent_id: str, *, limit: int = 2, max_age_days: int = 7
    ) -> list[dict]:
        """Batons still waiting on this agent, newest first: the recall fallback (D4).

        ``delivered`` rows younger than ``max_age_days``. One probe of the
        partial ``ix_baton_recipient_waiting`` (migration 076). On the replica
        like every recall read: a baton accepted a moment ago can show once
        more under lag.
        """
        r = BatonRecipient
        async with get_read_session() as session:
            rows = await session.execute(
                select(r.baton_id, r.from_agent, r.goal, r.created_at, r.message_id, r.bus_checked_at)
                .where(
                    r.tenant_id == tenant_id,
                    r.agent_id == agent_id,
                    r.state == "delivered",
                    r.created_at > func.now() - timedelta(days=max_age_days),
                )
                .order_by(r.created_at.desc(), r.baton_id)
                .limit(limit)
            )
            return [
                {
                    "baton_id": str(row.baton_id),
                    "from_agent": row.from_agent,
                    "goal": row.goal,
                    "created_at": row.created_at.isoformat(),
                    "message_id": row.message_id,
                    "bus_checked_at": _iso(row.bus_checked_at),
                }
                for row in rows.all()
            ]

    async def baton_accept(
        self, tenant_id: str, baton_id: str, agent_id: str, *, via: str, state: str = "accepted"
    ) -> dict | None:
        """``agent_id`` took the baton up; its row. ``None`` when it is not a receiver.

        Only a ``delivered`` row moves (to ``accepted`` or ``replied``), so a
        repeat keeps the first ``accepted_at`` and ``accepted_via``.
        """
        r = BatonRecipient
        bid = UUID(baton_id)
        mine = (r.tenant_id == tenant_id, r.baton_id == bid, r.agent_id == agent_id)
        async with get_session() as session:
            await session.execute(
                sql_update(r)
                .where(*mine, r.state == "delivered")
                .values(state=state, accepted_at=func.now(), accepted_via=via)
            )
            row = (
                await session.execute(
                    select(r.baton_id, r.agent_id, r.from_agent, r.state, r.accepted_at, r.message_id).where(
                        *mine
                    )
                )
            ).one_or_none()
            if row is None:
                return None
            return {
                "baton_id": str(row.baton_id),
                "agent_id": row.agent_id,
                "from_agent": row.from_agent,
                "state": row.state,
                "accepted_at": _iso(row.accepted_at),
                "message_id": row.message_id,
            }

    async def baton_bus_checked(self, tenant_id: str, agent_id: str, baton_ids: list[str]) -> int:
        """core-api read the bus state of these rows just now; the rows changed."""
        r = BatonRecipient
        async with get_session() as session:
            result = await session.execute(
                sql_update(r)
                .where(
                    r.tenant_id == tenant_id,
                    r.agent_id == agent_id,
                    r.baton_id.in_([UUID(b) for b in baton_ids]),
                )
                .values(bus_checked_at=func.now())
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def value_query(self, tenant_id: str, *, start: datetime, end: datetime, top: int = 8) -> dict:
        """One tenant's value figures in ``[start, end)``."""
        in_window = (MemoryReuse.first_recalled_at >= start, MemoryReuse.first_recalled_at < end)
        reuse = (
            select(
                MemoryReuse.session_id,
                MemoryReuse.memory_id,
                MemoryReuse.reader_agent_id,
                MemoryReuse.writer_agent_id,
                MemoryReuse.first_recalled_at,
                MemoryOrigin.origin_seconds,
                MemoryOrigin.origin_calls,
                MemoryOrigin.origin_tokens_in,
                MemoryOrigin.origin_tokens_out,
                MemoryOrigin.origin_turns,
                MemoryOrigin.memory_id.is_not(None).label("origin_recorded"),
                MemoryReuse.outcome,
            )
            .outerjoin(MemoryOrigin, MemoryOrigin.memory_id == MemoryReuse.memory_id)
            .where(MemoryReuse.tenant_id == tenant_id, *in_window)
            .subquery()
        )
        cross = (
            (reuse.c.reader_agent_id != "")
            & (reuse.c.writer_agent_id != "")
            & (reuse.c.reader_agent_id != reuse.c.writer_agent_id)
        )
        async with get_read_session() as session:
            totals = (
                (
                    await session.execute(
                        select(
                            func.count().label("reuses"),
                            # Helped = recalled a memory whose origin was recorded, so
                            # the work behind it is known. Recalls of memories older
                            # than value metering count as reuse, not as help.
                            func.count(func.distinct(reuse.c.session_id))
                            .filter(reuse.c.origin_recorded)
                            .label("sessions_helped"),
                            func.count().filter(reuse.c.origin_recorded).label("reuses_with_origin"),
                            func.count(func.distinct(reuse.c.memory_id)).label("memories_reused"),
                            func.coalesce(func.sum(reuse.c.origin_seconds), 0).label("origin_seconds"),
                            func.count(reuse.c.origin_seconds).label("reuses_with_time"),
                            func.coalesce(func.sum(reuse.c.origin_calls), 0).label("origin_calls"),
                            func.coalesce(func.sum(reuse.c.origin_tokens_in), 0).label("origin_tokens_in"),
                            func.coalesce(func.sum(reuse.c.origin_tokens_out), 0).label("origin_tokens_out"),
                            func.count(reuse.c.origin_tokens_in).label("reuses_with_tokens"),
                            func.coalesce(func.sum(reuse.c.origin_turns), 0).label("origin_turns"),
                            func.count().filter(cross).label("cross_agent_reuses"),
                            # Confirmed: the session later reported success for work
                            # that named this memory (Evolve).
                            func.count().filter(reuse.c.outcome == "success").label("confirmed_reuses"),
                            func.coalesce(
                                func.sum(reuse.c.origin_seconds).filter(reuse.c.outcome == "success"), 0
                            ).label("confirmed_seconds"),
                            func.coalesce(
                                func.sum(
                                    func.coalesce(reuse.c.origin_tokens_in, 0)
                                    + func.coalesce(reuse.c.origin_tokens_out, 0)
                                ).filter(reuse.c.outcome == "success"),
                                0,
                            ).label("confirmed_tokens"),
                            func.count().filter(reuse.c.outcome == "failure").label("failed_reuses"),
                        )
                    )
                )
                .mappings()
                .one()
            )
            sessions = await session.scalar(
                select(func.count())
                .select_from(AgentSession)
                .where(
                    AgentSession.tenant_id == tenant_id,
                    AgentSession.last_seen >= start,
                    AgentSession.first_seen < end,
                )
            )
            day = func.date_trunc("day", reuse.c.first_recalled_at)
            daily = (
                (
                    await session.execute(
                        select(
                            day.label("day"),
                            func.count().label("reuses"),
                            func.coalesce(func.sum(reuse.c.origin_seconds), 0).label("origin_seconds"),
                        )
                        .group_by(day)
                        .order_by(day)
                    )
                )
                .mappings()
                .all()
            )

            async def leaders(column: Any) -> list[dict]:
                rows = (
                    (
                        await session.execute(
                            select(
                                column.label("agent_id"),
                                func.count().label("reuses"),
                                func.coalesce(func.sum(reuse.c.origin_seconds), 0).label("origin_seconds"),
                            )
                            .where(column != "", cross)
                            .group_by(column)
                            .order_by(func.count().desc())
                            .limit(top)
                        )
                    )
                    .mappings()
                    .all()
                )
                return [
                    {k: int(v) if isinstance(v, int | Decimal) else v for k, v in r.items()} for r in rows
                ]

            teachers = await leaders(reuse.c.writer_agent_id)
            learners = await leaders(reuse.c.reader_agent_id)
            # Confirmed only: a person resolved it. Dismissed ones were false
            # alarms; pending ones are not prevented yet, so they are reported
            # as waiting rather than counted.
            decided = func.coalesce(MemoryConflict.resolved_at, MemoryConflict.created_at)
            conflicts = await session.scalar(
                select(func.count())
                .select_from(MemoryConflict)
                .where(
                    MemoryConflict.tenant_id == tenant_id,
                    MemoryConflict.review_status == "resolved",
                    decided >= start,
                    decided < end,
                )
            )
            pending = await session.scalar(
                select(func.count())
                .select_from(MemoryConflict)
                .where(MemoryConflict.tenant_id == tenant_id, MemoryConflict.review_status == "pending")
            )
            changed = func.coalesce(Memory.status_changed_at, Memory.created_at)
            superseded = await session.scalar(
                select(func.count())
                .select_from(Memory)
                .where(
                    Memory.tenant_id == tenant_id,
                    Memory.status == "outdated",
                    changed >= start,
                    changed < end,
                )
            )
        return {
            "totals": {k: int(v) for k, v in totals.items()},
            "sessions": int(sessions or 0),
            "daily": [
                {
                    "day": r["day"].date().isoformat(),
                    "reuses": int(r["reuses"]),
                    "origin_seconds": int(r["origin_seconds"]),
                }
                for r in daily
            ],
            "teachers": teachers,
            "learners": learners,
            "prevented": {
                "conflicts_resolved": int(conflicts or 0),
                "outdated_kept_out": int(superseded or 0),
                "conflicts_waiting": int(pending or 0),
            },
        }

    async def evidence_coverage(self, tenant_id: str, *, start: datetime, end: datetime) -> dict:
        """The evidence contract's two done-when numbers for one tenant, as counts.

        Over the returned candidates of recalls logged in ``[start, end)``, and
        over the tenant's live memories (all of them, and those written in the
        window). Aggregates only: one pass over the tenant's memories, one over
        its recall log in the window. ``verification`` reads the partial index
        ``ix_memories_verification`` for every status but the default, which is
        the remainder.
        """
        agent = Memory.agent_id.is_not(None) & func.btrim(Memory.agent_id).not_in(PLACEHOLDER_AGENT_IDS)
        written = Memory.created_at.is_not(None)
        trace = func.coalesce(func.btrim(Memory.trace_id), "") != ""
        tool_call = func.coalesce(func.btrim(Memory.tool_call_id), "") != ""
        uri = func.lower(func.btrim(func.coalesce(Memory.source_uri, "")))
        placeholder_uri = _non_evidence_source_uri_sql(uri)
        real_uri = (uri != "") & ~placeholder_uri
        counts = [
            func.count(Memory.id).label("rows"),
            func.count().filter(agent).label("with_agent"),
            func.count().filter(written).label("with_written_at"),
            func.count().filter(trace).label("with_trace_id"),
            func.count().filter(agent & written & trace).label("provenance"),
            func.count().filter(tool_call).label("with_tool_call_id"),
            func.count().filter(real_uri).label("with_real_source_uri"),
            func.count().filter(placeholder_uri).label("non_evidence_source_uri"),
            func.count().filter(tool_call | real_uri).label("external_evidence"),
        ]
        in_window = func.coalesce((Memory.created_at >= start) & (Memory.created_at < end), False)
        live = (Memory.tenant_id == tenant_id, Memory.deleted_at.is_(None))
        async with get_read_session() as session:
            by_window = (
                (
                    await session.execute(
                        select(in_window.label("in_window"), *counts)
                        .where(*live)
                        # By output name: the window bounds bind as fresh
                        # parameters, so a repeated expression would not match.
                        .group_by(literal_column("in_window"))
                    )
                )
                .mappings()
                .all()
            )
            # Outer join: a candidate whose memory row is gone is counted in
            # ``returned`` but carries nothing, so it lands in ``memory_gone``.
            returned = (
                (
                    await session.execute(
                        select(
                            func.count().label("returned"),
                            func.count(func.distinct(RecallEvent.id)).label("events_with_results"),
                            *counts,
                        )
                        .select_from(RecallCandidate)
                        .join(RecallEvent, RecallEvent.id == RecallCandidate.recall_event_id)
                        .outerjoin(
                            Memory, (Memory.id == RecallCandidate.memory_id) & (Memory.tenant_id == tenant_id)
                        )
                        .where(
                            RecallEvent.tenant_id == tenant_id,
                            RecallEvent.ts >= start,
                            RecallEvent.ts < end,
                            RecallCandidate.returned.is_(True),
                        )
                    )
                )
                .mappings()
                .one()
            )
            events = await session.scalar(
                select(func.count())
                .select_from(RecallEvent)
                .where(RecallEvent.tenant_id == tenant_id, RecallEvent.ts >= start, RecallEvent.ts < end)
            )
            checked = (
                await session.execute(
                    select(Memory.verification_status, func.count())
                    .where(*live, Memory.verification_status != DEFAULT_VERIFICATION_STATUS)
                    .group_by(Memory.verification_status)
                )
            ).all()

        def as_counts(row: Any) -> dict:
            return {c.name: int((row or {}).get(c.name) or 0) for c in counts}

        windowed = next((r for r in by_window if r["in_window"]), None)
        all_rows = {c.name: sum(int(r[c.name] or 0) for r in by_window) for c in counts}
        verification = {status: int(n) for status, n in checked}
        verification[DEFAULT_VERIFICATION_STATUS] = all_rows["rows"] - sum(verification.values())
        candidates = as_counts(returned)
        return {
            "memories": all_rows,
            "memories_in_window": as_counts(windowed),
            "recall": {
                "events": int(events or 0),
                "events_with_results": int(returned["events_with_results"] or 0),
                "returned": int(returned["returned"] or 0),
                "memory_gone": int(returned["returned"] or 0) - candidates["rows"],
                **candidates,
            },
            "verification": verification,
        }

    async def tenant_usage_query(
        self,
        tenant_id: str,
        *,
        period_start: datetime | None = None,
        periods: int = 6,
    ) -> list[dict]:
        """Per-period, per-operation totals for ONE tenant.

        Takes a binding singular ``tenant_id`` (#1095, contract step). It used
        to take a ``tenant_ids`` LIST and sum across it, because the consumer
        bills an ORGANISATION and an org owns several tenants. That summing now
        happens in ``platform-admin-api``, which owns the org->tenant mapping;
        this service does not, so a list arriving here could never be checked
        against the caller and was simply the caller naming its own scope.
        Returns
        ``[{"period_start": iso-string, "operations": {op: total}}, ...]``,
        newest period first.

        ``period_start`` pins one period. Otherwise the newest ``periods``
        periods THAT HAVE DATA are returned — not the last N calendar months,
        which would spend a slot on a quiet month. That matches what the counter
        table can answer: it has no row for a period nobody used.

        Operation names are passed through as stored, not mapped onto a fixed
        set. See ``core_api.services.usage_service.OperationType`` for the ones
        core-api currently emits; the table keys the operation as data
        deliberately, so a new one needs no migration.
        """

        # No ORDER BY on the aggregate: the newest-first contract is met by
        # sorting the reshaped result below, which is at most ``periods``
        # entries, rather than asking Postgres to sort every grouped row.
        totals = (
            select(
                TenantUsageCounter.period_start,
                TenantUsageCounter.operation,
                func.sum(TenantUsageCounter.count).label("total"),
            )
            .where(TenantUsageCounter.tenant_id == tenant_id)
            .group_by(TenantUsageCounter.period_start, TenantUsageCounter.operation)
        )
        if period_start is not None:
            totals = totals.where(TenantUsageCounter.period_start == period_start)
        else:
            # Ranked over the AGGREGATE, not the base table. Two things fall out
            # of that.
            #
            # A plain LIMIT would cut mid-period, since one period contributes
            # one row per operation. ``dense_rank`` ties every row of a period
            # to one rank, so ``<= periods`` keeps whole periods —
            # ``test_periods_means_periods_not_rows`` pins that.
            #
            # And choosing the window with a second subquery over
            # ``tenant_usage_counters`` reads it twice: EXPLAIN gives that shape
            # two ``Seq Scan``s on the table joined by a Hash Join, against one
            # for this shape. Neither can prune by ``period_start`` — the
            # composite index leads on ``tenant_id`` with ``operation`` in the
            # middle — so each pass costs the named tenants' whole history.
            # Ranking the aggregate pays that once, over a row set bounded by
            # periods x operations, and Postgres additionally caps the window
            # with a ``Run Condition`` on the rank.
            agg = totals.cte("tenant_usage_agg")
            ranked = select(
                agg.c.period_start,
                agg.c.operation,
                agg.c.total,
                func.dense_rank().over(order_by=agg.c.period_start.desc()).label("rnk"),
            ).subquery()
            totals = select(ranked.c.period_start, ranked.c.operation, ranked.c.total).where(
                ranked.c.rnk <= periods
            )

        async with get_session() as session:
            rows = (await session.execute(totals)).all()

        by_period: dict[datetime, dict[str, int]] = {}
        for period, operation, total in rows:
            by_period.setdefault(period, {})[operation] = int(total)
        return [
            {"period_start": period.isoformat(), "operations": operations}
            for period, operations in sorted(by_period.items(), reverse=True)
        ]

    # ------------------------------------------------------------------
    # H) Entity links (memory side)
    # ------------------------------------------------------------------

    async def memory_add_entity_links(
        self,
        memory_id: UUID,
        tenant_id: str,
        links: list[dict],
    ) -> bool:
        """Link entities to one memory, both endpoints scoped to ``tenant_id``.

        Returns ``False`` when the memory is not in ``tenant_id`` or any named
        entity is not, having written nothing; ``True`` when the links are in.

        ``memory_entity_links`` has no ``tenant_id`` of its own, so the join row
        cannot carry a predicate — but both parents do (``Memory.tenant_id``,
        ``Entity.tenant_id``), which is what makes an existence check sufficient
        and a schema change unnecessary.

        **Both sides are load-bearing and neither implies the other.** Checking
        only the memory lets a caller staple a foreign entity onto their own
        memory, pulling another tenant's graph node into their namespace;
        checking only the entities lets them staple their own entity onto a
        foreign memory. The two failures are independent, so the checks are too.

        One ``False`` for "no such memory", "not your memory" and "not your
        entity" alike: distinguishing them would answer as an existence oracle
        for memory and entity UUIDs, which is the thing a service that
        authenticates nothing (GHSA-wgvw-28pq-jc36) must not do.

        The check and the insert share a session and neither parent's
        ``tenant_id`` is caller-writable — ``_ENTITY_UPDATABLE_FIELDS`` omits it
        on entities (#1081) and ``_MEMORY_IMMUTABLE_FIELDS`` names it on
        memories (#1118) — so a row cannot change hands between the two.

        Shares ``_owned_link_endpoints`` with ``POST /entities/links/bulk``
        (#1124), so both writers to this join table resolve ownership the same
        way and a fix to one cannot miss the other.
        """
        # Bulk-insert with ``ON CONFLICT (memory_id, entity_id) DO NOTHING``
        # so a pair another writer already committed is skipped instead of
        # raising a unique violation (CAURA-686). Each ``link`` dict carries
        # ``entity_id`` (UUID) and ``role`` (str).
        #
        # It does NOT keep concurrent writers off ``Lock/transactionid``, which
        # is what an earlier version of this comment claimed and why nothing
        # here was ordered; ``_ordered_link_rows`` carries the correction and
        # the measurement.
        if not links:
            # Nothing is written, so there is nothing to scope. Reported as
            # success rather than checked-then-succeeded: the answer is the
            # same for every tenant, so it discloses nothing either way.
            return True
        entity_ids = {link["entity_id"] for link in links}
        # Ordered + deduped so two concurrent statements over an overlapping
        # set cannot form a lock cycle.
        # ``source=caller``: this is ``PATCH /memories/{id}``'s ``entity_links``,
        # which is a caller-owned additive API. The edit-time graph reset spares
        # these — see ``_delete_entity_artifacts``.
        rows = _ordered_link_rows(
            [
                {
                    "memory_id": memory_id,
                    "entity_id": link["entity_id"],
                    "role": link["role"],
                    "source": LINK_SOURCE_CALLER,
                }
                for link in links
            ]
        )
        async with get_session() as session:
            owned_memories, owned_entities = await self._owned_link_endpoints(
                session, tenant_id, {memory_id}, entity_ids
            )
            # Set difference on the entity side, not a count: a caller who
            # repeats one owned id enough times would satisfy
            # ``len(found) == len(requested)`` while a foreign id rode along in
            # the same request.
            if memory_id not in owned_memories or entity_ids - owned_entities:
                return False
            stmt = (
                pg_insert(MemoryEntityLink)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["memory_id", "entity_id"])
            )
            await session.execute(stmt)
            return True

    async def memory_get_entity_links_for_memories(
        self,
        memory_ids: list[UUID],
        tenant_id: str,
    ) -> dict[UUID, list[dict]]:
        """Links for these memories, restricted to ``tenant_id`` on both ends.

        A memory outside the tenant is absent from the result rather than
        rejected: the caller passes a list, and a per-id error would say which
        of the ids exist elsewhere. Absent and "has no links" are already the
        same answer here — the old code omitted link-less memories too — so the
        result shape discloses nothing new.

        See ``_link_within_tenant`` for why both ends are checked and not just
        the memory side the caller named.
        """
        if not memory_ids:
            return {}
        async with get_session() as session:
            result = await session.execute(
                select(MemoryEntityLink).where(
                    MemoryEntityLink.memory_id.in_(memory_ids),
                    _link_within_tenant(tenant_id),
                )
            )
            links_by_memory: dict[UUID, list[dict]] = {}
            for link in result.scalars().all():
                links_by_memory.setdefault(link.memory_id, []).append(
                    {"entity_id": link.entity_id, "role": link.role}
                )
            return links_by_memory

    async def memory_get_memories_by_ids(
        self,
        memory_ids: list[UUID],
        *,
        tenant_id: str,
        with_embedding: bool = False,
    ) -> dict[UUID, Memory]:
        """Fetch multiple memories by ID within one tenant, as {id: Memory}.

        ``tenant_id`` is required and is applied in SQL. This method used to
        take ids alone and return whatever they matched, leaving the caller to
        compare ``tenant_id`` on each row afterwards — which is the primitive
        GHSA-wgvw-28pq-jc36 describes. Two things were wrong with that. The
        filter was optional one layer up, so a request that omitted it got
        every row it named; and even when supplied, the rows crossed the
        database boundary before anything checked them, so the protection was a
        Python comparison the next refactor could drop with no test failing.

        Filtering here means another tenant's row is never selected at all.

        The rows leave out their vectors unless ``with_embedding`` (L-189): only
        the bulk re-embed reads one.
        """
        if not memory_ids:
            return {}
        async with get_session() as session:
            stmt = (
                select(Memory)
                .options(*_without_vectors(keep_embedding=with_embedding))
                .where(
                    Memory.id.in_(memory_ids),
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
            )
            result = await session.execute(stmt)
            return {m.id: m for m in result.scalars().all()}

    # ------------------------------------------------------------------
    # B) Fix 2 Phase 2 — fleet/admin discovery + detail + bulk mutations
    # ------------------------------------------------------------------

    async def memory_fleet_distribution(
        self,
        tenant_id: str | None,
        *,
        exclude_scope_agent: bool,
    ) -> list[dict]:
        """Distinct ``fleet_id`` with memory + distinct-agent counts, desc.

        Serves both the tenant-facing ``/fleets`` (``exclude_scope_agent``
        True — no caller identity to legitimately see ``scope_agent`` rows,
        so they're excluded the same way ``list_by_filters`` does; False for a
        signed-in person, who sees every scope) and the
        admin ``/admin/fleets`` (``exclude_scope_agent`` False, cross-tenant
        when ``tenant_id`` is None). Read-only (reader replica).
        """
        filters: list[ColumnElement[bool]] = [
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
            Memory.fleet_id.isnot(None),
        ]
        if exclude_scope_agent:
            # ``Memory.visibility`` is NOT NULL with a server default, so the
            # three-valued-logic NULL pitfall doesn't apply.
            filters.append(Memory.visibility != "scope_agent")
        if tenant_id is not None:
            filters.append(Memory.tenant_id == tenant_id)
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    select(
                        Memory.fleet_id,
                        func.count(),
                        func.count(func.distinct(Memory.agent_id)),
                    )
                    .where(*filters)
                    .group_by(Memory.fleet_id)
                    .order_by(func.count().desc())
                )
            ).all()
        return [{"fleet_id": r[0], "memory_count": r[1], "agent_count": r[2]} for r in rows]

    async def memory_get_detail(
        self,
        memory_id: UUID,
        tenant_id: str,
        *,
        include_held: bool = False,
    ) -> dict | None:
        """Bundle a single memory's full row + entity links + embedding stats.

        The raw pgvector NEVER crosses the wire: embedding min/max/mean/
        non_zero/dimensions and a first-20 preview are computed here and the
        embedding column is stripped from the returned row dict. The memory
        row and its entity-link outerjoin are fetched in two queries in one
        session (no per-link N+1). Returns None when the row is absent, soft-
        deleted, or belongs to another tenant, and when it is held unless
        ``include_held`` (a person reviewing it). Read-only (reader replica).
        """
        async with get_read_session() as session:
            # Fetch the memory + its agent label in one query (the agent join is
            # free — 1:0..1 on the unique (tenant_id, agent_id)), consistent with
            # the other read paths; entity links are the second query below.
            #
            # Tenant, deletion and hold are in the statement, as in
            # ``memory_get_by_id_for_tenant``, not compared in Python after the
            # fetch: then another tenant's row crossed the database boundary
            # first, and the protection was a comparison a later edit could drop.
            stmt = (
                select(Memory, *_AUTHOR_COLUMNS)
                .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
                .where(
                    Memory.id == memory_id,
                    Memory.tenant_id == tenant_id,
                    Memory.deleted_at.is_(None),
                )
            )
            if not include_held:
                stmt = stmt.where(Memory.status != QUARANTINED_MEMORY_STATUS)
            mem_row = (await session.execute(stmt)).one_or_none()
            if mem_row is None:
                return None
            [memory] = _attach_author([mem_row])

            link_rows = (
                await session.execute(
                    # M-64, and not part of that finding's text — the same
                    # disclosure through a second door. The MEMORY is
                    # tenant-checked above, the link row has no tenant column of
                    # its own, and the entity was joined on id alone: a
                    # straddling link (this tenant's memory, another tenant's
                    # entity) handed back that entity's ``canonical_name`` and
                    # ``attributes`` below. The write path has refused to create
                    # those since #1085/#1124, which is exactly why the ones that
                    # remain are historical and unreachable by any later guard.
                    #
                    # Stays an OUTER join, so the entry keeps its ``entity_id``
                    # and ``role`` and simply loses the fields it should never
                    # have carried — the None branch below already handles it.
                    select(MemoryEntityLink, Entity)
                    .outerjoin(
                        Entity,
                        and_(
                            MemoryEntityLink.entity_id == Entity.id,
                            Entity.tenant_id == tenant_id,
                        ),
                    )
                    .where(MemoryEntityLink.memory_id == memory_id)
                )
            ).all()
            entity_links: list[dict] = []
            for link, entity in link_rows:
                entry: dict = {"entity_id": str(link.entity_id), "role": link.role}
                if entity is not None:
                    entry["entity_type"] = entity.entity_type
                    entry["canonical_name"] = entity.canonical_name
                    entry["attributes"] = entity.attributes
                entity_links.append(entry)

            embedding_preview: list[float] | None = None
            embedding_stats: dict | None = None
            if memory.embedding is not None:
                vec = [float(v) for v in memory.embedding]
                if vec:
                    embedding_preview = vec[:20]
                    embedding_stats = {
                        "dimensions": len(vec),
                        "min": round(min(vec), 6),
                        "max": round(max(vec), 6),
                        "mean": round(sum(vec) / len(vec), 6),
                        "non_zero": sum(1 for v in vec if abs(v) > 1e-8),
                    }

            # MEMORY_LIST_FIELDS excludes embedding + search_vector: the client
            # consumes the server-computed preview/stats, never the raw vector,
            # so it's neither serialised nor shipped.
            row = orm_to_dict(memory, MEMORY_LIST_FIELDS)
        return {
            "memory": row,
            "entity_links": entity_links,
            "embedding_preview": embedding_preview,
            "embedding_stats": embedding_stats,
        }

    async def memory_contradiction_rows(
        self,
        memory_id: UUID,
        tenant_id: str,
    ) -> dict | None:
        """Bundle the 3 contradiction reads in one round-trip.

        Returns ``{memory, supersessors[], older|null}`` as flat row dicts;
        the upstream core-api keeps the ``_reason_for`` / direction /
        ``detection_status`` shaping. The cross-tenant ``older`` guard
        (a corrupted ``supersedes_id`` pointing at another tenant's row)
        is enforced here so the leak never crosses the wire. Returns None
        when the target memory is absent/soft-deleted/wrong tenant.
        Read-only (reader replica).
        """
        async with get_read_session() as session:
            memory = await session.get(Memory, memory_id)
            if (
                memory is None
                or memory.tenant_id != tenant_id
                or memory.deleted_at is not None
                or memory.status == QUARANTINED_MEMORY_STATUS
            ):
                return None

            not_gone = (
                Memory.tenant_id == tenant_id,
                Memory.deleted_at.is_(None),
                Memory.status != QUARANTINED_MEMORY_STATUS,
            )
            supersessors = list(
                (await session.execute(select(Memory).where(Memory.supersedes_id == memory_id, *not_gone)))
                .scalars()
                .all()
            )
            if memory.status in CONTRADICTED_STATUSES:
                # M-34 — a contradiction's further losers have no edge, only
                # the record naming the memory that beat them.
                for stmt in _recorded_winners([memory_id], tenant_id, *not_gone):
                    supersessors.extend((await session.execute(stmt)).scalars().all())
            supersessors = sorted(
                {m.id: m for m in supersessors}.values(), key=lambda m: m.created_at, reverse=True
            )

            older = None
            if memory.supersedes_id:
                older_row = await session.get(Memory, memory.supersedes_id)
                # ``session.get`` is a bare PK lookup — guard against a
                # corrupted cross-tenant ``supersedes_id`` leaking another
                # tenant's content.
                if older_row is not None and older_row.tenant_id == tenant_id:
                    older = older_row

            return {
                # MEMORY_LIST_FIELDS: core-api's contradiction shaping never
                # reads the embedding/search_vector, so don't ship them.
                "memory": orm_to_dict(memory, MEMORY_LIST_FIELDS),
                "supersessors": [orm_to_dict(m, MEMORY_LIST_FIELDS) for m in supersessors],
                "older": orm_to_dict(older, MEMORY_LIST_FIELDS) if older is not None else None,
            }

    async def _soft_delete(
        self,
        tenant_id: str,
        where: Callable[[Any], list[ColumnElement[bool]]],
        *,
        exclude_ids: list[UUID] | None = None,
        with_derived: bool = True,
    ) -> int:
        """Soft-delete the tenant's live rows ``where`` selects; returns count.

        B25 (M-52, M-53). With ``with_derived`` the live rows derived from them
        go too, so a bulk delete, a filter delete or an ingest undo no longer
        leaves the deleted text live in auto-chunk and atomic-fact children.
        ``where`` adds the caller's clauses for the entity it is given, so one
        predicate picks the rows to delete and, through an alias, the parents
        whose children go with them. Children first, in one transaction, and
        counted. ``exclude_ids`` are spared, children included.

        The single-row delete passes ``with_derived=False``: its callers
        (``soft_delete_memory``, governance remediation) delete and audit each
        child themselves, governance auditing before it deletes.

        The ingest batches the deleted rows came from lose their summaries in
        the same transaction (``_clear_ingest_summaries``).

        A held row (``QUARANTINED_MEMORY_STATUS``) is never selected: it leaves
        quarantine only by a person's decision on it, so no delete, the
        writer's own included, takes it out of the review queue. A bulk
        delete's audit row names no memory, so it can't stand for a person's
        decision on one. A fleet or tenant purge still removes it.
        """

        def selected(m: Any) -> list[ColumnElement[bool]]:
            clauses = [
                m.tenant_id == tenant_id,
                m.deleted_at.is_(None),
                m.status != QUARANTINED_MEMORY_STATUS,
                *where(m),
            ]
            if exclude_ids:
                clauses.append(m.id.notin_(exclude_ids))
            return clauses

        now = datetime.now(UTC)
        run_ids: list[str | None] = []
        async with get_session() as session:
            if with_derived:
                parent = aliased(Memory)
                parents = select(cast(parent.id, String)).where(*selected(parent))
                children = derived_rows_where(tenant_id, parents)
                if exclude_ids:
                    children.append(Memory.id.notin_(exclude_ids))
                result = await session.execute(
                    sql_update(Memory)
                    .where(*children)
                    .values(deleted_at=now, status="deleted", status_changed_at=now)
                    .returning(Memory.run_id)
                )
                run_ids.extend(result.scalars().all())
            result = await session.execute(
                sql_update(Memory)
                .where(*selected(Memory))
                .values(deleted_at=now, status="deleted", status_changed_at=now)
                .returning(Memory.run_id)
            )
            run_ids.extend(result.scalars().all())
            await _clear_ingest_summaries(session, tenant_id, run_ids)
            return len(run_ids)

    async def memory_soft_delete_by_filter(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        memory_type: str | None = None,
        status: str | None = None,
        run_id: str | None = None,
        exclude_memory_types: list[str] | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        exclude_ids: list[UUID] | None = None,
        metadata_filter: dict[str, str] | None = None,
    ) -> int:
        """Soft-delete every matching live memory for a tenant, and the rows
        derived from them; returns count.

        The JSONB ``metadata->>'key' = 'value'`` predicates are built with
        SQLAlchemy bound params (``Memory.metadata_[key].astext == bindparam(...)``)
        — never string interpolation. ``run_id``, the created window and
        ``exclude_memory_types`` match ``memory_list_by_filters`` exactly, so a
        delete removes what the filtered list shows (ENT2-013). Transactional
        (writer session).
        """

        def where(m: Any) -> list[ColumnElement[bool]]:
            clauses: list[ColumnElement[bool]] = []
            if fleet_id:
                clauses.append(m.fleet_id == fleet_id)
            if agent_id:
                clauses.append(m.agent_id == agent_id)
            if memory_type:
                clauses.append(m.memory_type == memory_type)
            if status:
                clauses.append(m.status == status)
            if run_id:
                clauses.append(m.run_id == run_id)
            if exclude_memory_types:
                clauses.append(m.memory_type.notin_(exclude_memory_types))
            if created_after is not None:
                clauses.append(m.created_at >= created_after)
            if created_before is not None:
                clauses.append(m.created_at <= created_before)
            for i, (key, value) in enumerate((metadata_filter or {}).items()):
                # Distinct bindparam name per pair so multiple predicates
                # don't collide; the KEY indexes the JSONB column (a SQL
                # expression, not a bound value) while the VALUE is bound.
                param: Any = bindparam(f"meta_val_{i}", value)
                clauses.append(m.metadata_[str(key)].astext == param)
            return clauses

        return await self._soft_delete(tenant_id, where, exclude_ids=exclude_ids)

    async def memory_soft_delete_by_ids(
        self,
        tenant_id: str,
        ids: list[UUID],
        *,
        with_derived: bool = True,
    ) -> int:
        """Soft-delete live memories by id (tenant-scoped), and the rows derived
        from them unless ``with_derived`` is off; returns count.

        Transactional (writer session). The 1-1000 cap stays in core-api.
        """
        if not ids:
            return 0
        return await self._soft_delete(tenant_id, lambda m: [m.id.in_(ids)], with_derived=with_derived)

    async def memory_soft_delete_by_run(
        self,
        tenant_id: str,
        run_id: str,
        *,
        metadata_source: str = "ingest",
    ) -> int:
        """Soft-delete live memories tagged with ``run_id`` AND
        ``metadata.source = metadata_source`` (belt-and-braces so non-ingest
        memories sharing a run_id aren't touched), and the rows derived from
        them; returns count. M-52: an ingested fact's atomic-fact children carry
        ``source = "atomic_fact_fanout"`` and, written before #1775, no run_id;
        they go with their parent. Transactional (writer session).
        """
        return await self._soft_delete(
            tenant_id, lambda m: [m.run_id == run_id, m.metadata_["source"].astext == metadata_source]
        )

    async def memory_drop(self, tenant_id: str, memory_id: UUID) -> bool:
        """Soft-delete one memory a governance policy dropped, and clear its text.

        A policy drop is not a delete anyone may take back, so unlike a plain
        soft delete it keeps nothing for the undo window: ``content`` becomes
        ``''`` (the column is NOT NULL), and the title, embedding, both content
        hashes and the triple's predicate and object become NULL. The metadata
        keeps only ``_DROPPED_ROW_METADATA_KEYS``, ``_system`` included. The id, owner, lineage and
        timestamps stay, so the audit row, the graph purge and the derived-row
        cascade still find the row. ``search_vector`` is rebuilt from the
        cleared text by its trigger.

        Matched whether or not the row is already soft-deleted, since a delete
        that landed before the verdict left the text in place. A held row
        (``QUARANTINED_MEMORY_STATUS``) is never matched: it leaves quarantine
        only by a person's decision, as ``_soft_delete`` says. Derived rows are
        the caller's: governance audits each one before it drops it.

        Returns whether a row matched.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    select(Memory.metadata_, Memory.run_id)
                    .where(
                        Memory.tenant_id == tenant_id,
                        Memory.id == memory_id,
                        Memory.status != QUARANTINED_MEMORY_STATUS,
                    )
                    .with_for_update()
                )
            ).first()
            if row is None:
                return False
            now = datetime.now(UTC)
            await session.execute(
                sql_update(Memory)
                .where(Memory.tenant_id == tenant_id, Memory.id == memory_id)
                .values(
                    content="",
                    title=None,
                    embedding=None,
                    content_hash=None,
                    embedded_content_hash=None,
                    predicate=None,
                    object_value=None,
                    metadata_=_dropped_row_metadata(row.metadata_),
                    deleted_at=func.coalesce(Memory.deleted_at, now),
                    status="deleted",
                    status_changed_at=now,
                )
            )
            await _clear_ingest_summaries(session, tenant_id, [row.run_id])
            return True

    async def memory_redistribute(
        self,
        *,
        tenant_id: str,
        memory_ids: list[UUID],
        target_agent_id: str,
    ) -> dict:
        """Bulk-reassign memories to ``target_agent_id`` in ONE transaction.

        Locks the matching live rows ``FOR UPDATE`` in ``id`` order (see
        ``_ordered_memory_lock_select`` — unordered, this cycles against a
        concurrent entity-link insert), loops computing
        moved/promoted/skipped/from_agents, sets ``agent_id`` and auto-promotes
        ``scope_agent`` → ``scope_team`` to prevent data loss, and computes
        ``not_found`` for ids that didn't match (deleted, wrong tenant, or
        non-existent). Trust gates + the agent_id==auth precedence check stay
        in core-api BEFORE the call. Transactional (writer session).
        """
        async with get_session() as session:
            memories = (
                (await session.execute(_ordered_memory_lock_select(memory_ids, tenant_id))).scalars().all()
            )

            found_ids = {mem.id for mem in memories}
            not_found = [str(mid) for mid in memory_ids if mid not in found_ids]

            moved = 0
            promoted = 0
            skipped = 0
            from_agents: set[str] = set()

            for mem in memories:
                if mem.agent_id == target_agent_id:
                    skipped += 1
                    continue
                from_agents.add(mem.agent_id)
                mem.agent_id = target_agent_id
                if mem.visibility == "scope_agent":
                    mem.visibility = "scope_team"
                    promoted += 1
                moved += 1

        return {
            "moved": moved,
            "promoted": promoted,
            "skipped": skipped,
            "from_agents": sorted(from_agents),
            "not_found": not_found,
        }

    async def memory_admin_list(
        self,
        *,
        tenant_id: str | None = None,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        memory_type: str | None = None,
        status: str | None = None,
        include_deleted: bool = False,
        sort: str = "created_at",
        order: str = "desc",
        offset: int = 0,
        limit: int = 50,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[Memory]:
        """Admin cross-tenant memory list (NO visibility scoping).

        Returns up to ``limit`` rows (the route passes ``limit`` already
        widened to ``limit+1`` so it can detect ``has_more`` and build the
        next cursor). Mirrors the prior inline admin query's filter, cursor,
        and tiebreaker exactly. Read-only (reader replica). The route serialises
        ``MEMORY_LIST_FIELDS``, so the vectors are not loaded (L-194).
        """
        stmt = select(Memory).options(*_without_vectors())
        if tenant_id:
            stmt = stmt.where(Memory.tenant_id == tenant_id)
        if fleet_id:
            stmt = stmt.where(Memory.fleet_id == fleet_id)
        if not include_deleted:
            stmt = stmt.where(Memory.deleted_at.is_(None))
        # Held rows stay out even with the deleted ones in: a held row is never
        # deleted, so this drops no deleted row.
        stmt = stmt.where(Memory.status != QUARANTINED_MEMORY_STATUS)
        if agent_id:
            stmt = stmt.where(Memory.agent_id == agent_id)
        if memory_type:
            stmt = stmt.where(Memory.memory_type == memory_type)
        if status:
            stmt = stmt.where(Memory.status == status)

        using_cursor = cursor_ts is not None and cursor_id is not None
        if using_cursor:
            # Row-value comparison on ``(created_at, id)``, pointing the way the
            # page is ordered, as ``memory_list_by_filters`` does: a desc page
            # walks to older rows, an asc page to newer ones. Always ``<`` sent
            # an asc page back the way it came (L-45). The routers refuse a
            # cursor on any other sort. ``type: ignore`` because the SQLAlchemy
            # stubs don't model bare Python literals as ``tuple_`` args.
            if order == "desc":
                stmt = stmt.where(tuple_(Memory.created_at, Memory.id) < tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]
            else:
                stmt = stmt.where(tuple_(Memory.created_at, Memory.id) > tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]

        # core-api restricts ``sort`` via a route regex, but this endpoint is
        # independently callable — allowlist the column so an unknown value
        # falls back to created_at instead of AttributeError-ing (500) on
        # getattr(Memory, sort).
        if sort not in _ADMIN_LIST_SORTABLE:
            sort = "created_at"
        col = getattr(Memory, sort)
        if order == "desc":
            stmt = stmt.order_by(col.desc(), Memory.id.desc())
        else:
            stmt = stmt.order_by(col.asc(), Memory.id.asc())
        if not using_cursor:
            stmt = stmt.offset(offset)
        stmt = stmt.limit(limit)

        async with get_read_session() as session:
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def memory_admin_stats(
        self,
        tenant_id: str | None,
        fleet_id: str | None,
    ) -> dict:
        """Admin memory stats — ``{total, by_type, by_agent, by_status}``.

        Single GROUPING SETS scan over ``(memory_type), (agent_id), (status),
        ()``. Unlike ``memory_compute_health_stats`` (which has no ``by_agent``
        and a different shape), this matches the admin route's response. NO
        visibility scoping (admin sees everything). Cross-tenant when
        ``tenant_id`` is None. Read-only (reader replica).
        """
        # Single GROUPING SETS scan. Optional filters use the
        # ``(:p IS NULL OR col = :p)`` idiom with bound params — no compiled-SQL
        # splicing, injection-safe by construction. ``CAST(:p AS text)`` (not
        # ``:p::text`` — the ``::`` collides with text()'s ``:param`` colon
        # syntax) is required so asyncpg can infer the type of a NULL bound
        # param used in ``IS NULL`` (else AmbiguousParameterError).
        # ``GROUPING(col)=0`` ⇒ this output row groups on that column; the
        # all-bits-set value (7) flags the overall total (the empty grouping set).
        sql = text(
            """
            SELECT
                CASE
                    WHEN GROUPING(memory_type, agent_id, status) = 7 THEN 'total'
                    WHEN GROUPING(memory_type) = 0 THEN 'by_type'
                    WHEN GROUPING(agent_id) = 0 THEN 'by_agent'
                    WHEN GROUPING(status) = 0 THEN 'by_status'
                END                                              AS bucket,
                memory_type, agent_id, status,
                COUNT(*)                                         AS cnt
            FROM memories
            WHERE deleted_at IS NULL AND status <> 'quarantined'
              AND (CAST(:tenant_id AS text) IS NULL OR tenant_id = CAST(:tenant_id AS text))
              AND (CAST(:fleet_id AS text) IS NULL OR fleet_id = CAST(:fleet_id AS text))
            GROUP BY GROUPING SETS ((memory_type), (agent_id), (status), ())
            """
        ).bindparams(tenant_id=tenant_id, fleet_id=fleet_id)

        total = 0
        by_type: dict = {}
        by_agent: dict = {}
        by_status: dict = {}
        async with get_read_session() as session:
            rows = (await session.execute(sql)).all()
        for row in rows:
            bucket = row[0]
            cnt = int(row[4] or 0)
            if bucket == "total":
                total = cnt
            elif bucket == "by_type":
                by_type[row[1]] = cnt
            elif bucket == "by_agent":
                by_agent[row[2]] = cnt
            elif bucket == "by_status":
                by_status[row[3]] = cnt
        return {"total": total, "by_type": by_type, "by_agent": by_agent, "by_status": by_status}

    async def memory_list_by_filters(
        self,
        *,
        tenant_id: str,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        fleet_id: str | None = None,
        written_by: str | None = None,
        memory_type: str | None = None,
        exclude_memory_types: list[str] | None = None,
        status: str | None = None,
        run_id: str | None = None,
        baton_id: str | None = None,
        weight_min: float | None = None,
        weight_max: float | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        include_deleted: bool = False,
        sort: str = "created_at",
        order: str = "desc",
        limit: int = 25,
        offset: int = 0,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
        readable_tenant_ids: list[str] | None = None,
        visibility: str | None = None,
        include_scope_agent: bool = False,
    ) -> list[Memory]:
        """Filter, sort, paginate memories WITH visibility scoping.

        Ports core-api ``memory_repository.list_by_filters`` verbatim — same
        visibility predicate, filters, cursor predicate, ``(sort, id)``
        tiebreaker, and ``limit + 1`` over-fetch (the caller slices + builds
        the next cursor). Distinct from ``memory_admin_list`` which has NO
        visibility scoping. Read-only (reader replica).

        **Visibility:** when ``caller_agent_id`` is set, ``scope_agent`` rows
        are visible only to the authoring agent in its home tenant
        (``caller_tenant_id``, defaulting to ``tenant_id``); team/org always
        visible. When unset, all ``scope_agent`` rows are excluded, unless
        ``include_scope_agent`` asks for every row whatever its visibility:
        core-api sets it for a signed-in person, who sees every scope.
        ``include_scope_agent`` is ignored when ``caller_agent_id`` is set, as
        in ``memory_stats_breakdown``.
        **Cross-tenant widening:**
        a non-empty ``readable_tenant_ids`` expands ``tenant_id = $1`` to
        ``tenant_id = ANY($1)``; ``tenant_id`` stays the binding/home tenant.
        """
        # The route serialises ``MEMORY_LIST_FIELDS``, so the vectors are not
        # loaded: a 500-row page parsed ~6 MB of vector text it then dropped (L-194).
        base = (
            select(Memory, *_AUTHOR_COLUMNS)
            .outerjoin(Agent, _AGENT_DISPLAY_JOIN)
            .options(*_without_vectors())
        )
        if readable_tenant_ids:
            stmt = base.where(Memory.tenant_id.in_(readable_tenant_ids))
        else:
            stmt = base.where(Memory.tenant_id == tenant_id)

        # Visibility predicate (critical: prevents scope_agent leaks).
        if caller_agent_id or not include_scope_agent:
            stmt = stmt.where(_visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id))

        if fleet_id:
            # Same predicate as the bare ``Memory.fleet_id == fleet_id`` this
            # replaces (``fleet_id IN (:f)``), routed through the helper so D4
            # lives in one place and "strict" cannot mean different things in
            # different queries -- the copy-drift A54 was filed for.
            #
            # THE ARGUMENTS ARE LOAD-BEARING. Do not "simplify" them toward the
            # defaults the multi-fleet reads use. ``resolve_read_fleet_gate`` case
            # (a) PINS ``fleet_id`` here for a trust < 2 caller asking
            # ``scope='fleet'`` -- a security decision, stated as one in its own
            # docstring -- and this predicate is that confinement. Dropping
            # ``strict`` would re-admit null-fleet rows; dropping
            # ``include_org_visibility=False`` is worse, because
            # ``visibility = 'scope_org'`` carries NO fleet term at all, so a
            # caller pinned precisely to stop it fanning out would see every
            # scope_org row in every other fleet of the tenant. Either turns the
            # trust ladder into a no-op, silently, on an endpoint in the frozen
            # broker subset that oasdiff cannot flag (semantic change, no schema
            # movement).
            #
            # The distinction to hold onto: the plural ``fleet_ids`` reads take an
            # AUTHORIZATION SCOPE and correctly apply D4; this singular
            # ``fleet_id`` is a caller-supplied FILTER that core-api sometimes
            # overloads as a pin, and storage cannot tell the two apart from the
            # value alone. Closing that gap properly means passing provenance, not
            # widening the predicate (ax-0917-m-19).
            stmt = stmt.where(
                _fleet_scope_clause(Memory, [fleet_id], strict=True, include_org_visibility=False)
            )
        if written_by:
            stmt = stmt.where(Memory.agent_id == written_by)
        if memory_type:
            stmt = stmt.where(Memory.memory_type == memory_type)
        if exclude_memory_types:
            stmt = stmt.where(Memory.memory_type.notin_(exclude_memory_types))
        if status:
            stmt = stmt.where(Memory.status == status)
        if run_id is not None:
            stmt = stmt.where(Memory.run_id == run_id)
        if baton_id:
            # Handoff batons (HB-10) — narrowing, like ``visibility`` below.
            stmt = stmt.where(_baton_clause(baton_id))
        if visibility:
            # OSS 09/02 M-27 — a caller-supplied NARROWING filter, and only
            # that. It is ANDed onto a statement the scoping predicate above
            # has already restricted, so it can hide rows the caller may see
            # and can never surface one it may not: asking for
            # ``visibility=scope_org`` does not grant scope_org reach, it just
            # drops everything else from the page.
            stmt = stmt.where(Memory.visibility == visibility)
        if weight_min is not None:
            stmt = stmt.where(Memory.weight >= weight_min)
        if weight_max is not None:
            stmt = stmt.where(Memory.weight <= weight_max)
        if created_after is not None:
            stmt = stmt.where(Memory.created_at >= created_after)
        if created_before is not None:
            stmt = stmt.where(Memory.created_at <= created_before)
        if not include_deleted:
            stmt = stmt.where(Memory.deleted_at.is_(None))
        # Held rows stay out even with the deleted ones in: a held row is never
        # deleted, so this drops no deleted row.
        stmt = stmt.where(Memory.status != QUARANTINED_MEMORY_STATUS)

        if cursor_ts is not None and cursor_id is not None:
            # Cursor predicate direction must match the ORDER BY below: a desc
            # page walks toward older rows (tuple `<` cursor), an asc page
            # toward newer rows (tuple `>` cursor). Splitting on `order` keeps
            # asc pagination moving forward (regression-covered by
            # test_list_by_filters_asc_cursor_returns_forward_page).
            if order == "desc":
                stmt = stmt.where(tuple_(Memory.created_at, Memory.id) < tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]
            else:
                stmt = stmt.where(tuple_(Memory.created_at, Memory.id) > tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]

        # Allowlist the sort column — this endpoint is independently callable,
        # so an unknown value falls back to created_at rather than
        # AttributeError-ing (500) on getattr(Memory, sort). core-api applies
        # its own stricter allowlist upstream.
        if sort not in _ADMIN_LIST_SORTABLE:
            sort = "created_at"
        col = getattr(Memory, sort)
        if order == "desc":
            stmt = stmt.order_by(col.desc(), Memory.id.desc())
        else:
            stmt = stmt.order_by(col.asc(), Memory.id.asc())
        if offset and cursor_ts is None:
            stmt = stmt.offset(offset)
        stmt = stmt.limit(limit + 1)

        async with get_read_session() as session:
            return _attach_author((await session.execute(stmt)).all())

    # ------------------------------------------------------------------
    #  Memory field (2D map layout input)
    # ------------------------------------------------------------------

    @staticmethod
    def _field_scope_filters(
        *,
        tenant_id: str,
        caller_agent_id: str | None,
        caller_tenant_id: str | None,
        fleet_id: str | None,
        include_scope_agent: bool,
    ) -> list[ColumnElement[bool]]:
        """WHERE clauses for the field reads, held to ``memory_list_by_filters``.

        The field is a picture of what ``GET /memories`` lists, so every row it
        places must be one that route would list to the same caller: the same
        tenant binding, the same visibility predicate (``scope_agent`` rows only
        for their author, every scope for a signed-in person via
        ``include_scope_agent``), the same strict org-blind fleet confinement,
        and the same exclusions (soft-deleted and held rows). Superseded and
        archived rows stay in, as they do on the list — the map draws them as
        ghosts. No cross-tenant widening: the field route pins one tenant.
        """
        filters: list[ColumnElement[bool]] = [Memory.tenant_id == tenant_id]
        if caller_agent_id or not include_scope_agent:
            filters.append(_visibility_scope_clause(caller_agent_id, caller_tenant_id or tenant_id))
        if fleet_id:
            # Same arguments as ``memory_list_by_filters`` — see the comment
            # there; this is a security confinement (ax-0917-m-19).
            filters.append(_fleet_scope_clause(Memory, [fleet_id], strict=True, include_org_visibility=False))
        filters.append(Memory.deleted_at.is_(None))
        filters.append(Memory.status != QUARANTINED_MEMORY_STATUS)
        return filters

    async def memory_field_signature(
        self,
        *,
        tenant_id: str,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        fleet_id: str | None = None,
        include_scope_agent: bool = False,
        window: int | None = None,
        newer_than: datetime | None = None,
    ) -> dict:
        """Cheap change-detector for the field layout cache.

        Returns ``{count, embedded, newest, revision}``: how many rows the
        field would place, how many of them carry an embedding, the newest
        ``created_at`` / ``status_changed_at`` among them, and a hash summed
        over the columns each placed row shows. A write, an embedding landing,
        a delete, a status flip or an edit moves at least one of the four, so
        core-api can serve a cached layout while all four hold. Recall
        counters are not tracked here; the cache TTL bounds their age.

        ``window`` reads only the newest that many rows, newest first as the
        field page reads them, and adds ``more``: whether rows lie past them.
        A field never shows more than its window, so an edit past it need not
        move the four, and the read costs the same for a tenant of any size.
        Without one, every row is read. ``newer_than`` adds ``newer``: the
        embedded rows written after it, within the window.
        """
        filters = self._field_scope_filters(
            tenant_id=tenant_id,
            caller_agent_id=caller_agent_id,
            caller_tenant_id=caller_tenant_id,
            fleet_id=fleet_id,
            include_scope_agent=include_scope_agent,
        )
        # An edit keeps the count, the embedded count and both timestamps
        # (``memories`` has no ``updated_at``), so the cache kept showing an
        # edited or redacted row as it was (L-236). Summed, so row order does
        # not matter; ``content_hash`` stands in for the content an edit
        # rewrites.
        shown = func.concat_ws(
            literal_column("'|'"),
            *(
                func.coalesce(cast(column, String), "")
                for column in (
                    Memory.content_hash,
                    Memory.title,
                    Memory.visibility,
                    Memory.memory_type,
                    Memory.weight,
                    Memory.fleet_id,
                    Memory.agent_id,
                    Memory.status,
                    Memory.supersedes_id,
                )
            ),
        )
        per_row = (
            Memory.embedding.isnot(None).label("embedded"),
            Memory.created_at.label("created_at"),
            func.greatest(
                Memory.created_at, func.coalesce(Memory.status_changed_at, Memory.created_at)
            ).label("changed_at"),
            func.hashtextextended(shown, literal_column("0")).label("shown"),
        )
        inside: ColumnElement[bool]
        if window is None:
            rows = select(*per_row).where(*filters).subquery()
            inside = true()
        else:
            # One row past the window says whether more lie beyond it. The scan
            # stops there: ``ix_memories_tenant_created_active`` holds this order.
            newest_first = (Memory.created_at.desc(), Memory.id.desc())
            rows = (
                select(*per_row, func.row_number().over(order_by=newest_first).label("n"))
                .where(*filters)
                .order_by(*newest_first)
                .limit(window + 1)
                .subquery()
            )
            inside = rows.c.n <= window
        measures: list[ColumnElement[Any]] = [
            func.count().filter(inside),
            func.count().filter(inside, rows.c.embedded),
            func.max(rows.c.changed_at).filter(inside),
            func.sum(rows.c.shown).filter(inside),
        ]
        if window is not None:
            measures.append(func.count() > window)
        if newer_than is not None:
            measures.append(func.count().filter(inside, rows.c.embedded, rows.c.created_at > newer_than))
        stmt = select(*measures)
        from core_storage_api.config import settings as _field_settings

        async with get_read_session() as session:
            await session.execute(
                select(
                    func.set_config(
                        "statement_timeout", f"{_field_settings.memory_field_signature_timeout_ms}ms", True
                    )
                )
            )
            count, embedded, newest, revision, *asked = (await session.execute(stmt)).one()
        signature: dict = {
            "count": int(count or 0),
            "embedded": int(embedded or 0),
            "newest": newest.isoformat() if newest else None,
            "revision": str(revision) if revision is not None else None,
        }
        if window is not None:
            signature["more"] = bool(asked.pop(0))
        if newer_than is not None:
            signature["newer"] = int(asked.pop(0) or 0)
        return signature

    async def memory_field_page(
        self,
        *,
        tenant_id: str,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        fleet_id: str | None = None,
        include_scope_agent: bool = False,
        limit: int = 2000,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
        model_version: str | None = None,
        embeddings: str = "all",
    ) -> dict:
        """One keyset page (newest first) of compact rows for the field layout.

        Each row carries the list fields the map draws, a 240-char ``preview``
        and the full ``content_chars`` (both computed in SQL so full content
        never crosses the wire), the row's linked ``entity_ids``, and its
        embedding as base64 little-endian float32 (``embedding_b64``, null when
        not embedded yet) — a quarter of the JSON-float size. ``entities``
        carries id/label/type for the entities linked from this page.
        ``next_cursor`` is ``{ts, id}`` of the last row when a further page may
        exist, else null.

        With ``model_version``, each row also carries its saved position under
        that version (``x``, ``y``, ``cluster``; null when it has none) and its
        ``row_version``, which a position computed from this read must name
        when it is saved (``projection_positions_save``). ``embeddings`` picks
        which rows ship their vector: ``all`` (the default), ``unplaced`` (only
        rows with no position under ``model_version``, the ones a reader still
        has to place) or ``none``.
        """
        if embeddings not in FIELD_PAGE_EMBEDDINGS:
            raise ValueError(f"embeddings must be one of {sorted(FIELD_PAGE_EMBEDDINGS)}")
        filters = self._field_scope_filters(
            tenant_id=tenant_id,
            caller_agent_id=caller_agent_id,
            caller_tenant_id=caller_tenant_id,
            fleet_id=fleet_id,
            include_scope_agent=include_scope_agent,
        )
        if cursor_ts is not None and cursor_id is not None:
            filters.append(tuple_(Memory.created_at, Memory.id) < tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]
        columns: list[Any] = [
            Memory.id,
            Memory.agent_id,
            Memory.fleet_id,
            Memory.memory_type,
            Memory.weight,
            Memory.title,
            func.substr(Memory.content, 1, 240).label("preview"),
            func.char_length(Memory.content).label("content_chars"),
            Memory.created_at,
            Memory.recall_count,
            Memory.last_recalled_at,
            Memory.status,
            Memory.visibility,
            Memory.supersedes_id,
        ]
        if embeddings == "all":
            columns.append(Memory.embedding)
        if model_version is not None:
            columns += [MemoryProjection.x, MemoryProjection.y, MemoryProjection.cluster, _MEMORY_ROW_VERSION]
        stmt = select(*columns).where(*filters)
        if model_version is not None:
            stmt = stmt.outerjoin(
                MemoryProjection,
                and_(
                    MemoryProjection.tenant_id == tenant_id,
                    MemoryProjection.memory_id == Memory.id,
                    MemoryProjection.model_version == model_version,
                ),
            )
        stmt = stmt.order_by(Memory.created_at.desc(), Memory.id.desc()).limit(limit)
        async with get_read_session() as session:
            rows = (await session.execute(stmt)).all()
            ids = [r.id for r in rows]
            vectors: dict[UUID, Any] = {}
            if embeddings == "all":
                vectors = {r.id: r.embedding for r in rows}
            elif embeddings == "unplaced":
                # Only the rows the reader still has to place, in a second
                # statement so a placed row's vector never leaves the database.
                unplaced = [r.id for r in rows if model_version is None or r.x is None]
                if unplaced:
                    found = await session.execute(
                        select(Memory.id, Memory.embedding).where(
                            Memory.tenant_id == tenant_id, Memory.id.in_(unplaced)
                        )
                    )
                    vectors = dict(found.tuples().all())
            links: dict[UUID, list[str]] = defaultdict(list)
            entities: dict[str, dict] = {}
            if ids:
                link_stmt = (
                    select(
                        MemoryEntityLink.memory_id,
                        Entity.id,
                        Entity.canonical_name,
                        Entity.entity_type,
                    )
                    .join(Entity, Entity.id == MemoryEntityLink.entity_id)
                    .where(
                        MemoryEntityLink.memory_id.in_(ids),
                        # Both ends bound to the tenant: the memory side by
                        # ``ids`` (from the tenant-bound page above), the
                        # entity side here — the invariant
                        # ``_link_within_tenant`` states, spelled as a join
                        # because its correlated EXISTS cannot sit beside an
                        # ``Entity`` already in this FROM.
                        Entity.tenant_id == tenant_id,
                    )
                )
                for mem_id, ent_id, name, etype in (await session.execute(link_stmt)).all():
                    eid = str(ent_id)
                    if eid not in links[mem_id]:
                        links[mem_id].append(eid)
                    entities.setdefault(eid, {"id": eid, "label": name, "type": etype})
        out_rows = []
        for r in rows:
            out = {
                "id": str(r.id),
                "agent_id": r.agent_id,
                "fleet_id": r.fleet_id,
                "memory_type": r.memory_type,
                "weight": r.weight,
                "title": r.title,
                "preview": r.preview or "",
                "content_chars": int(r.content_chars or 0),
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "recall_count": r.recall_count or 0,
                "last_recalled_at": r.last_recalled_at.isoformat() if r.last_recalled_at else None,
                "status": r.status,
                "visibility": r.visibility,
                "supersedes_id": str(r.supersedes_id) if r.supersedes_id else None,
                "entity_ids": links.get(r.id, []),
                "embedding_b64": _encode_embedding_f32(vectors.get(r.id)),
            }
            if model_version is not None:
                out["x"] = r.x
                out["y"] = r.y
                out["cluster"] = r.cluster
                out["row_version"] = r.row_version
            out_rows.append(out)
        next_cursor = None
        if len(rows) == limit and rows:
            last = rows[-1]
            next_cursor = {"ts": last.created_at.isoformat(), "id": str(last.id)}
        return {"rows": out_rows, "entities": list(entities.values()), "next_cursor": next_cursor}

    # ------------------------------------------------------------------
    # Saved field layouts (``common/models/memory_projection.py``)
    # ------------------------------------------------------------------

    async def projection_claim(self, *, tenant_id: str, claim_token: str, lease_seconds: int) -> dict:
        """Claim the tenant's next field-layout fit for ``lease_seconds``.

        A compare-and-set on the tenant's ``projection_models`` row, created by
        the first claim. It succeeds when no claim is live, when the live one
        has passed its lease (its holder died mid-fit), or when ``claim_token``
        is the holder's own: the storage client retries on a timeout, and a
        claim that landed but lost its response must not read as a rival's.
        Returns ``{claimed, model_version, fitted_at}``, the last two naming the
        model saved so far.
        """
        expires = func.now() + timedelta(seconds=lease_seconds)
        stmt = (
            pg_insert(ProjectionModel)
            .values(tenant_id=tenant_id, claim_token=claim_token, claim_expires_at=expires)
            .on_conflict_do_update(
                index_elements=[ProjectionModel.tenant_id],
                set_={"claim_token": claim_token, "claim_expires_at": expires},
                where=or_(
                    ProjectionModel.claim_token.is_(None),
                    ProjectionModel.claim_expires_at < func.now(),
                    ProjectionModel.claim_token == claim_token,
                ),
            )
            .returning(ProjectionModel.tenant_id)
        )
        async with get_session() as session:
            claimed = (await session.execute(stmt)).first() is not None
            saved = (
                await session.execute(
                    select(ProjectionModel.model_version, ProjectionModel.fitted_at).where(
                        ProjectionModel.tenant_id == tenant_id
                    )
                )
            ).first()
        return {
            "claimed": claimed,
            "model_version": saved.model_version if saved else None,
            "fitted_at": saved.fitted_at.isoformat() if saved and saved.fitted_at else None,
        }

    async def projection_release(self, *, tenant_id: str, claim_token: str) -> bool:
        """Give up a claim without saving a model (the fit failed). Only the
        holder's token releases it; returns whether it did."""
        async with get_session() as session:
            result = await session.execute(
                sql_update(ProjectionModel)
                .where(ProjectionModel.tenant_id == tenant_id, ProjectionModel.claim_token == claim_token)
                .values(claim_token=None, claim_expires_at=None)
            )
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def projection_model_get(self, *, tenant_id: str) -> dict:
        """The tenant's saved model, with ``fitting`` true while a claim is
        live. Every model field is null for a tenant never fitted."""
        fitting = and_(ProjectionModel.claim_token.isnot(None), ProjectionModel.claim_expires_at > func.now())
        async with get_read_session() as session:
            row = (
                await session.execute(
                    select(
                        ProjectionModel.model_version,
                        ProjectionModel.kind,
                        ProjectionModel.dim,
                        ProjectionModel.n_fit,
                        ProjectionModel.params,
                        ProjectionModel.fitted_at,
                        fitting.label("fitting"),
                    ).where(ProjectionModel.tenant_id == tenant_id)
                )
            ).first()
        return {
            "tenant_id": tenant_id,
            "model_version": row.model_version if row else None,
            "kind": row.kind if row else None,
            "dim": row.dim if row else None,
            "n_fit": row.n_fit if row else None,
            "params_b64": base64.b64encode(row.params).decode("ascii") if row and row.params else None,
            "fitted_at": row.fitted_at.isoformat() if row and row.fitted_at else None,
            "fitting": bool(row.fitting) if row else False,
        }

    async def projection_model_save(
        self,
        *,
        tenant_id: str,
        claim_token: str,
        model_version: str,
        kind: str,
        dim: int,
        n_fit: int,
        params: bytes,
    ) -> bool:
        """Save a fit, if ``claim_token`` holds the tenant's live claim.

        Clears the claim in the same statement, and deletes every position
        saved under another version: those were computed by a model no reader
        will ask for again. Returns False, saving nothing, when the claim was
        never this token's, has expired or has moved on.
        """
        async with get_session() as session:
            result = await session.execute(
                sql_update(ProjectionModel)
                .where(
                    ProjectionModel.tenant_id == tenant_id,
                    ProjectionModel.claim_token == claim_token,
                    ProjectionModel.claim_expires_at > func.now(),
                )
                .values(
                    model_version=model_version,
                    kind=kind,
                    dim=dim,
                    n_fit=n_fit,
                    params=params,
                    fitted_at=func.now(),
                    claim_token=None,
                    claim_expires_at=None,
                )
            )
            if not result.rowcount:  # type: ignore[attr-defined]
                return False
            await session.execute(
                delete(MemoryProjection).where(
                    MemoryProjection.tenant_id == tenant_id, MemoryProjection.model_version != model_version
                )
            )
            return True

    async def projection_positions_save(
        self,
        *,
        tenant_id: str,
        model_version: str,
        items: list[dict],
        claim_token: str | None = None,
    ) -> int | None:
        """Upsert positions under ``model_version`` for the tenant's live memories.

        ``model_version`` must be the tenant's saved model, or ``claim_token``
        must hold the live claim (a fit writing the version it is about to
        save); otherwise nothing is saved and this returns None. The model row
        is share-locked, so a model save cannot land in between: a position
        either lands first and is deleted with its version by that save, or
        sees the new version and is refused. Nothing is left that no reader
        will ask for.

        ``items`` are ``{memory_id: UUID, x, y, cluster, row_version}``, where
        ``row_version`` is what the field page returned for the memory when
        the position was computed. An item is skipped, not an error, when its
        memory is no longer a live memory of ``tenant_id`` (deleted while the
        position was computed) or its row has changed since: the embedding may
        have, and ``_drop_projections`` only deletes positions that already
        exist. The memory rows are share-locked, so neither can change between
        the check and the insert. A repeated id keeps its last position.
        Returns how many were saved.
        """
        latest = {item["memory_id"]: item for item in items}
        holds_claim = (
            and_(ProjectionModel.claim_token == claim_token, ProjectionModel.claim_expires_at > func.now())
            if claim_token is not None
            else false()
        )
        async with get_session() as session:
            model = (
                await session.execute(
                    select(ProjectionModel.model_version, holds_claim.label("holds_claim"))
                    .where(ProjectionModel.tenant_id == tenant_id)
                    .with_for_update(read=True)
                )
            ).first()
            if model is None or not (model.model_version == model_version or model.holds_claim):
                return None
            current: dict[UUID, str] = dict(
                (
                    await session.execute(
                        select(Memory.id, _MEMORY_ROW_VERSION)
                        .where(
                            Memory.tenant_id == tenant_id,
                            Memory.id.in_(list(latest)),
                            Memory.deleted_at.is_(None),
                        )
                        .with_for_update(read=True)
                    )
                )
                .tuples()
                .all()
            )
            rows = [
                {
                    "tenant_id": tenant_id,
                    "memory_id": memory_id,
                    "model_version": model_version,
                    "x": item["x"],
                    "y": item["y"],
                    "cluster": item["cluster"],
                }
                for memory_id, item in latest.items()
                if current.get(memory_id) == item["row_version"]
            ]
            if not rows:
                return 0
            stmt = pg_insert(MemoryProjection).values(rows)
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[
                        MemoryProjection.tenant_id,
                        MemoryProjection.memory_id,
                        MemoryProjection.model_version,
                    ],
                    set_={
                        "x": stmt.excluded.x,
                        "y": stmt.excluded.y,
                        "cluster": stmt.excluded.cluster,
                        "placed_at": func.now(),
                    },
                )
            )
            return len(rows)

    async def memory_stats_breakdown(
        self,
        *,
        tenant_id: str | None,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        memory_type: str | None = None,
        status: str | None = None,
        run_id: str | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        exclude_memory_types: list[str] | None = None,
        exclude_agent_ids: list[str] | None = None,
        exclude_title_regex: str | None = None,
        include_deleted: bool = False,
        include_scope_agent: bool = False,
        readable_tenant_ids: list[str] | None = None,
        include_pending: bool = False,
        caller_tenant_id: str | None = None,
        caller_agent_id: str | None = None,
    ) -> dict:
        """Return ``{total, by_type, by_agent, by_status}`` (+ optional
        ``by_tenant`` / ``deleted`` / ``total_including_deleted`` /
        ``pending`` + ``stranded`` + ``settled``).

        ``include_pending`` (lme-0929-m-03) adds ``pending: {embedding,
        enrichment, fanout}`` — live rows in the same scope that still have
        background work outstanding, read from durable row markers (see
        ``common.models.memory.PENDING_WORK_SQL``) — ``stranded: {embedding}``
        (L-96: the pending-embedding rows over an hour old, see
        ``STRANDED_EMBEDDING_SQL``), and ``settled`` (all three zero once the
        stranded rows are set aside). One extra query served by the partial index
        ``ix_memories_pending_work``, which holds only pending rows, so its
        cost is O(pending) rather than O(tenant). Off by default so the MCP
        ``caura_stats`` and report callers keep their exact shape and cost.

        ``created_after`` / ``created_before`` bound the aggregation to a
        half-open ``[after, before)`` window — used by the daily/weekly report
        (GET /api/v1/reports) for "what each agent did in the period". Both
        optional; omitting them aggregates all-time (the MCP ``caura_stats``
        behaviour, unchanged).

        Ports core-api ``services.memory_stats.compute_memory_stats`` — same
        single-pass GROUPING SETS aggregation, same cross-tenant widening +
        ``by_tenant`` breakdown, and same ``include_deleted`` CTE. Read-only
        (reader replica). Visibility follows ``memory_list_by_filters``:
        ``caller_agent_id`` is the identity the counted rows must be visible to,
        so the caller's own ``scope_agent`` rows count, and ``agent_id`` is only
        the author filter (M-104). A caller that sends ``agent_id`` alone keeps
        the historical rule, where it doubles as the visibility identity; with
        neither, ``scope_agent`` rows are excluded.

        ``include_scope_agent`` (default False keeps the historical MCP
        ``caura_stats`` behaviour) opts into counting agent-private
        (``scope_agent``) rows in the no-``agent_id`` team/org aggregate. This is
        a pure COUNT — no memory content is returned — so private rows can be
        tallied without leaking their contents; the report uses it so
        ``durable_memories_written`` reflects everything an agent wrote, not just
        what it shared. ``GET /memories/stats`` sets it for a signed-in person,
        whose list shows every scope. Ignored when an identity is set
        (``caller_agent_id`` or ``agent_id``), which already scopes visibility
        to that agent.
        """
        scope_filters: list[ColumnElement[bool]] = []
        if readable_tenant_ids:
            scope_filters.append(Memory.tenant_id.in_(readable_tenant_ids))
        else:
            # Always bind a tenant predicate — never run unscoped. With tenant_id
            # None this renders ``tenant_id IS NULL`` (matches nothing), so a caller
            # that omits tenant scope gets empty stats, never cross-tenant rows.
            scope_filters.append(Memory.tenant_id == tenant_id)
        if fleet_id:
            # Strict and org-blind on purpose, exactly as in
            # ``memory_list_by_filters`` -- see the comment there before changing
            # these arguments; this predicate is a security confinement, not a
            # convenience filter (ax-0917-m-19).
            scope_filters.append(
                _fleet_scope_clause(Memory, [fleet_id], strict=True, include_org_visibility=False)
            )
        if agent_id:
            scope_filters.append(Memory.agent_id == agent_id)
        visible_to = caller_agent_id or agent_id
        if visible_to:
            # Private rows count for that agent in its home tenant only — under
            # ``readable_tenant_ids``, or on a read pinned to a sibling, a sibling
            # tenant's same-named agent is a different agent (M-94).
            # ``caller_tenant_id`` names that home; ``tenant_id`` is it for every
            # caller that does not pin a sibling.
            scope_filters.append(_visibility_scope_clause(visible_to, caller_tenant_id or tenant_id))
        elif not include_scope_agent:
            scope_filters.append(_visibility_scope_clause(None))
        if memory_type:
            scope_filters.append(Memory.memory_type == memory_type)
        if status:
            scope_filters.append(Memory.status == status)
        if run_id:
            scope_filters.append(Memory.run_id == run_id)
        # Report time-window: half-open [created_after, created_before). Added to
        # ``scope_filters`` so it flows through BOTH the live and include_deleted
        # query paths below (each derives from this list).
        if created_after:
            scope_filters.append(Memory.created_at >= created_after)
        if created_before:
            scope_filters.append(Memory.created_at < created_before)
        # Report "durable, decision-bearing" filter: drop episodic activity-log
        # types and the unattributed firehose agent ("main") so the report
        # reflects real per-agent work rather than the raw activity stream.
        if exclude_memory_types:
            scope_filters.append(Memory.memory_type.notin_(exclude_memory_types))
        if exclude_agent_ids:
            scope_filters.append(Memory.agent_id.notin_(exclude_agent_ids))
        # Report "cohesive" filter: drop heartbeat / health-check / status-poll
        # noise that isn't type=episode (e.g. action/outcome "heartbeat" rows) so
        # the per-agent leaderboard reflects real work, not monitoring pings.
        # ``coalesce(title,'')`` keeps null-title rows instead of dropping them on
        # the NULL-propagating negation. Case-insensitive POSIX regex (``~*``).
        if exclude_title_regex:
            scope_filters.append(~func.coalesce(Memory.title, "").op("~*")(exclude_title_regex))

        filters = [Memory.deleted_at.is_(None), Memory.status != QUARANTINED_MEMORY_STATUS, *scope_filters]

        include_by_tenant = bool(readable_tenant_ids and len(readable_tenant_ids) > 1)

        grouping_sets = ["()", "(memory_type)", "(agent_id)", "(status)"]
        if include_by_tenant:
            grouping_sets.append("(tenant_id)")
        grouping_sets_sql = ", ".join(grouping_sets)

        grouping_total_cols = ["memory_type", "agent_id", "status"]
        if include_by_tenant:
            grouping_total_cols.append("tenant_id")
        grouping_total_arg = ", ".join(grouping_total_cols)
        grouping_total_value = (1 << len(grouping_total_cols)) - 1
        bucket_when = [
            f"WHEN GROUPING({grouping_total_arg}) = {grouping_total_value} THEN 'total'",
            "WHEN GROUPING(memory_type) = 0 THEN 'by_type'",
            "WHEN GROUPING(agent_id) = 0 THEN 'by_agent'",
            "WHEN GROUPING(status) = 0 THEN 'by_status'",
        ]
        if include_by_tenant:
            bucket_when.append("WHEN GROUPING(tenant_id) = 0 THEN 'by_tenant'")
        bucket_when_sql = "\n                ".join(bucket_when)

        # Compile the SQLAlchemy filter expressions to a WHERE fragment with BOUND
        # parameters (not literal_binds) — keeps the dynamic visibility / scoping
        # rules out of hand-written SQL while leaving user-supplied filter values
        # (fleet_id/agent_id/memory_type/status) parameterised, never inlined.
        # Returns (where_fragment, params) to thread into the ``text()`` execute.
        def _predicate_sql(filter_list) -> tuple[str, dict]:
            compiled = (
                select(Memory.id)
                .where(*filter_list)
                # ``render_postcompile`` expands IN/NOT IN bind lists (e.g. the
                # exclude_memory_types / exclude_agent_ids filters) into individual
                # named params at compile time. Without it the compiled string
                # carries an unexpanded ``[POSTCOMPILE_x]`` placeholder that the
                # raw ``text()`` re-execution below cannot bind ("column __ ...").
                .compile(
                    # psycopg2's dialect, pinned: from SQLAlchemy 2.1 the default
                    # PostgreSQL dialect is psycopg (v3), which renders
                    # ``:name::VARCHAR`` bind casts, and ``text()`` does not
                    # recognise a ``:name`` followed by ``::`` as a parameter.
                    dialect=postgresql.psycopg2.dialect(paramstyle="named"),
                    compile_kwargs={"render_postcompile": True},
                )
            )
            rendered = str(compiled)
            idx = rendered.upper().find("WHERE ")
            if idx < 0:
                # Never fall back to "TRUE": a missing WHERE would run the
                # aggregation UNSCOPED across all tenants. If SQLAlchemy ever
                # changes its compiled format, fail loudly instead.
                raise RuntimeError(
                    "memory_stats_breakdown: no WHERE clause in compiled output "
                    f"(refusing to run unscoped): {rendered[:200]!r}"
                )
            fragment = rendered[idx + len("WHERE ") :]
            return fragment, dict(compiled.params)

        select_cols = "memory_type, agent_id, status"
        if include_by_tenant:
            select_cols = f"{select_cols}, tenant_id"

        if include_deleted:
            # A held row is never deleted, so it is out of both counts.
            all_predicate, pred_params = _predicate_sql(
                [*scope_filters, Memory.status != QUARANTINED_MEMORY_STATUS]
            )
            sql = f"""
            WITH base AS (
                SELECT memory_type, agent_id, status, tenant_id,
                       (deleted_at IS NULL) AS alive
                FROM memories
                WHERE {all_predicate}
            )
            SELECT
                CASE
                    {bucket_when_sql}
                END                                              AS bucket,
                {select_cols},
                COUNT(*) FILTER (WHERE alive)                    AS live_cnt,
                COUNT(*) FILTER (WHERE NOT alive)                AS deleted_cnt
            FROM base
            GROUP BY GROUPING SETS ({grouping_sets_sql})
            """
        else:
            predicate, pred_params = _predicate_sql(filters)
            sql = f"""
            SELECT
                CASE
                    {bucket_when_sql}
                END                                              AS bucket,
                {select_cols},
                COUNT(*)                                         AS live_cnt,
                0                                                AS deleted_cnt
            FROM memories
            WHERE {predicate}
            GROUP BY GROUPING SETS ({grouping_sets_sql})
            """

        async with get_read_session() as session:
            rows = (await session.execute(text(sql), pred_params)).all()

        total = 0
        by_type: dict = {}
        by_agent: dict = {}
        by_status: dict = {}
        by_tenant: dict = {}
        deleted = 0

        live_idx = 5 if include_by_tenant else 4
        deleted_idx = live_idx + 1

        for row in rows:
            bucket = row[0]
            live = int(row[live_idx] or 0)
            dead = int(row[deleted_idx] or 0)
            if bucket == "total":
                total = live
                deleted = dead
            elif bucket == "by_type":
                by_type[row[1]] = live
            elif bucket == "by_agent":
                by_agent[row[2]] = live
            elif bucket == "by_status":
                by_status[row[3]] = live
            elif bucket == "by_tenant":
                by_tenant[row[4]] = live

        result = {
            "total": total,
            "by_type": by_type,
            "by_agent": by_agent,
            "by_status": by_status,
        }
        if include_by_tenant:
            result["by_tenant"] = by_tenant
        if include_deleted:
            result["deleted"] = deleted
            result["total_including_deleted"] = total + deleted
        if include_pending:
            pending, stranded = await self._memory_pending_work_counts(filters)
            result["pending"] = pending
            # L-96: a stranded row is still pending, but nothing is coming back
            # for it, so ``settled`` does not wait on it.
            result["stranded"] = stranded
            result["settled"] = not (
                pending["embedding"] - stranded["embedding"] or pending["enrichment"] or pending["fanout"]
            )
        return result

    async def _memory_pending_work_counts(
        self, filters: list[ColumnElement[bool]]
    ) -> tuple[dict[str, int], dict[str, int]]:
        """Count live rows under ``filters`` that still owe background work.

        ``filters`` must already carry ``deleted_at IS NULL`` plus the caller's
        scope. ``PENDING_WORK_SQL`` is added verbatim — the partial index
        ``ix_memories_pending_work`` is keyed on exactly that text, and the
        planner only uses a partial index whose predicate the query implies.
        A row can be pending on several axes at once and is counted in each.
        Returns ``(pending, stranded)``; ``stranded`` (L-96) has only an
        ``embedding`` count, of rows also counted in ``pending``.
        """
        async with get_read_session() as session:
            row = (await session.execute(pending_work_count_stmt(filters))).one()
        pending = {
            "embedding": int(row[0] or 0),
            "enrichment": int(row[1] or 0),
            "fanout": int(row[2] or 0),
        }
        return pending, {"embedding": int(row[3] or 0)}

    async def memory_daily_durable_counts(
        self,
        *,
        tenant_id: str,
        since: datetime,
        fleet_id: str | None = None,
        exclude_memory_types: list[str] | None = None,
        exclude_agent_ids: list[str] | None = None,
        exclude_title_regex: str | None = None,
        include_scope_agent: bool = False,
        readable_tenant_ids: list[str] | None = None,
    ) -> list[dict]:
        """Per-day durable-write counts since ``since`` — the report's
        activity-over-time trend. Same durable/firehose exclusions and
        team/org visibility scope as ``memory_stats_breakdown``. Runs as a plain
        ORM ``GROUP BY`` executed directly (no compile→text round-trip, so
        ``NOT IN`` expands natively). Read-only (reader replica).

        ``include_scope_agent`` (default False) mirrors ``memory_stats_breakdown``:
        opt in to counting agent-private rows so the trend line matches the
        report's ``durable_memories_written`` total. Pure count, no content.
        """
        conds = [
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
            Memory.created_at >= since,
        ]
        if not include_scope_agent:
            conds.append(Memory.visibility != "scope_agent")
        if readable_tenant_ids:
            conds.append(Memory.tenant_id.in_(readable_tenant_ids))
        else:
            conds.append(Memory.tenant_id == tenant_id)
        if fleet_id:
            conds.append(Memory.fleet_id == fleet_id)
        if exclude_memory_types:
            conds.append(Memory.memory_type.notin_(exclude_memory_types))
        if exclude_agent_ids:
            conds.append(Memory.agent_id.notin_(exclude_agent_ids))
        if exclude_title_regex:
            conds.append(~func.coalesce(Memory.title, "").op("~*")(exclude_title_regex))
        # Bucket by UTC day: the report caller builds its day-keys in UTC
        # (datetime.now(UTC)), but bare date_trunc uses the PG session TimeZone —
        # a non-UTC session TZ would shift the buckets so every raw_counts.get()
        # misses and silently zeroes the whole trend. ``timezone('UTC', ...)``
        # normalizes the timestamptz to UTC wall-clock before truncating.
        day = func.date_trunc("day", func.timezone("UTC", Memory.created_at))
        stmt = select(day.label("d"), func.count().label("c")).where(*conds).group_by(day).order_by(day)
        async with get_read_session() as session:
            rows = (await session.execute(stmt)).all()
        return [{"day": r.d.date().isoformat(), "count": int(r.c)} for r in rows]

    async def memory_quality_metrics(
        self,
        *,
        tenant_id: str | None,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        created_after: datetime | None = None,
        exclude_memory_types: list[str] | None = None,
        exclude_agent_ids: list[str] | None = None,
        exclude_title_regex: str | None = None,
        include_scope_agent: bool = False,
        readable_tenant_ids: list[str] | None = None,
        recalled_after: datetime | None = None,
    ) -> dict:
        """Reuse / recall quality aggregates over the SAME scoped corpus as
        ``memory_stats_breakdown`` (durable+cohesive when the exclude_* filters are
        passed). Backs the report Quality section:

        - ``by_type`` = ``{type: {total, reused}}`` → reuse RATE per type,
        - ``total`` / ``reused`` → never-recalled % (over rows created since
          ``created_after`` when it is set; ``recall_count`` is lifetime),
        - ``total_recalls`` + ``top_recalls`` (top 6 values) → recall concentration.

        With ``recalled_after``, also ``corpus_total`` / ``recalled_in_window``:
        the same scoped corpus WITHOUT the ``created_after`` bound and without
        ``outdated`` rows, which default search never returns (every row search
        can return, whenever it was written), and how many of those rows have
        ``last_recalled_at >= recalled_after``. That is the "was the memory used
        this period" figure; never-recalled % cannot be, because a row written
        an hour ago has had an hour to be recalled. One extra pass over the
        tenant's live rows, both counts in it (``COUNT(*) FILTER``), so they
        are kept for five minutes per scope and window (``CorpusCountCache``),
        and the window's start is rounded down to five minutes to share them
        (Prism App Review v2 N035).

        Kept separate from the GROUPING SETS breakdown so that shared (MCP stats)
        path stays untouched. The scope/visibility block below MUST mirror
        ``memory_stats_breakdown`` so the two report surfaces reconcile. Read-only
        (reader replica).
        """
        # ── Scope/visibility — MUST mirror memory_stats_breakdown. ──
        scope_filters: list[ColumnElement[bool]] = []
        if readable_tenant_ids:
            scope_filters.append(Memory.tenant_id.in_(readable_tenant_ids))
        else:
            scope_filters.append(Memory.tenant_id == tenant_id)
        if fleet_id:
            # Strict and org-blind on purpose, exactly as in
            # ``memory_list_by_filters`` -- see the comment there before changing
            # these arguments; this predicate is a security confinement, not a
            # convenience filter (ax-0917-m-19).
            scope_filters.append(
                _fleet_scope_clause(Memory, [fleet_id], strict=True, include_org_visibility=False)
            )
        if agent_id:
            scope_filters.append(Memory.agent_id == agent_id)
            # Private rows count for the named agent in ``tenant_id`` (the
            # binding/home tenant) only — under ``readable_tenant_ids`` a
            # sibling tenant's same-named agent is a different agent.
            scope_filters.append(_visibility_scope_clause(agent_id, tenant_id))
        elif not include_scope_agent:
            scope_filters.append(_visibility_scope_clause(None))
        if exclude_memory_types:
            scope_filters.append(Memory.memory_type.notin_(exclude_memory_types))
        if exclude_agent_ids:
            scope_filters.append(Memory.agent_id.notin_(exclude_agent_ids))
        if exclude_title_regex:
            scope_filters.append(~func.coalesce(Memory.title, "").op("~*")(exclude_title_regex))
        live_filters = [
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
            *scope_filters,
        ]
        filters = list(live_filters)
        if created_after:
            filters.append(Memory.created_at >= created_after)
        # The whole corpus search can return, any creation date (``recalled_after``
        # figures). Default search drops ``outdated`` rows (superseded, expired,
        # retracted) outright, on the scored and the entity-lookup path, so
        # counting them only drags the share down and inflates the total. They
        # are out of both counts, even one a history question recalled.
        # ``conflicted`` stays: search still returns it on an exact match and on
        # an entity lookup (Prism App Review v2 N034).
        corpus_filters = [*live_filters, Memory.status != "outdated"]
        corpus_key: tuple | None = None
        corpus_counts: tuple[int, int] | None = None
        if recalled_after is not None:
            # Rounded down, so every report in the same five minutes counts
            # from the same start and can share one count.
            hour = recalled_after.replace(minute=0, second=0, microsecond=0)
            recalled_after -= (recalled_after - hour) % _CORPUS_WINDOW_STEP
            # Every input the corpus filters read, so no two scopes share a
            # count. A new scope argument belongs here too.
            corpus_key = (
                tenant_id,
                tuple(sorted(readable_tenant_ids or ())),
                fleet_id,
                agent_id,
                include_scope_agent,
                tuple(sorted(exclude_memory_types or ())),
                tuple(sorted(exclude_agent_ids or ())),
                exclude_title_regex,
                recalled_after,
            )
            corpus_counts = _CORPUS_COUNTS.get(corpus_key)

        reused = case((Memory.recall_count > 0, 1), else_=0)
        per_type_stmt = (
            select(
                Memory.memory_type,
                func.count().label("n"),
                func.coalesce(func.sum(reused), 0).label("r"),
            )
            .where(*filters)
            .group_by(Memory.memory_type)
        )
        overall_stmt = select(
            func.count(),
            func.coalesce(func.sum(reused), 0),
            func.coalesce(func.sum(Memory.recall_count), 0),
        ).where(*filters)
        top_stmt = select(Memory.recall_count).where(*filters).order_by(Memory.recall_count.desc()).limit(6)
        async with get_read_session() as session:
            per_type = (await session.execute(per_type_stmt)).all()
            total, total_reused, total_recalls = (await session.execute(overall_stmt)).one()
            top_recalls = [int(x[0] or 0) for x in (await session.execute(top_stmt)).all()]
            if corpus_key is not None and corpus_counts is None:
                corpus_stmt = select(
                    func.count(),
                    func.count().filter(Memory.last_recalled_at >= recalled_after),
                ).where(*corpus_filters)
                corpus_total, recalled_in_window = (await session.execute(corpus_stmt)).one()
                corpus_counts = (int(corpus_total or 0), int(recalled_in_window or 0))
                _CORPUS_COUNTS.put(corpus_key, corpus_counts)
        result = {
            "total": int(total or 0),
            "reused": int(total_reused or 0),
            "total_recalls": int(total_recalls or 0),
            "top_recalls": top_recalls,
            "by_type": {r.memory_type: {"total": int(r.n), "reused": int(r.r or 0)} for r in per_type},
        }
        if corpus_counts is not None:
            result["corpus_total"], result["recalled_in_window"] = corpus_counts
        return result

    # ══════════════════════════════════════════════════════════════════════
    #  ENTITIES
    # ══════════════════════════════════════════════════════════════════════

    # ------------------------------------------------------------------
    # Entity CRUD
    # ------------------------------------------------------------------

    async def entity_get_by_id(
        self,
        entity_id: UUID,
        tenant_id: str,
        *,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        caller_fleet_ids: Sequence[str] | None = None,
    ) -> Entity | None:
        """Fetch one entity, bound to the tenant that asked for it.

        ``session.get`` addressed the row by primary key alone, which is the
        shape of GHSA-wgvw-28pq-jc36 — knowing a UUID is not the same as being
        entitled to the row behind it. ``Entity.tenant_id`` is indexed and
        ``nullable=False``, so the predicate is a plain conjunct on the same
        lookup rather than a second round-trip.

        A foreign id returns ``None`` and its routes 404, which is what a
        missing id already returned. That is deliberate: rejecting with a 403
        would confirm the row exists in someone else's tenant, so filtering
        leaks strictly less than refusing.

        With ``caller_agent_id``, an entity :meth:`entity_list` hides from that
        agent is ``None`` too (M-83): a by-id read must not show what the list
        withholds.
        """
        stmt = select(Entity).where(Entity.id == entity_id, Entity.tenant_id == tenant_id)
        if caller_agent_id:
            stmt = stmt.where(
                _entity_visible_to_agent(tenant_id, caller_agent_id, caller_tenant_id, caller_fleet_ids)
            )
        async with get_session() as session:
            return await session.scalar(stmt)

    async def entity_get_by_ids(
        self,
        entity_ids: list[UUID],
        tenant_id: str,
    ) -> dict[UUID, Entity]:
        """Batch form of ``entity_get_by_id``: many ids, one query.

        Exists because the contradiction detector hydrated every entity link
        with its own ``entity_get_by_id`` round-trip — one HTTP call per link
        per candidate, so a Path C run with 40 candidates at ~3 links each
        made ~120 calls where one ``IN`` does. The per-id route stays: it is
        the single-row read and this is not a replacement for it.

        Same tenant predicate as ``entity_get_by_id``, for the same reason
        (GHSA-wgvw-28pq-jc36) — knowing a UUID is not entitlement to the row
        behind it, and a batch read is the *sharper* version of that primitive
        because one request can name many ids.

        FILTER, not reject, on a partial match: an id outside ``tenant_id`` is
        simply absent from the returned mapping, which is already how a
        non-existent id answers. That is the same choice #1162 made for the
        entity-link batch read, and it is the only coherent one here — a list
        request cannot 404 "one of these" without telling the caller *which*
        of the ids exist elsewhere, i.e. becoming the existence oracle the
        per-id 404 deliberately is not.

        Returns a mapping so the caller can look up by id without scanning;
        callers must treat a missing key as "no such entity for me", never as
        an error.
        """
        if not entity_ids:
            return {}
        async with get_session() as session:
            result = await session.execute(
                select(Entity).where(
                    Entity.id.in_(entity_ids),
                    Entity.tenant_id == tenant_id,
                )
            )
            return {entity.id: entity for entity in result.scalars().all()}

    async def entity_find_exact(
        self,
        tenant_id: str,
        entity_type: str,
        canonical_name: str,
        fleet_id: str | None = None,
    ) -> Entity | None:
        """Phase 1 entity resolution: exact match on the natural key.

        The key is ``uq_entities_tenant_type_name_fleet``'s: tenant, type,
        ``lower(canonical_name)`` and ``COALESCE(fleet_id, '')``. Both sides are
        lowered in Postgres, so the casing rule is the index's own (M-40); a
        case-sensitive match missed a case variant the index then rejected. The
        fleet predicate is ``_fleet_scope`` (L-47): ``''`` and NULL are one key.
        """
        async with get_session() as session:
            stmt = select(Entity).where(
                Entity.tenant_id == tenant_id,
                Entity.entity_type == entity_type,
                func.lower(Entity.canonical_name) == func.lower(canonical_name),
                _fleet_scope(Entity.fleet_id, fleet_id),
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def entity_find_exact_any_type(
        self,
        tenant_id: str,
        canonical_name: str,
        fleet_id: str | None = None,
    ) -> list[Entity]:
        """``entity_find_exact`` without the type, for a caller that has only a
        name (M-25). The type is part of the key, so one name can match several
        rows; at most two are returned, which is enough to say it is ambiguous.
        On the read session: its caller resolves a subject it may skip, so a
        lagging replica only defers it.
        """
        async with get_read_session() as session:
            stmt = (
                select(Entity)
                .where(
                    Entity.tenant_id == tenant_id,
                    func.lower(Entity.canonical_name) == func.lower(canonical_name),
                    _fleet_scope(Entity.fleet_id, fleet_id),
                )
                .order_by(Entity.id)
                .limit(2)
            )
            return list((await session.execute(stmt)).scalars().all())

    async def entity_find_by_embedding_similarity(
        self,
        tenant_id: str,
        entity_type: str,
        name_embedding: list[float],
        fleet_id: str | None = None,
        limit: int = ENTITY_RESOLUTION_CANDIDATE_LIMIT,
    ) -> list[tuple[Entity, float]]:
        """Phase 2 entity resolution: embedding cosine similarity.

        Returns list of (Entity, similarity_score) ordered by distance.
        """
        async with get_session() as session:
            distance = Entity.name_embedding.cosine_distance(name_embedding)
            nearest = (
                select(Entity.id, distance.label("distance"))
                .where(
                    Entity.tenant_id == tenant_id,
                    Entity.entity_type == entity_type,
                    Entity.name_embedding.isnot(None),
                )
                .order_by(distance)
                .limit(limit)
            )
            # ``is not None`` rather than truthy so an empty-string
            # ``fleet_id`` matches an empty-string column value instead
            # of silently routing to the IS NULL branch.
            if fleet_id is not None:
                nearest = nearest.where(Entity.fleet_id == fleet_id)
            else:
                nearest = nearest.where(Entity.fleet_id.is_(None))

            # Re-sorted outside the scan; see ``_scan_past_other_tenants``.
            found = nearest.subquery()
            stmt = (
                select(Entity, (1.0 - found.c.distance).label("similarity"))
                .join(found, Entity.id == found.c.id)
                .order_by(found.c.distance)
            )
            await _scan_past_other_tenants(session)
            result = await session.execute(stmt)
            return list(result.all())  # type: ignore[arg-type]

    async def entity_bulk_resolve(
        self,
        tenant_id: str,
        items: list[dict],
        threshold: float,
        candidate_limit: int = ENTITY_RESOLUTION_CANDIDATE_LIMIT,
    ) -> list[dict | None]:
        """Bulk version of the two-phase resolution in entity_service.upsert_entity.

        Replicates the same precedence — Phase 1 exact match by
        ``(tenant_id, fleet_id, canonical_name, entity_type)``; Phase 1.5
        conservative normalised match (WT-2 — case/whitespace and a small
        fixed leading-qualifier strip, see ``common.entity_naming``);
        Phase 2 embedding cosine similarity (top-N by distance, first ≥
        threshold wins) — but in one round-trip and one DB connection.
        Phase 1 is a single batched SELECT keyed by row tuple; Phases 1.5
        and 2 issue one SELECT per still-unresolved item, all sharing the
        same session.

        Each input item: ``{"input_idx": int, "fleet_id": str|None,
        "canonical_name": str, "entity_type": str, "name_embedding":
        list[float]|None}``. Returns a list aligned to input order where
        each element is either ``None`` (no match) or
        ``{"entity_id", "canonical_name", "attributes", "matched_by",
        "similarity"}`` — ``matched_by`` ∈ {"exact", "normalized",
        "similarity"}.

        Threshold is required, not defaulted — the resolution rule lives
        in the core-api layer; the storage service is the executor.
        """
        if not items:
            return []

        out: list[dict | None] = [None] * len(items)

        async with get_read_session() as session:
            # Phase 1: one batched SELECT keyed by row tuple. We can't
            # use SQL VALUES/JOIN here because (canonical_name, entity_type,
            # fleet_id) includes a nullable column, so build an OR-of-ANDs
            # of the input tuples. Single round-trip, single plan.

            # Group items by their (canonical_name, entity_type, fleet key)
            # so a duplicate tuple in the input batch only triggers one
            # comparison; map back to input idxs at the end. The fleet key is
            # ``fleet_id or ""`` because the natural-key index groups on
            # ``COALESCE(fleet_id, '')``: ``''`` and NULL are one fleet (L-47),
            # and comparing the coalesced column also sidesteps ``tuple_``'s
            # NULL inequality in a single query.
            tuple_to_idxs: dict[tuple[str, str, str], list[int]] = {}
            for it in items:
                key = (
                    it["canonical_name"],
                    it["entity_type"],
                    it.get("fleet_id") or "",
                )
                tuple_to_idxs.setdefault(key, []).append(it["input_idx"])

            fleet_key = func.coalesce(Entity.fleet_id, "")
            stmt = select(Entity).where(
                Entity.tenant_id == tenant_id,
                tuple_(Entity.canonical_name, Entity.entity_type, fleet_key).in_(list(tuple_to_idxs)),
            )
            exact_rows: list[Entity] = list((await session.execute(stmt)).scalars().all())

            matched_idxs: set[int] = set()
            for row in exact_rows:
                key = (row.canonical_name, row.entity_type, row.fleet_id or "")
                for idx in tuple_to_idxs.get(key, []):
                    out[idx] = {
                        "entity_id": str(row.id),
                        "canonical_name": row.canonical_name,
                        "attributes": row.attributes or {},
                        "matched_by": "exact",
                        "similarity": 1.0,
                    }
                    matched_idxs.add(idx)

            # Phase 1.5 (WT-2): conservative normalised match. An extracted
            # surface form and an existing row that differ only by case,
            # whitespace, or a small fixed set of leading determiners /
            # temporal qualifiers ("the new analytics service" vs
            # "analytics service") are the SAME subject; minting a second
            # row splits the knowledge graph and blinds entity-scoped
            # contradiction detection (WT-3). Deterministic and symmetric:
            # a match fires iff ``canonical_match_key`` of both names is
            # equal (see common/entity_naming.py for the exact rule and the
            # two-token "new york" guard — "new york" does NOT reduce to
            # "york", in either direction). Runs BEFORE Phase 2 because a
            # deterministic string match outranks embedding similarity.
            # Same tenant / entity_type / fleet scoping as Phase 1.
            for it in items:
                idx = it["input_idx"]
                if idx in matched_idxs:
                    continue
                # Named ``match_key``, not ``key``: ``key`` is already bound in this
                # function to the Phase-1 lookup tuple
                # ``(canonical_name, entity_type, fleet_id)``. Rebinding it to a str
                # is harmless at runtime but reads as the same thing and is not.
                match_key = canonical_match_key(it["canonical_name"])
                if not match_key:
                    continue
                # Candidate prefetch only: lower(name) ending in the key
                # catches both directions (existing "new analytics service"
                # for incoming "analytics service", and existing
                # "analytics service" for incoming "new analytics service").
                # The DECIDER is the Python-side key equality below — the
                # suffix LIKE can never merge on its own ("data analytics
                # service" is prefetched but rejected: its own key differs).
                escaped = _like_escape(match_key)
                cand_stmt = (
                    select(Entity)
                    .where(
                        Entity.tenant_id == tenant_id,
                        Entity.entity_type == it["entity_type"],
                        func.lower(Entity.canonical_name).like(f"%{escaped}", escape="\\"),
                    )
                    # Deterministic candidate order; cap keeps a pathological
                    # tenant from turning the prefetch into a seq-scan dump.
                    # A true match beyond the cap degrades to today's
                    # behaviour (similarity / create), never to a bad merge.
                    .order_by(Entity.id)
                    .limit(50)
                )
                cand_stmt = cand_stmt.where(_fleet_scope(Entity.fleet_id, it.get("fleet_id")))

                candidates = (await session.execute(cand_stmt)).scalars().all()
                verified = [e for e in candidates if canonical_match_key(e.canonical_name) == match_key]
                if not verified:
                    continue
                # Prefer a pure case/whitespace variant (no qualifier was
                # stripped on either side) over a qualifier-stripped match;
                # ties broken by the deterministic id ordering above.
                norm_incoming = normalize_entity_name(it["canonical_name"])
                exact_norm = [e for e in verified if normalize_entity_name(e.canonical_name) == norm_incoming]
                chosen = (exact_norm or verified)[0]
                out[idx] = {
                    "entity_id": str(chosen.id),
                    "canonical_name": chosen.canonical_name,
                    "attributes": chosen.attributes or {},
                    "matched_by": "normalized",
                    "similarity": 1.0,
                }
                matched_idxs.add(idx)

            # Phase 2: per-unmatched-item similarity SELECT, all in this
            # session. N queries one HTTP — the win is HTTP-roundtrip
            # elimination, not query count. Items without a name_embedding
            # skip Phase 2 (mirrors ``entity_service.upsert_entity`` line 46).
            # One SET LOCAL covers every lookup below, and each is re-sorted
            # outside its scan, since the first match wins: see
            # ``_scan_past_other_tenants``.
            await _scan_past_other_tenants(session)
            for it in items:
                idx = it["input_idx"]
                if idx in matched_idxs:
                    continue
                emb = it.get("name_embedding")
                if emb is None:
                    continue
                distance = Entity.name_embedding.cosine_distance(emb)
                nearest = (
                    select(Entity.id, distance.label("distance"))
                    .where(
                        Entity.tenant_id == tenant_id,
                        Entity.entity_type == it["entity_type"],
                        Entity.name_embedding.isnot(None),
                    )
                    .order_by(distance)
                    .limit(candidate_limit)
                )
                # Phase 1's fleet key: ``''`` and NULL are one fleet (L-47).
                nearest = nearest.where(_fleet_scope(Entity.fleet_id, it.get("fleet_id")))
                found = nearest.subquery()
                scored = (
                    select(Entity, (1.0 - found.c.distance).label("similarity"))
                    .join(found, Entity.id == found.c.id)
                    .order_by(found.c.distance)
                )

                rows = (await session.execute(scored)).all()
                for entity, sim in rows:
                    if float(sim) >= threshold:
                        out[idx] = {
                            "entity_id": str(entity.id),
                            "canonical_name": entity.canonical_name,
                            "attributes": entity.attributes or {},
                            "matched_by": "similarity",
                            "similarity": float(sim),
                        }
                        break

        return out

    async def entity_bulk_upsert(self, items: list[dict]) -> list[dict]:
        """Apply many entity create / update operations in one round-trip.

        Each input item:
          - ``input_idx``: int (preserved in response)
          - ``action``: "create" | "update"
          - ``entity_id``: UUID (required when action="update")
          - ``tenant_id``, ``fleet_id``, ``entity_type``, ``canonical_name``,
            ``attributes`` (dict), ``name_embedding`` (list[float] | None)

        Returns aligned list: ``{"input_idx", "entity_id", "action"}``.
        ``action`` in the response reflects what actually happened:
        ``"created"`` (INSERT succeeded), ``"updated"`` (UPDATE matched),
        or ``"merged"`` (INSERT race lost → ON CONFLICT DO UPDATE picked
        up the prior row; same outcome as today's IntegrityError recovery
        in ``entity_add``).

        An update, and a create that finds its row already there, merges
        into the stored row under a lock (``entity_merge``, L-46): the
        item's ``attributes`` are what it adds, not a replacement, and its
        ``name_embedding`` only fills a row that has none (L-181). It used to
        assign the attributes the caller had merged from its resolve snapshot,
        so concurrent writers to one entity lost each other's aliases.
        """
        if not items:
            return []

        # One transaction per item, deliberately, unlike
        # ``entity_bulk_upsert_links`` (L-196; Eldad, 2026-10-09). Each costs a
        # commit, which waits for a WAL flush. But an update, or a create that
        # merges into a row already there, locks that row (``entity_merge``),
        # and one transaction for the batch would hold every such lock until the
        # batch commits: concurrent extractions naming the same entity would
        # queue behind one another, and two batches locking overlapping
        # entities in different orders could deadlock. Per item, a lock lasts
        # only that item's short transaction, and a constraint error on item N
        # leaves items 0..N-1 written.
        results: list[dict | None] = [None] * len(items)

        updates = [it for it in items if it["action"] == "update"]
        creates = [it for it in items if it["action"] == "create"]

        for item in updates:
            eid = item["entity_id"]
            if not isinstance(eid, UUID):
                eid = UUID(eid)
            # ``tenant_id`` scopes the locked read, so a cross-tenant
            # ``entity_id`` (caller bug or hostile input) is treated as
            # "missing" rather than silently updating someone else's row.
            merged = await self.entity_merge(
                eid, item["tenant_id"], item["attributes"], item.get("name_embedding")
            )
            # None means the entity_id no longer exists, was deleted, or
            # belongs to a different tenant. All three surface as
            # ``missing`` so the caller can disambiguate from ``updated``.
            results[item["input_idx"]] = {
                "input_idx": item["input_idx"],
                "entity_id": str(eid),
                "action": "missing" if merged is None else "updated",
            }

        for item in creates:
            # The natural-key unique index is functional (``lower(canonical_name)``,
            # ``COALESCE(fleet_id, '')``), which SQLAlchemy's ON CONFLICT helpers
            # can't target via the column list, so we use the read-then-write
            # shape with TOCTOU recovery. The recovery folds SELECT + UPDATE
            # into one writer session to guarantee read-your-writes against
            # the row we just collided with.

            # Step 1: was it already there before we tried? Determines the
            # response ``action`` field even when we win the insert race.
            existed_before = await self.entity_find_exact(
                tenant_id=item["tenant_id"],
                entity_type=item["entity_type"],
                canonical_name=item["canonical_name"],
                fleet_id=item.get("fleet_id"),
            )

            if existed_before is not None:
                # Pre-existing → merge the caller's attributes into it. If the
                # row got deleted between our SELECT and the merge (a narrow
                # but real window), the merge returns None — surface as
                # "missing" rather than reporting a "merged" that didn't
                # actually happen.
                merged = await self.entity_merge(
                    existed_before.id, item["tenant_id"], item["attributes"], item.get("name_embedding")
                )
                results[item["input_idx"]] = {
                    "input_idx": item["input_idx"],
                    "entity_id": str(existed_before.id),
                    "action": "missing" if merged is None else "merged",
                }
                continue

            # Step 2: insert; on IntegrityError another writer raced us
            # between Step 1 and now. Recover by re-SELECT + UPDATE in
            # a single writer session — guarantees read-your-writes against
            # the row we just collided with, and avoids the prior
            # two-session window where the racing writer could DELETE
            # between our SELECT and our UPDATE.
            payload: dict[str, Any] = {
                "tenant_id": item["tenant_id"],
                "fleet_id": item.get("fleet_id"),
                "entity_type": item["entity_type"],
                "canonical_name": item["canonical_name"],
                "attributes": item["attributes"],
            }
            if item.get("name_embedding") is not None:
                payload["name_embedding"] = item["name_embedding"]

            try:
                async with get_session() as session:
                    new_entity = Entity(**payload)
                    session.add(new_entity)
                    await session.flush()
                    new_id = new_entity.id
                results[item["input_idx"]] = {
                    "input_idx": item["input_idx"],
                    "entity_id": str(new_id),
                    "action": "created",
                }
            except IntegrityError:
                # TOCTOU recovery — SELECT + merge in one writer session.
                # By type and tenant, not by name (L-77): a canonical name is
                # tenant content, often a person's, and log sinks have no tenant
                # access control and outlive a purge.
                logger.info(
                    "Entity bulk-upsert race: a %s entity of tenant %s was created concurrently, re-selecting",
                    item["entity_type"],
                    item["tenant_id"],
                )
                async with get_session() as session:
                    sel = select(Entity).where(
                        Entity.tenant_id == item["tenant_id"],
                        Entity.entity_type == item["entity_type"],
                        func.lower(Entity.canonical_name) == item["canonical_name"].lower(),
                    )
                    # The index's own fleet key, or a '' vs NULL collision
                    # would re-select nothing (L-47).
                    sel = sel.where(_fleet_scope(Entity.fleet_id, item.get("fleet_id")))
                    racy_existing = (await session.execute(sel)).scalar_one_or_none()

                    if racy_existing is None:
                        # The row that conflicted with us was deleted in
                        # the microseconds between our IntegrityError and
                        # the recovery SELECT. Surface as "missing"; the
                        # caller can retry the whole flow if they care.
                        results[item["input_idx"]] = {
                            "input_idx": item["input_idx"],
                            "entity_id": None,
                            "action": "missing",
                        }
                    else:
                        # Defence-in-depth ``tenant_id`` guard on the
                        # recovery merge — the SELECT above already
                        # filters by tenant, but the merge's own locked
                        # read pins it too, so a future refactor of the
                        # SELECT can't let a cross-tenant row slip through.
                        merged = await self.entity_merge(
                            racy_existing.id,
                            item["tenant_id"],
                            item["attributes"],
                            item.get("name_embedding"),
                            session=session,
                        )
                        # None here means the row was deleted between our
                        # SELECT and the merge inside the SAME session —
                        # vanishingly unlikely but report consistently as
                        # "missing".
                        results[item["input_idx"]] = {
                            "input_idx": item["input_idx"],
                            "entity_id": str(racy_existing.id),
                            "action": "missing" if merged is None else "merged",
                        }

        # All slots filled (we partitioned over all items); filter for mypy.
        return [r for r in results if r is not None]

    async def entity_list(
        self,
        tenant_id: str,
        *,
        fleet_id: str | None = None,
        entity_type: str | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        caller_fleet_ids: Sequence[str] | None = None,
    ) -> list[Entity]:
        """List a tenant's entities.

        With ``caller_agent_id`` (an agent reader) an entity whose memory links
        all point at memories that reader may not read is left out — see
        ``_entity_visible_to_agent``; link-less entities stay listed. In SQL,
        before ``LIMIT``, so a page is never short because hidden rows took
        its slots. Without one (tenant / user / admin credentials) only an
        entity mined solely from soft-deleted memories is left out — see
        ``_entity_visible_to_tenant`` (M-92).
        """
        async with get_session() as session:
            # ORDER BY is what makes OFFSET/LIMIT mean anything. Postgres
            # guarantees no row order without it, so it is free to return the
            # same physical rows in a different sequence for page 2 than it did
            # for page 1 — a caller walking the pages then sees some entities
            # twice and never sees others, with nothing in the response to show
            # it happened. Plan changes (a fresh ANALYZE, a seq-scan becoming an
            # index scan as the table grows) are enough to shift it.
            #
            # ``id`` and not ``canonical_name``: the primary key is the only
            # column here that is unique, and uniqueness is the property a
            # stable sort needs. It is also already indexed, so this adds no
            # sort node. A human-friendlier display order is a presentation
            # decision and would still need ``id`` appended to be stable.
            stmt = (
                select(Entity)
                .where(Entity.tenant_id == tenant_id)
                .order_by(Entity.id)
                .offset(offset)
                .limit(limit)
            )
            if fleet_id:
                stmt = stmt.where(Entity.fleet_id == fleet_id)
            if entity_type:
                stmt = stmt.where(Entity.entity_type == entity_type)
            if search:
                # L-48: the user's text is matched literally; unescaped, ``%`` and
                # ``_`` were wildcards and a backslash escaped the next character.
                # L-129: an alias matches too, as first-seen-wins promises.
                pattern = f"%{_like_escape(search)}%"
                stmt = stmt.where(
                    or_(
                        Entity.canonical_name.ilike(pattern, escape="\\"),
                        text(_ALIAS_ILIKE).bindparams(alias_pattern=pattern),
                    )
                )
            if caller_agent_id:
                stmt = stmt.where(
                    _entity_visible_to_agent(tenant_id, caller_agent_id, caller_tenant_id, caller_fleet_ids)
                )
            else:
                stmt = stmt.where(_entity_visible_to_tenant(tenant_id))
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def entity_add(self, data: dict) -> Entity:
        """Create new entity — handle race with concurrent extraction tasks.

        ``INSERT ... ON CONFLICT DO NOTHING RETURNING`` against
        ``uq_entities_tenant_type_name_fleet``, paired with a same-session
        re-SELECT for the conflicted case — the shape ``agent_add`` and
        ``memory_add_all`` already use.

        NOT ``flush() → IntegrityError → rollback() → re-SELECT``, which is
        what this did and which could not work: ``get_session`` yields inside
        ``session.begin()``, so the mid-block ``rollback()`` closed the
        transaction the context manager still owned and the re-SELECT died on
        "Can't operate on closed transaction inside context manager". The
        recovery path was unreachable — every dedup race 500'd, and the
        ``winner is None`` guard below it had never run. ``agent_add``'s
        docstring already warned this pattern was brittle; it was simply never
        applied here.
        """
        async with get_session() as session:
            # Mirrors migration 001's CREATE INDEX expression-for-expression.
            # ``text()`` for the two computed elements for the reason spelled
            # out on ``memory_add_all``: conflict inference matches on the
            # rendered expression, and an unmatched target silently degrades to
            # "no inferred constraint" — here that would resurrect the 500.
            stmt = (
                pg_insert(Entity)
                .values(**data)
                .on_conflict_do_nothing(
                    index_elements=[
                        Entity.tenant_id,
                        Entity.entity_type,
                        text("lower(canonical_name)"),
                        text("COALESCE(fleet_id, '')"),
                    ]
                )
                .returning(Entity.id)
            )
            inserted_id = (await session.execute(stmt)).scalar_one_or_none()

            if inserted_id is not None:
                entity = await session.scalar(select(Entity).where(Entity.id == inserted_id))
                if entity is None:
                    raise ValueError(
                        f"Entity row {inserted_id} vanished after INSERT — concurrent delete during entity_add"
                    )
                return entity

            # By type and tenant, not by name (L-77), as the bulk race above.
            logger.info(
                "Entity dedup race: a %s entity of tenant %s already exists, re-selecting",
                data.get("entity_type"),
                data.get("tenant_id"),
            )
            # ``_fleet_scope`` rather than a NULL branch: the index groups
            # ``COALESCE(fleet_id, '')``, so the row that just won the conflict
            # may be stored NULL while the caller passed ``""`` (or the
            # reverse). Branching on NULL-ness would miss it and raise the
            # ValueError below for a row that is plainly there.
            #
            # ``.with_for_update()`` serialises against a concurrent
            # ``entity_delete`` — we either see the live row or wait for that
            # delete to commit, closing the window where the row was visible to
            # ON CONFLICT and gone by the time we read it.
            winner = await session.scalar(
                select(Entity)
                .where(
                    Entity.tenant_id == data["tenant_id"],
                    Entity.entity_type == data["entity_type"],
                    func.lower(Entity.canonical_name) == data["canonical_name"].lower(),
                    _fleet_scope(Entity.fleet_id, data.get("fleet_id")),
                )
                .with_for_update()
            )
            if winner is None:
                raise ValueError(
                    f"Entity '{data.get('canonical_name')}' conflict but re-select returned nothing"
                )
            return winner

    async def entity_merge(
        self,
        entity_id: UUID,
        tenant_id: str,
        attributes: Any,
        name_embedding: list[float] | None = None,
        *,
        session: AsyncSession | None = None,
    ) -> Entity | None:
        """An upsert's write into an existing entity, under a row lock (L-46, L-181).

        Both upsert paths used to assign attributes they had merged from their
        own snapshot of the row: ``entity_bulk_upsert`` with a plain UPDATE, and
        the REST ``upsert_entity`` through ``entity_update``. Two writers
        resolving to one entity each wrote their own alias list and the last one
        won, and a key another writer added after the snapshot was deleted.
        ``FOR UPDATE`` serialises the writers, and each merges into what the row
        holds now (``_merge_entity_attributes``).

        ``name_embedding`` is set only when the row has none (L-181). The stored
        vector is the first surface form's; overwriting it on every mention
        drifted it toward the latest alias and cost a non-HOT update plus an
        HNSW insert.

        The canonical name and type are left alone. Both upsert callers send the
        stored ones (first-seen wins), so writing them back only risked undoing
        a concurrent rename. ``entity_update`` is the path that replaces.

        Returns the merged row, so the REST upsert answers with what the row now
        holds rather than re-reading it from a replica that may lag. ``None`` for
        a missing or foreign entity, as ``entity_update``. ``session``: run
        inside the caller's transaction (the bulk upsert's race recovery).
        """
        if session is None:
            async with get_session() as own:
                return await self.entity_merge(entity_id, tenant_id, attributes, name_embedding, session=own)
        entity = await session.scalar(
            select(Entity).where(Entity.id == entity_id, Entity.tenant_id == tenant_id).with_for_update()
        )
        if entity is None:
            return None
        entity.attributes = _merge_entity_attributes(entity.attributes, attributes)
        if entity.name_embedding is None and name_embedding is not None:
            entity.name_embedding = name_embedding
        await session.flush()
        return entity

    async def entity_update(self, entity_id: UUID, tenant_id: str, data: dict) -> Entity | None:
        """Update an existing entity by ID, scoped to its home tenant.

        ``tenant_id`` is in the WHERE for the reason given on
        ``entity_bulk_upsert``'s update branch. Returning ``None`` for both
        "no such entity" and "not yours" is what keeps the route from
        answering as an existence oracle for entity UUIDs.

        Only ``_ENTITY_UPDATABLE_FIELDS`` are applied — see that constant for
        why the writable set is narrower than "every mapped column".
        """
        async with get_session() as session:
            entity = await session.scalar(
                select(Entity).where(Entity.id == entity_id, Entity.tenant_id == tenant_id)
            )
            if entity is None:
                return None
            for key, value in data.items():
                if key in _ENTITY_UPDATABLE_FIELDS:
                    setattr(entity, key, value)
            # A new name, type or name embedding can make a duplicate of an
            # entity the nightly merge has checked, so it checks it again.
            if data.keys() & {"canonical_name", "entity_type", "name_embedding"}:
                entity.dedup_checked_at = None
            await session.flush()
            return entity

    # ------------------------------------------------------------------
    # Entity FTS
    # ------------------------------------------------------------------

    async def entity_fts_search(
        self,
        tokens: list[str],
        tenant_id: str,
        fleet_ids: list[str] | None = None,
        strict_fleet_scoping: bool = False,
    ) -> list[UUID]:
        """Full-text search against the entity tsvector index.

        A7: ORs tokens (any-match) instead of ANDing (all-match). The
        AND default (``plainto_tsquery('english', " ".join(tokens))``)
        meant a query like ``Helios telescope`` AND'd → matched only
        entities containing BOTH terms, hiding ``Helios Robotics``
        from the entity-lookup short-circuit. Switching to OR matches
        any token; downstream graph expansion + memory linking +
        ``GRAPH_MAX_EXPANDED_ENTITIES`` cap are the precision filter.

        Empty token list → empty result (defensive: prior behaviour
        passed empty string to plainto_tsquery, which returned the
        empty tsquery and matched zero rows; explicit guard is
        clearer).
        """
        if not tokens:
            return []
        # The reader, as the scored search beside it on the search path: it
        # reads entities earlier requests wrote, never its own (L-190).
        async with get_read_session() as session:
            # OR across tokens via one plainto_tsquery per token. Each
            # term passes through PG's ``english`` config (stem +
            # stopword), so we don't have to escape — plainto_tsquery
            # is the safe variant. Empty / all-stopword tokens degrade
            # to ``''::tsquery`` and contribute False to the OR, which
            # is correct.
            per_token = [Entity.search_vector.op("@@")(func.plainto_tsquery("english", t)) for t in tokens]
            stmt = select(Entity.id).where(
                Entity.tenant_id == tenant_id,
                or_(*per_token),
            )
            if fleet_ids:
                stmt = stmt.where(
                    _fleet_scope_clause(
                        Entity, fleet_ids, strict=strict_fleet_scoping, include_org_visibility=False
                    )
                )
            result = await session.execute(stmt)
            return [row[0] for row in result.all()]

    # ------------------------------------------------------------------
    # Relations
    # ------------------------------------------------------------------

    async def _assert_relation_in_fleet(
        self, session: AsyncSession, data: dict, from_id: UUID, to_id: UUID, fleet_id: str | None
    ) -> None:
        """Refuse a relation that reaches outside ``fleet_id`` (M-84).

        The route checks the body's ``fleet_id``, but a relation reaches fleets
        through its ids too. Its endpoints and its evidence memory may be
        ``fleet_id``'s or tenant-wide (no fleet). An existing edge must be
        ``fleet_id``'s own: the natural key leaves fleet out, so the upsert below
        would rewrite that edge's weight and evidence wherever it lives, and a
        tenant-wide edge is read by every fleet's graph expansion.

        Raises ``PermissionError``, which the router maps to 403.
        """
        tenant_id = data["tenant_id"]
        ends = select(Entity.fleet_id).where(Entity.tenant_id == tenant_id, Entity.id.in_({from_id, to_id}))
        reached = set((await session.execute(ends)).scalars())
        if evidence_id := data.get("evidence_memory_id"):
            evidence = select(Memory.fleet_id).where(
                Memory.tenant_id == tenant_id, Memory.id == UUID(str(evidence_id))
            )
            reached.update((await session.execute(evidence)).scalars())
        edge = select(Relation.fleet_id).where(
            Relation.tenant_id == tenant_id,
            Relation.from_entity_id == from_id,
            Relation.relation_type == data["relation_type"],
            Relation.to_entity_id == to_id,
        )
        edge_fleets = (await session.execute(edge)).scalars()
        if reached - {None, fleet_id} or any(existing != fleet_id for existing in edge_fleets):
            logger.info("Relation rejected for %s → %s: outside fleet %s", from_id, to_id, fleet_id)
            raise PermissionError(_RELATION_FLEET_REJECTED)

    async def relation_add(self, data: dict) -> Relation:
        """Idempotent UPSERT keyed on the natural key
        ``(tenant_id, from_entity_id, relation_type, to_entity_id)``.

        Pre-fix this was a plain INSERT and silently drove the
        ``IntegrityError: duplicate key value violates unique constraint
        "uq_relations_natural_key"`` cluster that surfaced in
        ``loadtest-1777212094`` as 5xx storms in the entity-extraction
        path → cascaded into bulk_write 500s → driving the
        ``silent-create-bulk`` HIGH finding (rows committed but caller
        saw an error and retried). The caller in ``entity_service.py``
        already named itself ``upsert_relation`` and commented "Storage
        API handles upsert (create-or-update) internally" — the comment
        was aspirational; this method now actually delivers it.

        On conflict, refresh ``weight`` only when the caller names one
        (latest named write wins) and ``evidence_memory_id`` (latest
        non-NULL write wins; a caller that omits/NULLs the field does NOT
        wipe an existing evidence link). L-49: an omitted weight used to
        arrive as core-api's 1.0 default and overwrite the graded weight
        ``entity_infer_relations`` builds; now a new relation starts at 1.0
        and an existing one keeps its weight. Every non-NULL evidence memory is also recorded in
        ``relation_evidence`` so removal can retain an independently
        asserted edge. ``fleet_id`` is **first-writer-wins**: it is not part of
        the unique constraint and is intentionally NOT touched by the
        UPDATE clause. The returned ``Relation``'s ``fleet_id`` may
        therefore differ from ``data["fleet_id"]`` if the row was
        originally created by a different fleet — callers that surface
        the response to clients should treat the returned fleet_id as
        authoritative. The row id is preserved across upserts so
        callers reading by id still find the relation.

        M-64. Both entity ends must belong to ``data["tenant_id"]``, and this is
        the only place that can enforce it. The FKs require the rows to exist in
        SOME tenant, not this one; ``Relation.tenant_id`` describes the edge, not
        its endpoints; and upstream ``core-api`` (``entity_service.upsert_relation``)
        only calls ``enforce_tenant`` on the body before forwarding the raw ids.

        Unenforced, a write key for tenant T could point an edge at a victim
        entity UUID in tenant U and then read U's ``canonical_name`` and
        ``attributes`` straight back out of ``relation_get_outgoing``. Refusing
        the write is the half that stops new ones being created; the tenant
        predicate added to that reader is what closes the rows already there.

        Raises ``ValueError`` — which the router maps to 409 — with the same
        message whichever end is at fault, and the same message a nonexistent id
        gets. See ``_RELATION_REJECTED``.
        """
        # M-84: the fleet an agent credential below trust 3 may write, set by
        # core-api's route, absent for every other caller. Popped before the
        # insert, since it is not a column.
        fleet_scope = data.pop("fleet_scope", None)
        async with get_session() as session:
            from_id, to_id = data["from_entity_id"], data["to_entity_id"]
            if not isinstance(from_id, UUID):
                from_id = UUID(str(from_id))
            if not isinstance(to_id, UUID):
                to_id = UUID(str(to_id))
            owned = await self._owned_entities(session, data["tenant_id"], {from_id, to_id})
            if from_id not in owned or to_id not in owned:
                # The distinct log line is what keeps the real cause available to
                # an operator while the wire answer stays uniform.
                logger.info(
                    "Relation rejected for %s → %s: an endpoint is not in tenant %s",
                    from_id,
                    to_id,
                    data["tenant_id"],
                )
                raise ValueError(_RELATION_REJECTED)
            # The evidence memory too: an unknown id is an FK violation (500)
            # and another tenant's id an edge whose evidence lives across the
            # boundary. Checked after the endpoints so a bad endpoint keeps its
            # established 409 answer.
            await self._assert_pointers_in_tenant(session, data["tenant_id"], [data])
            if fleet_scope is not None:
                fleet_id = fleet_scope.get("fleet_id")
                await self._assert_relation_in_fleet(session, data, from_id, to_id, fleet_id)
            weight = data.get("weight")
            insert_stmt = pg_insert(Relation).values(**{**data, "weight": 1.0 if weight is None else weight})
            set_: dict[str, Any] = {
                # COALESCE so a caller that omits ``evidence_memory_id``
                # (or passes ``None``) does NOT wipe an existing evidence
                # link — common in the entity-extraction path where a
                # follow-up memory mentioning the same entities arrives
                # without a fresh evidence pointer. Latest non-NULL wins.
                "evidence_memory_id": func.coalesce(
                    insert_stmt.excluded.evidence_memory_id,
                    Relation.evidence_memory_id,
                ),
            }
            if weight is not None:
                set_["weight"] = insert_stmt.excluded.weight
            upsert_stmt = insert_stmt.on_conflict_do_update(constraint="uq_relations_natural_key", set_=set_)
            await session.execute(upsert_stmt)

            # Re-fetch through the session so the caller gets a fully
            # ORM-tracked ``Relation`` (matching the legacy ``session.add``
            # path's contract). ``RETURNING`` on a ``pg_insert + on_conflict``
            # statement yields a ``Row`` rather than a tracked instance,
            # which downstream serialisers (``orm_to_dict``) expect to be
            # an ORM object — re-querying keeps the contract.
            #
            # The four-column unique constraint guarantees at most one row per
            # natural key regardless of ``fleet_id``, so filtering on fleet_id
            # would crash with ``NoResultFound`` whenever the stored row's
            # fleet_id differs from the incoming call's (the upsert SET clause
            # intentionally does not touch fleet_id — first-writer wins on it).
            select_stmt = select(Relation).where(
                Relation.tenant_id == data["tenant_id"],
                Relation.from_entity_id == data["from_entity_id"],
                Relation.relation_type == data["relation_type"],
                Relation.to_entity_id == data["to_entity_id"],
            )
            result = await session.execute(select_stmt)
            relation = result.scalar_one()
            if evidence_id := data.get("evidence_memory_id"):
                # The row's single pointer remains the current visibility
                # marker, while this table remembers every actual assertion.
                await session.execute(
                    pg_insert(RelationEvidence)
                    .values(relation_id=relation.id, memory_id=UUID(str(evidence_id)))
                    .on_conflict_do_nothing(index_elements=["relation_id", "memory_id"])
                )
            return relation

    async def relation_get_outgoing(
        self,
        entity_id: UUID,
        tenant_id: str,
    ) -> list[tuple[Relation, Entity]]:
        """Return outgoing relations with their target entities.

        M-64. The join carries ``Entity.tenant_id`` as well, not just
        ``Relation.tenant_id``. The edge belonging to this tenant says nothing
        about where its TARGET lives: an edge written before the write-side
        guard (or by any caller reaching storage directly) can name an entity in
        another tenant, and this method hands the row's ``canonical_name`` and
        ``attributes`` back to whoever asked.

        An INNER join, so such an edge disappears from this endpoint entirely
        rather than returning with a hollow target. That is a visible change for
        any tenant holding one — but every row it hides is an edge into somebody
        else's data, and there is no version of showing it that is safe.
        """
        async with get_session() as session:
            stmt = (
                select(Relation, Entity)
                .join(
                    Entity,
                    and_(Entity.id == Relation.to_entity_id, Entity.tenant_id == tenant_id),
                )
                .where(
                    Relation.from_entity_id == entity_id,
                    Relation.tenant_id == tenant_id,
                    # M-92 — not an edge mined only from soft-deleted memories.
                    _relation_has_live_evidence(),
                )
            )
            result = await session.execute(stmt)
            return list(result.all())  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # Graph expansion
    # ------------------------------------------------------------------

    async def entity_expand_graph(
        self,
        seed_entity_ids: list[UUID],
        tenant_id: str,
        fleet_id: str | None,
        max_hops: int = GRAPH_MAX_HOPS,
        use_union: bool = False,
    ) -> dict[UUID, tuple[int, float]]:
        """Traverse relations from seed entities up to max_hops.

        Returns {entity_id: (min_hop_distance, relation_weight)} for all
        reachable entities (including seeds at hop 0, weight 1.0).

        Frontier-size cap (CAURA-000): on a dense relation graph (e.g. an
        enterprise tenant with tens of thousands of cross-linked entities)
        the BFS frontier grows multiplicatively each hop. The
        ``Relation.from/to_entity_id.in_(frontier)`` clause then becomes a
        SQL statement with a bind parameter per frontier entry. Customer
        log capture showed a single relations query reach **42,146 bind
        parameters** before failing — that exceeds asyncpg's safe window
        and crashed the request (the F4 500s observed on goodclaw / etoro
        06-07). We cap each hop's frontier at ``GRAPH_MAX_EXPANDED_ENTITIES``
        (200), keeping the **highest-weighted** edges so the most-relevant
        branches are preserved. Trade-off: low-weight branches past the
        cap are dropped from this hop's expansion (they may still appear
        via other paths). The ID tiebreak makes the selection deterministic
        across calls — the same query returns the same result twice.

        The downstream ``parallel_embed_entity_boost`` step applies the
        same cap defensively at the call boundary so a future regression
        here can't blow up ``get_memory_ids_by_entity_ids`` either.

        Reads on the replica, as the search path's other reads do (L-190).
        """
        async with get_read_session() as session:
            entity_hops: dict[UUID, tuple[int, float]] = dict.fromkeys(seed_entity_ids, (0, 1.0))
            frontier: set[UUID] | list[UUID] = set(seed_entity_ids)

            for hop in range(1, max_hops + 1):
                if not frontier:
                    break

                # Bound the IN-clause size BEFORE building the query. The
                # seed-set is small by construction (entity-FTS hits) but
                # subsequent hops can explode.
                if len(frontier) > GRAPH_MAX_EXPANDED_ENTITIES:
                    # Order by (weight desc, id asc) so the cap keeps the
                    # most-relevant edges deterministically. ``entity_hops``
                    # carries the weight assigned when this entity was
                    # first discovered (see end of loop) — seeds default to
                    # 1.0 so they're never dropped by the cap.
                    capped = sorted(
                        frontier,
                        key=lambda eid: (
                            -entity_hops.get(eid, (hop, 0.0))[1],
                            eid,
                        ),
                    )[:GRAPH_MAX_EXPANDED_ENTITIES]
                    logger.info(
                        "entity_expand_graph: frontier capped at %d (tenant=%s fleet=%s hop=%d dropped=%d)",
                        GRAPH_MAX_EXPANDED_ENTITIES,
                        tenant_id,
                        fleet_id,
                        hop,
                        len(frontier) - GRAPH_MAX_EXPANDED_ENTITIES,
                    )
                    frontier = capped

                # M-92: skip an edge mined only from soft-deleted memories, as
                # every other relation reader does, so it neither steers
                # boosting nor adds its far end to the next hop.
                fwd = select(
                    Relation.to_entity_id,
                    Relation.relation_type,
                    Relation.weight,
                ).where(
                    Relation.tenant_id == tenant_id,
                    Relation.from_entity_id.in_(frontier),
                    _relation_has_live_evidence(),
                )
                rev = select(
                    Relation.from_entity_id,
                    Relation.relation_type,
                    Relation.weight,
                ).where(
                    Relation.tenant_id == tenant_id,
                    Relation.to_entity_id.in_(frontier),
                    _relation_has_live_evidence(),
                )
                if fleet_id:
                    fwd = fwd.where(or_(Relation.fleet_id == fleet_id, Relation.fleet_id.is_(None)))
                    rev = rev.where(or_(Relation.fleet_id == fleet_id, Relation.fleet_id.is_(None)))

                if use_union:
                    combined = fwd.union_all(rev)
                    result = await session.execute(combined)
                    all_rows = result.all()
                else:
                    fwd_result = await session.execute(fwd)
                    rev_result = await session.execute(rev)
                    all_rows = (*fwd_result.all(), *rev_result.all())

                neighbor_weights: dict[UUID, float] = {}
                for eid, rel_type, row_w in all_rows:
                    w = _relation_weight(rel_type, row_w)
                    if eid not in neighbor_weights or w > neighbor_weights[eid]:
                        neighbor_weights[eid] = w

                for eid, w in neighbor_weights.items():
                    if eid not in entity_hops:
                        entity_hops[eid] = (hop, w)
                frontier = neighbor_weights.keys() - {eid for eid in entity_hops if entity_hops[eid][0] < hop}

            return entity_hops

    async def entity_get_full_graph(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        *,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        caller_fleet_ids: Sequence[str] | None = None,
        limit: int | None = None,
    ) -> tuple[list[Entity], list[Relation], bool]:
        """Return a tenant's entities and relations (optionally by fleet), and whether
        either was cut short.

        The nodes are narrowed exactly as ``entity_list`` narrows them for the
        same reader, and an edge is kept only when both of its endpoints
        survived (an edge to a hidden node would name it by id) and it is not
        derived only from soft-deleted memories (``_relation_has_live_evidence``,
        M-92). core-api separately drops edges whose evidence an agent cannot read.

        Skips the heavy ``name_embedding`` (pgvector) and ``search_vector`` (TSVECTOR)
        columns — the graph view doesn't need them, and loading + serialising them
        dominates the response time for tenants with many entities.

        L-176: both reads are capped, at ``GRAPH_MAX_ENTITIES`` and
        ``GRAPH_MAX_RELATIONS``. Past a cap the newest entities, and the heaviest
        relations among them, come back and the third value is ``True``. The edge
        filter runs in SQL, so the relation cap counts only edges between kept
        nodes; the node ids travel as one array parameter, however many there are.

        ``limit`` lowers the entity cap for one read and never raises it, so a
        caller drawing fifty nodes does not load ten thousand. Past it the newest
        come back and the third value is ``True``, as past the cap.
        """
        entity_cap = GRAPH_MAX_ENTITIES if limit is None else min(limit, GRAPH_MAX_ENTITIES)
        async with get_session() as session:
            entity_stmt = (
                select(Entity)
                .options(
                    load_only(
                        Entity.id,
                        Entity.tenant_id,
                        Entity.fleet_id,
                        Entity.entity_type,
                        Entity.canonical_name,
                        Entity.attributes,
                    )
                )
                .where(Entity.tenant_id == tenant_id)
            )
            if fleet_id:
                entity_stmt = entity_stmt.where(or_(Entity.fleet_id == fleet_id, Entity.fleet_id.is_(None)))
            if caller_agent_id:
                entity_stmt = entity_stmt.where(
                    _entity_visible_to_agent(tenant_id, caller_agent_id, caller_tenant_id, caller_fleet_ids)
                )
            else:
                entity_stmt = entity_stmt.where(_entity_visible_to_tenant(tenant_id))
            entity_stmt = entity_stmt.order_by(Entity.created_at.desc(), Entity.id)
            entity_stmt = entity_stmt.limit(entity_cap + 1)
            entities = list((await session.execute(entity_stmt)).scalars().all())
            truncated = len(entities) > entity_cap
            entities = entities[:entity_cap]

            node_ids = bindparam(
                "node_ids", [e.id for e in entities], type_=postgresql.ARRAY(postgresql.UUID(as_uuid=True))
            )
            relation_stmt = select(Relation).where(
                Relation.tenant_id == tenant_id,
                _relation_has_live_evidence(),
                # An edge to a node not returned would name it by id.
                Relation.from_entity_id == any_(node_ids),
                Relation.to_entity_id == any_(node_ids),
            )
            if fleet_id:
                relation_stmt = relation_stmt.where(
                    or_(Relation.fleet_id == fleet_id, Relation.fleet_id.is_(None))
                )
            # ``weight`` is nullable, and a NULL sorts first in a descending order.
            relation_stmt = relation_stmt.order_by(Relation.weight.desc().nulls_last(), Relation.id)
            relation_stmt = relation_stmt.limit(GRAPH_MAX_RELATIONS + 1)
            relations = list((await session.execute(relation_stmt)).scalars().all())
            truncated = truncated or len(relations) > GRAPH_MAX_RELATIONS

            return entities, relations[:GRAPH_MAX_RELATIONS], truncated

    # ------------------------------------------------------------------
    # Memory-entity links (entity side)
    # ------------------------------------------------------------------

    async def entity_count_memories_per_entity(
        self,
        entity_ids: list[UUID],
        tenant_id: str,
        *,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
        caller_fleet_ids: Sequence[str] | None = None,
    ) -> dict[UUID, int]:
        """Return {entity_id: count} for the given entity IDs, within ``tenant_id``.

        The count is over links whose memory AND entity are both in the tenant,
        so it is the number of the caller's own memories referencing the entity
        — not a tenant-wide popularity figure. Without the memory side, an
        entity shared by two tenants reported the other tenant's link count,
        which is a row count for data the caller cannot read.

        ``core-api``'s client has always sent ``tenant_id`` in the body for this
        endpoint; the route read only ``entity_ids`` and dropped it. This is the
        parameter it was already being handed.

        With ``caller_agent_id`` only memories that agent may read are counted
        (``_entity_reader_memory_clause``), so the figure matches what
        ``GET /entities/{id}`` would show it.
        """
        if not entity_ids:
            return {}
        memory_conds: list[ColumnElement[bool]] = [
            Memory.id == MemoryEntityLink.memory_id,
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
        ]
        if caller_agent_id:
            memory_conds.append(
                _entity_reader_memory_clause(tenant_id, caller_agent_id, caller_tenant_id, caller_fleet_ids)
            )
        async with get_session() as session:
            result = await session.execute(
                select(MemoryEntityLink.entity_id, func.count())
                .where(
                    MemoryEntityLink.entity_id.in_(entity_ids),
                    _link_within_tenant(tenant_id),
                    # Soft-deleted memories are excluded HERE rather than in
                    # ``_link_within_tenant``, which answers a different
                    # question: that predicate is about TENANCY (may this
                    # caller see this link at all), and liveness is a separate
                    # axis — folding one into the other would silently change
                    # its two other callers.
                    #
                    # The count is rendered beside ``entity_get_linked_memories``,
                    # which filters ``Memory.deleted_at IS NULL`` and says so in
                    # its own docstring. Without this the two endpoints disagree
                    # about the same entity: the list reports a memory_count of
                    # 5 while /with-memories returns 3, and the gap is exactly
                    # the memories the caller deleted.
                    select(Memory.id).where(*memory_conds).exists(),
                )
                .group_by(MemoryEntityLink.entity_id)
            )
            return dict(result.all())  # type: ignore[arg-type]

    async def _delete_entity_artifacts(
        self,
        tenant_id: str,
        memory_ids: Sequence[UUID],
        *,
        eligibility: ColumnElement[bool],
        link_scope: ColumnElement[bool] | None = None,
        session: AsyncSession | None = None,
        memories_going: bool = False,
    ) -> dict:
        """The delete sequence itself. Two predicates decide what it reaches.

        ``eligibility`` says WHICH MEMORIES qualify; ``link_scope`` narrows
        WHICH OF THAT MEMORY'S LINKS go. They are separate because the two
        public callers differ on both axes and not in the same way: the purge
        takes every link (the memory is dropped, so nothing mined from it has
        any justification left), while the reset takes only extraction's (a
        caller-curated link is an assertion about the memory, not about the text
        that changed). Everything else below is identical for both, and sharing
        it is what stops a fix to the orphan-entity anti-joins landing in one and
        not the other — the argument ``_fleet_scope_clause`` makes for the fleet
        predicate, on a path where the cost of drift is deleted rows.

        Predicates, not booleans: a flag would read as an option, and each public
        name exists precisely to fix its own answer to "which rows may I
        destroy". The caller passes clauses and cannot pass ``True``.

        Narrowing the links narrows the ORPHAN CANDIDATES with them, which is
        the behaviour you want and worth saying out loud: an entity whose only
        remaining link is a caller's is never a candidate, so it cannot be
        swept. That falls out of taking candidates from the rows actually
        deleted rather than from the memory's links as a whole.

        Ordering and scoping are documented on ``memory_purge_entity_artifacts``.

        ``session``: run inside the caller's transaction instead of opening one
        (``memory_purge_soft_deleted``, which deletes the memories themselves in
        the same transaction). ``memories_going``: those memories are about to
        be hard-deleted, so their own ``subject_entity_id`` is not a reason to
        keep an entity — the FK would only SET NULL it a moment later and leave
        the entity orphaned — and their subjects join the orphan candidates, a
        subject pointer being a reference to the entity just as a link is.
        """
        if session is None:
            async with get_session() as own:
                return await self._delete_entity_artifacts(
                    tenant_id,
                    memory_ids,
                    eligibility=eligibility,
                    link_scope=link_scope,
                    session=own,
                    memories_going=memories_going,
                )
        # One guard, checked before anything is deleted, rather than a
        # predicate threaded through each statement. It answers the only
        # question that authorises this call at all: is there a row with
        # this id, in this tenant, in the state the caller's name promises?
        #
        # An early return rather than narrowing each delete, because the
        # relation delete never took the ownership subquery: it keys on
        # ``evidence_memory_id`` and the tenant alone, so guarding only the
        # link path would leave a memory losing its RELATIONS while its
        # links and entities survived — partial destruction, which is worse
        # to diagnose than either outcome.
        eligible = set(
            (
                await session.execute(
                    select(Memory.id).where(
                        Memory.id.in_(memory_ids),
                        Memory.tenant_id == tenant_id,
                        eligibility,
                    )
                )
            ).scalars()
        )
        memory_ids = [mid for mid in memory_ids if mid in eligible]
        if not memory_ids:
            return {"links": 0, "relations": 0, "entities": 0}

        subject_candidates: list[UUID] = []
        if memories_going:
            subject_candidates = [
                sid
                for sid in (
                    await session.execute(
                        select(Memory.subject_entity_id).where(
                            Memory.tenant_id == tenant_id,
                            Memory.id.in_(memory_ids),
                            Memory.subject_entity_id.is_not(None),
                        )
                    )
                ).scalars()
                if sid is not None
            ]
        # ``RETURNING`` rather than a SELECT before the DELETE: the rows
        # this removes ARE the candidate set, so asking for them twice was
        # a round trip that could only ever agree with itself.
        link_where: list[ColumnElement[bool]] = [MemoryEntityLink.memory_id.in_(memory_ids)]
        if link_scope is not None:
            link_where.append(link_scope)
        candidates = list(
            (
                await session.execute(
                    delete(MemoryEntityLink).where(*link_where).returning(MemoryEntityLink.entity_id)
                )
            )
            .scalars()
            .all()
        )
        # Endpoint links do not prove that a memory asserted this particular
        # typed edge. Remove only the affected memory's recorded assertions;
        # then repoint a surviving relation to an actual live co-asserter.
        # A relation without one must be deleted, never left evidence-less.
        await session.execute(delete(RelationEvidence).where(RelationEvidence.memory_id.in_(memory_ids)))
        other_memory = aliased(Memory)
        replacement = (
            select(other_memory.id)
            .join(RelationEvidence, RelationEvidence.memory_id == other_memory.id)
            .where(
                RelationEvidence.relation_id == Relation.id,
                other_memory.tenant_id == tenant_id,
                other_memory.deleted_at.is_(None),
                other_memory.status.in_(LIVE_MEMORY_STATUSES),
            )
            .order_by(other_memory.created_at.desc(), other_memory.id)
            .limit(1)
            .correlate(Relation)
            .scalar_subquery()
        )
        affected_relations = (
            await session.execute(
                select(Relation.id, replacement)
                .where(Relation.tenant_id == tenant_id, Relation.evidence_memory_id.in_(memory_ids))
                .with_for_update(of=Relation)
            )
        ).all()
        relation_ids_to_delete: list[UUID] = []
        for relation_id, replacement_id in affected_relations:
            if replacement_id is None:
                relation_ids_to_delete.append(relation_id)
            else:
                await session.execute(
                    sql_update(Relation)
                    .where(Relation.id == relation_id)
                    .values(evidence_memory_id=replacement_id)
                )
        if relation_ids_to_delete:
            await session.execute(delete(Relation).where(Relation.id.in_(relation_ids_to_delete)))

        entity_count = 0
        orphan_candidates = [*candidates, *subject_candidates]
        if orphan_candidates:
            # "Is this entity still referenced by anything?" — asked only
            # about the candidates, which is what keeps these cheap. Left
            # unbounded, each anti-join selects every referencing id in the
            # tenant and PostgreSQL materialises it as a hashed SubPlan, so
            # a four-link memory scanned the tenant's whole link and
            # relation tables three times. Bounding them changes no row —
            # the outer DELETE is already restricted to ``candidates`` — and
            # turns each into an index lookup on a handful of ids. That
            # matters more since the reset path put this on every
            # content-changing PATCH rather than only on governance drops.
            #
            # Narrowed by the ENTITY's tenant, never by the referencing
            # row's own tenant_id — and the difference is not stylistic.
            # Scoping relations on ``Relation.tenant_id`` would drop a
            # historical straddling row (a relation in another tenant
            # pointing at an entity here) out of the anti-join, and this
            # entity would then be deleted while something still referenced
            # it. Keying on the entity's tenant narrows the scan just as
            # much and cannot lose a reference: every row that could name a
            # candidate names an entity in THIS tenant, because that is
            # what a candidate is.
            #
            # Erring wide here is free — an extra reference only keeps an
            # entity alive, and under-deleting is recoverable where
            # over-deleting is not.
            still_linked = (
                select(MemoryEntityLink.entity_id)
                .join(Entity, Entity.id == MemoryEntityLink.entity_id)
                .where(
                    Entity.tenant_id == tenant_id,
                    MemoryEntityLink.entity_id.in_(orphan_candidates),
                )
            )
            rel_from = (
                select(Relation.from_entity_id)
                .join(Entity, Entity.id == Relation.from_entity_id)
                .where(
                    Entity.tenant_id == tenant_id,
                    Relation.from_entity_id.in_(orphan_candidates),
                )
            )
            rel_to = (
                select(Relation.to_entity_id)
                .join(Entity, Entity.id == Relation.to_entity_id)
                .where(
                    Entity.tenant_id == tenant_id,
                    Relation.to_entity_id.in_(orphan_candidates),
                )
            )
            # The fourth reference, and the one a link-and-relation-only
            # sweep misses: ``memories.subject_entity_id`` is the RDF
            # subject pointer, and it is a FK with ``ON DELETE SET NULL``.
            # An entity that is some other live memory's subject but holds
            # no links and no relations satisfied the three anti-joins
            # above, so it was deleted and that memory's subject silently
            # became NULL — a row losing a field nobody asked to change,
            # recorded nowhere. Rare while this only ran on governance
            # drops; routine once the reset path runs it on ordinary edits.
            #
            # Bounding this one is load-bearing rather than merely cheap:
            # ``subject_entity_id`` is nullable and almost always NULL, and
            # a bare ``NOT IN`` over a set containing NULL matches nothing
            # at all — which would have turned entity deletion off entirely.
            subject_of = select(Memory.subject_entity_id).where(
                Memory.tenant_id == tenant_id,
                Memory.subject_entity_id.in_(orphan_candidates),
            )
            if memories_going:
                subject_of = subject_of.where(Memory.id.not_in(memory_ids))
            entity_rows = await session.execute(
                delete(Entity).where(
                    # Tenant-scoped like everything else here. Not about id
                    # collisions — about never letting one tenant's
                    # remediation reach another tenant's rows.
                    Entity.tenant_id == tenant_id,
                    Entity.id.in_(orphan_candidates),
                    Entity.id.not_in(still_linked),
                    Entity.id.not_in(rel_from),
                    Entity.id.not_in(rel_to),
                    Entity.id.not_in(subject_of),
                )
            )
            entity_count = entity_rows.rowcount or 0  # type: ignore[attr-defined]

        # ``rowcount`` is untyped on ``Result`` — same ignore as
        # ``memory_soft_delete_by_ids`` above, for the same reason.
        return {
            "links": len(candidates),
            "relations": len(relation_ids_to_delete),
            "entities": entity_count,
        }

    async def memory_reset_entity_artifacts(self, tenant_id: str, memory_id: UUID) -> dict:
        """Clear the graph rows mined out of a LIVE memory whose content changed.

        The twin of ``memory_purge_entity_artifacts`` below, and deliberately a
        separate method rather than a flag on it. That one refuses anything not
        soft-deleted, and its docstring gives the reason: the guard should not
        be an invariant living in the callers' heads. A boolean parameter would
        put it straight back there — the call site would decide which rows it
        may destroy, which is precisely what the name of the method should
        decide. So there are two names, each carrying its own guard, over one
        shared implementation.

        WHY A LIVE ROW NEEDS THIS AT ALL. Editing a memory's content re-runs
        entity extraction, and extraction only ever ADDS: ``memory_add_entity_links``
        upserts with ``ON CONFLICT DO NOTHING`` and nothing removes. So a row
        edited from "Alice joined Acme" to "Bob joined Globex" kept Alice and
        Acme — linked, related, and still ranking the row in recall for names
        its content no longer contains. The links are not merely stale; they are
        assertions about text that is gone.

        REFUSES TO RUN unless the memory is present, in this tenant, and LIVE —
        the exact complement of the purge's guard. A soft-deleted row belongs to
        the purge path, which additionally has governance's audit trail behind
        it; reaching it through here would clear the graph of a dropped memory
        under a name that says nothing about drops.

        EXTRACTION'S LINKS ONLY. ``entity_links`` on ``PATCH /memories/{id}`` is
        a caller-owned additive API — a way to tag a memory with a project or a
        person its text never literally names — and extraction, which mines
        text, will never recreate such a link. Clearing those too would destroy
        them permanently on the next content edit, with no signal to the caller,
        who need not have mentioned ``entity_links`` at all.
        ``tests/test_entity_links_are_additive.py`` already ruled on this shape:
        a shipped endpoint must not silently DELETE links a caller did not name,
        and reaching that outcome through a different code path is the same
        change. The purge below has no such carve-out, correctly — a dropped
        memory leaves nothing behind, curated or mined.

        Relations are NOT narrowed the same way, because they have no caller
        path. Each assertion by this memory is removed; an edge another live
        memory also asserted keeps that other memory as its evidence.

        Returns the same per-table counts, and the caller is expected to
        re-extract: this leaves the memory with no extraction-derived graph
        rows, which is correct only because the ones it removes describe content
        the row no longer holds. Absent beats wrong here — a missing link makes
        the row under-recalled until extraction lands, where a stale one makes
        it recalled for the wrong thing, and no later pass ever revisits it.

        One cost this shares with the purge and does not avoid: an entity left
        fully orphaned is deleted, so a re-extraction that mines the same name
        again mints a NEW id and starts its ``attributes`` and embeddings over.
        That is bounded to entities nothing else references — invisible to every
        graph query by definition — but a caller holding such an id sees it
        stop resolving.
        """
        return await self._delete_entity_artifacts(
            tenant_id,
            [memory_id],
            eligibility=Memory.deleted_at.is_(None),
            link_scope=MemoryEntityLink.source == LINK_SOURCE_EXTRACTION,
        )

    async def memory_purge_entity_artifacts(self, tenant_id: str, memory_id: UUID) -> dict:
        """Remove the graph rows mined out of one DROPPED memory. Per-table counts.

        H-02. The schema already says these rows must not outlive the memory:
        ``memory_entity_links.memory_id`` is ``ON DELETE CASCADE`` and
        ``relations.evidence_memory_id`` is ``ON DELETE SET NULL``. Both fire on
        a HARD delete. Governance does a SOFT delete — it sets ``deleted_at`` —
        so neither ever fires, and the entity names mined from dropped content
        (person names, under a PII policy) stay listable tenant-wide through
        ``/entities`` and ``/graph``.

        The entity row itself has no FK to the memory at all, so nothing would
        remove it even on a hard delete. That is why this is three statements
        and not one.

        Every statement is confined to ``tenant_id``. The link rows need that
        said out loud because ``memory_entity_links`` carries no ``tenant_id``
        column, so ``memory_id`` alone is an identifier and not an
        authorisation — see the comment on the guard in
        ``_delete_entity_artifacts``.

        REFUSES TO RUN unless the memory is present, in this tenant, and already
        soft-deleted; otherwise it is a no-op returning zero counts. Both callers
        check that themselves, so this changes nothing today — it is here because
        the method deletes across three tables and cannot be undone, and "only
        purge what governance actually dropped" should not be an invariant that
        lives only in the callers' heads.

        That guard is about PROVENANCE, not safety: clearing a live row's graph
        is a supported operation and has its own name, ``memory_reset_entity_artifacts``
        above. What this one refuses is doing it under a name that reads as
        governance — which would put a content edit and a policy drop in the
        same audit line. (Before the reset path existed this paragraph read as a
        safety property, warning that a caller reaching this method by mistake
        "would wipe the entity graph of a live, fully visible memory". That is
        no longer a mistake, only the wrong door.)

        Order matters and is not arbitrary:

        0. note which entities THIS memory linked to, before the links go,
        1. delete those links,
        2. remove this memory's relation assertions; repoint a shared edge to
           another live asserter, or delete it when none remains,
        3. delete, FROM THE NOTED SET ONLY, entities now left with no links, no
           relations, and no memory naming them as its subject.

        Step 0 is what keeps step 3 honest. Deleting every entity in the tenant
        that happens to have no links would be a far larger blast radius than
        this function's job: it would sweep entities orphaned for unrelated
        reasons, and race an entity that a concurrent write has created but not
        yet linked. The candidate set is bounded to what this memory touched,
        so an unrelated orphan is left alone. Under-deleting is recoverable;
        over-deleting another caller's rows is not.

        An entity still referenced by another live memory is likewise kept — the
        name is not this memory's to remove once something else asserts it.

        One transaction: a partial purge would leave the graph half-cleaned with
        nothing recording which half.

        The tenant half of the guard is deliberately the memory end only, NOT
        ``_link_within_tenant`` (which the readers above use). That helper
        requires BOTH ends in the tenant because a read returning a straddling
        row hands back the other tenant's UUID. The question here is different
        and is purely about authority to delete: this row references a memory we
        own and are dropping, so a foreign entity on the far end is a reason to
        keep the ENTITY (the tenant-scoped delete already does) — never a reason
        to keep a link pointing at dropped content. Requiring both ends would
        leave exactly those historical straddling links behind, which is the
        leak this function exists to close.
        """
        return await self._delete_entity_artifacts(
            tenant_id, [memory_id], eligibility=Memory.deleted_at.isnot(None)
        )

    async def entity_get_linked_memories(
        self,
        entity_id: UUID,
        tenant_id: str,
    ) -> list[tuple]:
        """Return (MemoryEntityLink, Memory) rows for an entity, excluding deleted memories."""
        async with get_session() as session:
            stmt = (
                select(MemoryEntityLink, Memory)
                .join(Memory, Memory.id == MemoryEntityLink.memory_id)
                .where(
                    MemoryEntityLink.entity_id == entity_id,
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                    Memory.tenant_id == tenant_id,
                )
            )
            result = await session.execute(stmt)
            return list(result.all())  # type: ignore[arg-type]

    async def entity_get_memory_ids_by_entity_ids(
        self,
        entity_ids: list[UUID],
        tenant_id: str,
    ) -> list[tuple[UUID, UUID, str]]:
        """Return (memory_id, entity_id, role) tuples within ``tenant_id``.

        This one returns memory ids, so the memory end is not incidental: it is
        the payload. It feeds the search graph-boost path, which then fetches
        those memories — unscoped, it handed the caller ids of memories in other
        tenants to look up. Both ends are checked; see ``_link_within_tenant``.

        Live memories only, newest first, at most ``MEMORY_LINKS_PER_ENTITY``
        per entity (L-13, L-195). Both callers keep 50 memories after a stable
        sort, so this order is what picks among a hub entity's tied links: it
        was whatever the planner returned, and could change between runs. The
        cap bounds what a hub sends; it is four times the 50 kept so a memory
        linked to several matched entities keeps every match it counts. A
        deleted memory took a slot and was then dropped by the load.

        On the replica, as the rest of the search path (L-190).
        """
        if not entity_ids:
            return []
        # Joined under an alias: ``_link_within_tenant`` correlates on
        # ``Memory`` itself, which a plain join would correlate away.
        linked = aliased(Memory)
        async with get_read_session() as session:
            rank = (
                func.row_number()
                .over(
                    partition_by=MemoryEntityLink.entity_id,
                    order_by=(linked.created_at.desc(), linked.id.desc()),
                )
                .label("link_rank")
            )
            ranked = (
                select(
                    MemoryEntityLink.memory_id,
                    MemoryEntityLink.entity_id,
                    MemoryEntityLink.role,
                    linked.created_at,
                    rank,
                )
                .join(linked, linked.id == MemoryEntityLink.memory_id)
                .where(
                    MemoryEntityLink.entity_id.in_(entity_ids),
                    linked.deleted_at.is_(None),
                    _link_within_tenant(tenant_id),
                )
                .subquery()
            )
            stmt = (
                select(ranked.c.memory_id, ranked.c.entity_id, ranked.c.role)
                .where(ranked.c.link_rank <= MEMORY_LINKS_PER_ENTITY)
                .order_by(ranked.c.created_at.desc(), ranked.c.memory_id.desc(), ranked.c.entity_id)
            )
            result = await session.execute(stmt)
            return list(result.all())  # type: ignore[arg-type]

    async def _owned_link_endpoints(
        self,
        session: AsyncSession,
        tenant_id: str,
        memory_ids: set[UUID],
        entity_ids: set[UUID],
    ) -> tuple[set[UUID], set[UUID]]:
        """Which of these memory / entity ids actually belong to ``tenant_id``.

        ``memory_entity_links`` has no ``tenant_id`` of its own, so a link row
        cannot carry a predicate — but both parents do (``Memory.tenant_id``,
        ``Entity.tenant_id``), which is what lets an existence check stand in
        for one and keeps this a data change rather than a schema change.

        Returns the owned subset of each side rather than a bool, so a caller
        holding many pairs can test membership per pair without a query each.
        Callers must treat "not in the returned set" as refusal for **both**
        ends: the two failures are independent, and checking one leaves the
        other half of the hole open.
        """
        owned_memories = set(
            (
                await session.scalars(
                    select(Memory.id).where(Memory.id.in_(memory_ids), Memory.tenant_id == tenant_id)
                )
            ).all()
        )
        return owned_memories, await self._owned_entities(session, tenant_id, entity_ids)

    async def _owned_entities(
        self,
        session: AsyncSession,
        tenant_id: str,
        entity_ids: set[UUID],
    ) -> set[UUID]:
        """Which of these entity ids belong to ``tenant_id``.

        Split out of :meth:`_owned_link_endpoints` so "an entity this tenant
        owns" has ONE definition. M-64 needed the same test for relation
        endpoints, where there is no memory side to check, and a second inline
        copy is how the two drift apart.
        """
        return set(
            (
                await session.scalars(
                    select(Entity.id).where(Entity.id.in_(entity_ids), Entity.tenant_id == tenant_id)
                )
            ).all()
        )

    async def entity_bulk_upsert_links(self, tenant_id: str, items: list[dict]) -> list[dict]:
        """Idempotently create many memory→entity links in one statement.

        Each input item: ``{"input_idx", "memory_id", "entity_id", "role"}``.
        Returns aligned list with ``{"input_idx", "memory_id", "entity_id",
        "role", "created": bool}``. ``created=False`` means a row with the
        same composite PK ``(memory_id, entity_id)`` already existed;
        its ``role`` is preserved.

        Every item is scoped to ``tenant_id`` on **both** ends. One binding
        tenant for the request rather than one per item: a per-item tenant would
        let a single batch span namespaces, which is the property this is here to
        remove. An item whose memory or entity is not in ``tenant_id`` is
        reported exactly like one whose endpoint does not exist — see
        ``error="fk_violation"`` below.

        One transaction (L-196): the ownership read, then every link in one
        INSERT, and one commit. Each link used to open its own session and
        commit, so a 500-link batch waited on 500 WAL flushes in turn.

        Cap enforced at the router level.
        """
        if not items:
            return []

        pair_ids = [
            (
                mid if isinstance(mid, UUID) else UUID(mid),
                eid if isinstance(eid, UUID) else UUID(eid),
            )
            for mid, eid in ((it["memory_id"], it["entity_id"]) for it in items)
        ]
        async with get_session() as session:
            # Ownership resolved once for the whole batch, then tested per item
            # below. Two queries rather than two per item — and the sets are what
            # the per-item test needs anyway, since a batch may name one memory
            # many times.
            owned_memories, owned_entities = await self._owned_link_endpoints(
                session,
                tenant_id,
                {mid for mid, _ in pair_ids},
                {eid for _, eid in pair_ids},
            )
            owned = [mid in owned_memories and eid in owned_entities for mid, eid in pair_ids]
            # Each pair is written with its first item's role: a later item
            # naming the same pair finds the row the first one wrote.
            roles: dict[tuple[UUID, UUID], str] = {}
            for it, pair, is_owned in zip(items, pair_ids, owned, strict=True):
                if is_owned:
                    roles.setdefault(pair, it["role"])
            # One row per pair, in pair order, so two batches that share pairs
            # lock those rows in the same order.
            pairs = sorted(roles)

            def upsert(batch: list[tuple[UUID, UUID]]) -> ReturningInsert[UUID, UUID, str, Any]:
                # Composite PK is (memory_id, entity_id); ``role`` is not part
                # of the unique key. The no-op SET (``role =
                # memory_entity_links.role``) is the standard trick that lets
                # RETURNING fire on both branches, so an insert is told from an
                # existing row by the ``xmax`` system column.
                return (
                    pg_insert(MemoryEntityLink)
                    .values(
                        [
                            {
                                "memory_id": mid,
                                "entity_id": eid,
                                "role": roles[(mid, eid)],
                                "source": LINK_SOURCE_EXTRACTION,
                            }
                            for mid, eid in batch
                        ]
                    )
                    .on_conflict_do_update(
                        index_elements=[MemoryEntityLink.memory_id, MemoryEntityLink.entity_id],
                        # ``source`` is deliberately NOT in the SET, so an
                        # existing row keeps the provenance it has. Extraction
                        # re-mining an entity a caller curated does not take the
                        # row over: the caller asked for that link to be there,
                        # and a later edit dropping the mention must not delete
                        # it. The cost is that a row which predates the column
                        # keeps its conservative ``caller`` default forever —
                        # under-deleting, which is the recoverable direction.
                        set_={"role": MemoryEntityLink.role},
                    )
                    .returning(
                        MemoryEntityLink.memory_id,
                        MemoryEntityLink.entity_id,
                        MemoryEntityLink.role,
                        literal_column("xmax"),
                    )
                )

            # ``(stored role, inserted)`` per pair that landed. xmax=0 ⇒ the
            # INSERT inserted; non-zero ⇒ an existing row hit by the no-op.
            landed: dict[tuple[UUID, UUID], tuple[str, bool]] = {}
            if pairs:
                try:
                    async with session.begin_nested():
                        result = await session.execute(upsert(pairs))
                        for mid, eid, role, xmax in result:
                            landed[(mid, eid)] = (role, int(xmax) == 0)
                except IntegrityError:
                    # An endpoint hard-deleted since the ownership read fails
                    # the statement's FK check as a whole. Write each pair in
                    # its own savepoint instead, so only a pair that fails is
                    # lost, and reported below as ``fk_violation``.
                    for pair in pairs:
                        try:
                            async with session.begin_nested():
                                result = await session.execute(upsert([pair]))
                                _mid, _eid, role, xmax = result.one()
                            landed[pair] = (role, int(xmax) == 0)
                        except IntegrityError:
                            logger.warning(
                                "Entity link bulk-upsert FK violation: memory_id=%s entity_id=%s",
                                pair[0],
                                pair[1],
                            )

        results: list[dict] = []
        written: set[tuple[UUID, UUID]] = set()
        for it, (mid, eid), is_owned in zip(items, pair_ids, owned, strict=True):
            row = landed.get((mid, eid))
            if row is None:
                # Not in the tenant, or gone by the insert. The same ``error``
                # value for both, because the two are one answer to the caller:
                # a row outside your tenant is not distinguishable from a row
                # that is not there, and making it distinguishable would turn a
                # batch endpoint into a bulk existence oracle. The log line
                # carries the real cause.
                if not is_owned:
                    logger.warning(
                        "Entity link bulk-upsert refused: memory_id=%s entity_id=%s not in tenant %s",
                        mid,
                        eid,
                        tenant_id,
                    )
                results.append(
                    {
                        "input_idx": it["input_idx"],
                        "memory_id": str(mid),
                        "entity_id": str(eid),
                        "role": it["role"],
                        "created": False,
                        "error": "fk_violation",
                    }
                )
                continue
            role, inserted = row
            results.append(
                {
                    "input_idx": it["input_idx"],
                    "memory_id": str(mid),
                    "entity_id": str(eid),
                    "role": role,
                    # Only the first item naming a pair can have created it.
                    "created": inserted and (mid, eid) not in written,
                }
            )
            written.add((mid, eid))
        return results

    # ------------------------------------------------------------------
    # Crystallizer helpers (entity)
    # ------------------------------------------------------------------

    async def entity_find_orphaned(
        self,
        tenant_id: str,
        fleet_id: str | None,
        limit: int = 100,
    ) -> list[tuple]:
        """Entities with zero memory_entity_links. Returns (id, canonical_name) tuples."""
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id, table="e")
            result = await session.execute(
                text(f"""
                SELECT e.id, e.canonical_name
                FROM entities e
                LEFT JOIN memory_entity_links mel ON mel.entity_id = e.id
                WHERE {scope}
                  AND mel.entity_id IS NULL
                LIMIT :lim
            """),
                {**params, "lim": limit},
            )
            return list(result.all())  # type: ignore[arg-type]

    async def entity_find_broken_links(
        self,
        tenant_id: str,
        fleet_id: str | None,
        limit: int = 100,
    ) -> list[tuple]:
        """Entity links pointing to soft-deleted memories. Returns (memory_id, entity_id) tuples."""
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            result = await session.execute(
                text(f"""
                SELECT mel.memory_id, mel.entity_id
                FROM memory_entity_links mel
                JOIN memories m ON m.id = mel.memory_id
                WHERE {scope}
                  AND m.deleted_at IS NOT NULL
                LIMIT :lim
            """),
                {**params, "lim": limit},
            )
            return list(result.all())  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # Entity-linking pipeline (Fix 2 Ph6 — resolve / cross-links /
    # relation-inference / embedding-backfill, all routed off core-api's
    # direct DB access). Tuning constants travel in the request body
    # (storage must not import ``core_api``). SQL/ORM is ported VERBATIM
    # from the four ``core_api/pipeline/steps/entity_linking/*`` steps.
    # ------------------------------------------------------------------

    async def entity_resolve_duplicates(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        threshold: float,
        candidate_limit: int,
    ) -> dict:
        """Merge duplicate entities whose name embeddings exceed ``threshold``.

        Folds the entire ``resolve_entities`` step into ONE ``get_session()``
        transaction so the per-dupe ``begin_nested()`` SAVEPOINT semantics — an
        HTTP boundary cannot express a SAVEPOINT — survive the move:

        * R1 pgvector LATERAL pair-find (read-your-writes on the SAME write
          session; NOT ``get_read_session`` — the merge loop re-reads rows it
          mutates).
        * union-find clustering (ports ``_find``/``_union`` verbatim via the
          module-level ``_entity_uf_*`` helpers).
        * per cluster: R2 locked load + canonical pick (a qualified name, then
          the first seen, then the longest, then the smallest UUID); per-cluster
          try/except continue-on-error.
        * per dupe: ``session.begin_nested()`` SAVEPOINT around R4-R13.

        Returns ``{merge_count, clusters, cluster_errors, merged_entity_ids}``
        mirroring the step's ``StepResult.detail``. Reproduces the "all clusters
        failed → error" branch as ``{"error": ...}`` in the dict (the caller
        maps it to a FAILED StepResult). Every answer also carries ``checked``,
        how many unchecked entities the batch took and stamped; fewer than
        ``batch_size`` means none are left."""
        fleet_clause = ""
        params: dict = {
            "tenant_id": tenant_id,
            "threshold": threshold,
            "batch_size": batch_size,
            "candidate_limit": candidate_limit,
            "exact_group_max_rows": _ENTITY_DEDUP_EXACT_GROUP_MAX_ROWS,
        }
        if fleet_id is not None:
            fleet_clause = "AND fleet_id = :fleet_id"
            params["fleet_id"] = fleet_id

        # M-122: a pair's two sides share a fleet, as the write-path resolver
        # requires (``entity_find_by_embedding_similarity``), and fleet-less
        # entities pair only with each other. The nightly fan-out passes no
        # fleet, so without this its run merged entities of different fleets.
        # Union-find joins only these pairs, so every cluster is one fleet's. A
        # run given a fleet filters the batch, and the pairs follow it.
        #
        # The batch is the tenant's unchecked entities, stamped below, so each
        # run starts past the last (migration 082). It was the first
        # ``batch_size`` by ``id``, the same ones every night: 100 of one prod
        # tenant's 409,694 entities.
        #
        # Each entity looks at its nearest neighbours of any id. With
        # ``e.id > b.id`` a pair was found only from its lower-id side, so an
        # entity checked on an earlier night would never meet a duplicate
        # written since. Union-find takes a pair found from both sides once.
        #
        # Each entity runs one of two branches, gated on the entity alone:
        #
        # * Up to ``_ENTITY_DEDUP_EXACT_GROUP_MAX_ROWS`` entities of its type in
        #   the tenant: score them all, through the ``(tenant_id,
        #   entity_type)`` prefix of ``uq_entities_tenant_type_name_fleet``.
        # * More: walk ``ix_entities_name_embedding_hnsw`` nearest first.
        #   Scoring every entity of the type took 587ms an entity in prod
        #   (~87k rows each, 2026-12-01); the walk took ~12ms. Of the exact
        #   scan's 57 pairs it found 54, plus 2 the exact scan did not return:
        #   entities with more than ``candidate_limit`` neighbours above the
        #   threshold, ranked differently. The planner costs each lookup at
        #   about one row, so it takes any btree that can match: ``|| ''``
        #   keeps the tenant and type out of every btree, and sequential scans
        #   are off for this statement, the one other path.
        #
        # ``large_types`` counts each batch type's entities in the tenant, up
        # to one past the limit, from the unique index.
        pair_sql = text(f"""
            WITH batch AS (
                SELECT id, canonical_name, entity_type, fleet_id, name_embedding
                FROM entities
                WHERE tenant_id = :tenant_id
                  AND name_embedding IS NOT NULL
                  AND dedup_checked_at IS NULL
                  {fleet_clause}
                ORDER BY id
                LIMIT :batch_size
            ),
            large_types AS (
                SELECT t.entity_type
                FROM (SELECT DISTINCT entity_type FROM batch) t
                WHERE (
                    SELECT count(*)
                    FROM (
                        SELECT 1
                        FROM entities s
                        WHERE s.tenant_id = :tenant_id
                          AND s.entity_type = t.entity_type
                        LIMIT :exact_group_max_rows + 1
                    ) type_rows
                ) > :exact_group_max_rows
            )
            SELECT b.id AS id_a, nb.id AS id_b,
                   b.canonical_name AS name_a, nb.canonical_name AS name_b,
                   b.entity_type,
                   nb.sim
            FROM batch b
            LEFT JOIN large_types lt ON lt.entity_type = b.entity_type
            LEFT JOIN LATERAL (
                SELECT nearest.id, nearest.canonical_name, nearest.sim
                FROM (
                    (
                        SELECT e.id, e.canonical_name,
                               1 - (e.name_embedding <=> b.name_embedding) AS sim
                        FROM entities e
                        WHERE e.tenant_id = :tenant_id
                          AND e.entity_type = b.entity_type
                          AND lt.entity_type IS NULL
                          AND e.name_embedding IS NOT NULL
                          AND e.id != b.id
                          AND e.fleet_id IS NOT DISTINCT FROM b.fleet_id
                        ORDER BY e.name_embedding <=> b.name_embedding
                        LIMIT :candidate_limit
                    )
                    UNION ALL
                    (
                        SELECT e.id, e.canonical_name,
                               1 - (e.name_embedding <=> b.name_embedding) AS sim
                        FROM entities e
                        WHERE (e.tenant_id || '') = :tenant_id
                          AND (e.entity_type || '') = b.entity_type
                          AND lt.entity_type IS NOT NULL
                          AND e.name_embedding IS NOT NULL
                          AND e.id != b.id
                          AND e.fleet_id IS NOT DISTINCT FROM b.fleet_id
                        ORDER BY e.name_embedding <=> b.name_embedding
                        LIMIT :candidate_limit
                    )
                ) nearest
                WHERE nearest.sim >= :threshold
            ) nb ON true
        """)

        async with get_session() as session:
            # The threshold applies to each entity's nearest neighbours, outside
            # the scan: Postgres never pushes a WHERE into a subquery with a
            # LIMIT. See ``_scan_past_other_tenants``.
            await _scan_past_other_tenants(session)
            await session.execute(select(func.set_config("enable_seqscan", "off", True)))
            rows = (await session.execute(pair_sql, params)).all()
            await session.execute(select(func.set_config("enable_seqscan", "on", True)))
            # Every batch entity yields a row, with NULLs when nothing is near
            # enough; these are the rows to stamp checked.
            batch_ids = {r.id_a for r in rows}
            rows = [r for r in rows if r.id_b is not None]

            async def mark_checked() -> None:
                # The whole batch, a cluster whose merge failed included: its
                # pair is found again from the other side while that side is
                # unchecked, and a cluster that fails every time would
                # otherwise hold the sweep on one batch. A merged duplicate is
                # gone and matches nothing.
                if batch_ids:
                    await session.execute(
                        sql_update(Entity)
                        .where(Entity.tenant_id == tenant_id, Entity.id.in_(batch_ids))
                        .values(dedup_checked_at=func.now())
                        .execution_options(synchronize_session=False)
                    )

            # Similarity alone is not identity: 'CAURA-712' / 'CAURA-713',
            # 'v1.0.2' / 'v1.0.3' and 'acme (ohio)' / 'acme (delaware)' embed
            # near-identically. The extraction worker refuses those merges
            # (``same_identifier_signature``); this nightly pass must not
            # undo them.
            names: dict[UUID, str] = {}
            for r in rows:
                names[r.id_a] = r.name_a
                names[r.id_b] = r.name_b
            rows = [r for r in rows if same_identifier_signature(r.name_a, r.name_b)]
            if not rows:
                await mark_checked()
                # ``skipped`` lets the core-api step reproduce the source's
                # early ``StepResult(SKIPPED)`` ONLY for the no-pairs case
                # (the source returns SUCCESS(0) when pairs exist but nothing
                # merges). ``checked`` is how many entities this batch took;
                # fewer than ``batch_size`` means the tenant has none left.
                return {
                    "skipped": True,
                    "merge_count": 0,
                    "clusters": 0,
                    "cluster_errors": 0,
                    "merged_entity_ids": [],
                    "checked": len(batch_ids),
                }

            # ── union-find clustering ──────────────────────────────────
            all_ids: set[UUID] = set()
            for r in rows:
                all_ids.add(r.id_a)
                all_ids.add(r.id_b)

            parent: dict[UUID, UUID] = {uid: uid for uid in all_ids}
            rank: dict[UUID, int] = dict.fromkeys(all_ids, 0)

            for r in rows:
                _entity_uf_union(parent, rank, r.id_a, r.id_b)

            clusters: dict[UUID, list[UUID]] = defaultdict(list)
            for uid in all_ids:
                clusters[_entity_uf_find(parent, uid)].append(uid)

            # ── Process each cluster ───────────────────────────────────
            merge_count = 0
            merged_ids: list[UUID] = []
            clusters_processed = 0
            cluster_errors = 0

            # Union-find chains through names that are compatible pairwise but
            # not as a group: 'acme (ohio)' -- 'acme' -- 'acme (delaware)'.
            # Split each cluster so every merge group is mutually compatible.
            groups: list[list[UUID]] = []
            for cluster_members in clusters.values():
                groups.extend(_entity_compatible_groups(cluster_members, names))
            for cluster_ids in groups:
                root = cluster_ids[0]
                if len(cluster_ids) < 2:
                    continue

                before = len(merged_ids)
                try:
                    await self._entity_merge_cluster(session, cluster_ids, merged_ids, tenant_id)
                except Exception:
                    cluster_errors += 1
                    logger.exception(
                        "Failed to merge entity cluster root=%s (%d members)",
                        root,
                        len(cluster_ids),
                    )
                # L-51: counted after the try, not inside it. Each merge is its
                # own released SAVEPOINT, so the ones before a failure stay
                # committed with the run; counting only clean clusters reported
                # them as nothing, and a run of such clusters as total failure.
                actual_merges = len(merged_ids) - before
                merge_count += actual_merges
                if actual_merges > 0:
                    clusters_processed += 1

            await mark_checked()
            if clusters_processed == 0 and cluster_errors > 0:
                return {
                    "error": "all clusters failed to merge",
                    "cluster_errors": cluster_errors,
                    "checked": len(batch_ids),
                }

            return {
                "merge_count": merge_count,
                "clusters": clusters_processed,
                "cluster_errors": cluster_errors,
                "merged_entity_ids": [str(eid) for eid in merged_ids],
                "checked": len(batch_ids),
            }

    async def _entity_merge_cluster(
        self,
        session: AsyncSession,
        cluster_ids: list[UUID],
        merged_ids: list[UUID],
        tenant_id: str,
    ) -> None:
        """Pick canonical entity and merge all duplicates into it."""

        # ── load and lock the cluster ──
        # L-234: locked before it is read, so an upsert into one of these rows
        # either commits first and is read here, or waits for the run, instead of
        # being overwritten from a stale snapshot. FOR NO KEY UPDATE, the strength
        # an attribute write takes: it does not block a link insert's FK check
        # (KEY SHARE), so extraction linking to these entities does not queue
        # behind the run. Id order, so two runs cannot lock one cluster crosswise.
        # In a savepoint, so a lock failure (a deadlock, a lock timeout) costs this
        # cluster and not the run's transaction.
        async with session.begin_nested():
            entities = (
                (
                    await session.execute(
                        select(Entity)
                        .where(Entity.id.in_(cluster_ids), Entity.tenant_id == tenant_id)
                        .order_by(Entity.id)
                        .with_for_update(key_share=True)
                    )
                )
                .scalars()
                .all()
            )

        if not entities:
            return

        # A qualified or identifier-bearing name wins over a bare one. The group
        # is mutually compatible (``_entity_compatible_groups``), so any such
        # member carries the group's qualifier; keeping it as the canonical is
        # what stops the next nightly run from seeing a bare 'Acme Corporation'
        # and merging 'acme (ohio)' into what was 'acme (delaware)'. Then the
        # first seen (H-05): the write path keeps the first name it meets and
        # aliases later ones, so this pass must not swap in a later, longer
        # spelling. Rows from before migration 060 share its ``created_at``, and
        # between them the longer name, then the smaller UUID, still decide.
        canonical = min(
            entities,
            key=lambda e: (
                not has_identifier_or_qualifier(e.canonical_name),
                e.created_at,
                -len(e.canonical_name),
                e.id.int,
            ),
        )
        dupes = [e for e in entities if e.id != canonical.id]

        # ── merge each duplicate (savepoint per dupe) ──
        for dupe in dupes:
            async with session.begin_nested():  # SAVEPOINT per dupe
                await self._entity_merge_dupe_into_canonical(session, canonical, dupe, tenant_id)
            merged_ids.append(dupe.id)

    async def _entity_merge_dupe_into_canonical(
        self,
        session: AsyncSession,
        canonical: Entity,
        dupe: Entity,
        tenant_id: str,
    ) -> None:
        """Re-point links/relations/subjects, merge aliases, delete duplicate."""
        db = session
        canonical_id = canonical.id
        dupe_id = dupe.id

        # 4a. Repoint MemoryEntityLink (scoped via memories.tenant_id) ──
        await db.execute(
            text("""
                DELETE FROM memory_entity_links
                WHERE entity_id = :dupe_id
                  AND memory_id IN (
                    SELECT mel.memory_id FROM memory_entity_links mel
                    JOIN memories m ON m.id = mel.memory_id
                      AND m.tenant_id = :tenant_id
                    WHERE mel.entity_id = :canonical_id
                  )
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        await db.execute(
            text("""
                UPDATE memory_entity_links
                SET entity_id = :canonical_id
                WHERE entity_id = :dupe_id
                  AND memory_id IN (
                    SELECT m.id FROM memories m
                    WHERE m.tenant_id = :tenant_id
                  )
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )

        # 4b. Repoint Relations (from_entity_id) ───────────────────────
        # Preserve the higher weight before deleting conflicting dupe relations.
        await db.execute(
            text("""
                UPDATE relations r_canonical
                SET weight = GREATEST(r_canonical.weight, r_dupe.weight)
                FROM relations r_dupe
                WHERE r_dupe.from_entity_id = :dupe_id
                  AND r_dupe.tenant_id = :tenant_id
                  AND r_canonical.from_entity_id = :canonical_id
                  AND r_canonical.tenant_id = :tenant_id
                  AND r_canonical.relation_type = r_dupe.relation_type
                  AND r_canonical.to_entity_id = r_dupe.to_entity_id
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        # L-233: the colliding duplicate relation is deleted next, and its
        # ``relation_evidence`` rows with it by FK cascade. Carry them onto the
        # canonical's relation first, so the edge keeps every memory that
        # asserted it.
        await db.execute(
            text("""
                INSERT INTO relation_evidence (relation_id, memory_id)
                SELECT r_canonical.id, ev.memory_id
                FROM relations r_dupe
                JOIN relation_evidence ev ON ev.relation_id = r_dupe.id
                JOIN relations r_canonical
                  ON r_canonical.from_entity_id = :canonical_id
                 AND r_canonical.tenant_id = :tenant_id
                 AND r_canonical.relation_type = r_dupe.relation_type
                 AND r_canonical.to_entity_id = r_dupe.to_entity_id
                WHERE r_dupe.from_entity_id = :dupe_id
                  AND r_dupe.tenant_id = :tenant_id
                ON CONFLICT DO NOTHING
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        # Delete dupe's outgoing relations that would become self-loops
        # (dupe→canonical) or duplicates of canonical's existing relations.
        await db.execute(
            text("""
                DELETE FROM relations
                WHERE from_entity_id = :dupe_id
                  AND tenant_id = :tenant_id
                  AND (
                    to_entity_id = :canonical_id
                    OR (tenant_id, relation_type, to_entity_id) IN (
                        SELECT tenant_id, relation_type, to_entity_id
                        FROM relations WHERE from_entity_id = :canonical_id
                          AND tenant_id = :tenant_id
                    )
                  )
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        await db.execute(
            text("""
                UPDATE relations
                SET from_entity_id = :canonical_id
                WHERE from_entity_id = :dupe_id
                  AND tenant_id = :tenant_id
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )

        # 4c. Repoint Relations (to_entity_id) ─────────────────────────
        # Preserve the higher weight before deleting conflicting dupe relations.
        await db.execute(
            text("""
                UPDATE relations r_canonical
                SET weight = GREATEST(r_canonical.weight, r_dupe.weight)
                FROM relations r_dupe
                WHERE r_dupe.to_entity_id = :dupe_id
                  AND r_dupe.tenant_id = :tenant_id
                  AND r_canonical.to_entity_id = :canonical_id
                  AND r_canonical.tenant_id = :tenant_id
                  AND r_canonical.from_entity_id = r_dupe.from_entity_id
                  AND r_canonical.relation_type = r_dupe.relation_type
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        # L-233, as for the outgoing relations above.
        await db.execute(
            text("""
                INSERT INTO relation_evidence (relation_id, memory_id)
                SELECT r_canonical.id, ev.memory_id
                FROM relations r_dupe
                JOIN relation_evidence ev ON ev.relation_id = r_dupe.id
                JOIN relations r_canonical
                  ON r_canonical.to_entity_id = :canonical_id
                 AND r_canonical.tenant_id = :tenant_id
                 AND r_canonical.from_entity_id = r_dupe.from_entity_id
                 AND r_canonical.relation_type = r_dupe.relation_type
                WHERE r_dupe.to_entity_id = :dupe_id
                  AND r_dupe.tenant_id = :tenant_id
                ON CONFLICT DO NOTHING
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        # Delete dupe's incoming relations that would become self-loops
        # (canonical→dupe) or duplicates of canonical's existing relations.
        await db.execute(
            text("""
                DELETE FROM relations
                WHERE to_entity_id = :dupe_id
                  AND tenant_id = :tenant_id
                  AND (
                    from_entity_id = :canonical_id
                    OR (tenant_id, from_entity_id, relation_type) IN (
                        SELECT tenant_id, from_entity_id, relation_type
                        FROM relations WHERE to_entity_id = :canonical_id
                          AND tenant_id = :tenant_id
                    )
                  )
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )
        await db.execute(
            text("""
                UPDATE relations
                SET to_entity_id = :canonical_id
                WHERE to_entity_id = :dupe_id
                  AND tenant_id = :tenant_id
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )

        # 4d. Repoint RDF subjects ─────────────────────────────────────
        # ``memories.subject_entity_id`` is the fourth reference to an entity
        # (see ``_delete_entity_artifacts``) and the one the repoints above do
        # not cover. Deleting the dupe without this left every memory whose
        # subject it was pointing at a deleted row — or NULL where the
        # ``ON DELETE SET NULL`` FK exists — with ``predicate`` / ``object_value``
        # still set, so the subject-keyed contradiction path stopped seeing it.
        await db.execute(
            text("""
                UPDATE memories
                SET subject_entity_id = :canonical_id
                WHERE subject_entity_id = :dupe_id
                  AND tenant_id = :tenant_id
            """),
            {"dupe_id": dupe_id, "canonical_id": canonical_id, "tenant_id": tenant_id},
        )

        # 4e. Merge attributes and aliases ─────────────────────────────
        # L-234: the duplicate's keys outlive its row, and where both name a key
        # the canonical's value stays (it is ``incoming`` here). Both names join
        # the aliases.
        merged = _merge_entity_attributes(dupe.attributes, canonical.attributes)
        aliases: set[str] = set(merged.get("_aliases", []))
        aliases.add(canonical.canonical_name)
        aliases.add(dupe.canonical_name)
        merged["_aliases"] = sorted(aliases)  # sorted for determinism
        canonical.attributes = merged

        # 4f. Delete duplicate entity ──────────────────────────────────
        await db.delete(dupe)

    async def entity_discover_cross_links(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        threshold: float,
        text_verify: bool,
        target_memory_ids: list | None,
    ) -> dict:
        """Link under-connected memories to similar entities (both modes).

        Folds D1/D2 candidate-find + D3 pgvector LATERAL + the Python
        text-verify filter + D4 bulk ON-CONFLICT insert into ONE
        ``get_session()`` transaction. ``target_memory_ids`` (non-empty) selects
        targeted mode (D1); otherwise batch mode (D2). Returns
        ``{links_created}``.

        D4 keeps the single multi-VALUES ``pg_insert(...).values(rows)`` form
        (CAURA-686) — NOT ``execute(stmt, rows)`` (executemany kills RETURNING).

        The four steps are timed SEPARATELY because this is the call that times
        out. caura#1616 has a tenant whose request Cloud Run severs at 120s, and
        a 504 names only the endpoint: it cannot distinguish a candidate query
        that aggregates every memory in the tenant from a LATERAL that runs one
        ANN scan per candidate, and those two want opposite fixes. ``PhaseTimer``
        reports the step still in flight when the request dies, so ONE failure
        settles it rather than one guess.
        """
        # ── 1. Find candidate memories ──────────────────────────────
        fleet_clause = "AND m.fleet_id = :fleet_id" if fleet_id else ""

        # Built before the session is opened, and both modes reduced to one
        # execute below, so that "candidates" times the query and not the
        # branch that chose it.
        candidate_params: dict[str, Any]
        if target_memory_ids:
            # Targeted mode: specific memories (e.g. after entity extraction)
            candidate_query = text(f"""
                SELECT m.id, m.content, m.embedding
                FROM memories m
                WHERE m.id = ANY(CAST(:memory_ids AS uuid[]))
                  AND m.tenant_id = :tenant_id
                  AND m.deleted_at IS NULL
                  AND m.status = 'active'
                  AND m.embedding IS NOT NULL
                  {fleet_clause}
            """)
            candidate_params = {
                "tenant_id": tenant_id,
                "memory_ids": [str(mid) for mid in target_memory_ids],
                **({"fleet_id": fleet_id} if fleet_id else {}),
            }
        else:
            # Batch mode: under-connected memories (lifecycle / scheduled)
            candidate_query = text(f"""
                SELECT m.id, m.content, m.embedding
                FROM memories m
                LEFT JOIN memory_entity_links mel ON mel.memory_id = m.id
                WHERE m.tenant_id = :tenant_id
                  AND m.deleted_at IS NULL
                  AND m.status = 'active'
                  AND m.embedding IS NOT NULL
                  {fleet_clause}
                GROUP BY m.id
                HAVING COUNT(mel.entity_id) < 3
                ORDER BY m.created_at DESC
                LIMIT :batch_size
            """)
            candidate_params = {
                "tenant_id": tenant_id,
                **({"fleet_id": fleet_id} if fleet_id else {}),
                "batch_size": batch_size,
            }

        # ``PhaseTimer`` outermost on purpose: it then also covers connection
        # acquisition and the COMMIT that ``get_session`` does on the way out,
        # neither of which is inside a named phase. Both land in ``other`` —
        # see the summary log below, which has to sit outside this block for
        # the COMMIT half of that to be true.
        async with (
            PhaseTimer(
                "entity_discover_cross_links",
                tenant_id=tenant_id,
                mode="targeted" if target_memory_ids else "batch",
            ) as phases,
            get_session() as session,
        ):
            with phases.phase("candidates"):
                candidates = (await session.execute(candidate_query, candidate_params)).all()

            if not candidates:
                # ``skipped`` so the step can reproduce the source's
                # StepOutcome.SKIPPED on the no-candidates case (parity with
                # resolve/backfill; keeps pipeline skipped_count accurate).
                return {"skipped": True, "links_created": 0}

            # ── 2. Find similar entities for all candidate memories (LATERAL JOIN) ──
            # L-149: a fleet's memories link to tenant-shared (NULL-fleet)
            # entities too, which wire contract D4 makes readable by every
            # fleet. The candidate memories above stay the fleet's own.
            entity_fleet_clause = "AND (e.fleet_id = :fleet_id OR e.fleet_id IS NULL)" if fleet_id else ""
            memory_id_strs = [str(row[0]) for row in candidates]
            # ``content`` is only consulted by the text-verify filter below; skip
            # building the map (and holding every candidate's content in memory)
            # when text-verify is off.
            content_map = {row[0]: row[1] for row in candidates} if text_verify else {}

            lateral_query = text(f"""
                SELECT m.id AS memory_id,
                       e.id AS entity_id, e.canonical_name, e.attributes, e.sim
                FROM (SELECT id, embedding FROM memories
                      WHERE id = ANY(CAST(:memory_ids AS uuid[])) AND tenant_id = :tenant_id) m
                JOIN LATERAL (
                    SELECT nearest.id, nearest.canonical_name, nearest.attributes, nearest.sim
                    FROM (
                        SELECT e.id, e.canonical_name, e.attributes,
                               1 - (e.name_embedding <=> m.embedding) AS sim
                        FROM entities e
                        WHERE e.tenant_id = :tenant_id
                          AND e.name_embedding IS NOT NULL
                          {entity_fleet_clause}
                        ORDER BY e.name_embedding <=> m.embedding
                        LIMIT 10
                    ) nearest
                    WHERE nearest.sim >= :threshold
                ) e ON true
                ORDER BY m.id, e.sim DESC
            """)

            with phases.phase("lateral"):
                # The threshold applies to each memory's nearest entities,
                # outside the scan; see ``_scan_past_other_tenants``.
                await _scan_past_other_tenants(session)
                lateral_rows = (
                    await session.execute(
                        lateral_query,
                        {
                            "tenant_id": tenant_id,
                            "memory_ids": memory_id_strs,
                            "threshold": threshold,
                            **({"fleet_id": fleet_id} if fleet_id else {}),
                        },
                    )
                ).all()

            # Filter candidates in Python, then bulk-insert
            to_insert: list[dict] = []
            with phases.phase("text_verify"):
                for memory_id, entity_id, canonical_name, attributes, _sim in lateral_rows:
                    if text_verify:
                        content = content_map.get(memory_id, "")
                        names_to_check = [canonical_name]
                        if attributes and isinstance(attributes, dict):
                            names_to_check.extend(attributes.get("_aliases", []))
                        content_lower = content.lower() if content else ""
                        if not any(n.lower() in content_lower for n in names_to_check):
                            continue
                    to_insert.append({"memory_id": memory_id, "entity_id": entity_id})

            links_created = 0
            with phases.phase("insert"):
                if to_insert:
                    # Single multi-VALUES statement via ``pg_insert(...).values(rows)``
                    # (the CAURA-686 pattern) — NOT ``execute(stmt, rows)``, which
                    # takes SQLAlchemy's executemany path where RETURNING rows are
                    # unavailable and ``result.all()`` raises ResourceClosedError.
                    # memory_entity_links has a composite PK (memory_id, entity_id)
                    # and no surrogate ``id`` column, so RETURNING must reference
                    # real columns; with ON CONFLICT DO NOTHING only actually-
                    # inserted rows return, keeping the count accurate.
                    # Ordered for the same reason as ``memory_add_entity_links``:
                    # this statement carries many pairs, and ``to_insert`` is built
                    # by iterating candidates, so without this its order is
                    # whatever the scan returned.
                    # ``source`` explicitly: these links are mined from the
                    # memory's text (the text-verify filter above is the proof),
                    # so they are extraction's, and the edit-time reset must be
                    # able to clear them. Left to the column default they landed
                    # as ``caller`` and outlived every content edit.
                    rows = _ordered_link_rows(
                        [{**row, "role": "mentioned", "source": LINK_SOURCE_EXTRACTION} for row in to_insert]
                    )
                    insert_link_returning = (
                        pg_insert(MemoryEntityLink)
                        .values(rows)
                        .on_conflict_do_nothing(index_elements=["memory_id", "entity_id"])
                        .returning(MemoryEntityLink.memory_id, MemoryEntityLink.entity_id)
                    )
                    result = await session.execute(insert_link_returning)
                    links_created = len(result.all())

            candidate_count = len(candidates)

        # OUTSIDE the block on purpose. ``get_session`` yields from inside
        # ``session.begin()``, so COMMIT runs in its ``__aexit__`` — a summary
        # logged one indent level in is logged BEFORE the commit it is meant to
        # account for, and ``other`` would silently exclude it. That matters
        # because a large ``other`` is exactly how a slow commit or a starved
        # connection pool is supposed to announce itself here.
        logger.info(
            "Created %d cross-links for %d candidate memories (tenant %s) [%s]",
            links_created,
            candidate_count,
            tenant_id,
            phases.breakdown(),
        )
        return {"links_created": links_created}

    async def entity_infer_relations(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        min_cooccurrence: int,
        reinforce_delta: float,
        max_relation_weight: float,
    ) -> dict:
        """Infer 'related_to' relations from entity co-occurrence.

        Folds I1 co-occurrence + I2 existing-relations + the reinforce-vs-create
        Python split + I3 reinforce UPDATE + I4 ON-CONFLICT INSERT into ONE
        ``get_session()`` transaction. Tuning (``min_cooccurrence``,
        ``reinforce_delta``, ``max_relation_weight``) arrives in the body.

        I3 binds the Python-clamped ``:new_weight`` directly — NOT
        ``LEAST(:a,:b)`` over untyped binds (asyncpg DatatypeMismatchError, prod
        2026-06-13). Returns ``{relations_created, relations_reinforced}``."""
        # ── 1. Co-occurrence query ────────────────────────────────────
        entity_fleet_clause = "AND fleet_id = :fleet_id" if fleet_id else ""
        memory_fleet_clause = "AND mem.fleet_id = :fleet_id" if fleet_id else ""
        async with get_session() as session:
            cooccurrences = (
                await session.execute(
                    text(f"""
                        WITH tenant_entity_ids AS (
                            SELECT id FROM entities
                            WHERE tenant_id = :tenant_id
                              {entity_fleet_clause}
                        )
                        SELECT a.entity_id AS from_id, b.entity_id AS to_id,
                               COUNT(*) AS cooccur
                        FROM memory_entity_links a
                        JOIN memory_entity_links b
                          ON a.memory_id = b.memory_id
                          AND a.entity_id < b.entity_id
                        JOIN memories mem
                          ON mem.id = a.memory_id
                          AND mem.tenant_id = :tenant_id
                          AND mem.deleted_at IS NULL
                          AND mem.status <> 'quarantined'
                          {memory_fleet_clause}
                        WHERE a.entity_id IN (SELECT id FROM tenant_entity_ids)
                          AND b.entity_id IN (SELECT id FROM tenant_entity_ids)
                        GROUP BY a.entity_id, b.entity_id
                        HAVING COUNT(*) >= :min_cooccurrence
                        ORDER BY cooccur DESC
                        LIMIT :batch_size
                    """),
                    {
                        "tenant_id": tenant_id,
                        **({"fleet_id": fleet_id} if fleet_id else {}),
                        "min_cooccurrence": min_cooccurrence,
                        "batch_size": batch_size,
                    },
                )
            ).all()

            if not cooccurrences:
                # ``skipped`` so the step reproduces the source's SKIPPED on the
                # no-co-occurrence case (parity with resolve/backfill).
                return {"skipped": True, "relations_created": 0, "relations_reinforced": 0}

            # ── 2. Bulk-fetch existing 'related_to' relations for all pairs ─
            # Scoped by tenant_id only (not fleet_id) so fleet-scoped runs can
            # reinforce relations created by full runs; the unique constraint
            # uq_relations_natural_key does not include fleet_id.
            all_entity_ids = {eid for row in cooccurrences for eid in (row[0], row[1])}
            existing_rows = (
                await session.execute(
                    text("""
                        SELECT from_entity_id, to_entity_id, id, weight
                        FROM relations
                        WHERE tenant_id = :tenant_id
                          AND relation_type = 'related_to'
                          AND (from_entity_id = ANY(CAST(:ids AS uuid[])) OR to_entity_id = ANY(CAST(:ids AS uuid[])))
                    """),
                    {
                        "tenant_id": tenant_id,
                        "ids": [str(eid) for eid in all_entity_ids],
                    },
                )
            ).all()

            # Build lookup: frozenset({from_id, to_id}) -> (rel_id, weight)
            existing_map: dict[frozenset, tuple] = {
                frozenset({r[0], r[1]}): (r[2], r[3]) for r in existing_rows
            }

            # ── 3. Split into reinforce vs. create batches ────────────────
            reinforce_batch: list[dict] = []
            insert_batch: list[dict] = []

            for from_id, to_id, cooccur in cooccurrences:
                pair_key = frozenset({from_id, to_id})
                existing = existing_map.get(pair_key)

                if existing:
                    rel_id, current_weight = existing
                    new_weight = min(
                        current_weight + cooccur * reinforce_delta,
                        max_relation_weight,
                    )
                    reinforce_batch.append(
                        {
                            "rel_id": rel_id,
                            # Already clamped to max_relation_weight above — bound
                            # directly below (no SQL-side LEAST), matching the
                            # INSERT path's ``:weight``.
                            "new_weight": new_weight,
                            "tenant_id": tenant_id,
                        }
                    )
                else:
                    weight = min(cooccur * reinforce_delta, max_relation_weight)
                    insert_batch.append(
                        {
                            "tenant_id": tenant_id,
                            "fleet_id": fleet_id,
                            "from_id": from_id,
                            "to_id": to_id,
                            "weight": weight,
                        }
                    )

            # ── 4. Execute batched UPDATEs ────────────────────────────────
            relations_reinforced = 0
            if reinforce_batch:
                await session.execute(
                    # ``SET weight = :new_weight`` NOT ``LEAST(:new_weight, :max_weight)``:
                    # Postgres resolves ``LEAST`` over two untyped bind params as
                    # ``text`` and then rejects the assignment to the
                    # double-precision ``weight`` column (asyncpg
                    # DatatypeMismatchError, prod 2026-06-13). Direct assignment
                    # infers the column type from context; new_weight is already
                    # clamped in Python.
                    text("""
                        UPDATE relations
                        SET weight = :new_weight
                        WHERE id = :rel_id AND tenant_id = :tenant_id
                    """),
                    reinforce_batch,
                )
                relations_reinforced = len(reinforce_batch)

            # ── 5. Execute batched INSERTs ────────────────────────────────
            relations_created = 0
            if insert_batch:
                result = await session.execute(
                    text("""
                        INSERT INTO relations
                            (tenant_id, fleet_id, from_entity_id, relation_type,
                             to_entity_id, weight)
                        VALUES
                            (:tenant_id, :fleet_id, :from_id, 'related_to',
                             :to_id, :weight)
                        ON CONFLICT ON CONSTRAINT uq_relations_natural_key
                        DO NOTHING
                    """),
                    insert_batch,
                )
                rc = result.rowcount  # type: ignore[attr-defined]
                relations_created = rc if rc >= 0 else len(insert_batch)

            logger.info(
                "Inferred relations for tenant %s: created=%d reinforced=%d",
                tenant_id,
                relations_created,
                relations_reinforced,
            )
            return {
                "relations_created": relations_created,
                "relations_reinforced": relations_reinforced,
            }

    async def entity_list_null_embeddings(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        after_id: str | None = None,
    ) -> list[dict]:
        """Entities whose ``name_embedding`` is NULL (read half of backfill).

        Read-only → ``get_read_session()``. Returns ``[{id, canonical_name},
        ...]`` for core-api's LLM embed loop.

        L-174: ordered by id, resuming after ``after_id``. The scan had no order
        or cursor, so names that fail to embed every night came back first every
        night and could stall the rows behind them; the step now pages past
        them. L-149: a fleet's run includes tenant-shared (NULL-fleet) entities,
        which wire contract D4 makes readable by every fleet."""
        fleet_clause = "AND (fleet_id = :fleet_id OR fleet_id IS NULL)" if fleet_id else ""
        after_clause = "AND id > CAST(:after_id AS uuid)" if after_id else ""
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(f"""
                        SELECT id, canonical_name
                        FROM entities
                        WHERE tenant_id = :tenant_id
                          AND name_embedding IS NULL
                          {fleet_clause}
                          {after_clause}
                        ORDER BY id
                        LIMIT :batch_size
                    """),
                    {
                        "tenant_id": tenant_id,
                        **({"fleet_id": fleet_id} if fleet_id else {}),
                        **({"after_id": after_id} if after_id else {}),
                        "batch_size": batch_size,
                    },
                )
            ).all()
        return [{"id": str(eid), "canonical_name": canonical_name} for eid, canonical_name in rows]

    async def entity_set_embeddings(
        self,
        *,
        tenant_id: str,
        updates: list[dict],
    ) -> int:
        """Write back computed name embeddings (write half of backfill).

        Ports B3 verbatim: a Core ``update(Entity.__table__)`` executemany — NOT
        ``update(Entity)`` (ORM bulk-by-PK requires ``id`` in each dict →
        InvalidRequestError, prod 2026-06-16). Each update is
        ``{"id": <uuid str>, "embedding": [float, ...]}``; tenant-scoped. Returns the
        count of rows written (``len(updates)``)."""
        if not updates:
            return 0
        params = [{"eid": UUID(u["id"]), "emb": u["embedding"]} for u in updates]
        async with get_session() as session:
            await session.execute(
                # Target the Core ``entities`` table, NOT the ORM-mapped ``Entity``.
                # ``session.execute(update(Entity), <list of param dicts>)`` routes to
                # SQLAlchemy's "ORM Bulk UPDATE by Primary Key", which requires every
                # dict to carry the PK column ``id`` — but our dicts key the PK off a
                # custom ``eid`` bindparam in the WHERE clause, so that path raised
                # ``InvalidRequestError: No primary key value supplied for column(s)
                # entities.id`` (prod 2026-06-16). ``update(Entity.__table__)`` is a
                # plain Core executemany UPDATE that honours the custom bindparams and
                # has no ORM bulk-by-PK or session-synchronisation behaviour at all.
                # ``_table(Entity)`` IS ``Entity.__table__`` — it only narrows the
                # declared type; the Core-not-ORM target above is unchanged.
                sql_update(_table(Entity))
                .where(
                    Entity.__table__.c.id == bindparam("eid"),
                    Entity.__table__.c.tenant_id == tenant_id,
                )
                .values(name_embedding=bindparam("emb")),
                params,
            )
        return len(updates)

    # ══════════════════════════════════════════════════════════════════════
    #  AGENTS
    # ══════════════════════════════════════════════════════════════════════

    async def agent_get_by_id(
        self,
        agent_id: str,
        tenant_id: str,
    ) -> Agent | None:
        async with get_session() as session:
            result = await session.execute(
                select(Agent).where(
                    Agent.tenant_id == tenant_id,
                    Agent.agent_id == agent_id,
                )
            )
            return result.scalar_one_or_none()

    async def agent_list_by_tenant(
        self,
        tenant_id: str,
        *,
        fleet_id: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Agent]:
        """The tenant's agents, newest first; one fleet's when ``fleet_id`` is set.

        L-186: ``limit``/``offset`` page it in SQL, with ``id`` breaking ties so
        pages neither overlap nor skip. The fleet filter is in SQL too: applied
        after a page it would shrink the page, not select it.
        """
        stmt = select(Agent).where(Agent.tenant_id == tenant_id)
        if fleet_id:
            stmt = stmt.where(Agent.fleet_id == fleet_id)
        stmt = stmt.order_by(Agent.created_at.desc(), Agent.id).offset(offset).limit(limit)
        async with get_session() as session:
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def agent_add(self, data: dict) -> Agent:
        agent, _ = await self._agent_add(data, create_only=False)
        return agent

    async def agent_create_only(self, tenant_id: str, data: dict) -> tuple[Agent, bool]:
        """Return the tenant-bound Agent and whether this call inserted it."""
        if not tenant_id or data.get("tenant_id") != tenant_id:
            raise ValueError("Agent tenant_id does not match the requested tenant")
        return await self._agent_add(data, create_only=True)

    async def _agent_add(self, data: dict, *, create_only: bool) -> tuple[Agent, bool]:
        """Insert an agent, optionally preserving every field on conflict.

        Uses ``INSERT ... ON CONFLICT (tenant_id, agent_id) DO NOTHING
        RETURNING ...`` paired with a same-session re-SELECT for the
        conflicted case. The same shape ``memory_add_all`` uses for
        per-attempt idempotency (caura#23): it avoids the
        ``flush() → IntegrityError → rollback() → re-SELECT`` pattern's
        mid-session rollback, which is brittle (the rollback aborts any
        other pending writes in the same session) and forced
        ``test_concurrent_same_key_returns_same_id`` to pre-create the
        agent row to dodge the failure mode. ``create_only`` is for credential
        provisioning: a concurrent registration must never overwrite an
        existing agent's trust, fleet or name after a preceding GET missed it.

        An id with an :class:`AgentTombstone` (its agent was deleted, and no
        admin has approved it since) is created at trust 0 whatever trust
        ``data`` asks for, and an existing row of it keeps its trust. Every
        first touch comes through here: the heartbeat roster, a broker write,
        read-path identity resolution and agent-key provisioning alike.
        """
        async with get_session() as session:
            stmt = (
                pg_insert(Agent)
                .values(**data)
                .on_conflict_do_nothing(index_elements=["tenant_id", "agent_id"])
                .returning(Agent.id)
            )
            inserted_id = (await session.execute(stmt)).scalar_one_or_none()
            # Read after the INSERT, not before: an INSERT that waited out a
            # concurrent ``agent_delete`` sees the tombstone that delete
            # committed with it.
            tombstoned = (
                await session.execute(
                    select(AgentTombstone.agent_id).where(
                        AgentTombstone.tenant_id == data["tenant_id"],
                        AgentTombstone.agent_id == data["agent_id"],
                    )
                )
            ).first() is not None

            if inserted_id is not None:
                # New row — fetch the full ORM object for the return.
                # ``scalar_one_or_none`` (not ``scalar_one``) defends
                # against a concurrent delete between INSERT RETURNING
                # and the re-SELECT: ``scalar_one`` would raise
                # ``NoResultFound`` and surface as a 500 with no
                # actionable detail. We just-INSERTED this row in the
                # same session so the realistic race window is
                # vanishingly small, but cheap to be loud about it.
                result = await session.execute(select(Agent).where(Agent.id == inserted_id))
                agent = result.scalar_one_or_none()
                if agent is None:
                    raise ValueError(
                        f"Agent row {inserted_id} vanished after INSERT — concurrent delete during agent_add"
                    )
                if tombstoned and agent.trust_level != 0:
                    agent.trust_level = 0
                    await session.flush()
                return agent, True

            # Conflict: another caller (or a prior attempt) already
            # created the row. Re-SELECT and apply any new fields the
            # caller supplied (e.g. ``fleet_id`` backfill from a write
            # that learned the fleet after the agent existed, or the
            # heartbeat-refreshed ``display_name`` / first-contact
            # ``install_id`` introduced by the agent identity split).
            #
            # ``.with_for_update()`` on the re-SELECT serialises against
            # an in-progress concurrent ``agent_delete`` so we either
            # see the live row or wait until that delete commits — if
            # it does commit before we read, we still raise the
            # ``ValueError`` below (the row genuinely vanished), but
            # the lock removes the gap where the row was visible during
            # ``ON CONFLICT`` and gone here.
            logger.info(
                "Agent dedup race: '%s/%s' already exists, re-selecting",
                data.get("tenant_id"),
                data.get("agent_id"),
            )
            result = await session.execute(
                select(Agent)
                .where(
                    Agent.tenant_id == data["tenant_id"],
                    Agent.agent_id == data["agent_id"],
                )
                .with_for_update()
            )
            agent = result.scalar_one_or_none()
            if agent is None:
                # Conflict happened but the row vanished — concurrent
                # delete or schema drift. Surface as a clean ValueError
                # so the caller sees the inconsistent state rather than
                # an opaque ``None`` returned from a "create" call.
                raise ValueError(f"Agent '{data.get('agent_id')}' conflict but re-select returned nothing")
            if create_only:
                # ON CONFLICT is the atomic decision. A prior GET in the
                # caller cannot close a concurrent insert/upsert race.
                return agent, False
            # Track whether any field actually changed so we don't
            # bump ``updated_at`` (or burn an UPDATE roundtrip) when
            # the caller's data has nothing to backfill — e.g. a
            # plain idempotent re-register that just wants the
            # existing row back.
            changed = False
            for key in ("fleet_id", "trust_level", "display_name", "install_id", "owner_install_uuid"):
                if key == "trust_level" and tombstoned:
                    # Only an admin changes a tombstoned id's trust.
                    continue
                if key in data and data[key] is not None and getattr(agent, key) != data[key]:
                    if key in ("install_id", "owner_install_uuid") and getattr(agent, key) is not None:
                        # ``install_id`` / ``owner_install_uuid`` are stable
                        # per-install identities: backfill when previously NULL
                        # but never overwrite. ``install_id`` disambiguates the
                        # default ``agent_id="main"`` across fleet machines;
                        # ``owner_install_uuid`` records the credential-install
                        # that first wrote as this agent (broker ownership gate).
                        # ``get_or_create_agent`` enforces this at the app layer;
                        # duplicated here so any direct ``agent_add`` caller
                        # (REST endpoint, admin tool) can't silently rewrite a
                        # stable identity. ``display_name`` / ``fleet_id``
                        # intentionally overwrite on change (rename / reassign).
                        continue
                    setattr(agent, key, data[key])
                    changed = True
            if changed:
                agent.updated_at = datetime.now(UTC)
                await session.flush()
            return agent, False

    async def agent_delete(self, agent_id: str, tenant_id: str) -> bool:
        """Delete one tenant's agent, leaving its :class:`AgentTombstone`.

        In the same transaction, so the id is never without both. ``False``
        when no row matched, and then no tombstone is written.
        """
        async with get_session() as session:
            result = await session.execute(
                select(Agent).where(
                    Agent.tenant_id == tenant_id,
                    Agent.agent_id == agent_id,
                )
            )
            agent = result.scalar_one_or_none()
            if agent is not None:
                await session.delete(agent)
                await session.execute(
                    pg_insert(AgentTombstone)
                    .values(tenant_id=tenant_id, agent_id=agent_id)
                    .on_conflict_do_update(
                        index_elements=["tenant_id", "agent_id"],
                        set_={"deleted_at": func.now()},
                    )
                )
            return agent is not None

    async def agent_update_trust_level(
        self,
        agent_id: str,
        tenant_id: str,
        trust_level: int,
        fleet_id: str | None = None,
    ) -> bool:
        """Set one tenant's agent's trust. ``False`` when no row matched.

        Raising it above 0 approves the agent, so it also removes the id's
        :class:`AgentTombstone`, if any: from then on it is an ordinary agent.
        """
        async with get_session() as session:
            result = await session.execute(
                select(Agent).where(
                    Agent.tenant_id == tenant_id,
                    Agent.agent_id == agent_id,
                )
            )
            agent = result.scalar_one_or_none()
            if agent is not None:
                agent.trust_level = trust_level
                if fleet_id is not None:
                    agent.fleet_id = fleet_id
                agent.updated_at = datetime.now(UTC)
                await session.flush()
                if trust_level > 0:
                    await session.execute(
                        delete(AgentTombstone).where(
                            AgentTombstone.tenant_id == tenant_id,
                            AgentTombstone.agent_id == agent_id,
                        )
                    )
            return agent is not None

    async def agent_update_fleet(
        self,
        agent_id: str,
        tenant_id: str,
        fleet_id: str,
    ) -> bool:
        """Move one tenant's agent to a fleet. ``False`` when no row matched."""
        async with get_session() as session:
            result = await session.execute(
                select(Agent).where(
                    Agent.tenant_id == tenant_id,
                    Agent.agent_id == agent_id,
                )
            )
            agent = result.scalar_one_or_none()
            if agent is not None:
                agent.fleet_id = fleet_id
            return agent is not None

    async def agent_update_search_profile(
        self,
        agent_id_pk: object,
        *,
        tenant_id: str,
        search_profile: dict,
    ) -> None:
        """Update one tenant's agent search profile by primary key."""
        async with get_session() as session:
            await session.execute(
                sql_update(Agent)
                .where(
                    Agent.id == agent_id_pk,
                    Agent.tenant_id == tenant_id,
                )
                .values(search_profile=search_profile)
            )

    async def agent_reset_search_profile(
        self,
        agent_id_pk: object,
        *,
        tenant_id: str,
    ) -> None:
        """Clear one tenant's agent search profile by primary key."""
        async with get_session() as session:
            await session.execute(
                sql_update(Agent)
                .where(
                    Agent.id == agent_id_pk,
                    Agent.tenant_id == tenant_id,
                )
                .values(search_profile=None)
            )

    async def agent_backfill_from_memories(self) -> int:
        """Create agent rows for (tenant_id, agent_id) pairs in memories
        that don't have an agent row yet."""
        async with get_session() as session:
            result = await session.execute(
                text("""
                INSERT INTO agents (tenant_id, agent_id, fleet_id, trust_level)
                SELECT DISTINCT ON (m.tenant_id, m.agent_id)
                       m.tenant_id, m.agent_id,
                       m.fleet_id,
                       1
                FROM memories m
                WHERE m.deleted_at IS NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM agents a
                      WHERE a.tenant_id = m.tenant_id AND a.agent_id = m.agent_id
                  )
                ORDER BY m.tenant_id, m.agent_id, m.created_at ASC
                ON CONFLICT (tenant_id, agent_id) DO NOTHING
            """)
            )
            await session.flush()
            return result.rowcount  # type: ignore[attr-defined]

    # ══════════════════════════════════════════════════════════════════════
    #  DOCUMENTS
    # ══════════════════════════════════════════════════════════════════════

    async def document_upsert(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        data: dict,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        system: bool = False,
        force: bool = False,
        expected_status: Sequence[str | None] | None = None,
        expected_content_hash: str | None = None,
        expected_updated_at: str | None = None,
        session: AsyncSession | None = None,
    ) -> Document:
        """INSERT ... ON CONFLICT DO UPDATE. Returns the upserted Document.

        Collections whose name starts with ``_`` are system-managed
        (e.g. ``_keystones``); writes to them must pass ``system=True``.
        Public ``/documents`` endpoint never sets the flag, so callers
        that accidentally target a system collection get a clear
        ``ValueError`` instead of polluting governance state.

        C34 — the upsert is last-writer-wins over the whole ``data`` blob, so
        a caller that computes an empty or truncated payload destroys the
        stored document and gets a 200 for it. That is not hypothetical: on
        2026-08-27 a failed GET left a client file empty, the follow-up upsert
        of those 0 bytes replaced a 105KB shared checklist, and recovery meant
        reconstructing it by hand. ``_guard_document_shrink`` refuses a
        catastrophic shrink unless the caller passes ``force``.

        The check and the write share one transaction: the caller's when it
        passes ``session`` (a keystone write records its version in it).

        L-24 — ``expected_status`` lists the ``data.status`` values the stored
        document may hold for the write to land; ``None`` among them means it
        may also not exist yet. The skills inbox and Forge read a document,
        decide on its status, and write the whole of it back, so without this a
        status another writer set in between was silently replaced. The check
        is the write's own ``WHERE``, so nothing lands between them; a miss
        raises ``DocumentStatusChangedError`` and writes nothing.
        Review writes may also bind the stored content hash and row timestamp;
        these predicates require an existing document and share the UPDATE.
        """
        if collection.startswith("_") and not system:
            raise ValueError(f"Collection '{collection}' is system-managed; use the dedicated endpoint.")
        if session is None:
            async with get_session() as own:
                return await self.document_upsert(
                    tenant_id=tenant_id,
                    collection=collection,
                    doc_id=doc_id,
                    data=data,
                    fleet_id=fleet_id,
                    agent_id=agent_id,
                    system=system,
                    force=force,
                    expected_status=expected_status,
                    expected_content_hash=expected_content_hash,
                    expected_updated_at=expected_updated_at,
                    session=own,
                )
        if not force:
            await self._guard_document_shrink(session, tenant_id, collection, doc_id, data)
        new_values = {
            "data": data,
            "fleet_id": fleet_id,
            # ax-0917-m-14 — the upsert replaces the document, so
            # the author recorded is whoever wrote THIS version.
            # Keeping the original author would attribute someone
            # else's edit to the first writer.
            "agent_id": agent_id,
            "updated_at": datetime.now(UTC),
        }
        allowed = [status for status in expected_status or () if status is not None]
        status_matches = Document.data["status"].astext.in_(allowed)
        predicates = [status_matches] if expected_status is not None else []
        if expected_content_hash is not None:
            if not isinstance(expected_content_hash, str) or not expected_content_hash:
                raise ValueError("expected_content_hash must be a non-empty string")
            predicates.append(Document.data["content_hash"].astext == expected_content_hash)
        if expected_updated_at is not None:
            if not isinstance(expected_updated_at, str):
                raise ValueError("expected_updated_at must be an ISO timestamp")
            reviewed_at = datetime.fromisoformat(expected_updated_at)
            if reviewed_at.tzinfo is None:
                raise ValueError("expected_updated_at must include a timezone")
            predicates.append(Document.updated_at == reviewed_at)
        stmt: Any
        if (
            expected_content_hash is not None
            or expected_updated_at is not None
            or (expected_status is not None and None not in expected_status)
        ):
            # The document has to exist, so an upsert, which would insert it,
            # is the wrong statement.
            stmt = (
                sql_update(Document)
                .where(
                    Document.tenant_id == tenant_id,
                    Document.collection == collection,
                    Document.doc_id == doc_id,
                    *predicates,
                )
                .values(**new_values)
                .returning(Document)
                .execution_options(synchronize_session=False)
            )
        else:
            stmt = (
                pg_insert(Document)
                .values(
                    tenant_id=tenant_id,
                    fleet_id=fleet_id,
                    collection=collection,
                    doc_id=doc_id,
                    data=data,
                    agent_id=agent_id,
                )
                .on_conflict_do_update(
                    constraint="uq_documents_tenant_collection_doc",
                    set_=new_values,
                    where=None if expected_status is None else status_matches,
                )
                .returning(Document)
            )
        doc = (await session.execute(stmt)).scalar_one_or_none()
        if doc is None:
            raise DocumentStatusChangedError(
                f"document '{collection}/{doc_id}' is not in a status this write may replace "
                f"({list(expected_status or ())}); nothing was written. Reload it and decide again."
            )
        return doc

    # C34 — a replacement this much smaller than what is stored is treated as
    # a truncated payload, not an intentional edit. 10% keeps ordinary
    # rewrites (even aggressive pruning) working while catching the
    # empty/near-empty case that actually caused data loss.
    _SHRINK_RATIO = 0.10
    # Below this the absolute loss is small and the ratio gets noisy, so the
    # guard stays out of the way of genuinely tiny documents.
    _SHRINK_MIN_STORED_BYTES = 2048

    async def _guard_document_shrink(
        self, session: AsyncSession, tenant_id: str, collection: str, doc_id: str, data: dict
    ) -> None:
        """Refuse an upsert that would replace a substantial document with a
        near-empty one. Raises ``ValueError`` (surfaced as 400) naming both
        sizes and the override, so a caller who MEANT it can retry."""
        stored = (
            await session.execute(
                select(Document.data).where(
                    Document.tenant_id == tenant_id,
                    Document.collection == collection,
                    Document.doc_id == doc_id,
                )
            )
        ).scalar_one_or_none()
        if stored is None:
            return
        old_len = len(json.dumps(stored, ensure_ascii=False))
        if old_len < self._SHRINK_MIN_STORED_BYTES:
            return
        new_len = len(json.dumps(data, ensure_ascii=False))
        if new_len >= old_len * self._SHRINK_RATIO:
            return
        raise ValueError(
            f"refusing to shrink document '{collection}/{doc_id}' from {old_len} to {new_len} bytes "
            f"({new_len / old_len:.1%} of the stored size). A truncated payload from a failed read "
            f"looks exactly like this. Retry with force=true if the shrink is intended."
        )

    async def document_upsert_returning_xmax(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        data: dict,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        embedding: list[float] | None = None,
        system: bool = False,
        force: bool = False,
    ) -> tuple:
        """Upsert and return (id, created_at, updated_at, xmax) for MCP callers.

        ``embedding`` is opt-in — callers that skip it leave the column
        ``NULL`` and the doc won't participate in semantic search. Upsert
        always writes the embedding column, so passing ``None`` on a
        re-write will clear a previously-indexed doc (intentional — the
        caller chose not to index this version).

        Mirrors ``document_upsert``'s system-collection guard: writes to
        ``_``-prefixed (system-managed, e.g. ``_keystones``) collections
        require ``system=True``, so the public endpoint can't reach them.
        """
        if collection.startswith("_") and not system:
            raise ValueError(f"Collection '{collection}' is system-managed; use the dedicated endpoint.")
        # C34 — same catastrophic-shrink guard as ``document_upsert``. This is
        # the path INDEXED documents take (the one the 2026-08-27 data loss
        # actually went through), so guarding only the sibling would have
        # missed the real incident.
        async with get_session() as session:
            if not force:
                await self._guard_document_shrink(session, tenant_id, collection, doc_id, data)
            stmt = (
                pg_insert(Document)
                .values(
                    tenant_id=tenant_id,
                    fleet_id=fleet_id,
                    collection=collection,
                    doc_id=doc_id,
                    data=data,
                    agent_id=agent_id,
                    embedding=embedding,
                )
                .on_conflict_do_update(
                    constraint="uq_documents_tenant_collection_doc",
                    set_={
                        "data": data,
                        "fleet_id": fleet_id,
                        "agent_id": agent_id,
                        "embedding": embedding,
                        "updated_at": text("now()"),
                    },
                )
                .returning(Document.id, Document.created_at, Document.updated_at, text("xmax"))
            )
            result = await session.execute(stmt)
            return result.one()  # type: ignore[return-value]

    async def document_list_collections(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
    ) -> list[tuple[str, int]]:
        """Enumerate collections a tenant has written to, with per-collection
        document counts.

        Returns rows of ``(collection, count)`` sorted alphabetically by
        collection name. If ``fleet_id`` is supplied, only documents matching
        that fleet are counted; otherwise counts span every fleet within the
        tenant.

        ``readable_tenant_ids`` widens to ``ANY($readable)`` — counts then
        span every collection across the readable set (collections with the
        same name across multiple tenants merge into one row).
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        stmt = (
            select(Document.collection, func.count().label("count"))
            .where(tenant_pred)
            .group_by(Document.collection)
            .order_by(Document.collection)
        )
        if fleet_id:
            stmt = stmt.where(_document_fleet_clause(None, fleet_id))
        async with get_read_session() as session:
            result = await session.execute(stmt)
            # Positional access: ``row.count`` resolves to ``Row.count()`` (the
            # tuple method) under the type checker; index by position instead.
            return [(row[0], int(row[1])) for row in result.all()]

    async def document_count_in_collection(
        self,
        *,
        tenant_id: str,
        collection: str,
        status: str | None = None,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
    ) -> int:
        """Count documents in one collection, optionally filtered by a
        ``data->>'status'`` value.

        Backs the MCP ``list_collections`` skills active-only count correction
        (the server-owned active-only gate): an opted-in tenant's listing must
        not advertise non-active skills in the count. ``readable_tenant_ids``
        widens to ``ANY($readable)`` over the same scope the listing used.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        stmt = (
            select(func.count()).select_from(Document).where(tenant_pred, Document.collection == collection)
        )
        if status is not None:
            stmt = stmt.where(Document.data["status"].astext == status)
        if fleet_id:
            stmt = stmt.where(_document_fleet_clause(collection, fleet_id))
        async with get_read_session() as session:
            return int((await session.execute(stmt)).scalar_one())

    async def document_search(
        self,
        *,
        tenant_id: str,
        query_embedding: list[float],
        collection: str | None = None,
        top_k: int = 5,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
        status: str | None = None,
    ) -> list[tuple[Document, float]]:
        """Semantic search over docs — scoped or cross-collection.

        If ``collection`` is supplied, search is restricted to that
        collection (narrow / strategy 1). If ``collection`` is ``None``,
        search spans every collection in the tenant (broad / strategy 2).
        Only rows with ``embedding IS NOT NULL`` are considered.

        ``readable_tenant_ids`` widens to ``ANY($readable)`` — semantic
        search then spans every document across the readable set, sorted
        by global cosine distance.

        ``status`` (optional) adds a ``data->>'status' = :status``
        equality filter. Returns ``(Document, similarity)`` pairs where
        ``similarity = 1 - cosine_distance``.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        distance = Document.embedding.cosine_distance(query_embedding)
        nearest = (
            select(Document.id, distance.label("distance"))
            .where(
                tenant_pred,
                Document.embedding.is_not(None),
            )
            .order_by(distance)
            .limit(max(top_k, 1))
        )
        if collection is not None:
            nearest = nearest.where(Document.collection == collection)
        if fleet_id:
            nearest = nearest.where(_document_fleet_clause(collection, fleet_id))
        if status is not None:
            nearest = nearest.where(Document.data["status"].astext == status)
        # Re-sorted outside the scan; see ``_scan_past_other_tenants``.
        found = nearest.subquery()
        stmt = (
            select(Document, found.c.distance)
            .join(found, Document.id == found.c.id)
            .order_by(found.c.distance)
        )
        async with get_read_session() as session:
            await _scan_past_other_tenants(session)
            result = await session.execute(stmt)
            return [(row.Document, 1.0 - float(row.distance)) for row in result.all()]

    async def document_get_by_doc_id(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        readable_tenant_ids: list[str] | None = None,
    ) -> Document | None:
        """Fetch one document by (tenant, collection, doc_id).

        ``readable_tenant_ids`` widens the tenant predicate to
        ``ANY($readable)`` so cross-tenant credentials can read docs from
        sibling tenants; ``tenant_id`` stays the binding/home tenant.
        Mirrors core-api ``document_repository.get_by_doc_id``.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        async with get_session() as session:
            stmt = select(Document).where(
                tenant_pred,
                Document.collection == collection,
                Document.doc_id == doc_id,
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def document_get_by_pk(
        self,
        *,
        tenant_id: str,
        doc_pk: UUID,
        readable_tenant_ids: list[str] | None = None,
    ) -> Document | None:
        """Fetch one document by its PRIMARY KEY.

        ax-0917-h-07. ``POST /documents`` returns BOTH ``id`` (this primary
        key) and ``doc_id`` (the caller's own key), and an agent that stores
        the returned ``id`` — the conventional thing to keep — could not read
        its own document back: the only lookup was by (tenant, collection,
        doc_id), so the UUID 404'd.

        Tenant scoping is identical to ``document_get_by_doc_id``: a primary
        key is globally unique, so WITHOUT the predicate this would be a
        cross-tenant read for anyone who learned an id. ``collection`` is not
        part of the lookup because the pk already identifies the row — the
        caller still passes one, and the route checks it matches rather than
        silently returning a document from a different collection.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        async with get_session() as session:
            stmt = select(Document).where(tenant_pred, Document.id == doc_pk)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def document_count_unindexed(
        self,
        *,
        tenant_id: str,
        collection: str | None = None,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
    ) -> int:
        """Documents in scope that vector search CANNOT see.

        ax-0917-h-08. ``document_search`` filters ``embedding IS NOT NULL``,
        and a document only gets an embedding when its write resolved an
        embed source (``data["summary"]``, or ``description`` for skills).
        Everything else is stored UNINDEXED and is permanently invisible to
        search — which is correct by design but indistinguishable, from the
        caller's side, from "your query matched nothing".

        This counts the difference so the two can be told apart. Same scope
        predicates as the search itself, so the number answers the question
        the caller actually asked.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        stmt = select(func.count(Document.id)).where(
            tenant_pred,
            Document.embedding.is_(None),
        )
        if collection is not None:
            stmt = stmt.where(Document.collection == collection)
        if fleet_id:
            stmt = stmt.where(_document_fleet_clause(collection, fleet_id))
        async with get_read_session() as session:
            return int((await session.execute(stmt)).scalar_one() or 0)

    async def document_query(
        self,
        *,
        tenant_id: str,
        collection: str,
        fleet_id: str | None = None,
        where: dict | None = None,
        order_by: str | None = None,
        order: str = "asc",
        limit: int = 20,
        offset: int = 0,
        readable_tenant_ids: list[str] | None = None,
    ) -> list[Document]:
        """Query documents with optional JSONB field-equality filters.

        ``readable_tenant_ids`` widens ``tenant_id`` to ``ANY($readable)``
        for cross-tenant credentials. Mirrors core-api
        ``document_repository.query``.
        """
        tenant_pred: ColumnElement[bool]
        if readable_tenant_ids:
            tenant_pred = Document.tenant_id.in_(readable_tenant_ids)
        else:
            tenant_pred = Document.tenant_id == tenant_id
        async with get_session() as session:
            stmt = select(Document).where(
                tenant_pred,
                Document.collection == collection,
            )
            if fleet_id:
                stmt = stmt.where(_document_fleet_clause(collection, fleet_id))

            for key, value in (where or {}).items():
                if isinstance(value, bool):
                    stmt = stmt.where(Document.data[key].as_boolean() == value)
                elif isinstance(value, (int, float)):
                    stmt = stmt.where(Document.data[key].as_float() == value)
                else:
                    stmt = stmt.where(Document.data[key].astext == str(value))

            if order_by:
                col = Document.data[order_by].astext
                stmt = stmt.order_by(col.desc() if order == "desc" else col.asc())
            else:
                stmt = stmt.order_by(Document.updated_at.desc())

            stmt = stmt.offset(offset).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def document_list_by_collection(
        self,
        *,
        tenant_id: str,
        collection: str,
        fleet_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Document]:
        async with get_session() as session:
            stmt = select(Document).where(
                Document.tenant_id == tenant_id,
                Document.collection == collection,
            )
            if fleet_id:
                stmt = stmt.where(_document_fleet_clause(collection, fleet_id))
            stmt = stmt.order_by(Document.updated_at.desc()).offset(offset).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def document_delete_by_doc_id(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        system: bool = False,
        require_status: str | None = None,
        session: AsyncSession | None = None,
    ) -> UUID | None:
        """Delete by (tenant_id, collection, doc_id). Returns the deleted id or None.

        Mirrors the ``system`` guard on ``document_upsert`` — deletes against
        system-managed collections (``_``-prefixed) require ``system=True``.

        ``require_status`` (optional) folds a ``data->>'status' = :status``
        guard directly into the DELETE's WHERE so the check and the delete are
        a single atomic statement — no TOCTOU window. Backs the MCP skills
        active-only delete gate: a non-matching (or missing) doc deletes zero
        rows and returns ``None``, indistinguishable from a missing one (no
        existence leak). Home-tenant scoped (deletes never span readable
        tenants).

        ``session``: delete inside the caller's transaction, as
        ``document_upsert``.
        """
        if collection.startswith("_") and not system:
            raise ValueError(f"Collection '{collection}' is system-managed; use the dedicated endpoint.")
        if session is None:
            async with get_session() as own:
                return await self.document_delete_by_doc_id(
                    tenant_id=tenant_id,
                    collection=collection,
                    doc_id=doc_id,
                    system=system,
                    require_status=require_status,
                    session=own,
                )
        base = delete(Document).where(
            Document.tenant_id == tenant_id,
            Document.collection == collection,
            Document.doc_id == doc_id,
        )
        if require_status is not None:
            base = base.where(Document.data["status"].astext == require_status)
        return (await session.execute(base.returning(Document.id))).scalar_one_or_none()

    async def document_update_status(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        new_status: str,
        expected_status: str,
    ) -> bool:
        """Conditional (CAS) status flip on one document's ``data`` jsonb.

        Ports ``skill_promoter.make_db_status_updater._update`` verbatim:
        narrows the UPDATE on the EXPECTED source status so a concurrent
        writer that already transitioned the row matches zero rows. Stamps
        ``<new_status>_at`` alongside the status flip (mirroring
        ``routes/skills_inbox._persist_status_transition``) so a worker-driven
        promotion leaves a ``staged_at`` / ``active_at`` timestamp the
        "promoted age" queries rely on.

        Returns ``True`` when a row matched and was updated, ``False`` when
        the CAS missed (no row with ``data->>'status' = expected_status``).
        The route translates ``False`` to a 404 so core-api raises
        ``AlreadyTransitionedError``.
        """
        at_key = f"{new_status}_at"
        now_iso = datetime.now(UTC).isoformat(timespec="seconds")
        async with get_session() as session:
            result = await session.execute(
                text(
                    """
                    UPDATE documents
                    SET data = jsonb_set(
                                   jsonb_set(data::jsonb, '{status}', to_jsonb(CAST(:new_status AS text))),
                                   ARRAY[:at_key],
                                   to_jsonb(CAST(:now_iso AS text))
                               )::json
                    WHERE tenant_id = :tenant_id
                      AND collection = :collection
                      AND doc_id     = :doc_id
                      AND (data->>'status') = :expected_status
                    RETURNING doc_id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "collection": collection,
                    "doc_id": doc_id,
                    "new_status": new_status,
                    "expected_status": expected_status,
                    "at_key": at_key,
                    "now_iso": now_iso,
                },
            )
            return result.fetchone() is not None

    # ══════════════════════════════════════════════════════════════════════
    #  SKILL FACTORY — forge poison, session traces, outcome-signal reads
    #  (Fix 2 Ph5a)
    # ══════════════════════════════════════════════════════════════════════
    #
    # These port the raw PG SQL from the core-api skill-factory pipeline
    # (services/forge/poison.py, services/session_trace.py,
    # services/outcome_inference/*) VERBATIM — DISTINCT ON, the self-join on
    # supersedes_id, the 3-arm fleet predicate, INTERVAL '1 day' * cooloff_days,
    # ANY(CAST(:ids AS uuid[])), ON CONFLICT ... DO UPDATE, RETURNING. Each
    # takes an explicit tenant_id (+ fleet/window/params); there are no RLS
    # GUCs server-side.

    async def forge_write_rejected_fingerprint(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        cluster_fingerprint: str,
        rejected_by_agent: str,
        cooloff_days: int,
        reason: str | None = None,
    ) -> str:
        """Insert one ``forge_rejected_fingerprints`` row; return its id.

        Ports ``forge/poison.write_rejected_fingerprint`` verbatim. The
        ValueError guards (empty fingerprint / cooloff_days < 1) stay on the
        core-api side so the existing route's 422 contract is unchanged; this
        method trusts its inputs.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    text(
                        """
                        INSERT INTO forge_rejected_fingerprints
                            (tenant_id, fleet_id, cluster_fingerprint,
                             rejected_by_agent, cooloff_days, reason)
                        VALUES
                            (:tenant_id, :fleet_id, :cluster_fingerprint,
                             :rejected_by_agent, :cooloff_days, :reason)
                        RETURNING id::text AS id
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "cluster_fingerprint": cluster_fingerprint,
                        "rejected_by_agent": rejected_by_agent,
                        "cooloff_days": cooloff_days,
                        "reason": reason,
                    },
                )
            ).fetchone()
            return row.id if row else "unknown"

    async def forge_is_fingerprint_poisoned(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        cluster_fingerprint: str,
    ) -> bool:
        """Return True iff a live cooloff row exists for this (tenant, fleet,
        fp) triple. Ports ``forge/poison.is_fingerprint_poisoned`` verbatim,
        including the 3-arm fleet predicate and the
        ``rejected_at + (interval '1 day' * cooloff_days) > now()`` window.

        Reads the PRIMARY (``get_session``), not a replica: this is a write-path
        guard — the forge tick gates candidate creation on it, so it must see a
        just-committed rejection. A replica-lag miss would let a freshly rejected
        cluster be re-proposed. Mirrors ``memory_find_by_content_hash``; the pure
        analytics reads below stay on the replica.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    text(
                        """
                        SELECT 1
                        FROM forge_rejected_fingerprints
                        WHERE tenant_id = :tenant_id
                          AND cluster_fingerprint = :cluster_fingerprint
                          AND (
                              fleet_id IS NULL
                              OR CAST(:fleet_id AS text) IS NULL
                              OR fleet_id = :fleet_id
                          )
                          AND rejected_at + (interval '1 day' * cooloff_days) > now()
                        LIMIT 1
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "cluster_fingerprint": cluster_fingerprint,
                    },
                )
            ).fetchone()
            return row is not None

    async def session_traces_upsert(self, *, tenant_id: str, traces: list[dict]) -> None:
        """Batch-upsert ``session_traces`` rows keyed by
        ``(tenant_id, run_id, agent_id)``. Ports
        ``session_trace._upsert_session_traces`` verbatim (one statement per
        row, jsonb-cast binds). Every trace's ``tenant_id`` is forced to the
        batch-level ``tenant_id`` so a caller can't smuggle a foreign tenant
        into the batch.
        """
        if not traces:
            return
        sql = """
            INSERT INTO session_traces (
                tenant_id, fleet_id, run_id, agent_id,
                outcome_label, memory_ids, entity_ids,
                signals_summary, goal_phrase, started_at, ended_at
            )
            VALUES (
                :tenant_id, :fleet_id, :run_id, :agent_id,
                :outcome_label,
                CAST(:memory_ids AS jsonb), CAST(:entity_ids AS jsonb),
                CAST(:signals_summary AS jsonb), :goal_phrase,
                :started_at, :ended_at
            )
            ON CONFLICT (tenant_id, run_id, agent_id) DO UPDATE SET
                fleet_id         = EXCLUDED.fleet_id,
                outcome_label    = EXCLUDED.outcome_label,
                memory_ids       = EXCLUDED.memory_ids,
                entity_ids       = EXCLUDED.entity_ids,
                signals_summary  = EXCLUDED.signals_summary,
                goal_phrase      = EXCLUDED.goal_phrase,
                started_at       = EXCLUDED.started_at,
                ended_at         = EXCLUDED.ended_at
        """
        async with get_session() as session:
            for trace in traces:
                bind = {
                    "tenant_id": tenant_id,
                    "fleet_id": trace.get("fleet_id"),
                    "run_id": trace["run_id"],
                    "agent_id": trace["agent_id"],
                    "outcome_label": trace["outcome_label"],
                    # JSONB params need to be JSON strings for asyncpg. The
                    # caller may hand either a python object or a pre-dumped
                    # string; normalise to a string here.
                    "memory_ids": _as_json_str(trace.get("memory_ids", [])),
                    "entity_ids": _as_json_str(trace.get("entity_ids", [])),
                    "signals_summary": _as_json_str(trace.get("signals_summary", {})),
                    "goal_phrase": trace.get("goal_phrase"),
                    "started_at": _coerce_dt(trace["started_at"]),
                    "ended_at": _coerce_dt(trace["ended_at"]),
                }
                await session.execute(text(sql), bind)

    async def session_memories_in_window(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
    ) -> list[dict]:
        """Return run-scoped memories in the window for trace enumeration.

        Ports ``session_trace._query_memories_in_window`` verbatim. Rows
        carry ``memory_id, run_id, agent_id, fleet_id, created_at``; the
        builder groups them by ``(run_id, agent_id)``.

        Forge distils these traces into skill candidates any credential of
        the tenant can read, so only shared rows (``_FORGE_CORPUS_ROWS``).
        """
        sql = f"""
            SELECT
                m.id           AS memory_id,
                m.run_id       AS run_id,
                m.agent_id     AS agent_id,
                m.fleet_id     AS fleet_id,
                m.created_at   AS created_at
            FROM memories AS m
            WHERE m.tenant_id = :tenant_id
              AND m.created_at >= :w_start
              AND m.created_at <  :w_end
              AND m.run_id IS NOT NULL
              AND (CAST(:fleet_id AS text) IS NULL OR m.fleet_id = :fleet_id OR m.fleet_id IS NULL)
              AND {_FORGE_CORPUS_ROWS.format(m="m")}
            ORDER BY m.run_id, m.agent_id, m.created_at ASC
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(sql),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "w_start": window_start,
                        "w_end": window_end,
                        "shared_visibilities": list(_SHARED_VISIBILITIES),
                    },
                )
            ).fetchall()
        return [
            {
                "memory_id": str(r.memory_id),
                "run_id": r.run_id,
                "agent_id": r.agent_id,
                "fleet_id": r.fleet_id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    async def memory_entity_links_batch(self, *, tenant_id: str, memory_ids: list[str]) -> list[dict]:
        """Return ``(memory_id, entity_id)`` pairs for a batch of memory ids.

        Ports ``session_trace._query_entity_ids_for_memories`` — casts the
        PARAMETER to ``uuid[]`` (NOT the column to text) so the index on
        ``memory_entity_links.memory_id`` stays eligible. Scoped to
        ``tenant_id`` via a join on ``memories`` (the link table has no
        tenant column) so the HTTP boundary can't return another tenant's
        links for a smuggled id. Empty input → empty list (no query issued).
        """
        if not memory_ids:
            return []
        sql = """
            SELECT mel.memory_id::text AS memory_id, mel.entity_id::text AS entity_id
            FROM memory_entity_links AS mel
            JOIN memories AS m ON m.id = mel.memory_id AND m.tenant_id = :tenant_id
            WHERE mel.memory_id = ANY(CAST(:memory_ids AS uuid[]))
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(text(sql), {"tenant_id": tenant_id, "memory_ids": list(memory_ids)})
            ).fetchall()
        return [{"memory_id": r.memory_id, "entity_id": r.entity_id} for r in rows]

    async def memory_content_by_ids(self, *, tenant_id: str, memory_ids: list[str]) -> list[dict]:
        """Bulk-load ``(id, content)`` by memory id. Ports
        ``forge/cron_handler._make_memory_fetcher._fetch`` — the param-cast
        (text[] → uuid[]) preserves the btree index on ``memories.id``.
        Scoped to ``tenant_id`` so the HTTP boundary can't return another
        tenant's content for a smuggled id. Empty input → empty list.

        Only shared rows (``_FORGE_CORPUS_ROWS``): a trace may list a member
        that was made private, deleted or held after it was built, and its id
        is simply absent from the result.
        """
        if not memory_ids:
            return []
        sql = (
            "SELECT id::text AS id, content FROM memories "
            "WHERE id = ANY(CAST(:ids AS uuid[])) AND tenant_id = :tenant_id "
            f"AND {_FORGE_CORPUS_ROWS.format(m='memories')}"
        )
        params = {
            "ids": list(memory_ids),
            "tenant_id": tenant_id,
            "shared_visibilities": list(_SHARED_VISIBILITIES),
        }
        async with get_read_session() as session:
            rows = (await session.execute(text(sql), params)).fetchall()
        return [{"id": r.id, "content": r.content if r.content is not None else ""} for r in rows]

    async def outcome_contradiction_signals(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
        contradicted_statuses: list[str],
        run_id: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        """Contradicted memories whose status flip falls in the window.

        Ports ``outcome_inference/contradictions.extract`` (``status =
        ANY(:contradicted_statuses)`` + a window on the status-transition
        time).

        09/02 M-55: the ``status_changed_at`` column the previous note called
        for has landed (migration 045), so the window is on the status
        TRANSITION time — the event this signal is actually about.

        Before it, this windowed on ``created_at``, which meant a memory
        written weeks ago and contradicted TODAY fell outside the current scan
        window and its failure evidence was dropped. Silently: "no rows" and
        "no contradictions" are the same answer to the caller, so the signal
        under-reported without ever erroring.

        ``COALESCE(m.status_changed_at, m.created_at)`` because the column is
        NULL on every row written before 045 and is deliberately NOT
        backfilled — there is no source of truth for when a historical row's
        status changed, and inventing one would fabricate evidence. The
        fallback reproduces the old behaviour exactly for those rows.
        """
        sql = """
            SELECT
                m.id          AS memory_id,
                m.run_id      AS run_id,
                m.agent_id    AS agent_id,
                m.status      AS status,
                COALESCE(m.status_changed_at, m.created_at) AS observed_at
            FROM memories AS m
            WHERE m.tenant_id = :tenant_id
              AND m.status = ANY(CAST(:contradicted_statuses AS text[]))
              AND COALESCE(m.status_changed_at, m.created_at) >= :w_start
              AND COALESCE(m.status_changed_at, m.created_at) <  :w_end
              AND (CAST(:fleet_id AS text) IS NULL OR m.fleet_id = :fleet_id OR m.fleet_id IS NULL)
              AND (CAST(:run_id AS text) IS NULL OR m.run_id   = :run_id)
              AND (CAST(:agent_id AS text) IS NULL OR m.agent_id = :agent_id)
              AND m.run_id IS NOT NULL
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(sql),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "w_start": window_start,
                        "w_end": window_end,
                        "run_id": run_id,
                        "agent_id": agent_id,
                        "contradicted_statuses": list(contradicted_statuses),
                    },
                )
            ).fetchall()
        return [
            {
                "memory_id": str(r.memory_id),
                "run_id": r.run_id,
                "agent_id": r.agent_id,
                "status": r.status,
                "observed_at": r.observed_at.isoformat() if r.observed_at else None,
            }
            for r in rows
        ]

    async def outcome_supersession_signals(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
        run_id: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        """Memories superseded within the window (self-join on
        ``supersedes_id``). Ports ``outcome_inference/supersessions.extract``
        SQL verbatim, including the cross-fleet isolation predicate on the
        OLD memory.
        """
        sql = """
            SELECT
                old_mem.id           AS superseded_id,
                old_mem.run_id       AS run_id,
                old_mem.agent_id     AS agent_id,
                new_mem.id           AS by_id,
                new_mem.created_at   AS observed_at
            FROM memories AS new_mem
            JOIN memories AS old_mem
              ON old_mem.id = new_mem.supersedes_id
             AND old_mem.tenant_id = new_mem.tenant_id
            WHERE new_mem.tenant_id = :tenant_id
              AND new_mem.created_at >= :w_start
              AND new_mem.created_at <  :w_end
              AND (CAST(:fleet_id AS text) IS NULL OR new_mem.fleet_id  = :fleet_id  OR new_mem.fleet_id IS NULL)
              AND (CAST(:fleet_id AS text) IS NULL OR old_mem.fleet_id  = :fleet_id  OR old_mem.fleet_id IS NULL)
              AND (CAST(:run_id AS text) IS NULL OR old_mem.run_id    = :run_id)
              AND (CAST(:agent_id AS text) IS NULL OR old_mem.agent_id  = :agent_id)
              AND old_mem.run_id IS NOT NULL
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(sql),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "w_start": window_start,
                        "w_end": window_end,
                        "run_id": run_id,
                        "agent_id": agent_id,
                    },
                )
            ).fetchall()
        return [
            {
                "superseded_id": str(r.superseded_id),
                "run_id": r.run_id,
                "agent_id": r.agent_id,
                "by_id": str(r.by_id),
                "observed_at": r.observed_at.isoformat() if r.observed_at else None,
            }
            for r in rows
        ]

    async def outcome_cross_agent_reuse_signals(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
        threshold: int,
        run_id: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        """Load-bearing memories (``recall_count >= threshold``) authored in
        the window. Ports ``outcome_inference/cross_agent_reuse.extract`` SQL
        verbatim.
        """
        sql = """
            SELECT
                m.id           AS memory_id,
                m.run_id       AS run_id,
                m.agent_id     AS agent_id,
                m.recall_count AS recall_count,
                m.last_recalled_at AS observed_at
            FROM memories AS m
            WHERE m.tenant_id = :tenant_id
              AND m.recall_count >= :threshold
              AND m.created_at >= :w_start
              AND m.created_at <  :w_end
              AND m.run_id IS NOT NULL
              AND (CAST(:fleet_id AS text) IS NULL OR m.fleet_id = :fleet_id OR m.fleet_id IS NULL)
              AND (CAST(:run_id AS text) IS NULL OR m.run_id   = :run_id)
              AND (CAST(:agent_id AS text) IS NULL OR m.agent_id = :agent_id)
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(sql),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "w_start": window_start,
                        "w_end": window_end,
                        "run_id": run_id,
                        "agent_id": agent_id,
                        "threshold": threshold,
                    },
                )
            ).fetchall()
        return [
            {
                "memory_id": str(r.memory_id),
                "run_id": r.run_id,
                "agent_id": r.agent_id,
                "recall_count": r.recall_count,
                "observed_at": r.observed_at.isoformat() if r.observed_at else None,
            }
            for r in rows
        ]

    async def outcome_terminal_memory_signals(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
        run_id: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        """The LAST memory of each session in the window (``DISTINCT ON
        (run_id, agent_id) ... ORDER BY run_id, agent_id, created_at DESC``).
        Ports ``outcome_inference/terminal_memory.extract`` SQL verbatim; the
        keyword classifier stays on the core-api side.
        """
        sql = """
            SELECT DISTINCT ON (m.run_id, m.agent_id)
                m.id          AS memory_id,
                m.run_id      AS run_id,
                m.agent_id    AS agent_id,
                m.content     AS content,
                m.created_at  AS observed_at
            FROM memories AS m
            WHERE m.tenant_id = :tenant_id
              AND m.created_at >= :w_start
              AND m.created_at <  :w_end
              AND m.run_id IS NOT NULL
              AND (CAST(:fleet_id AS text) IS NULL OR m.fleet_id = :fleet_id OR m.fleet_id IS NULL)
              AND (CAST(:run_id AS text) IS NULL OR m.run_id   = :run_id)
              AND (CAST(:agent_id AS text) IS NULL OR m.agent_id = :agent_id)
            ORDER BY m.run_id, m.agent_id, m.created_at DESC
        """
        async with get_read_session() as session:
            rows = (
                await session.execute(
                    text(sql),
                    {
                        "tenant_id": tenant_id,
                        "fleet_id": fleet_id,
                        "w_start": window_start,
                        "w_end": window_end,
                        "run_id": run_id,
                        "agent_id": agent_id,
                    },
                )
            ).fetchall()
        return [
            {
                "memory_id": str(r.memory_id),
                "run_id": r.run_id,
                "agent_id": r.agent_id,
                "content": r.content,
                "observed_at": r.observed_at.isoformat() if r.observed_at else None,
            }
            for r in rows
        ]

    # ══════════════════════════════════════════════════════════════════════
    #  INSIGHTS — analytic memory reads + supersede/restore writes
    #  (Fix 2 Ph5b)
    # ══════════════════════════════════════════════════════════════════════
    #
    # These port the SQLAlchemy ORM queries from the core-api insights service
    # (services/insights_service.py ``_query_*`` + ``_persist_findings``) and
    # the lifecycle_audit ``insights()`` activity gate VERBATIM. The 6 analytic
    # READS use ``select(Memory)`` (sidesteps the asyncpg array-cast risk and
    # matches ``memory_find_successors``); the supersede/restore UPDATEs use
    # raw ``text()`` with ``ANY(CAST(:ids AS uuid[]))`` where it's natural.
    #
    # The ``scope`` argument reconstructs ``_scope_filters``: base
    # ``tenant_id == :tid AND deleted_at IS NULL``; scope='agent' adds
    # ``agent_id == :aid`` (+ fleet when given); scope='fleet' adds
    # ``fleet_id == :fid``; scope='all' adds nothing. Every read also excludes
    # ``memory_type != 'insight'`` (feedback-loop guard). Each takes an explicit
    # ``tenant_id`` — there are no RLS GUCs server-side. Rows are returned as
    # plain dicts in the ``_rows_to_dicts`` shape the core-api prompt formatter
    # expects (NO embedding) except for discover-sample, which includes the
    # embedding (client-side k-means).

    # Content-free reasoning artifact: an episode whose content is an empty
    # thinking block carrying only an encrypted signature —
    # ``[{"type":"thinking","thinking":"","thinkingSignature":"..."}]``.
    # There is nothing for the insights LLM to analyze in these rows, yet they
    # embed near-identically and so form the tightest clusters discover can
    # find (measured on the eToro fleet: 4.3% of 30-day episodes but 23.9% of
    # all insight citations). Excluded from EVERY insights read via
    # ``_insights_scope_filters``; the rows themselves are untouched and stay
    # recallable — this is an insights-input filter, not a lifecycle change.
    _INSIGHTS_OPAQUE_CONTENT_PREFIX = '[{"type":"thinking","thinking":""%'

    @staticmethod
    def _insights_scope_filters(tenant_id: str, fleet_id: str | None, agent_id: str, scope: str) -> list:
        """Reconstruct ``insights_service._scope_filters`` ORM WHERE clauses,
        plus the opaque-payload noise guard (see
        ``_INSIGHTS_OPAQUE_CONTENT_PREFIX``) that applies to all 6 analytic
        reads — including contradictions/divergence, since a row with no
        readable content can't evidence anything."""
        base = [
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
            Memory.content.notlike(PostgresService._INSIGHTS_OPAQUE_CONTENT_PREFIX),
            # The same visibility rule every read path applies: team and org
            # rows, plus the caller's own private rows. Insights put row
            # content into an LLM prompt and persist the findings team- or
            # org-wide, so another agent's ``scope_agent`` rows must never be
            # in the corpus, whatever the scope.
            _visibility_scope_clause(agent_id),
        ]
        if scope == "agent":
            base.append(Memory.agent_id == agent_id)
            if fleet_id:
                base.append(Memory.fleet_id == fleet_id)
        elif scope == "fleet":
            if not fleet_id:
                raise ValueError("fleet_id is required when scope is 'fleet'")
            base.append(Memory.fleet_id == fleet_id)
        # scope == "all": tenant-wide, no additional filters
        return base

    @staticmethod
    def _insights_rows_to_dicts(rows, *, include_embedding: bool = False) -> list[dict]:
        """Port ``insights_service._rows_to_dicts`` (NO embedding) so the
        core-api prompt formatter consumes the same dict shape it did when it
        held the rows directly. ``include_embedding`` adds the raw vector for
        the discover-sample path (client-side k-means)."""
        out: list[dict] = []
        for r in rows:
            d = {
                "id": str(r.id),
                "memory_type": r.memory_type,
                "title": r.title or "",
                "content": r.content,
                "weight": r.weight,
                "agent_id": r.agent_id,
                "fleet_id": r.fleet_id,
                # Where the row is seen and, for a row the platform derived, the
                # source trust it recorded: core-api gives a run's insights the
                # narrowest home and the lowest trust among the rows it read.
                "visibility": r.visibility,
                "is_inferred": bool(r.is_inferred),
                "source_trust": (
                    ((r.metadata_ or {}).get(_SYSTEM_NAMESPACE) or {}).get("source_trust")
                    if r.is_inferred
                    else None
                ),
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "status": r.status,
                "recall_count": r.recall_count or 0,
                "last_recalled_at": r.last_recalled_at.isoformat() if r.last_recalled_at else None,
                "supersedes_id": str(r.supersedes_id) if r.supersedes_id else None,
                "subject_entity_id": str(r.subject_entity_id) if r.subject_entity_id else None,
                "object_value": r.object_value,
                "ts_valid_start": r.ts_valid_start.isoformat() if r.ts_valid_start else None,
            }
            if include_embedding:
                # pgvector returns a numpy-ish sequence; normalise to a plain
                # list of floats so it JSON-serialises over the HTTP boundary.
                emb = r.embedding
                d["embedding"] = [float(x) for x in emb] if emb is not None else None
            out.append(d)
        return out

    @staticmethod
    def _insights_dedup_stmt(filters: list, order_by, limit: int, *, keep_embedding: bool = False):
        """Build a one-exemplar-per-exact-title select for the theme-finding
        insight reads (patterns / stale / failures / discover-sample).

        Routine operations on a busy fleet repeat the same episode title
        hundreds of times per window (heartbeats, polling loops, bastion
        sessions...). Feeding every instance to the insights LLM makes the
        sample one giant echo — measured on the eToro fleet, "newest 200"
        spanned under a day and ~1/3 of insight citations were repetition
        noise. Collapsing to the NEWEST row per title keeps every distinct
        activity discoverable while the ``dup_count`` / ``first_seen`` window
        annotations preserve the frequency-and-duration signal the dropped
        copies carried (rendered by the core-api prompt formatter as
        "[repeats: Nx, first seen: date]").

        Deliberately NOT used by contradictions/divergence: same-titled rows
        that disagree are precisely the evidence those modes exist to find.

        Correctness notes:
        - NULL/empty titles must not collapse into one exemplar — the dedup
          key falls back to the row id, so untitled rows all survive.
        - ``dup_count``/``first_seen`` are computed over the FILTERED set
          (the window functions run after ``filters``), so the annotation
          means "N matching rows in this window", not "N rows ever".
        - Exemplar choice is newest-by-created_at (id-desc tiebreak for
          determinism); the caller's ``order_by`` is applied AFTER the join,
          so each mode keeps its own result ordering. ``order_by`` may be a
          callable receiving the inner subquery, for modes whose ordering
          needs the window annotations themselves (failures sorts by
          ``inner.c.dup_count`` so high-frequency patterns aren't cut by
          LIMIT below one-off rows).
        - The rows leave out their vectors (L-194); ``keep_embedding`` keeps
          the embedding for discover-sample, the one read that returns it.
        """
        dedup_key = func.coalesce(func.nullif(Memory.title, ""), cast(Memory.id, String))
        inner = (
            select(
                Memory.id.label("mid"),
                func.row_number()
                .over(partition_by=dedup_key, order_by=(Memory.created_at.desc(), Memory.id.desc()))
                .label("rn"),
                func.count().over(partition_by=dedup_key).label("dup_count"),
                func.min(Memory.created_at).over(partition_by=dedup_key).label("first_seen"),
            )
            .where(*filters)
            .subquery()
        )
        order_cols = order_by(inner) if callable(order_by) else order_by
        return (
            select(Memory, inner.c.dup_count, inner.c.first_seen)
            .join(inner, Memory.id == inner.c.mid)
            .where(inner.c.rn == 1)
            .order_by(*order_cols)
            .limit(limit)
            .options(*_without_vectors(keep_embedding=keep_embedding))
        )

    def _insights_annotated_rows_to_dicts(self, rows, *, include_embedding: bool = False) -> list[dict]:
        """Dictify ``(Memory, dup_count, first_seen)`` tuples from
        ``_insights_dedup_stmt`` — the ``_rows_to_dicts`` shape plus the two
        window annotations."""
        out = self._insights_rows_to_dicts([r[0] for r in rows], include_embedding=include_embedding)
        for d, r in zip(out, rows, strict=True):
            d["dup_count"] = int(r[1] or 1)
            d["first_seen"] = r[2].isoformat() if r[2] else None
        return out

    async def insights_query_contradictions(
        self, *, tenant_id: str, fleet_id: str | None, agent_id: str, scope: str, max_memories: int
    ) -> list[dict]:
        """Memories that supersede others, are conflicted, or share entities
        with divergent values. Ports ``_query_contradictions`` verbatim (the
        3-step supersede / superseded-by-id / entity-divergence build), dedup
        by id, capped at ``max_memories`` (``INSIGHTS_MAX_MEMORIES`` forwarded
        from core-api — the tuning constant stays the single source of truth
        on the core-api side, mirroring Ph5a's ``threshold`` param)."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        async with get_read_session() as session:
            stmt = (
                select(Memory)
                .options(*_without_vectors())
                .where(
                    *base,
                    Memory.status != "deleted",
                    Memory.memory_type != "insight",
                )
                .where((Memory.supersedes_id.isnot(None)) | (Memory.status == "conflicted"))
                .order_by(Memory.created_at.desc())
                .limit(max_memories)
            )
            result = await session.execute(stmt)
            rows = list(result.scalars().all())
            seen_ids = {r.id for r in rows}

            superseded_ids = [
                r.supersedes_id
                for r in rows
                if r.supersedes_id is not None and r.supersedes_id not in seen_ids
            ]
            if superseded_ids and len(rows) < max_memories:
                sup_stmt = (
                    select(Memory)
                    .options(*_without_vectors())
                    .where(
                        *base,
                        Memory.memory_type != "insight",
                        Memory.id.in_(superseded_ids),
                    )
                    .limit(max_memories - len(rows))
                )
                sup_result = await session.execute(sup_stmt)
                for r in sup_result.scalars().all():
                    if r.id not in seen_ids:
                        rows.append(r)
                        seen_ids.add(r.id)

            if len(rows) < max_memories:
                remaining = max_memories - len(rows)
                entity_stmt = (
                    select(Memory.subject_entity_id)
                    .where(
                        *base,
                        Memory.status != "deleted",
                        Memory.memory_type != "insight",
                        Memory.subject_entity_id.isnot(None),
                        Memory.object_value.isnot(None),
                    )
                    .group_by(Memory.subject_entity_id)
                    .having(func.count(distinct(Memory.object_value)) > 1)
                    .limit(10)
                )
                entity_result = await session.execute(entity_stmt)
                entity_ids = [r[0] for r in entity_result.all()]

                if entity_ids:
                    extra_stmt = (
                        select(Memory)
                        .options(*_without_vectors())
                        .where(
                            *base,
                            Memory.status != "deleted",
                            Memory.memory_type != "insight",
                            Memory.subject_entity_id.in_(entity_ids),
                        )
                        .order_by(Memory.created_at.desc())
                        .limit(remaining)
                    )
                    extra_result = await session.execute(extra_stmt)
                    for r in extra_result.scalars().all():
                        if r.id not in seen_ids:
                            rows.append(r)
                            seen_ids.add(r.id)

        return self._insights_rows_to_dicts(rows[:max_memories])

    async def insights_query_failures(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        agent_id: str,
        scope: str,
        max_memories: int,
        window_start: datetime | None = None,
    ) -> list[dict]:
        """Low-weight memories that were recalled (agents acted on weak info).
        Ports ``_query_failures``, deduped to one exemplar per exact title
        (see ``_insights_dedup_stmt``) — repeated weak-recall rows show up
        once with a ``dup_count`` instead of crowding out distinct failures.

        ``window_start`` (core-api clock, ``INSIGHTS_FAILURES_WINDOW_DAYS``)
        bounds the dedup scan — the weight/recall predicates prune less as
        the corpus grows, and the window-function subquery has no inner
        LIMIT. Omitted (None) → the ORIGINAL pre-dedup query (identical
        results AND cost for older core-api callers; no full-corpus window
        scan for annotations they don't read).

        Dedup ordering: ``dup_count`` is the secondary key — the exemplar is
        the NEWEST row per title, whose individual ``recall_count`` may be
        low even when the pattern repeats constantly, so without it a
        40-instance pattern (newest rc=2) would be cut by LIMIT below a
        one-off rc=5 row."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        filters = [
            *base,
            Memory.memory_type != "insight",
            Memory.weight < 0.3,
            Memory.recall_count > 0,
            Memory.status == "active",
        ]
        async with get_read_session() as session:
            if window_start is None:
                stmt = (
                    select(Memory)
                    .options(*_without_vectors())
                    .where(*filters)
                    .order_by(Memory.recall_count.desc(), Memory.weight.asc())
                    .limit(max_memories)
                )
                result = await session.execute(stmt)
                return self._insights_rows_to_dicts(result.scalars().all())
            filters.append(Memory.created_at > window_start)
            stmt = self._insights_dedup_stmt(
                filters,
                lambda inner: (
                    Memory.recall_count.desc(),
                    inner.c.dup_count.desc(),
                    Memory.weight.asc(),
                ),
                max_memories,
            )
            result = await session.execute(stmt)
            return self._insights_annotated_rows_to_dicts(result.all())

    async def insights_query_stale(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        agent_id: str,
        scope: str,
        thirty_days_ago: datetime,
        fourteen_days_ago: datetime,
        max_memories: int,
        window_start: datetime | None = None,
    ) -> list[dict]:
        """Memories likely outdated based on age + recall activity. Ports
        ``_query_stale``, deduped to one exemplar per exact title (see
        ``_insights_dedup_stmt``). The two age thresholds are passed from the
        caller's clock (core-api) and bound as datetimes server-side.

        ``window_start`` (core-api clock, ``INSIGHTS_STALE_WINDOW_DAYS`` —
        deliberately WIDER than the 30-day age threshold rows must exceed to
        qualify) bounds the dedup scan AND changes what the mode reports:
        the ordered-oldest-first unbounded read perpetually re-reported the
        same ancient tail; windowed, it surfaces the "recently became stale"
        band instead (the ancient tail is the archive-stale lifecycle job's
        business). Omitted (None) → the ORIGINAL pre-dedup query (identical
        results AND cost for older core-api callers)."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        filters = [
            *base,
            Memory.memory_type != "insight",
            Memory.status == "active",
            ((Memory.recall_count == 0) & (Memory.created_at < thirty_days_ago))
            | (
                (Memory.weight < 0.3)
                & or_(
                    Memory.last_recalled_at.is_(None),
                    Memory.last_recalled_at < fourteen_days_ago,
                )
            ),
        ]
        async with get_read_session() as session:
            if window_start is None:
                stmt = (
                    select(Memory)
                    .options(*_without_vectors())
                    .where(*filters)
                    .order_by(Memory.created_at.asc())
                    .limit(max_memories)
                )
                result = await session.execute(stmt)
                return self._insights_rows_to_dicts(result.scalars().all())
            filters.append(Memory.created_at > window_start)
            stmt = self._insights_dedup_stmt(
                filters,
                (Memory.created_at.asc(),),
                max_memories,
            )
            result = await session.execute(stmt)
            return self._insights_annotated_rows_to_dicts(result.all())

    async def insights_query_divergence(
        self, *, tenant_id: str, fleet_id: str | None, agent_id: str, scope: str, max_memories: int
    ) -> list[dict]:
        """Memories where multiple agents reference the same entities
        differently. Ports ``_query_divergence`` verbatim: entity pre-query
        (GROUP BY subject_entity_id HAVING COUNT(DISTINCT agent_id) >= 2) then
        fetch; ``[]`` when no entity qualifies."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        async with get_read_session() as session:
            entity_stmt = (
                select(Memory.subject_entity_id)
                .where(
                    *base,
                    Memory.memory_type != "insight",
                    Memory.subject_entity_id.isnot(None),
                )
                .group_by(Memory.subject_entity_id)
                .having(func.count(distinct(Memory.agent_id)) >= 2)
                .limit(10)
            )
            entity_result = await session.execute(entity_stmt)
            entity_ids = [r[0] for r in entity_result.all()]

            if not entity_ids:
                return []

            mem_stmt = (
                select(Memory)
                .options(*_without_vectors())
                .where(
                    *base,
                    Memory.status != "deleted",
                    Memory.memory_type != "insight",
                    Memory.subject_entity_id.in_(entity_ids),
                )
                .order_by(Memory.subject_entity_id, Memory.agent_id, Memory.created_at.desc())
                .limit(max_memories)
            )
            result = await session.execute(mem_stmt)
            return self._insights_rows_to_dicts(result.scalars().all())

    async def insights_query_patterns(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        agent_id: str,
        scope: str,
        max_memories: int,
        window_start: datetime | None = None,
    ) -> list[dict]:
        """Recent active memories for trend/pattern analysis. Ports
        ``_query_patterns``, deduped to one exemplar per exact title (see
        ``_insights_dedup_stmt``).

        ``window_start`` (core-api clock, ``INSIGHTS_PATTERNS_WINDOW_DAYS``)
        bounds the dedup scan: the window-function subquery has no LIMIT, so
        without it this read scans the tenant's ENTIRE active history to
        return ``max_memories`` deduped rows — the pre-dedup query
        early-terminated on the (tenant_id, created_at DESC) index instead.
        A trailing window is also what the mode means ("recent memories").
        Omitted (None) → the ORIGINAL pre-dedup query (identical results AND
        cost for older core-api callers; no full-corpus window scan)."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        filters = [
            *base,
            Memory.memory_type != "insight",
            Memory.status == "active",
        ]
        async with get_read_session() as session:
            if window_start is None:
                stmt = (
                    select(Memory)
                    .options(*_without_vectors())
                    .where(*filters)
                    .order_by(Memory.created_at.desc())
                    .limit(max_memories)
                )
                result = await session.execute(stmt)
                return self._insights_rows_to_dicts(result.scalars().all())
            filters.append(Memory.created_at > window_start)
            stmt = self._insights_dedup_stmt(
                filters,
                (Memory.created_at.desc(),),
                max_memories,
            )
            result = await session.execute(stmt)
            return self._insights_annotated_rows_to_dicts(result.all())

    async def insights_discover_sample(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        agent_id: str,
        scope: str,
        sample_size: int,
        window_start: datetime | None = None,
    ) -> list[dict]:
        """Sample active memories WITH embeddings for client-side k-means.
        Ports ``_query_discover``'s row-fetch (the numpy clustering + cluster
        build stay on the core-api side). Returns rows INCLUDING ``embedding``,
        capped at ``sample_size`` (``INSIGHTS_DISCOVER_SAMPLE_SIZE`` forwarded
        from core-api).

        Two sampling changes vs the original newest-first fetch:

        - Deduped to one exemplar per exact title (``_insights_dedup_stmt``).
        - When ``window_start`` is given (computed on the core-api clock from
          ``INSIGHTS_DISCOVER_WINDOW_DAYS``, mirroring the stale thresholds),
          the draw is restricted to that window and SPREAD across it by
          ordering on ``random()`` instead of recency. On a busy tenant
          "newest N" spans hours — clustering yesterday's firehose rather
          than the corpus — and a genuinely run-varying uniform draw both
          widens coverage and de-correlates consecutive runs' samples (a
          deterministic hash order like ``md5(id)`` would NOT: it's a fixed
          permutation per corpus state, so low-hash rows re-enter the sample
          every night). Omitted (None) → the ORIGINAL pre-dedup newest-first
          query (identical results AND cost for older core-api callers; no
          full-corpus window scan)."""
        base = self._insights_scope_filters(tenant_id, fleet_id, agent_id, scope)
        filters = [
            *base,
            Memory.status == "active",
            Memory.memory_type != "insight",
            Memory.embedding.isnot(None),
        ]
        async with get_read_session() as session:
            if window_start is None:
                stmt = (
                    select(Memory)
                    .options(*_without_vectors(keep_embedding=True))
                    .where(*filters)
                    .order_by(Memory.created_at.desc())
                    .limit(sample_size)
                )
                result = await session.execute(stmt)
                return self._insights_rows_to_dicts(result.scalars().all(), include_embedding=True)
            filters.append(Memory.created_at > window_start)
            stmt = self._insights_dedup_stmt(filters, (func.random(),), sample_size, keep_embedding=True)
            result = await session.execute(stmt)
            return self._insights_annotated_rows_to_dicts(result.all(), include_embedding=True)

    async def insights_supersede_priors(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        focus: str,
        scope: str,
        fleet_id: str | None = None,
    ) -> dict:
        """Atomically select + outdate prior live insights for this
        focus/scope/fleet. Ports ``_persist_findings`` prior-select + outdate
        UPDATE into ONE transaction on the PRIMARY.

        Covers ``pending`` as well as ``active``: historically the enrichment
        classifier filed plan-phrased findings as ``pending``, and those
        escaped an active-only supersede forever (219+ zombies accumulated on
        the eToro fleet, one reaching 9,521 recalls). New insights are pinned
        ``active`` at creation, but widening the supersede retires the
        already-accumulated zombies organically — each run sweeps its own
        focus/scope/agent slice, no manual cleanup pass needed. ``confirmed``
        stays exempt: that's the operator's deliberate keep signal.

        ``:focus`` / ``:scope`` compare text-to-text via the ``->>`` jsonb
        text-accessor (NO jsonb cast). Returns ``{prior_ids, outdated_count}``.
        """
        # Single atomic UPDATE ... RETURNING: the returned ids are EXACTLY the
        # rows THIS call transitioned active→outdated. A SELECT-then-UPDATE
        # would capture ids a concurrent caller outdates first; the total-
        # failure restore in _persist_findings would then re-activate the other
        # caller's legitimately-outdated priors, leaving two insight generations
        # active at once. The single statement locks + updates atomically, so a
        # concurrent caller either sees zero active priors or blocks until commit.
        async with get_session() as session:
            result = await session.execute(
                text(
                    """
                    UPDATE memories
                    SET status = 'outdated', status_changed_at = NOW()
                    WHERE tenant_id = :tenant_id
                      AND agent_id = :agent_id
                      AND memory_type = 'insight'
                      AND status IN ('active', 'pending')
                      AND deleted_at IS NULL
                      AND metadata->>'insight_focus' = :focus
                      AND metadata->>'insight_scope' = :scope
                      AND (
                          -- A scope='all' run saves its findings in the
                          -- narrowest fleet the rows it read allow, so its
                          -- priors are the agent's in any fleet.
                          CAST(:scope AS text) = 'all'
                          OR (CAST(:fleet_id AS text) IS NULL AND fleet_id IS NULL)
                          OR fleet_id = :fleet_id
                      )
                    RETURNING id::text AS id
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "agent_id": agent_id,
                    "focus": focus,
                    "scope": scope,
                    "fleet_id": fleet_id,
                },
            )
            prior_ids = [r.id for r in result.fetchall()]
        return {"prior_ids": prior_ids, "outdated_count": len(prior_ids)}

    async def insights_restore_priors(self, *, tenant_id: str, prior_ids: list[str]) -> dict:
        """Restore previously-outdated prior insights to ``active`` (the
        total-failure safety net in ``_persist_findings``). Scoped to
        ``tenant_id`` so a smuggled id can't flip another tenant's row.
        Returns ``{restored: rowcount}``."""
        if not prior_ids:
            return {"restored": 0}
        async with get_session() as session:
            result = await session.execute(
                text(
                    """
                    UPDATE memories
                    SET status = 'active', status_changed_at = NOW()
                    WHERE id = ANY(CAST(:prior_ids AS uuid[]))
                      AND status = 'outdated'
                      AND tenant_id = :tenant_id
                    """
                ),
                {"prior_ids": list(prior_ids), "tenant_id": tenant_id},
            )
            return {"restored": result.rowcount or 0}  # type: ignore[attr-defined]

    async def insights_activity_gate(self, *, tenant_id: str, fleet_id: str | None) -> dict:
        """Cheap two-query activity gate for the lifecycle insights pass.
        Ports ``lifecycle_audit.insights()`` gate queries: ``MAX(created_at)``
        for non-insight vs insight memories, scoped to tenant (+ fleet).
        Returns ``{latest_non_insight: iso|null, latest_insight: iso|null}``."""
        scope_filter = [
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
        ]
        if fleet_id:
            scope_filter.append(Memory.fleet_id == fleet_id)
        async with get_read_session() as session:
            latest_non_insight = await session.scalar(
                select(func.max(Memory.created_at)).where(*scope_filter, Memory.memory_type != "insight")
            )
            latest_insight = await session.scalar(
                select(func.max(Memory.created_at)).where(*scope_filter, Memory.memory_type == "insight")
            )
        return {
            "latest_non_insight": latest_non_insight.isoformat() if latest_non_insight else None,
            "latest_insight": latest_insight.isoformat() if latest_insight else None,
        }

    async def crystallizer_activity_gate(self, *, tenant_id: str, fleet_id: str | None) -> dict:
        """Cheap two-query activity gate for the crystallizer sweep (A72).

        The sweep fires on a daily cron at 02:00, which a heavy writing day
        outruns entirely — everything written after the tick waits ~24h for the
        janitor. Raising the cadence is the fix, but a bare cadence increase
        multiplies cost across every idle tenant, most of which wrote nothing.
        This is the gate that makes a frequent tick cheap: a tenant with no
        writes since its last COMPLETED sweep is answered in two indexed
        aggregates and never reaches the LLM.

        ``last_sweep_at`` deliberately reads only ``status="completed"`` rows,
        the same reasoning as ``_type_ii_watermark``: a run reserves its report
        with ``status="running"`` before it works, so "the latest report" is
        frequently the caller itself, and a crashed run leaves a ``running`` row
        behind forever. Either would advance the watermark past work that never
        happened, and the memories written before it would never be swept.

        Returns ``{latest_memory_at, last_sweep_at}`` as ISO strings or null and
        leaves the comparison to the caller — mirroring
        ``insights_activity_gate``, which likewise returns two timestamps rather
        than a verdict so the decision stays readable in core-api.

        No ``fleet_id`` means the whole tenant, and only a tenant-wide sweep
        (``fleet_id IS NULL``) covers that, as in ``report_find_running``. A
        fleet-scoped run never swept the other fleets, so letting it answer here
        skipped them until the next write (L-52).
        """
        mem_filter = [
            Memory.tenant_id == tenant_id,
            Memory.deleted_at.is_(None),
            Memory.status != QUARANTINED_MEMORY_STATUS,
        ]
        report_filter = [
            CrystallizationReport.tenant_id == tenant_id,
            CrystallizationReport.status == "completed",
        ]
        if fleet_id:
            mem_filter.append(Memory.fleet_id == fleet_id)
            report_filter.append(CrystallizationReport.fleet_id == fleet_id)
        else:
            report_filter.append(CrystallizationReport.fleet_id.is_(None))
        async with get_read_session() as session:
            latest_memory = await session.scalar(select(func.max(Memory.created_at)).where(*mem_filter))
            last_sweep = await session.scalar(
                select(func.max(CrystallizationReport.completed_at)).where(*report_filter)
            )
        return {
            "latest_memory_at": latest_memory.isoformat() if latest_memory else None,
            "last_sweep_at": last_sweep.isoformat() if last_sweep else None,
        }

    # ══════════════════════════════════════════════════════════════════════
    #  EVOLVE — scope-filter read + atomic weight-adjust/backfill write
    #  (Fix 2 Ph5b, PR2)
    # ══════════════════════════════════════════════════════════════════════
    #
    # Ports the two raw-DB passes the core-api evolve service held against
    # ``memories`` (services/evolve_service.py): the ``_filter_by_scope``
    # SELECT and the ``_ADJUST_WEIGHTS_BULK_SQL`` CTE + ``_BACKFILL_RULE_OUTCOME_SQL``
    # UPDATE. The filter-by-scope READ uses ``select(Memory.id)`` (sidesteps the
    # asyncpg array-cast risk, mirrors insights/skill_factory); the apply-weights
    # WRITE ports the CTE + jsonb_set backfill VERBATIM as raw ``text()`` (ORM-
    # awkward) inside ONE transaction so the weight clamp and the rule→outcome
    # backfill commit atomically. The ``IN :mids`` expanding-bindparam from the
    # source becomes ``ANY(CAST(:ids AS uuid[]))`` for the asyncpg driver. Each
    # method takes an explicit ``tenant_id`` and scopes every statement by it —
    # there are no RLS GUCs server-side. The dedup / UUID-parse / cap / rounding
    # / skip-reason logic stays client-side in ``_adjust_weights`` /
    # ``_filter_by_scope``; only the DB passes move here.

    async def evolve_filter_by_scope(
        self,
        *,
        tenant_id: str,
        caller_agent_id: str,
        fleet_id: str | None,
        scope: str,
        ids: list[str],
    ) -> list[str]:
        """Return the subset of ``ids`` visible to the caller under ``scope``.

        Ports ``_filter_by_scope``'s SELECT verbatim: base
        ``id IN (...) AND tenant_id == :tid AND deleted_at IS NULL``; scope
        ='agent' adds ``agent_id == :caller``, scope='fleet' adds
        ``fleet_id == :fid`` (fleet_id required), scope='all' adds nothing.

        Every scope also applies the read visibility rule
        (``_visibility_scope_clause``): team and org rows plus the caller's
        own private rows. The kept ids feed an LLM rule prompt by content and
        the rule is persisted team- or org-wide, so another agent's
        ``scope_agent`` row must never pass, whatever the scope — the same
        reasoning ``_insights_scope_filters`` and the crystallizer apply.
        Uses ``select(Memory.id).where(Memory.id.in_(...))`` (UUID objects,
        not stringified) so the asyncpg array-cast risk is avoided and
        canonical-form mismatches don't drop valid ids. Returns the matched
        ids as plain strings; the caller maps these back to its first-seen
        ordering + tallies ``out_of_scope_count``."""
        if not ids:
            return []
        if scope == "fleet" and fleet_id is None:
            raise ValueError("evolve_filter_by_scope: fleet_id is required when scope is 'fleet'")
        uuids = [UUID(s) for s in ids]
        stmt = (
            select(Memory.id)
            .where(Memory.id.in_(uuids))
            .where(Memory.tenant_id == tenant_id)
            .where(Memory.deleted_at.is_(None), Memory.status != QUARANTINED_MEMORY_STATUS)
            .where(_visibility_scope_clause(caller_agent_id, tenant_id))
        )
        if scope == "agent":
            stmt = stmt.where(Memory.agent_id == caller_agent_id)
        elif scope == "fleet":
            stmt = stmt.where(Memory.fleet_id == fleet_id)
        async with get_read_session() as session:
            result = await session.execute(stmt)
            return [str(row[0]) for row in result]

    async def evolve_apply_weights(
        self,
        *,
        tenant_id: str,
        ids: list[str],
        delta: float,
        floor: float,
        cap: float,
        rule_id: str | None = None,
        outcome_id: str | None = None,
        mark_used: bool = False,
    ) -> dict:
        """Clamp-and-adjust weights for ``ids`` and (atomically) backfill the
        rule→outcome link, in ONE transaction.

        Stmt 1 ports ``_ADJUST_WEIGHTS_BULK_SQL`` verbatim: an ``old_vals`` CTE
        captures the pre-update weight, the UPDATE clamps
        ``GREATEST(:floor, LEAST(:cap, weight + :delta))`` and RETURNs
        ``(id, old_weight, new_weight)``. The source's ``id IN :mids``
        expanding bindparam becomes ``ANY(CAST(:ids AS uuid[]))`` for asyncpg.

        Stmt 2 ports ``_BACKFILL_RULE_OUTCOME_SQL`` verbatim and runs ONLY when
        both ``rule_id`` and ``outcome_id`` are present: a ``jsonb_set`` of
        ``metadata.source_outcome_id`` on the rule memory. Folding it into this
        endpoint keeps the weight clamp + the backfill in a single storage
        transaction so evolve's documented split-commit isn't widened into two
        HTTP calls.

        Stmt 3 (A41) runs ONLY when ``mark_used`` is true: one UPDATE bumping
        each id's confirmed-use counter — ``metadata._system.recall_used_count``
        (+1) and ``recall_used_at`` (now()) — the platform-key namespace whose
        deep-merge guard in ``memory_update`` protects it from PATCH clobbering
        (B7 x C25). An outcome report naming a memory in ``related_ids`` is the
        explicit "an agent acted on this memory" signal, so it rides the same
        transaction that adjusts those rows' weights. This counter is what
        ``recall_boost`` reads under ``recall_boost_source=1``; under the
        default 0 it is pure measurement (the returned-vs-used counterfactual).
        The JSONB column lives in ``metadata``, NOT a new column — no schema
        migration; the ``metadata::jsonb`` cast covers the CAURA-595 legacy
        ``json``-typed installs like the sibling statements.

        Every statement is scoped by ``tenant_id``. Returns
        ``{adjustments:[{id, old_weight, new_weight}], backfilled: bool}`` —
        the caller (``_adjust_weights``) applies rounding / ordering / the
        ``delta`` + ``memory_id`` key shape from these rows."""
        if not ids:
            return {"adjustments": [], "backfilled": False}
        async with get_session() as session:
            result = await session.execute(
                text(
                    """
                    WITH old_vals AS (
                        SELECT id, weight AS old_weight
                          FROM memories
                         WHERE id = ANY(CAST(:ids AS uuid[]))
                           AND tenant_id = :tid
                           AND deleted_at IS NULL
                    )
                    UPDATE memories
                       SET weight = GREATEST(:floor, LEAST(:cap, weight + :delta))
                      FROM old_vals
                     WHERE memories.id = old_vals.id
                       AND memories.tenant_id = :tid
                       AND memories.deleted_at IS NULL
                    RETURNING memories.id AS id, old_vals.old_weight AS old_weight,
                              memories.weight AS new_weight
                    """
                ),
                {
                    "ids": list(ids),
                    "tid": tenant_id,
                    "floor": floor,
                    "cap": cap,
                    "delta": delta,
                },
            )
            adjustments = [
                {
                    "id": str(row.id),
                    "old_weight": float(row.old_weight),
                    "new_weight": float(row.new_weight),
                }
                for row in result.fetchall()
            ]
            backfilled = False
            if rule_id and outcome_id:
                br = await session.execute(
                    text(
                        """
                        UPDATE memories
                           SET metadata = jsonb_set(
                               -- ``metadata::jsonb`` cast: legacy/test rows store
                               -- the column as ``json`` (CAURA-595 drift); without
                               -- it COALESCE(json, '{}'::jsonb) raises CannotCoerceError.
                               -- Mirrors memory_update's metadata-merge.
                               COALESCE(metadata::jsonb, '{}'::jsonb),
                               '{source_outcome_id}',
                               to_jsonb(CAST(:outcome_id AS text))
                           )
                         WHERE id = CAST(:rule_id AS uuid) AND tenant_id = :tid
                        """
                    ),
                    {"rule_id": rule_id, "outcome_id": outcome_id, "tid": tenant_id},
                )
                # Report ``backfilled`` honestly: a soft-deleted, never-committed,
                # or cross-tenant ``rule_id`` matches 0 rows, so the link wasn't
                # actually written. ``rowcount`` is reliable for an UPDATE on the
                # asyncpg dialect (parsed from the ``UPDATE N`` command tag).
                backfilled = (br.rowcount or 0) > 0  # type: ignore[attr-defined]
            if mark_used:
                # A41 — confirmed-use counter bump, same transaction. The
                # ``_system`` sub-object is merged with ``||`` (sibling platform
                # keys survive) and the whole ``'{_system}'`` path is written
                # with ``jsonb_set`` at the TOP level, where the target always
                # exists — ``jsonb_set`` only creates the LAST path element, so
                # a two-level ``'{_system,recall_used_count}'`` path would be a
                # silent no-op on rows that have never carried ``_system``.
                # ``to_jsonb(now())`` serialises as an ISO-8601 timestamptz
                # string, castable back with ``::timestamptz`` on the read side.
                await session.execute(
                    text(
                        """
                        UPDATE memories
                           SET metadata = jsonb_set(
                               COALESCE(metadata::jsonb, '{}'::jsonb),
                               '{_system}',
                               COALESCE(metadata::jsonb -> '_system', '{}'::jsonb)
                                 || jsonb_build_object(
                                      'recall_used_count',
                                      COALESCE((metadata::jsonb #>> '{_system,recall_used_count}')::int, 0) + 1,
                                      'recall_used_at',
                                      to_jsonb(now())
                                    )
                           )
                         WHERE id = ANY(CAST(:ids AS uuid[]))
                           AND tenant_id = :tid
                           AND deleted_at IS NULL
                        """
                    ),
                    {"ids": list(ids), "tid": tenant_id},
                )
        return {"adjustments": adjustments, "backfilled": backfilled}

    # ══════════════════════════════════════════════════════════════════════
    #  FLEET
    # ══════════════════════════════════════════════════════════════════════

    # -- Fleet stats --

    async def fleet_agent_stats(
        self,
        tenant_id: str,
        fleet_id: str | None,
    ) -> dict:
        """Per-agent memory stats + fleet summary for the Fleet UI."""
        async with get_session() as session:
            scope, params = _scope_sql(tenant_id, fleet_id)
            scope += " AND m.status <> 'quarantined'"
            # Per-agent stats from memories
            result = await session.execute(
                text(f"""
                SELECT m.agent_id,
                       COUNT(m.id)              AS total_memories,
                       MAX(m.created_at)        AS last_write_at,
                       COALESCE(SUM(m.recall_count), 0) AS total_recalls,
                       MAX(m.last_recalled_at)  AS last_recall_at
                FROM memories m
                WHERE {scope} AND m.deleted_at IS NULL
                GROUP BY m.agent_id
                ORDER BY COUNT(m.id) DESC
            """),
                params,
            )
            agent_rows = result.all()

            trust_result = await session.execute(
                text("SELECT agent_id, trust_level FROM agents WHERE tenant_id = :tenant_id"),
                {"tenant_id": tenant_id},
            )
            trust_by_id: dict[str, int] = {row.agent_id: row.trust_level for row in trust_result.all()}

            now = datetime.now(UTC)
            day_ago = now - timedelta(days=1)
            week_ago = now - timedelta(days=7)

            active_24h: set[str] = set()
            agents: list[dict] = []
            for r in agent_rows:
                last_write = r.last_write_at.replace(tzinfo=UTC) if r.last_write_at else None
                last_recall = r.last_recall_at.replace(tzinfo=UTC) if r.last_recall_at else None
                if last_write and last_write > day_ago:
                    active_24h.add(r.agent_id)
                agents.append(
                    {
                        "agent_id": r.agent_id,
                        "trust_level": trust_by_id.get(r.agent_id, 1),
                        "total_memories": r.total_memories,
                        "last_write_at": last_write.isoformat() if last_write else None,
                        "total_recalls": int(r.total_recalls),
                        "last_recall_at": last_recall.isoformat() if last_recall else None,
                        "active_24h": r.agent_id in active_24h,
                        "stale": last_write is not None and last_write < week_ago,
                    }
                )

            # Memory totals + status breakdown (single query, one table scan).
            # ``deleted_at IS NULL`` keeps live rows separate from soft-deleted
            # rows; the soft-deleted count is computed on its own below.
            result_totals = await session.execute(
                text(f"""
                SELECT
                    COUNT(*) FILTER (WHERE m.deleted_at IS NULL)                                      AS total_memories,
                    COUNT(*) FILTER (WHERE m.deleted_at IS NULL AND m.status = 'conflicted')          AS conflicted_memories,
                    COUNT(*) FILTER (WHERE m.deleted_at IS NULL AND m.status = 'outdated')            AS outdated_memories,
                    COUNT(*) FILTER (WHERE m.deleted_at IS NOT NULL)                                  AS deleted_memories,
                    COUNT(*) FILTER (WHERE m.deleted_at IS NULL AND m.created_at > :day_ago)          AS memories_24h,
                    COUNT(*) FILTER (WHERE m.deleted_at IS NULL AND m.last_recalled_at > :day_ago)    AS recalled_memories_24h
                FROM memories m
                WHERE {scope}
            """),
                {**params, "day_ago": day_ago},
            )
            totals = result_totals.one()
            memories_24h = int(totals.memories_24h or 0)

            # Agents from fleet nodes (may have agents with no memories)
            node_scope, node_params = _scope_sql(tenant_id, fleet_id, table="fn")
            result_nodes = await session.execute(
                text(f"""
                SELECT fn.agents_json FROM fleet_nodes fn
                WHERE {node_scope} AND fn.node_name NOT LIKE '\\_fleet\\_%'
            """),
                node_params,
            )
            known_agent_ids = {a["agent_id"] for a in agents}
            for (agents_json,) in result_nodes.all():
                if not agents_json or not isinstance(agents_json, list):
                    continue
                for a in agents_json:
                    aid = a.get("agentId") or a.get("name") if isinstance(a, dict) else str(a)
                    if aid and aid not in known_agent_ids:
                        known_agent_ids.add(aid)
                        agents.append(
                            {
                                "agent_id": aid,
                                "trust_level": trust_by_id.get(aid, 1),
                                "total_memories": 0,
                                "last_write_at": None,
                                "total_recalls": 0,
                                "last_recall_at": None,
                                "active_24h": False,
                                "stale": False,
                            }
                        )

            return {
                "agents": agents,
                "fleet_summary": {
                    "total_agents": len(agents),
                    "active_agents_24h": len(active_24h),
                    "memories_24h": memories_24h,
                    "stale_agents": sum(1 for a in agents if a["stale"]),
                    "total_memories": int(totals.total_memories or 0),
                    "conflicted_memories": int(totals.conflicted_memories or 0),
                    "outdated_memories": int(totals.outdated_memories or 0),
                    "deleted_memories": int(totals.deleted_memories or 0),
                    "recalled_memories_24h": int(totals.recalled_memories_24h or 0),
                },
            }

    # ------------------------------------------------------------------
    # CAURA-723 — agent-scope probe
    # ------------------------------------------------------------------

    async def memory_agent_scope_probe(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        fleet_ids: list[str] | None = None,
        readable_tenant_ids: list[str] | None = None,
        include_agent_registered: bool = True,
    ) -> dict:
        """Can an agent-filtered search return anything, and is the agent known?

        Answers both halves of CAURA-723 in ONE round trip, because core-api
        needs them together and a second HTTP hop would cost more than the
        queries do.

        Runs only AFTER a search that came back empty, never instead of one —
        nothing here decides whether the search executes. Both earlier drafts of
        this docstring claimed otherwise ("makes skipping the search provably
        safe"); that was true of the first design, which probed first and
        short-circuited, and survived the rewrite as prose after the code
        changed.

        ``has_memories`` is a deliberate SUPERSET of what the search can see,
        not a mirror of it:

          * fleet scoping goes through ``_fleet_scope_clause(..., strict=False)``
            — non-strict, so tenant-shared null-fleet rows and ``scope_org``
            count even where the tenant's switch is strict;
          * there is no visibility predicate at all, so another agent's
            ``scope_agent`` rows count;
          * only ``deleted_at IS NULL`` is applied, not the status set the
            scored search uses, so an agent holding nothing but archived rows
            still reads as in-use.

        Every one of those biases the same way: toward saying "this id is in
        use" and so toward saying LESS. A false True costs a warning we do not
        emit; a false False would tell a caller an id is unused when its search
        could still have matched. Only the first is acceptable, which is why
        the predicates are loose rather than faithful.

        The cost of that looseness: ``has_memories=True`` can be true of rows
        this caller cannot read. Callers must not turn it into a claim that
        results are reachable — see ``_deregistered`` in
        ``core_api.services.agent_scope``, whose wording is deliberately
        non-committal for exactly this reason. Tightening it to the search's
        own visibility rules would make the answer faithful, and is the only
        way to make a reachability claim honest; it is a behaviour change to
        what this method means and has not been made.

        ``agent_registered`` only chooses the wording of the warning, never
        whether the search runs. Absence of an agent row does NOT imply absence
        of memories: ``agent_delete`` removes the row and leaves every memory
        behind, and rows predating agent tracking were never registered at all.
        Returned as ``None`` when ``include_agent_registered`` is False, which
        means "not asked" and never "not registered".
        """
        async with get_read_session() as session:
            tenant_pred = (
                Memory.tenant_id.in_(readable_tenant_ids)
                if readable_tenant_ids
                else Memory.tenant_id == tenant_id
            )
            mem_stmt = (
                select(Memory.id)
                .where(
                    tenant_pred,
                    Memory.agent_id == agent_id,
                    Memory.deleted_at.is_(None),
                    Memory.status != QUARANTINED_MEMORY_STATUS,
                )
                .limit(1)
            )
            if fleet_ids:
                # C27 — through the helper, never a hand-rolled ``fleet_id.in_``.
                # An inline copy is how A54 leaked: the predicate lived in
                # several queries, one was fixed, and the leak moved to the next.
                #
                # ``strict=False`` deliberately, and it is the safe direction
                # rather than an oversight. Non-strict is a SUPERSET — it also
                # admits tenant-shared null-fleet rows and ``scope_org`` — so
                # this probe can only ever be MORE generous than the search it
                # explains. Over-reporting "has memories" costs a search that
                # returns nothing; under-reporting would skip a search that had
                # results, which is the one outcome this must never produce.
                # (Threading the tenant's real ``strict_fleet_scoping`` here
                # would tighten the probe and buy exactly that risk.)
                mem_stmt = mem_stmt.where(_fleet_scope_clause(Memory, fleet_ids, strict=False))
            has_memories = (await session.execute(mem_stmt)).scalar_one_or_none() is not None

            # Skipped when core-api already knows. Its read paths call
            # ``get_or_create_agent`` before reaching here, and that does this
            # very lookup — so asking again would be the second of two
            # identical queries, and worse, would answer POST-registration and
            # report a typo as a known agent.
            agent_registered: bool | None = None
            if include_agent_registered:
                # The SAME tenant set ``has_memories`` used, not the home
                # tenant alone. An earlier version pinned this to
                # ``tenant_id``, reasoning that an agent is registered in the
                # tenant that owns it — true in isolation, and wrong beside the
                # memories lookup above. For a cross-tenant reader the two
                # halves then answered over different tenant sets: a peer
                # tenant's legitimately registered agent came back as
                # ``has_memories=True, agent_registered=False``, which the
                # caller reports as deregistered. Two facts that are compared
                # have to be gathered over the same scope.
                agent_stmt = (
                    select(Agent.id)
                    .where(
                        Agent.tenant_id.in_(readable_tenant_ids)
                        if readable_tenant_ids
                        else Agent.tenant_id == tenant_id,
                        Agent.agent_id == agent_id,
                    )
                    .limit(1)
                )
                agent_registered = (await session.execute(agent_stmt)).scalar_one_or_none() is not None

        return {"has_memories": has_memories, "agent_registered": agent_registered}

    # -- Fleet CRUD --

    async def fleet_exists(
        self,
        *,
        tenant_id: str,
        fleet_id: str,
    ) -> bool:
        async with get_session() as session:
            result = await session.execute(
                select(FleetNode.id)
                .where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.fleet_id == fleet_id,
                )
                .limit(1)
            )
            return result.scalar_one_or_none() is not None

    async def fleet_list(
        self,
        *,
        tenant_id: str,
    ) -> Sequence[Any]:
        """Return rows of (fleet_id, node_count, last_heartbeat)."""
        async with get_session() as session:
            result = await session.execute(
                select(
                    FleetNode.fleet_id,
                    func.sum(
                        case(
                            # ``autoescape``: unescaped, ``_`` is a LIKE wildcard,
                            # so ``xfleet1`` was counted out as a sentinel (L-53).
                            (~FleetNode.node_name.startswith("_fleet_", autoescape=True), 1),
                            else_=0,
                        )
                    ).label("node_count"),
                    func.max(FleetNode.last_heartbeat).label("last_heartbeat"),
                )
                .where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.fleet_id.isnot(None),
                )
                .group_by(FleetNode.fleet_id)
                .order_by(FleetNode.fleet_id)
            )
            return result.all()

    async def fleet_delete(
        self,
        *,
        tenant_id: str,
        fleet_id: str,
    ) -> None:
        """Delete all nodes (and their commands) for a fleet."""
        async with get_session() as session:
            # Get node IDs first
            result = await session.execute(
                select(FleetNode.id).where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.fleet_id == fleet_id,
                )
            )
            node_ids = list(result.scalars().all())

            if node_ids:
                await session.execute(_table(FleetCommand).delete().where(FleetCommand.node_id.in_(node_ids)))

            await session.execute(
                _table(FleetNode)
                .delete()
                .where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.fleet_id == fleet_id,
                )
            )

    # -- Nodes --

    async def fleet_upsert_node(
        self,
        *,
        values: dict[str, Any],
        owner_principal: str | None = None,
    ) -> UUID | None:
        """Insert or refresh a node row. ``None`` when its binding refuses the caller.

        ``owner_principal`` is the credential the heartbeat came from (M-85):
        ``NODE_PRINCIPAL_TENANT`` for a tenant-wide one, ``agent:<id>`` or
        ``install:<uuid>`` for a narrow one. A new or unbound row takes it. A row
        bound to another narrow credential refuses a narrow caller; a
        tenant-wide caller is always admitted and takes the node back, so a node
        a narrow credential bound first is recovered by its tenant's own next
        heartbeat. Omitted, as for the sentinel row ``POST /fleet`` writes, the
        binding is left as it is.

        An unbound row is claimed by the first credential to heartbeat it, and
        that heartbeat receives the node's pending commands. Every row that
        predates migration 055 starts unbound, as does one released without a
        named credential. That window is the accepted cost of binding existing
        nodes with no record of their owner; ``fleet_release_node`` can name the
        new credential so a key rotation does not reopen it.

        Decided in the conflict arm's WHERE, against the row the statement
        locked, so two heartbeats racing for an unbound node cannot both be
        admitted. A refused caller changes nothing: no row comes back.
        """
        # Only the argument moves the binding, never a key of ``values``.
        values = dict(values)
        values.pop("owner_principal", None)
        where: ColumnElement[bool] | None = None
        if owner_principal is not None:
            values["owner_principal"] = owner_principal
            if owner_principal != NODE_PRINCIPAL_TENANT:
                bound = FleetNode.__table__.c.owner_principal
                where = or_(bound.is_(None), bound == owner_principal)
        set_ = {k: v for k, v in values.items() if k not in _FLEET_NODE_IMMUTABLE_FIELDS}
        async with get_session() as session:
            stmt = pg_insert(_table(FleetNode)).values(**values)
            stmt = stmt.on_conflict_do_update(  # type: ignore[assignment]
                constraint="uq_fleet_nodes_tenant_node",
                set_=set_,
                where=where,
            ).returning(FleetNode.__table__.c.id)
            result = await session.execute(stmt)
            await session.flush()
            return result.scalar_one_or_none()

    async def fleet_release_node(
        self,
        *,
        tenant_id: str,
        node_id: UUID,
        owner_principal: str | None = None,
    ) -> bool:
        """Rebind a node to ``owner_principal``, or clear its binding. True when it exists.

        The way out of a refused heartbeat after a credential change (M-85): a
        node bound to one narrow credential refuses every other narrow one, by
        design, including the one an operator just rotated it to. Naming the new
        credential binds the node to it in this statement, so no other narrow
        credential can claim it first. Cleared (``None``), it binds to whichever
        credential heartbeats next.
        """
        async with get_session() as session:
            result = await session.execute(
                sql_update(FleetNode)
                .where(FleetNode.id == node_id, FleetNode.tenant_id == tenant_id)
                .values(owner_principal=owner_principal)
            )
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def fleet_get_node_id(
        self,
        *,
        tenant_id: str,
        node_name: str,
    ) -> UUID | None:
        """The node's id, or ``None`` when this tenant has no such node.

        ``scalar_one_or_none`` rather than ``scalar_one``: an unknown name is
        an ordinary answer to a lookup, not a server fault. Under
        ``scalar_one`` it raised ``NoResultFound`` straight out of all four
        callers in ``routers/fleet.py``, so every by-name endpoint answered a
        typo with a 500 — and the ``if node is None: 404`` two lines below two
        of those calls could never run, because nothing returned to compare.
        ``GET /commands`` had already been written against the None-returning
        contract this now actually provides (``if node_id is None and
        node_name``).
        """
        async with get_session() as session:
            result = await session.execute(
                select(FleetNode.id).where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.node_name == node_name,
                )
            )
            return result.scalar_one_or_none()

    async def fleet_get_node_by_id(
        self,
        *,
        node_id: UUID,
        tenant_id: str,
    ) -> FleetNode | None:
        """One node, scoped to its tenant. ``None`` when either half misses.

        ``tenant_id`` is required. No caller could reach another tenant's node
        through this before — two derive ``node_id`` from the tenant-scoped
        ``fleet_get_node_id``, and ``create_command`` compared
        ``node.tenant_id`` after the fetch — so this removes an unscoped
        primitive rather than a live hole. It is the form that survives the
        next caller: a predicate cannot be forgotten the way a follow-up
        comparison can.
        """
        async with get_session() as session:
            return await session.scalar(
                select(FleetNode).where(
                    FleetNode.id == node_id,
                    FleetNode.tenant_id == tenant_id,
                )
            )

    async def fleet_list_nodes(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> Sequence[FleetNode]:
        async with get_session() as session:
            query = select(FleetNode).where(FleetNode.tenant_id == tenant_id)
            if fleet_id:
                query = query.where(FleetNode.fleet_id == fleet_id)
            result = await session.execute(query.order_by(FleetNode.last_heartbeat.desc()))
            return result.scalars().all()

    async def fleet_count_nodes(
        self,
        *,
        tenant_id: str,
        fleet_id: str,
    ) -> int:
        async with get_session() as session:
            result = await session.execute(
                select(func.count(FleetNode.id)).where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.fleet_id == fleet_id,
                )
            )
            return result.scalar() or 0

    async def fleet_nodes_summary(
        self,
        *,
        tenant_id: str,
        since: datetime,
    ) -> tuple[int, list[str]]:
        """Count of this tenant's nodes seen since ``since`` and their distinct
        ``plugin_version`` values (raw strings, sorted, at most 50).

        Read-only; the anonymous heartbeat calls it once a day per tenant.
        """
        async with get_read_session() as session:
            count = await session.scalar(
                select(func.count(FleetNode.id)).where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.last_heartbeat >= since,
                )
            )
            rows = await session.execute(
                select(FleetNode.plugin_version)
                .where(
                    FleetNode.tenant_id == tenant_id,
                    FleetNode.last_heartbeat >= since,
                    FleetNode.plugin_version.is_not(None),
                )
                .distinct()
                .order_by(FleetNode.plugin_version)
                .limit(50)
            )
            versions = [row[0] for row in rows.all() if row[0]]
            return int(count or 0), versions

    # -- Commands --

    async def fleet_get_pending_commands(
        self,
        *,
        node_id: UUID,
        tenant_id: str,
    ) -> Sequence[FleetCommand]:
        # Scoped on the node/tenant PAIR, not on ``node_id`` alone. The caller
        # resolves ``node_id`` from (tenant_id, node_name), so a node_id-only
        # predicate looks tenant-safe and is not: any row whose ``node_id``
        # matches is handed over regardless of which tenant it was filed under.
        # ``create_command`` now refuses to write such a row, but this is the
        # delivery gate — it also neutralises any row already in the table.
        async with get_session() as session:
            result = await session.execute(
                select(FleetCommand)
                .where(
                    FleetCommand.node_id == node_id,
                    FleetCommand.tenant_id == tenant_id,
                    FleetCommand.status == "pending",
                )
                .order_by(FleetCommand.created_at)
            )
            return result.scalars().all()

    async def fleet_has_recent_in_flight_deploy(
        self,
        *,
        node_id: UUID,
        tenant_id: str,
        since: datetime,
    ) -> bool:
        """True if a ``deploy`` command for this node is still in flight.

        "In flight" means status in (``pending``, ``acked``) and
        ``created_at >= since``. Used by the auto-upgrade gate to suppress
        queueing duplicate deploys when a previous one has been sent to
        the plugin but never reported back as completed/failed.

        Scoped on the node/tenant PAIR for the same reason
        ``fleet_get_pending_commands`` is: a ``node_id``-only predicate reads as
        tenant-safe and is not. Unscoped, this answered for any node whose UUID
        the caller could name, which disclosed another tenant's rollouts as they
        happened.
        """
        # Primary (writer) session, not get_read_session: this is a read-after-write
        # deploy-dedup gate — a replica read under lag could miss a just-queued command
        # and let a duplicate deploy through.
        async with get_session() as session:
            result = await session.execute(
                select(FleetCommand.id)
                .where(
                    FleetCommand.node_id == node_id,
                    FleetCommand.tenant_id == tenant_id,
                    FleetCommand.command == "deploy",
                    FleetCommand.status.in_(("pending", "acked")),
                    FleetCommand.created_at >= since,
                )
                .limit(1)
            )
            return result.scalar_one_or_none() is not None

    async def fleet_count_recent_deploys_for_target(
        self,
        *,
        node_id: UUID,
        tenant_id: str,
        target_version: str,
        since: datetime,
    ) -> int:
        """Count auto-upgrade ``deploy`` commands queued for this node at
        ``target_version`` since ``since`` — ALL statuses.

        Backs the auto-upgrade attempt budget (CAURA-000). Counting ALL
        statuses is deliberate: the nastiest mode is ``status=done`` with
        no version progress, which a status filter would miss. Keyed on
        ``target_version`` so a NEW release starts a fresh budget.

        Scoped on the node/tenant pair. Unscoped, this both counted another
        tenant's attempts and answered "is this node moving to version X" for a
        caller-named version — an oracle for someone else's release schedule.
        """
        # Primary (writer) session, not get_read_session: the attempt budget must
        # count deploys queued by a prior heartbeat (replica lag would under-count
        # and let the budget be exceeded).
        async with get_session() as session:
            result = await session.execute(
                select(func.count(FleetCommand.id)).where(
                    FleetCommand.node_id == node_id,
                    FleetCommand.tenant_id == tenant_id,
                    FleetCommand.command == "deploy",
                    FleetCommand.payload["target_version"].astext == target_version,
                    FleetCommand.created_at >= since,
                )
            )
            return result.scalar_one() or 0

    async def fleet_ack_commands(
        self,
        *,
        command_ids: list[UUID],
        tenant_id: str,
        now: datetime,
    ) -> int:
        """Mark this tenant's commands acked. Returns how many rows matched.

        ``tenant_id`` scopes the UPDATE. Keyed on ``command_ids`` alone, any
        caller that knew a command UUID could ack another tenant's commands —
        the same cross-tenant BOLA as GHSA-xw4x-jwf5-8m9h in this subsystem,
        and as ``fleet_update_command_result`` above, which was scoped for it.

        Required and plainly ``str``, NOT the ``Unscoped`` sentinel the sibling
        takes. That sentinel exists because core-api genuinely serializes an
        admin case as ``{"tenant_id": null}`` when completing a command; ack has
        no such caller. Its one call path is the heartbeat, whose ``tenant_id``
        is a non-optional ``str`` on ``HeartbeatIn``. An opt-out nobody needs is
        just an unlocked door.

        The count is what actually matched, not what was asked for, so a caller
        acking a command that is not its own is told nothing happened rather
        than getting a silent success. It is not an existence oracle: a UUID
        belonging to another tenant and a UUID that does not exist both return
        0, which is the property ``fleet_update_command_result`` documents.
        """
        if not command_ids:
            return 0
        async with get_session() as session:
            result = await session.execute(
                sql_update(FleetCommand)
                .where(
                    FleetCommand.id.in_(command_ids),
                    FleetCommand.tenant_id == tenant_id,
                )
                .values(status="acked", acked_at=now)
            )
            return result.rowcount or 0  # type: ignore[attr-defined]

    async def fleet_update_command_result(
        self,
        *,
        command_id: UUID,
        status: str,
        tenant_id: str | Unscoped,
        result: dict | None = None,
        completed_at: datetime | None = None,
        owner_principal: str | None = None,
    ) -> bool:
        """Record a command's completion (``done`` / ``failed`` / ``acked``).

        ``tenant_id`` scopes the UPDATE so a caller can only touch its own
        tenant's commands — keying on ``command_id`` alone let any
        authenticated tenant complete another tenant's command by UUID
        (cross-tenant BOLA). Returns ``True`` iff a row matched.

        Required, and ``Unscoped`` rather than ``None``, because this method
        previously defaulted to skipping the filter: the caller that forgot
        the argument got the pre-fix cross-tenant UPDATE back with nothing to
        notice it. Admin callers legitimately run unscoped and now say so —
        ``tenant_id=UNSCOPED``. See :class:`Unscoped`.

        ``owner_principal`` narrows it further to commands of nodes bound to
        that credential (M-85), for a caller that may act only as its own node.
        """
        values: dict
        if status == "acked":
            values = {"status": "acked", "acked_at": completed_at}
        else:
            values = {"status": status}
            if result is not None:
                values["result"] = result
            if completed_at is not None:
                values["completed_at"] = completed_at
        async with get_session() as session:
            stmt = sql_update(FleetCommand).where(FleetCommand.id == command_id)
            if not isinstance(tenant_id, Unscoped):
                stmt = stmt.where(FleetCommand.tenant_id == tenant_id)
            if owner_principal is not None:
                stmt = stmt.where(FleetCommand.node_id.in_(_node_ids_bound_to(owner_principal, tenant_id)))
            res = await session.execute(stmt.values(**values))
            return (res.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def fleet_claim_interview_request(
        self,
        *,
        tenant_id: str,
        command_id: UUID,
        node_id: UUID,
    ) -> bool:
        """Spend a delivered ``interview_request`` on one window. True the first time only.

        An agent or install credential may submit a fleet node's interview window
        only by citing the request the scheduler queued for that node (M-86): this
        tenant's, for this node, and ``acked``, which the node's heartbeat does on
        delivery. The same conditional UPDATE writes a marker into ``result``, so
        the id admits nothing a second time; once used, the job doc and watermark
        record it. The node's own result report overwrites the marker and closes
        the command.
        """
        async with get_session() as session:
            res = await session.execute(
                sql_update(FleetCommand)
                .where(
                    FleetCommand.id == command_id,
                    FleetCommand.tenant_id == tenant_id,
                    FleetCommand.node_id == node_id,
                    FleetCommand.command == "interview_request",
                    FleetCommand.status == "acked",
                    # Written without a result it holds SQL NULL; with an explicit
                    # ``None``, JSON ``null``. Compared as text so it holds on ``json``
                    # (every migrated database) and on ``jsonb`` (CAURA-595).
                    or_(FleetCommand.result.is_(None), cast(FleetCommand.result, String) == "null"),
                )
                .values(result={"claimed_by": "interview_submit"})
            )
            return (res.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def fleet_add_command(self, data: dict) -> FleetCommand:
        async with get_session() as session:
            command = FleetCommand(**self._filter_fields(FleetCommand, data))
            session.add(command)
            await session.flush()
            return command

    async def fleet_list_commands(
        self,
        *,
        tenant_id: str,
        node_id: UUID | None = None,
        status: str | None = None,
        command: str | None = None,
        limit: int = 50,
        owner_principal: str | None = None,
    ) -> Sequence[FleetCommand]:
        # ``status``/``command`` filter in SQL, BEFORE the limit — a
        # post-limit filter would silently drop matching rows older than
        # the ``limit`` newest commands (e.g. a long-pending
        # interview_request behind 50 newer deploys). ``owner_principal`` the
        # same way: a caller that may see only its own nodes' commands (M-85).
        async with get_session() as session:
            stmt = (
                select(FleetCommand)
                .where(FleetCommand.tenant_id == tenant_id)
                .order_by(FleetCommand.created_at.desc())
                .limit(limit)
            )
            if node_id:
                stmt = stmt.where(FleetCommand.node_id == node_id)
            if status:
                stmt = stmt.where(FleetCommand.status == status)
            if command:
                stmt = stmt.where(FleetCommand.command == command)
            if owner_principal is not None:
                stmt = stmt.where(FleetCommand.node_id.in_(_node_ids_bound_to(owner_principal, tenant_id)))
            result = await session.execute(stmt)
            return result.scalars().all()

    # ══════════════════════════════════════════════════════════════════════
    #  AUDIT
    # ══════════════════════════════════════════════════════════════════════

    async def audit_add(
        self,
        *,
        tenant_id: str,
        agent_id: str | None = None,
        action: str,
        resource_type: str,
        resource_id: UUID | None = None,
        detail: dict | None = None,
    ) -> None:
        """Persist one audit event (single-event + sync-fallback path).

        Chains the event so single-event inserts (the sync fallback in
        core-api's ``log_action``, plus keystone audit writes) land in the
        same per-tenant hash chain as the batched path — otherwise they
        would write NULL-hash rows that break the chain (eToro governance).
        Calls the per-tenant writer directly (one tenant, one event) rather
        than paying the batch group-by for a singleton.
        """
        await self._audit_chain_one_tenant(
            tenant_id,
            [
                {
                    "agent_id": agent_id,
                    "action": action,
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                    "detail": detail,
                }
            ],
        )

    async def audit_add_batch(self, events: list[dict]) -> None:
        """Persist N audit events (CAURA-628 batched path).

        Thin alias for :meth:`audit_add_batch_chained` so the existing
        bulk router call site keeps working while every audit event now
        joins the tamper-evident per-tenant hash chain.
        """
        await self.audit_add_batch_chained(events)

    async def audit_add_batch_chained(self, events: list[dict]) -> None:
        """Persist audit events into the per-tenant tamper-evident chain.

        Each event gets a monotonic per-tenant ``seq`` and an
        ``event_hash = SHA256(canonical_event || prev_hash)`` linking it to
        the prior event. Events are grouped by tenant and each tenant's
        group is built + committed in its OWN transaction, so one tenant's
        failure can't roll back another's and the per-tenant head-row lock
        only serializes same-tenant writers.

        Empty ``events`` short-circuits (the audit flusher ticks on an
        interval even when idle).
        """
        if not events:
            return
        by_tenant: dict[str, list[dict]] = {}
        for ev in events:
            by_tenant.setdefault(ev["tenant_id"], []).append(ev)
        # Every tenant is attempted even when an earlier one fails. Each group
        # commits in its own transaction, so stopping at the first failure only
        # threw away the LATER tenants' events — the caller's retry re-sends the
        # whole request, committed groups dedupe on ``client_event_id``, and only
        # the failed tenant is actually redone. The first failure is re-raised
        # once all groups have had their attempt, so the request still fails.
        first_error: BaseException | None = None
        for tenant_id, tenant_events in by_tenant.items():
            try:
                await self._audit_chain_one_tenant(tenant_id, tenant_events)
            except Exception as exc:
                logger.error(
                    "audit chain write failed for tenant %s (%d events); continuing with the rest",
                    tenant_id,
                    len(tenant_events),
                    exc_info=True,
                )
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise first_error

    async def _audit_chain_one_tenant(self, tenant_id: str, events: list[dict]) -> None:
        """Chain + insert one tenant's events inside a single transaction.

        The ``audit_chain_head`` row is the serialization point: we
        ``SELECT ... FOR UPDATE`` it so concurrent same-tenant writers run
        one-at-a-time (different tenants lock different rows and never
        block). ``ON CONFLICT DO NOTHING`` resolves the concurrent-genesis
        race (two workers racing a tenant's first-ever event). The
        ``FOR UPDATE`` lock releases atomically with the row inserts on
        commit, so the chain can never interleave.
        """
        async with get_session() as session:
            # Lock-or-create the head row. The insert is a no-op once the
            # head exists; the unconditional FOR UPDATE select below is what
            # actually serializes writers.
            await session.execute(
                pg_insert(_table(AuditChainHead))
                .values(tenant_id=tenant_id, last_seq=0, last_hash=GENESIS_PREV_HASH)
                .on_conflict_do_nothing(index_elements=["tenant_id"])
            )
            head = (
                await session.execute(
                    select(AuditChainHead).where(AuditChainHead.tenant_id == tenant_id).with_for_update()
                )
            ).scalar_one()

            # Idempotent retry: the audit bulk flush retries transient errors,
            # so a lost-ack batch is re-sent with the SAME client_event_ids.
            # Drop any event already chained for this tenant — looked up here,
            # under the head FOR UPDATE lock, so the read is serialized with
            # concurrent same-tenant writers — plus any duplicated within this
            # batch. Survivors below get contiguous seqs, so the chain stays
            # gap-free and the head consistent. Events with no client_event_id
            # (legacy single-event path) are never deduped.
            # ``is not None`` (not a truthy check) to match the per-event loop's
            # guard below, so both paths treat the field identically.
            incoming_ids = [ev["client_event_id"] for ev in events if ev.get("client_event_id") is not None]
            already_chained: set[str | None] = set()
            if incoming_ids:
                already_chained = set(
                    (
                        await session.execute(
                            select(AuditLog.client_event_id).where(
                                AuditLog.tenant_id == tenant_id,
                                AuditLog.client_event_id.in_(incoming_ids),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )

            prev_hash = head.last_hash
            seq = head.last_seq
            now = datetime.now(UTC)
            seen_in_batch: set[str] = set()
            rows: list[AuditLog] = []
            for ev in events:
                client_event_id = ev.get("client_event_id")
                if client_event_id is not None:
                    # Already committed by a prior attempt, or a duplicate
                    # within this batch — skip without consuming a seq.
                    if client_event_id in already_chained or client_event_id in seen_in_batch:
                        continue
                    seen_in_batch.add(client_event_id)
                # Scrub-before-hash: the chain must never attest a raw secret.
                # Scrubbed rather than refused — a refusal here rolled back
                # every event of this tenant in the batch (see ``scrub_pii``).
                # The assertion stays as the backstop on what is actually
                # chained; after the scrub it has nothing left to find.
                detail = scrub_pii(ev.get("detail"))
                assert_pii_safe(detail)
                seq += 1
                # Assign created_at in-app (not server_default now()) because
                # the hash binds it — reading it back post-insert would risk
                # the stored value differing from the hashed one. Events from
                # the queue carry no created_at, so a batch shares one `now`;
                # `seq` disambiguates same-timestamp events.
                created = ev.get("created_at") or now
                resource_id = ev.get("resource_id")
                canon = canonical_event(
                    tenant_id=tenant_id,
                    seq=seq,
                    agent_id=ev.get("agent_id"),
                    action=ev["action"],
                    resource_type=ev["resource_type"],
                    resource_id=resource_id,
                    detail=detail,
                    created_at_iso=canonical_created_at(created),
                )
                this_hash = compute_event_hash(canon, prev_hash)
                rows.append(
                    AuditLog(
                        tenant_id=tenant_id,
                        agent_id=ev.get("agent_id"),
                        action=ev["action"],
                        resource_type=ev["resource_type"],
                        resource_id=resource_id,
                        detail=detail,
                        created_at=created,
                        seq=seq,
                        prev_hash=prev_hash,
                        event_hash=this_hash,
                        client_event_id=client_event_id,
                    )
                )
                prev_hash = this_hash
            session.add_all(rows)
            head.last_seq = seq
            head.last_hash = prev_hash
            head.updated_at = now

    async def audit_verify_chain(self, tenant_id: str, *, limit: int = 100_000, start_seq: int = 1) -> dict:
        """Walk a tenant's hash chain in ``seq`` order and verify integrity.

        Recomputes each ``event_hash`` and checks ``prev_hash`` linkage +
        genesis; stops at and reports the first broken link (everything
        after it is untrustworthy). A final tail-check against
        ``audit_chain_head`` catches rows deleted off the END of the chain
        (a forward walk alone can't see a missing tail).

        ``limit`` bounds one window and ``start_seq`` resumes the next: when a
        result comes back ``truncated``, its ``next_seq`` is the ``start_seq``
        for the following call. This used to say ``truncated`` was set "so the
        caller knows to paginate" while offering nothing to paginate WITH —
        there was no cursor parameter, so a chain longer than the route's 500k
        cap could never have its tail verified at all.

        A walk of every contiguous window is NOT equivalent to one full pass,
        and the difference is worth stating precisely because it is easy to
        assume otherwise.

        What DOES carry across windows is the linkage. A window above genesis
        seeds ``expected_prev`` from row ``start_seq - 1``'s stored
        ``event_hash`` rather than recomputing it, but the previous window
        recomputed that row's hash, so the chain holds transitively — and the
        terminal (empty) window anchors its tail check to that same seed, so a
        deleted tail is still caught no matter how the chain length divides by
        ``limit``.

        What does NOT carry is atomicity. One pass reads every row in a single
        REPEATABLE READ snapshot (below); a walk is N transactions across N
        snapshots, and under ``read_database_url`` possibly N replicas at
        differing lag. So a walk proves each window was intact WHEN IT WAS
        READ, not that the chain was intact at any single instant. An attacker
        with write access can therefore tamper with a region the cursor has
        already passed and have every window come back valid. That is a
        detection DELAY, not permanent evasion — the next verification that
        covers the region catches it — but a walk is the weaker statement and
        should not be reported as "chain verified" the way a full pass can be.

        Contiguity is also entirely the caller's obligation and is not
        enforced here: ``start_seq`` is a plain integer, not an opaque cursor
        bound to the previous window's ``next_seq``, and nothing records that a
        caller ever started from genesis. Verifying one window in isolation
        proves only that it is internally consistent and correctly attached to
        a row it did not itself check.
        """
        async with get_read_session() as session:
            # Pin one snapshot across ALL THREE reads (rows + seed + head). Under READ
            # COMMITTED each statement gets its own snapshot, so a concurrent
            # same-tenant insert committing between the two reads makes the head
            # look one seq ahead of the fetched rows and fires a FALSE
            # tail_truncated "tampering" alert. REPEATABLE READ freezes the
            # snapshot at the first query for the rest of the transaction
            # (must be set before any query in the tx).
            await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            rows = list(
                (
                    await session.execute(
                        select(AuditLog)
                        .where(
                            AuditLog.tenant_id == tenant_id,
                            AuditLog.seq.isnot(None),
                            AuditLog.seq >= start_seq,
                        )
                        .order_by(AuditLog.seq.asc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            # The link this window attaches to. Read inside the same pinned
            # snapshot as the rows, so a concurrent write cannot make the seed
            # and the window disagree. A missing row here means the caller
            # asked to resume from a seq whose predecessor does not exist —
            # left as ``None`` and reported below rather than silently
            # verifying against genesis, which would accept a chain whose head
            # had been cut off exactly at ``start_seq``.
            seed_prev: bytes | None = GENESIS_PREV_HASH
            if start_seq > 1:
                seed_prev = (
                    await session.execute(
                        select(AuditLog.event_hash).where(
                            AuditLog.tenant_id == tenant_id,
                            AuditLog.seq == start_seq - 1,
                        )
                    )
                ).scalar_one_or_none()
            head = (
                await session.execute(select(AuditChainHead).where(AuditChainHead.tenant_id == tenant_id))
            ).scalar_one_or_none()

        # The walk is pure CPU (SHA-256 + JSON canonicalization per row) and can
        # cover up to `limit` (≤ 500k) rows — offload it so it doesn't block the
        # event loop and starve concurrent requests. The rows/head are already
        # fully loaded, so the thread only touches in-memory attributes.
        return await asyncio.to_thread(
            _verify_audit_chain_rows, tenant_id, rows, head, limit, start_seq, seed_prev
        )

    async def audit_list_by_tenant(
        self,
        tenant_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        action: str | None = None,
        resource_type: str | None = None,
        agent_id: str | None = None,
        resource_id: UUID | None = None,
        since: datetime | None = None,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[AuditLog]:
        """One page of a tenant's audit log, newest first.

        Every filter is applied in SQL, and that is the whole point of the
        signature. ``action`` / ``resource_type`` / ``offset`` used to be
        applied by the route, in Python, to the rows this method had ALREADY
        truncated with ``LIMIT`` — so a filter could only ever match within the
        newest ``limit`` rows, and returned ``[]`` when the matches were older
        than that however many existed. ``offset`` was worse: slicing a list
        that was itself capped at ``limit`` made page 2 (``offset=limit``)
        empty for every tenant, always, so the endpoint could not paginate at
        all.

        ``(created_at DESC, id DESC)`` rather than ``created_at`` alone: the
        column is not unique, and a stable tiebreak is what makes paging
        coherent — without it two rows sharing a timestamp can swap between
        pages and be served twice or skipped. The tiebreak runs in the same
        direction as the timestamp because the keyset cursor is the row value
        ``(created_at, id) < (cursor_ts, cursor_id)``, which means "after the
        cursor" under exactly this order and no other (the same contract as the
        memory list; see ``core_api.pagination``). Both halves of the cursor are
        required; one alone is ignored.
        """
        async with get_session() as session:
            # Filters first, then order/offset/limit. SQLAlchemy builds the same
            # statement either way — WHERE always precedes LIMIT in the emitted
            # SQL — but written in this order the code reads the way it runs,
            # which is the whole point of the change above it.
            q = select(AuditLog).where(AuditLog.tenant_id == tenant_id)
            if since:
                q = q.where(AuditLog.created_at > since)
            if action:
                q = q.where(AuditLog.action == action)
            if resource_type:
                q = q.where(AuditLog.resource_type == resource_type)
            if agent_id:
                q = q.where(AuditLog.agent_id == agent_id)
            if resource_id:
                q = q.where(AuditLog.resource_id == resource_id)
            if cursor_ts is not None and cursor_id is not None:
                q = q.where(tuple_(AuditLog.created_at, AuditLog.id) < tuple_(cursor_ts, cursor_id))  # type: ignore[arg-type]
            q = q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(offset).limit(limit)
            result = await session.execute(q)
            return list(result.scalars().all())

    # ══════════════════════════════════════════════════════════════════════
    #  LIFECYCLE AUDIT (CAURA-655)
    # ══════════════════════════════════════════════════════════════════════

    async def lifecycle_audit_create(
        self,
        *,
        org_id: str,
        action: str,
        triggered_by: str,
    ) -> int:
        """Insert a ``status='pending'`` row and return its id.

        Called by the core-api fanout endpoint just before publishing
        each per-org Pub/Sub message — the id rides along in the
        envelope so the consumer can finalise the same row on
        completion.
        """
        async with get_session() as session:
            row = LifecycleAudit(
                org_id=org_id,
                action=action,
                triggered_by=triggered_by,
            )
            session.add(row)
            await session.flush()
            return row.id

    async def lifecycle_audit_get(
        self,
        audit_id: int,
        *,
        org_id: str,
    ) -> dict[str, Any] | None:
        """Return one lifecycle audit row for exact probe correlation."""
        async with get_session() as session:
            result = await session.execute(
                select(LifecycleAudit).where(
                    LifecycleAudit.id == audit_id,
                    LifecycleAudit.org_id == org_id,
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                return None
            return {
                "audit_id": row.id,
                "org_id": row.org_id,
                "action": row.action,
                "triggered_by": row.triggered_by,
                "started_at": row.started_at,
                "finished_at": row.finished_at,
                "status": row.status,
                "stats": row.stats,
                "error_message": row.error_message,
            }

    async def lifecycle_audit_summary(
        self,
        *,
        org_id: str | Unscoped,
        since_hours: int,
        triggered_by: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate recent lifecycle rows by action and status.

        This is intentionally an aggregate rather than a capped row listing: a
        large fanout must not push an early failure out of the response and turn
        a partial outage into a green deployment probe.

        ``failure_reasons`` counts each action's failures by the reason the op
        named (``stats.reason``, from ``PermanentOpError(reason=...)``), so a
        deployment probe can tell an upstream outage such as ``llm_unavailable``
        from a broken pipeline. Failures that name none aren't in it, and other
        statuses group under NULL, so a skip's ``recent_success`` can't split
        them.
        """
        failure_reason = case(
            (LifecycleAudit.status == "failure", LifecycleAudit.stats["reason"].astext),
            else_=None,
        ).label("failure_reason")
        stmt = (
            select(
                LifecycleAudit.action,
                LifecycleAudit.status,
                failure_reason,
                func.count().label("row_count"),
                func.max(LifecycleAudit.started_at).label("latest_started_at"),
                func.max(LifecycleAudit.finished_at).label("latest_finished_at"),
            )
            .where(LifecycleAudit.started_at > func.now() - timedelta(hours=since_hours))
            .group_by(LifecycleAudit.action, LifecycleAudit.status, failure_reason)
        )
        if triggered_by is not None:
            stmt = stmt.where(LifecycleAudit.triggered_by == triggered_by)
        if not isinstance(org_id, Unscoped):
            stmt = stmt.where(LifecycleAudit.org_id == org_id)

        async with get_read_session() as session:
            rows = (await session.execute(stmt)).all()

        actions: dict[str, dict[str, Any]] = {}
        for action, status, reason, row_count, latest_started_at, latest_finished_at in rows:
            summary = actions.setdefault(
                action,
                {
                    "total": 0,
                    "statuses": {},
                    "failure_reasons": {},
                    "latest_started_at": None,
                    "latest_finished_at": None,
                },
            )
            count = int(row_count)
            summary["total"] += count
            # A status now spans one group per failure reason, so add, don't assign.
            summary["statuses"][status] = summary["statuses"].get(status, 0) + count
            if reason is not None:
                summary["failure_reasons"][reason] = summary["failure_reasons"].get(reason, 0) + count
            if summary["latest_started_at"] is None or latest_started_at > summary["latest_started_at"]:
                summary["latest_started_at"] = latest_started_at
            if latest_finished_at is not None and (
                summary["latest_finished_at"] is None or latest_finished_at > summary["latest_finished_at"]
            ):
                summary["latest_finished_at"] = latest_finished_at

        return {
            "org_id": None if isinstance(org_id, Unscoped) else org_id,
            "since_hours": since_hours,
            "triggered_by": triggered_by,
            "actions": {action: actions[action] for action in sorted(actions)},
        }

    async def lifecycle_audit_list_stranded(
        self,
        *,
        org_id: str | Unscoped,
        triggered_by: str,
        older_than_minutes: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        """Rows still at ``pending`` long after their fanout dispatched.

        ``pending`` is written by the fanout BEFORE the per-org Pub/Sub
        message goes out, so a row sits here whenever that publish never
        happened -- most often because the fanout request was cancelled
        part-way through its ``gather`` and the rows it had already
        written were never reached. Such a row is not merely unreported:
        the work behind it never ran, and nothing retries it.

        Deliberately excludes ``in_progress``. That state means a
        consumer already holds the message, so republishing would
        duplicate live work. A consumer that dies mid-run gets its
        redelivery from Pub/Sub -- which is exactly the mechanism that
        does not exist for a message that was never published at all.

        ``org_id`` is a binding scope, not a convenience filter: the
        sweep's own caller passes ``UNSCOPED`` because a fanout drop is
        not confined to one tenant, but the parameter is explicit so a
        cross-tenant read is a stated choice at the call site rather
        than the default. Same shape as ``lifecycle_audit_summary``.

        ``triggered_by`` is required rather than optional because the
        two producers are not equally republishable. Fanout rows carry
        no state beyond this table -- ``fleet_id`` is always None and
        the publisher kwargs come from the per-org settings resolver --
        so they reproduce exactly. Manual rows may have carried a
        ``fleet_id`` or an operator's one-off ``retention_days``, and
        neither is persisted here, so republishing one would silently
        run a DIFFERENT job than the row records. Making the caller
        name the producer keeps that choice deliberate.

        Oldest first, so a backlog larger than ``limit`` drains in
        arrival order over successive sweeps instead of starving the
        earliest rows.
        """
        stmt = (
            select(
                LifecycleAudit.id,
                LifecycleAudit.org_id,
                LifecycleAudit.action,
                LifecycleAudit.triggered_by,
                LifecycleAudit.started_at,
            )
            .where(LifecycleAudit.status == "pending")
            .where(LifecycleAudit.triggered_by == triggered_by)
            .where(LifecycleAudit.started_at < func.now() - timedelta(minutes=older_than_minutes))
            .order_by(LifecycleAudit.started_at)
            .limit(limit)
        )
        if not isinstance(org_id, Unscoped):
            stmt = stmt.where(LifecycleAudit.org_id == org_id)

        async with get_read_session() as session:
            rows = (await session.execute(stmt)).all()
        return [
            {
                "audit_id": int(row.id),
                "org_id": row.org_id,
                "action": row.action,
                "triggered_by": row.triggered_by,
                "started_at": row.started_at.isoformat(),
            }
            for row in rows
        ]

    async def lifecycle_audit_finalize(
        self,
        audit_id: int,
        *,
        org_id: str,
        status: str,
        stats: dict | None = None,
        error_message: str | None = None,
        claim_token: str | None = None,
    ) -> str:
        """Set terminal-or-progress state on the row.

        Returns which of four things happened, because the three
        ``rowcount==0`` causes need different handling by the caller:
        * ``"updated"``       — row updated.
        * ``"noop_success"``  — row exists but is already at
          ``status='success'`` (the sticky-success gate skipped the
          UPDATE). A no-op, NOT an error — typically a Pub/Sub
          redelivery of an already-acked successful message.
        * ``"claim_conflict"`` — an ``in_progress`` request lost the
          claim: another consumer holds this row and its claim has not
          gone stale. The caller must NOT run the primitive. A caller
          re-presenting its own ``claim_token`` never gets this, so an
          HTTP-level retry of a claim that already succeeded is not
          mistaken for a competitor.
        * ``"claim_lost"``    — a terminal write from a consumer whose
          claim was taken over while it was still running. The row is
          NOT written: the holder's own result stands. Nothing can undo
          the duplicate run, so the caller should record it loudly
          rather than retry.
        * ``"missing"``       — no row matches both ``audit_id`` and
          ``org_id`` (pruned, belongs to another org, or a buggy
          publisher invented an id).

        ``finished_at`` is only stamped on terminal status values so the
        ``in_progress`` transition leaves the row addressable for a
        later success/failure update.

        ``org_id`` is part of both the UPDATE and the no-op existence
        check, so an id from another org is indistinguishable from a
        missing row and cannot be finalized by id alone.
        """
        values: dict = {"status": status}
        if status in ("success", "failure"):
            values["finished_at"] = func.now()
        elif status == "in_progress":
            # Pub/Sub redelivery after a prior ``failure`` re-enters this
            # method with status="in_progress"; without the explicit NULL
            # the row would carry the previous attempt's ``finished_at``,
            # and any query using ``finished_at IS NOT NULL`` to find
            # completed rows would misclassify the retrying row.
            values["finished_at"] = None
            # Stamping the claim is what makes this transition
            # single-winner; the guard below reads it back.
            values["claimed_at"] = func.now()
            values["claim_token"] = claim_token
        if stats is not None:
            values["stats"] = stats
        if error_message is not None:
            values["error_message"] = error_message
        if status == "success":
            # A redelivery that recovered from a prior ``failure`` must
            # not leave the failure's ``error_message`` lingering on a
            # now-successful row.
            values["error_message"] = None
        async with get_session() as session:
            # ``success`` is sticky — once a row reaches it, no
            # subsequent transition (Pub/Sub redelivery of an already-
            # acked-but-late-acked message) can downgrade or overwrite
            # it. Without this, a redelivery would re-enter as
            # ``in_progress`` → re-run the (idempotent) archive
            # primitive that returns 0 → clobber the original
            # ``stats.archived`` count with 0. Failure recovery
            # (failure → in_progress → success) still works because
            # ``failure`` is NOT gated.
            stmt = (
                sql_update(LifecycleAudit)
                .where(
                    LifecycleAudit.id == audit_id,
                    LifecycleAudit.org_id == org_id,
                )
                .where(LifecycleAudit.status != "success")
                .values(**values)
            )
            if status == "in_progress":
                # Compare-and-swap. Only one delivery may move a row out of
                # ``pending``: without this, an original message that was
                # merely slow and the reconcile sweep's republish of it both
                # pass this transition and run the primitive at once. The
                # staleness arm keeps the older behaviour where it was load
                # bearing -- a consumer that died mid-run leaves a claim that
                # nobody will ever clear, so after the lease another delivery
                # may take the row. ``failure -> in_progress`` is unaffected;
                # only a live ``in_progress`` claim blocks.
                arms = [
                    LifecycleAudit.status != "in_progress",
                    # Migration 047 stamps every row that was mid-flight when it ran,
                    # so this arm is not what carries pre-existing work. It covers the
                    # narrower case of a row moved to ``in_progress`` by a pre-047
                    # revision still serving during a rolling deploy, which writes no
                    # claim. Without the arm such a row is unclaimable forever --
                    # ``NULL < now() - lease`` is NULL, not true -- and the reconcile
                    # sweep will not rescue it either, because that only looks at
                    # ``pending``. Keeping it trades a bounded theft window during one
                    # deploy for rows that can never be recovered at all.
                    LifecycleAudit.claimed_at.is_(None),
                    LifecycleAudit.claimed_at < func.now() - timedelta(minutes=LIFECYCLE_CLAIM_LEASE_MINUTES),
                ]
                if claim_token is not None:
                    # Same claimant re-presenting its own claim. The storage
                    # client retries a PATCH on ReadTimeout and 5xx, so a claim
                    # that succeeded server-side but lost its response is
                    # re-sent verbatim; without this arm the CAS reads that
                    # retry as a competing consumer and the handler nacks a
                    # delivery it had already won. A genuine second delivery is
                    # a different invocation with a different token, so it
                    # still loses the race.
                    arms.append(LifecycleAudit.claim_token == claim_token)
                stmt = stmt.where(or_(*arms))
            elif status in ("success", "failure") and claim_token is not None:
                # Only the holder of the live claim may finalize it. Winning the
                # claim is not the same as still holding it: the staleness arm
                # above exists so an abandoned claim can be taken over, and it
                # cannot tell an abandoned consumer from a slow one, so a
                # primitive that outruns the lease is preempted while alive.
                # Both then finalize, and without this the loser's write lands
                # silently -- the duplicate run leaves no trace anywhere.
                #
                # ``claim_token IS NULL`` is admitted so this never blocks a
                # caller that does not participate in the protocol at all (the
                # embed-backfill consumer claims without a token); those keep
                # their previous behaviour rather than becoming unfinalizable.
                stmt = stmt.where(
                    or_(
                        LifecycleAudit.claim_token.is_(None),
                        LifecycleAudit.claim_token == claim_token,
                    )
                )
            result = await session.execute(stmt)
            if result.rowcount > 0:  # type: ignore[attr-defined]
                return "updated"
            # rowcount==0 has three causes — disambiguate so the router can
            # return 200 for the no-op (already-success) path instead of a
            # misleading 404 that would surface as a spurious "audit row not
            # found" warning on every redelivery of an acked-but-late-acked
            # successful message, and so a lost claim is distinguishable from
            # both: the caller has to skip the primitive for one and may run
            # it for the other.
            row = (
                await session.execute(
                    select(LifecycleAudit.status, LifecycleAudit.claim_token).where(
                        LifecycleAudit.id == audit_id,
                        LifecycleAudit.org_id == org_id,
                    )
                )
            ).first()
            if row is None:
                return "missing"
            if (
                status in ("success", "failure")
                and claim_token is not None
                and row[1] is not None
                and row[1] != claim_token
            ):
                # A terminal write from a consumer that no longer holds the
                # claim. The work already ran twice; that cannot be undone here,
                # but it must not also be invisible.
                #
                # This is tested BEFORE the sticky-success no-op below, and the
                # order is the whole point. A preempted consumer loses its claim
                # to a winner that usually goes on to SUCCEED, so the row it
                # finds is almost always at ``success`` -- checking the status
                # first would classify the overwhelmingly common case as an
                # ordinary redelivery and report nothing. The rarer failure case
                # would be the only one this ever caught.
                #
                # A caller that still holds the claim reaches the no-op below
                # normally: its own token matches, so this arm is false and its
                # HTTP retry of a successful write is not mistaken for a
                # competitor.
                return "claim_lost"
            if row[0] == "success":
                return "noop_success"
            return "claim_conflict"

    async def lifecycle_audit_has_recent_success(
        self,
        *,
        org_id: str,
        action: str,
        since_hours: float,
    ) -> bool:
        """CAURA-657 dedup gate: did this org+action succeed within the
        last ``since_hours``? Used by the pipeline-op consumers to
        skip a redundant run when the cron tick double-fires (deploy
        + immediate redeploy, manual re-trigger after a recent
        successful run, etc.).

        The window is measured from ``started_at`` -- the moment the fanout
        wrote the row, i.e. the tick the run belongs to -- not from when it
        finished. Keyed on ``finished_at``, a run that finished late (the
        reconcile sweep republishing a lost message an hour or more after
        its tick, or simply a long run) landed inside the NEXT tick's window
        and made the org skip its next scheduled run. The in-progress row of
        the current attempt is excluded by the ``status`` filter. The
        ``finished_at`` bound is implied by the ``started_at`` one and kept
        because it is what the partial dedup index is ordered on.
        """
        async with get_read_session() as session:
            row = await session.execute(
                select(LifecycleAudit.id)
                .where(LifecycleAudit.org_id == org_id)
                .where(LifecycleAudit.action == action)
                .where(LifecycleAudit.status == "success")
                # A skip is finalized as ``success{skipped}``; counting it
                # re-armed the gate on every tick, so any cadence under the
                # window ran once and then skipped forever. Only real runs count.
                .where(func.coalesce(LifecycleAudit.stats["skipped"].astext, "false") != "true")
                .where(LifecycleAudit.finished_at > func.now() - timedelta(hours=since_hours))
                .where(LifecycleAudit.started_at > func.now() - timedelta(hours=since_hours))
                .limit(1)
            )
            return row.scalar_one_or_none() is not None

    # ══════════════════════════════════════════════════════════════════════
    #  ORGANIZATION SETTINGS (OrganizationSettings + audit)
    # ══════════════════════════════════════════════════════════════════════

    async def organization_settings_get(self, org_id: str) -> dict:
        """Return the org's raw override JSONB, or ``{}`` when no row exists."""
        settings, _ = await self.organization_settings_read(org_id)
        return settings

    async def organization_settings_read(self, org_id: str) -> tuple[dict, str]:
        """The org's raw overrides and their version (``common.settings_version``).

        Read from the PRIMARY. core-api reloads its cache through this right
        after a settings change, and a replica that has not caught up would hand
        it the settings from before the change to cache for five minutes. That
        is why core-api sends this read to the writer service, but the writer
        service has a replica too (``READ_DATABASE_URL``, the read pool on
        staging and prod), and this read used to go there. core-api's cache is
        what keeps it rare: one read per tenant per process per five minutes,
        or per settings change.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    select(OrganizationSettings.settings, OrganizationSettings.updated_at).where(
                        OrganizationSettings.org_id == org_id
                    )
                )
            ).one_or_none()
        if row is None:
            return {}, version_of(None)
        return (row.settings if isinstance(row.settings, dict) else {}), version_of(row.updated_at)

    async def organization_settings_update(
        self,
        *,
        org_id: str,
        new_settings: dict,
        changed_by: str | None = None,
        actor_kind: str | None = None,
        actor_credential_id: str | None = None,
    ) -> dict:
        """Upsert org overrides + append an audit row, in ONE transaction.

        The flat diff is computed against the ``FOR UPDATE``-locked current
        row so the read and write can't interleave with a concurrent writer
        for the same org (lost-update guard). Returns
        ``{"settings": <merged overrides>, "changed": bool}``. A no-op payload
        (the diff is empty) writes neither row and returns the current
        overrides with ``changed=False``.

        Schema validation is the caller's responsibility — core-api validates
        keys / leaf types / governance enums / cron before calling.
        """
        async with get_session() as session:

            async def _locked_overrides() -> dict | None:
                """The row's overrides under ``FOR UPDATE``; ``None`` if absent."""
                row = (
                    await session.execute(
                        select(OrganizationSettings.settings)
                        .where(OrganizationSettings.org_id == org_id)
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                return row if isinstance(row, dict) else ({} if row is not None else None)

            async def _write_audit(diff: dict) -> None:
                await session.execute(
                    pg_insert(OrganizationSettingsAudit).values(
                        org_id=org_id,
                        changed_by=changed_by,
                        actor_kind=actor_kind,
                        actor_credential_id=actor_credential_id,
                        diff=diff,
                    )
                )

            current = await _locked_overrides()

            if current is None:
                # No row yet, so the FOR UPDATE above locked NOTHING — that gap
                # is the entire first-time race, and it used to be papered over
                # with ``ON CONFLICT DO UPDATE SET settings = settings ||
                # EXCLUDED.settings``. JSONB ``||`` is SHALLOW, so that was only
                # safe under the claim that top-level keys are independent — true
                # of two writers touching DIFFERENT namespaces, and false of the
                # case that actually happens: two first-time writers under the
                # SAME namespace, where ``||`` replaces the whole nested object
                # and drops the loser's sub-keys. It also disagreed with
                # ``deep_merge`` directly above it, so the row's contents
                # depended on whether the write took the insert or the conflict
                # path. Both writers were then told ``changed: True`` and handed
                # back their own ``merged`` — a success response quoting a value
                # that was never stored, plus an audit row for a diff that did
                # not survive.
                #
                # So: claim the row instead of merging in SQL. One writer wins
                # the INSERT; every other writer falls through to a lock that now
                # has a row to hold and redoes the read-merge-write against what
                # is actually stored, through the same ``merge_settings_update``
                # as every other path.
                seed_diff = diff_settings({}, new_settings)
                if not seed_diff:
                    return {"settings": {}, "changed": False}
                seeded = merge_settings_update({}, new_settings)
                claimed = (
                    await session.execute(
                        pg_insert(OrganizationSettings)
                        .values(org_id=org_id, settings=seeded)
                        .on_conflict_do_nothing(index_elements=["org_id"])
                        .returning(OrganizationSettings.org_id)
                    )
                ).scalar_one_or_none()
                if claimed is not None:
                    await _write_audit(seed_diff)
                    return {"settings": seeded, "changed": True}
                # Lost the claim. The winner's row exists and is committed (our
                # INSERT blocked on their uncommitted one), so this lock holds.
                current = await _locked_overrides() or {}

            diff = diff_settings(current, new_settings)
            if not diff:
                # Identical payload — skip the write and the audit row entirely.
                return {"settings": current, "changed": False}

            merged = merge_settings_update(current, new_settings)
            await session.execute(
                sql_update(OrganizationSettings)
                .where(OrganizationSettings.org_id == org_id)
                .values(settings=merged, updated_at=func.now())
            )
            await _write_audit(diff)
            return {"settings": merged, "changed": True}

    async def organization_settings_encrypt_api_keys(
        self,
        *,
        org_id: str,
        expected: dict[str, str],
        encrypted: dict[str, str],
        changed_by: str | None = None,
    ) -> list[str]:
        """Swap plaintext provider keys for core-api's ciphertext, each only while unchanged (M-99).

        ``expected`` is the plaintext core-api read and encrypted. A key the
        tenant has saved since no longer matches it and is left alone, so a
        newer save is never overwritten with an older key, and workers loading
        the same org at once swap each key once. A replacement without the encrypted prefix
        is refused, so this never stores plaintext. Same transaction as
        ``organization_settings_update``: the row ``FOR UPDATE``, the write, and an
        audit row through ``diff_settings``, which masks both sides. Returns the
        names swapped, sorted.
        """
        async with get_session() as session:
            current = (
                await session.execute(
                    select(OrganizationSettings.settings)
                    .where(OrganizationSettings.org_id == org_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if not isinstance(current, dict) or not isinstance(current.get("api_keys"), dict):
                return []
            stored = current["api_keys"]
            swap = {
                name: encrypted[name]
                for name, value in expected.items()
                if encrypted.get(name, "").startswith(ENCRYPTED_SETTING_PREFIXES)
                and stored.get(name) == value
            }
            if not swap:
                return []
            patch = {"api_keys": swap}
            await session.execute(
                sql_update(OrganizationSettings)
                .where(OrganizationSettings.org_id == org_id)
                .values(settings=merge_settings_update(current, patch), updated_at=func.now())
            )
            await session.execute(
                pg_insert(OrganizationSettingsAudit).values(
                    org_id=org_id, changed_by=changed_by, diff=diff_settings(current, patch)
                )
            )
            return sorted(swap)

    # ══════════════════════════════════════════════════════════════════════
    #  TENANT DISCOVERY (lifecycle fanout target lists)
    # ══════════════════════════════════════════════════════════════════════

    async def tenants_list_active(self) -> list[str]:
        """Distinct ``tenant_id`` from non-soft-deleted memories, sorted.

        Archive/lifecycle fanout target: an org with no live memories has
        nothing to archive. A suppressed tenant is left out, so no scheduled
        job sends its content to a model. Read-only (reader replica).
        """
        async with get_read_session() as session:
            result = await session.execute(
                select(Memory.tenant_id)
                .where(Memory.deleted_at.is_(None), ~_tenant_suppressed(Memory.tenant_id))
                .distinct()
            )
            return sorted(row[0] for row in result.all())

    async def tenants_list_purgeable(self) -> list[str]:
        """Distinct ``tenant_id`` from soft-deleted memories older than the
        shortest retention window an org can set (``MEMORY_RETENTION_MIN_DAYS``),
        sorted.

        The purge primitive applies each org's own window
        (``lifecycle.memory_retention_days``), so an org whose rows are all
        inside its window gets a no-op purge. Discovering at the 30-day maximum
        left an org on a shorter window unpurged until its oldest row reached 30
        days. Orgs with no row older than a day are still left out, which keeps
        the scan bounded. Suppressed tenants stay listed: purging is deletion.
        ``func.now()`` (DB clock) matches the purge primitive's cutoff and
        avoids client-clock drift.

        The purge also sweeps the recall log and spent replays, so a tenant
        with a recall event older than the same cutoff
        (``_TENANTS_WITH_RECALL_EVENTS_BEFORE``), or an expired idempotency
        response, is listed too, deleted memories or not.
        """
        cutoff = func.now() - timedelta(days=MEMORY_RETENTION_MIN_DAYS)
        async with get_read_session() as session:
            result = await session.execute(
                select(Memory.tenant_id)
                .where(Memory.deleted_at.is_not(None), Memory.deleted_at < cutoff)
                .union(
                    select(IdempotencyResponse.tenant_id).where(IdempotencyResponse.expires_at <= func.now())
                )
            )
            tenants = {row[0] for row in result.all()}
            result = await session.execute(
                _TENANTS_WITH_RECALL_EVENTS_BEFORE, {"days": MEMORY_RETENTION_MIN_DAYS}
            )
            tenants.update(row[0] for row in result.all())
        return sorted(tenants)

    async def tenants_list_skills_factory_enabled(self) -> list[str]:
        """``org_id`` values whose ``skills_factory.enabled`` JSONB flag is True,
        sorted.

        The forge-distill lifecycle fanout uses this so a tenant that hasn't
        opted in pays ZERO per-tick cost. Orgs with no settings row are excluded
        (the ``DEFAULT_SETTINGS`` default of ``enabled=False`` applies), and so
        are suppressed ones.
        """
        async with get_read_session() as session:
            result = await session.execute(
                select(OrganizationSettings.org_id).where(
                    OrganizationSettings.settings["skills_factory"]["enabled"].as_boolean().is_(True),
                    ~_tenant_suppressed(OrganizationSettings.org_id),
                )
            )
            return sorted(row[0] for row in result.all())

    async def tenants_list_agent_digest_enabled(self) -> list[str]:
        """``org_id`` values whose ``agent_digest.enabled`` JSONB flag is True,
        sorted. The nightly digest fanout uses this so a tenant that hasn't opted
        in pays zero cost. Orgs with no settings row are excluded (default off),
        and so are suppressed ones."""
        async with get_read_session() as session:
            result = await session.execute(
                select(OrganizationSettings.org_id).where(
                    OrganizationSettings.settings["agent_digest"]["enabled"].as_boolean().is_(True),
                    ~_tenant_suppressed(OrganizationSettings.org_id),
                )
            )
            return sorted(row[0] for row in result.all())

    async def tenants_list_interviewer_enabled(self, *, enabled: bool = True) -> list[str]:
        """``org_id`` values whose ``interviewer.enabled`` JSONB flag is True,
        sorted. The interviewer schedule tick uses this so a tenant that hasn't
        opted in pays zero cost. Orgs with no settings row are excluded
        (default off).

        ``enabled=False`` lists the orgs that carry an ``interviewer`` block that
        is not enabled instead: the sweep purges their finished jobs past
        retention, so turning the interviewer off keeps none. A tenant that never
        had the block has no jobs. A suppressed org counts as off: it runs no
        interviews, and its finished jobs still age out."""
        flag = OrganizationSettings.settings["interviewer"]["enabled"].as_boolean()
        suppressed = _tenant_suppressed(OrganizationSettings.org_id)
        where = (
            [flag.is_(True), ~suppressed]
            if enabled
            else [OrganizationSettings.settings.has_key("interviewer"), or_(flag.is_not(True), suppressed)]
        )
        async with get_read_session() as session:
            result = await session.execute(select(OrganizationSettings.org_id).where(*where))
            return sorted(row[0] for row in result.all())

    # ══════════════════════════════════════════════════════════════════════
    #  REPORTS (CrystallizationReport)
    # ══════════════════════════════════════════════════════════════════════

    async def report_get_by_id(
        self,
        report_id: UUID,
        tenant_id: str,
    ) -> CrystallizationReport | None:
        """One report, by id, within a tenant.

        ``tenant_id`` is required rather than optional: this was
        ``session.get(CrystallizationReport, report_id)`` — a bare primary-key
        fetch — so a caller who knew an id got the row, whichever tenant owned
        it, along with the ``summary`` / ``hygiene`` / ``health`` /
        ``usage_data`` / ``issues`` / ``crystallization`` blobs. #1082 fixed the
        write half of this pair; this is the read half (#1167).

        A `select` rather than `session.get`, because `get` takes a primary key
        and cannot take a predicate. The cost is losing the identity-map short
        circuit, which this path never relied on: each call opens its own
        session.
        """
        async with get_session() as session:
            result = await session.execute(
                select(CrystallizationReport).where(
                    CrystallizationReport.id == report_id,
                    CrystallizationReport.tenant_id == tenant_id,
                )
            )
            return result.scalar_one_or_none()

    async def report_find_running(
        self,
        tenant_id: str,
        fleet_id: str | None,
    ) -> UUID | None:
        """The in-flight report for this tenant/fleet, if one is genuinely running.

        H-07: this is the short-circuit that ``run_crystallization`` consults, so
        whatever it returns disables crystallization for that tenant until the row
        stops matching. It matched on ``status == 'running'`` and nothing else, so
        a row orphaned by a crashed run — which is what an escaping exception used
        to produce — suppressed every future run, manual and scheduled, forever.

        The guard in ``run_crystallization`` stops NEW orphans appearing. The
        cutoff here is what recovers the ones already in the table, and the
        backstop for the case that guard cannot cover: the failure-marking write
        itself failing.

        ``REPORT_RUNNING_STALE_AFTER`` is a ceiling on a plausible run, not a
        timeout — nothing is cancelled. A run that outlives it simply stops
        holding the lock, so a concurrent run becomes possible; that is the
        deliberate trade against a permanent wedge, and the loser of such a race
        writes a second report row rather than corrupting anything.
        """
        cutoff = datetime.now(UTC) - REPORT_RUNNING_STALE_AFTER
        async with get_session() as session:
            result = await session.execute(
                select(CrystallizationReport.id)
                .where(
                    CrystallizationReport.tenant_id == tenant_id,
                    CrystallizationReport.fleet_id == fleet_id
                    if fleet_id
                    else CrystallizationReport.fleet_id.is_(None),
                    CrystallizationReport.status == "running",
                    CrystallizationReport.started_at > cutoff,
                )
                # H-04 family: ``scalar_one_or_none()`` raises
                # ``MultipleResultsFound`` on two matching rows, which here means
                # a 500 on EVERY call rather than a wedge — and two rows is
                # reachable, because two first calls racing both create one.
                # Nothing in the schema prevents it, so the read degrades instead:
                # newest first, take one. Newest rather than oldest because this
                # answers "is a run in flight", and the newest is the one most
                # likely still alive.
                .order_by(CrystallizationReport.started_at.desc())
                .limit(1)
            )
            return result.scalars().first()

    async def report_add(self, data: dict) -> CrystallizationReport:
        async with get_session() as session:
            report = CrystallizationReport(**self._filter_fields(CrystallizationReport, data))
            session.add(report)
            await session.flush()
            return report

    async def report_update_completed(
        self,
        report_id: UUID,
        *,
        tenant_id: str,
        status: str,
        completed_at: datetime,
        duration_ms: int,
        summary: dict,
        hygiene: dict,
        health: dict,
        usage_data: dict,
        issues: list,
        crystallization: dict,
    ) -> bool:
        """Finalize one report. ``False`` when no row matches both id and tenant.

        ``tenant_id`` is part of the predicate, so a report belonging to another
        tenant is indistinguishable from one that does not exist — the caller
        turns both into the same 404 rather than confirming the id is real.

        The SET clause is assembled from the keyword arguments above, so no
        caller-supplied key reaches it and neither ``id`` nor ``tenant_id`` is
        writable through this path.
        """
        async with get_session() as session:
            result = await session.execute(
                sql_update(CrystallizationReport)
                .where(
                    CrystallizationReport.id == report_id,
                    CrystallizationReport.tenant_id == tenant_id,
                )
                .values(
                    status=status,
                    completed_at=completed_at,
                    duration_ms=duration_ms,
                    summary=summary,
                    hygiene=hygiene,
                    health=health,
                    usage_data=usage_data,
                    issues=issues,
                    crystallization=crystallization,
                )
            )
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]

    async def report_list_by_tenant(
        self,
        tenant_id: str,
        limit: int = 10,
        offset: int = 0,
    ) -> list[CrystallizationReport]:
        async with get_session() as session:
            result = await session.execute(
                select(CrystallizationReport)
                .where(CrystallizationReport.tenant_id == tenant_id)
                .order_by(CrystallizationReport.started_at.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(result.scalars().all())

    async def report_get_latest_completed(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> CrystallizationReport | None:
        """The most recently STARTED completed report, optionally one fleet's.

        ``fleet_id`` was accepted by ``GET /reports/latest`` and dropped on the
        floor, which made this the wrong clock for the only caller that passes
        it. ``_type_ii_watermark`` uses the returned ``completed_at`` to skip
        subjects with nothing new since the last sweep; handed a *different*
        fleet's more recent run, a fleet whose own sweep is older skips
        subjects that did change. Its own docstring calls that the
        unrecoverable direction.

        Absent ``fleet_id`` means ANY fleet, deliberately unlike the sibling
        ``report_find_running``, where absent means ``fleet_id IS NULL``. The
        two answer different questions: that one asks "is a run in flight for
        exactly this scope", where the tenant-wide run is its own scope and
        must not be blocked by a fleet's. This one backs
        ``GET /crystallize/latest``, a user-facing "show me my most recent
        report" that has no fleet concept in its API at all — filtering to
        ``IS NULL`` here would 404 every tenant that only ever runs
        fleet-scoped crystallization.

        That leaves one gap this cannot close from the server side: a
        tenant-wide run (``fleet_id=None``) still reads across fleets.
        ``_type_ii_watermark`` closes it by discarding a report whose scope is
        not its own — see there.
        """
        report_filter = [
            CrystallizationReport.tenant_id == tenant_id,
            CrystallizationReport.status == "completed",
        ]
        if fleet_id is not None:
            report_filter.append(CrystallizationReport.fleet_id == fleet_id)
        async with get_session() as session:
            result = await session.execute(
                select(CrystallizationReport)
                .where(*report_filter)
                .order_by(CrystallizationReport.started_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    # ══════════════════════════════════════════════════════════════════════
    #  AGENT ACTIVITY DIGEST (AgentActivityDigest) — cached per-agent summaries
    # ══════════════════════════════════════════════════════════════════════

    async def agent_activity_digest_get_latest(
        self,
        tenant_id: str,
        period: str,
        *,
        agent_id: str | None = None,
        as_of: datetime | None = None,
    ) -> list[AgentActivityDigest]:
        """Return every agent row from the most recent run for a tenant/period.

        A "run" is identified by ``run_id``; all its rows share one
        ``window_start``. We pick the latest run (``window_start`` at or before
        ``as_of`` when given — for viewing past snapshots) and return its rows.
        ``agent_id`` narrows to a single agent. Returns ``[]`` when no run
        exists yet — the caller renders "not generated yet", never an error.
        """
        async with get_session() as session:
            # Resolve the latest run_id for this tenant/period. Keying the row
            # fetch on run_id (not window_start) keeps the result to a single
            # coherent run: a same-window re-run mints a new run_id, and the
            # generated_at tie-break makes the newest such run win.
            run_stmt = select(AgentActivityDigest.run_id).where(
                AgentActivityDigest.tenant_id == tenant_id,
                AgentActivityDigest.period == period,
            )
            if as_of is not None:
                run_stmt = run_stmt.where(AgentActivityDigest.window_start <= as_of)
            run_stmt = run_stmt.order_by(
                AgentActivityDigest.window_start.desc(),
                AgentActivityDigest.generated_at.desc(),
            ).limit(1)
            latest_run_id = (await session.execute(run_stmt)).scalar_one_or_none()
            if latest_run_id is None:
                return []

            # Scope to tenant_id as well: a fleet-wide pass shares one run_id
            # across tenants, so run_id alone would return other tenants' rows.
            rows_stmt = select(AgentActivityDigest).where(
                AgentActivityDigest.run_id == latest_run_id,
                AgentActivityDigest.tenant_id == tenant_id,
            )
            if agent_id is not None:
                rows_stmt = rows_stmt.where(AgentActivityDigest.agent_id == agent_id)
            rows_stmt = rows_stmt.order_by(AgentActivityDigest.source_count.desc())
            result = await session.execute(rows_stmt)
            return list(result.scalars().all())

    async def agent_activity_digest_upsert(self, data: dict) -> AgentActivityDigest:
        """Insert or replace one digest row; idempotent on the run window.

        Re-running the same (tenant_id, [fleet_id], agent_id, period,
        window_start) overwrites the prior content — a re-run mints a fresh
        ``run_id`` and refreshes ``generated_at``. Uniqueness is enforced by two
        PARTIAL unique indexes (fleet / no-fleet), and ``ON CONFLICT`` can infer
        only one, so we target the index matching this row's fleet_id NULL-ness.
        """
        async with get_session() as session:
            insert_stmt = pg_insert(AgentActivityDigest).values(**data)
            set_ = {
                "run_id": insert_stmt.excluded.run_id,
                "window_end": insert_stmt.excluded.window_end,
                "narrative": insert_stmt.excluded.narrative,
                "sections": insert_stmt.excluded.sections,
                "subagents": insert_stmt.excluded.subagents,
                "source_count": insert_stmt.excluded.source_count,
                "recall_count": insert_stmt.excluded.recall_count,
                "model": insert_stmt.excluded.model,
                "status": insert_stmt.excluded.status,
                "error_detail": insert_stmt.excluded.error_detail,
                # A re-run's row is freshly generated — stamp update time.
                "generated_at": func.now(),
            }
            if data.get("fleet_id") is None:
                upsert_stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["tenant_id", "agent_id", "period", "window_start"],
                    index_where=text("fleet_id IS NULL"),
                    set_=set_,
                )
            else:
                upsert_stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["tenant_id", "fleet_id", "agent_id", "period", "window_start"],
                    index_where=text("fleet_id IS NOT NULL"),
                    set_=set_,
                )
            await session.execute(upsert_stmt)

            # Re-fetch for a tracked ORM instance: RETURNING on a
            # pg_insert+on_conflict yields a Row, not the ORM object orm_to_dict
            # expects (mirrors relation_upsert). The natural key + fleet_id
            # NULL-ness pins exactly one row.
            select_stmt = select(AgentActivityDigest).where(
                AgentActivityDigest.tenant_id == data["tenant_id"],
                AgentActivityDigest.agent_id == data["agent_id"],
                AgentActivityDigest.period == data["period"],
                AgentActivityDigest.window_start == data["window_start"],
            )
            if data.get("fleet_id") is None:
                select_stmt = select_stmt.where(AgentActivityDigest.fleet_id.is_(None))
            else:
                select_stmt = select_stmt.where(AgentActivityDigest.fleet_id == data["fleet_id"])
            return (await session.execute(select_stmt)).scalar_one()

    async def agent_activity_digest_prune(self, tenant_id: str, older_than: datetime) -> int:
        """Delete this tenant's digest rows generated before ``older_than``
        (retention sweep). Returns the number of rows deleted."""
        async with get_session() as session:
            result = await session.execute(
                delete(AgentActivityDigest).where(
                    AgentActivityDigest.tenant_id == tenant_id,
                    AgentActivityDigest.generated_at < older_than,
                )
            )
            return result.rowcount or 0  # type: ignore[attr-defined]

    # ══════════════════════════════════════════════════════════════════════
    #  TASKS (BackgroundTaskLog)
    # ══════════════════════════════════════════════════════════════════════

    async def task_add_failure(
        self,
        *,
        task_name: str,
        memory_id: UUID | None = None,
        tenant_id: str,
        error_message: str,
        error_traceback: str,
        status: str = "failed",
    ) -> None:
        """Record one background-task outcome.

        ``status`` exists on the model with a ``(tenant_id, status)`` index and
        was hardcoded to ``"failed"`` by this, its only writer — so the column
        and the index the schema built for querying had exactly one value in
        them. ``"cancelled"`` (OSS 09/02 M-56) is the second: work that a
        shutdown stopped, which is not a failure and must not be read as one,
        but is also not a success and needs to be findable.
        """
        async with get_session() as session:
            session.add(
                BackgroundTaskLog(
                    task_name=task_name,
                    memory_id=memory_id,
                    tenant_id=tenant_id,
                    status=status,
                    error_message=error_message[:1000],
                    error_traceback=error_traceback,
                    completed_at=datetime.now(UTC),
                )
            )
            await session.flush()

    async def task_list_open_failures(
        self,
        *,
        tenant_id: str,
        task_names: Sequence[str],
        since: datetime,
        limit: int,
        memory_id: UUID | None = None,
        max_reruns_per_memory: int | None = None,
    ) -> list[dict]:
        """A tenant's task outcomes nothing has handled yet, oldest first.

        The read half of this table, which had none: rows still ``failed`` or
        ``cancelled`` for a memory, written since ``since``. A row leaves this
        list when ``task_mark_handled`` moves it on, so a sweep does not pick it
        again.

        ``max_reruns_per_memory`` leaves out every memory whose rows of these
        tasks have been marked ``rerun`` that many times already. A re-run that
        fails writes a fresh row, and without the cap a memory whose work keeps
        failing would be re-run on every sweep until its rows aged out. One
        re-run marks all the memory's open rows in one call, so the cap counts
        distinct ``handled_at`` values, not rows.

        On the replica: a sweep that misses a row written a moment ago finds
        it on its next pass.
        """
        log = BackgroundTaskLog
        stmt = select(log.id, log.task_name, log.memory_id, log.status, log.created_at).where(
            log.tenant_id == tenant_id,
            log.status.in_(TASK_OPEN_STATUSES),
            log.task_name.in_(task_names),
            log.memory_id.is_not(None),
            log.created_at >= since,
        )
        if memory_id is not None:
            stmt = stmt.where(log.memory_id == memory_id)
        if max_reruns_per_memory is not None:
            spent = (
                select(log.memory_id)
                .where(
                    log.tenant_id == tenant_id,
                    log.task_name.in_(task_names),
                    log.status == TASK_RERUN,
                    log.memory_id.is_not(None),
                )
                .group_by(log.memory_id)
                .having(func.count(distinct(log.handled_at)) >= max_reruns_per_memory)
            )
            stmt = stmt.where(log.memory_id.not_in(spent))
        stmt = stmt.order_by(log.created_at, log.id).limit(limit)
        async with get_read_session() as session:
            rows = (await session.execute(stmt)).all()
        return [
            {
                "id": str(row.id),
                "task_name": row.task_name,
                "memory_id": str(row.memory_id),
                "status": row.status,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    async def task_mark_handled(self, *, tenant_id: str, ids: Sequence[UUID], status: str) -> int:
        """Move a tenant's open task rows to ``status``; returns how many moved.

        Only rows still ``failed`` or ``cancelled`` move, so two sweeps that
        picked the same row cannot both claim it, and a handled row is never
        reopened by a late mark. The rows moved get one ``handled_at``.
        """
        if status not in TASK_HANDLED_STATUSES:
            raise ValueError(f"status must be one of {sorted(TASK_HANDLED_STATUSES)}")
        if not ids:
            return 0
        async with get_session() as session:
            result = await session.execute(
                sql_update(BackgroundTaskLog)
                .where(
                    BackgroundTaskLog.tenant_id == tenant_id,
                    BackgroundTaskLog.id.in_(list(ids)),
                    BackgroundTaskLog.status.in_(TASK_OPEN_STATUSES),
                )
                # ``now()`` is the transaction's time, so every row this call
                # moves gets the same ``handled_at``: what the re-run cap counts.
                .values(status=status, handled_at=func.now())
            )
            return result.rowcount or 0  # type: ignore[attr-defined]

    # ══════════════════════════════════════════════════════════════════════
    # Idempotency inbox
    # ══════════════════════════════════════════════════════════════════════

    async def idempotency_get(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
    ) -> IdempotencyResponse | None:
        """Return the stored idempotency row if live, else None.

        Expired rows are treated as absent so callers transparently
        re-run the request after TTL. The daily purge deletes them
        (``memory_purge_soft_deleted``).
        """
        async with get_session() as session:
            stmt = select(IdempotencyResponse).where(
                IdempotencyResponse.tenant_id == tenant_id,
                IdempotencyResponse.idempotency_key == idempotency_key,
                # Match ``func.now()`` used by ``idempotency_claim``'s
                # ON CONFLICT WHERE so the two paths agree on what
                # "expired" means even when the app and DB clocks drift.
                IdempotencyResponse.expires_at > func.now(),
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def idempotency_claim(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
        expires_at: datetime,
    ) -> IdempotencyResponse | None:
        """Atomically claim ``(tenant_id, idempotency_key)`` for a new
        request. Returns the freshly inserted (or reclaimed) row if the
        caller won the race, ``None`` if a *live* row already existed.

        Expired rows are reclaimed in place: the conflict triggers an
        UPDATE only when ``expires_at`` is in the past. Without that
        clause an expired-but-not-yet-pruned row would block fresh
        claims indefinitely — ``idempotency_get`` filters expired rows
        out, so the middleware would loop forever between "no cache"
        and "claim conflicts" until the daily purge deleted the row.

        The claim row carries ``is_pending=True`` and an empty
        ``response_body``. :meth:`idempotency_record` flips
        ``is_pending`` to False once the handler completes.
        """
        async with get_session() as session:
            stmt = (
                pg_insert(IdempotencyResponse)
                .values(
                    tenant_id=tenant_id,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    response_body={},
                    status_code=0,
                    expires_at=expires_at,
                    is_pending=True,
                )
                .on_conflict_do_update(
                    constraint="pk_idempotency_responses",
                    set_={
                        "request_hash": request_hash,
                        "response_body": {},
                        "status_code": 0,
                        "expires_at": expires_at,
                        "is_pending": True,
                    },
                    # ``func.now()`` evaluates against the DB clock, not the
                    # app clock — avoids a row being treated as still-live
                    # when the app and DB clocks have drifted.
                    where=IdempotencyResponse.expires_at <= func.now(),
                )
                .returning(IdempotencyResponse)
            )
            # ``ON CONFLICT DO UPDATE WHERE`` either inserts a fresh row,
            # reclaims an expired row, or returns nothing — the WHERE
            # blocks the UPDATE on a live row, so RETURNING yields no
            # rows. ``scalar_one_or_none`` cleanly maps that to None
            # (caller must poll for the original request's completion).
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def idempotency_record(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
        response_body: dict,
        status_code: int,
        expires_at: datetime,
    ) -> IdempotencyResponse:
        """Persist the handler's response and clear ``is_pending``.

        Optimistic about the prior :meth:`idempotency_claim` having
        inserted the row: this is an UPDATE-by-(tenant, key, hash) first,
        scoped to the still-pending claim. If no row exists (claim was
        skipped, e.g. legacy callers calling ``upsert`` directly), falls
        back to INSERT ON CONFLICT DO NOTHING and returns whichever row
        wins. The ``request_hash`` filter ensures a late-arriving record
        for an *expired* claim doesn't clobber a fresh claim that
        reclaimed the slot — its UPDATE will match no rows and the
        fallback INSERT will conflict against the new claim, returning
        the new row's state.
        """
        async with get_session() as session:
            update_stmt = (
                sql_update(IdempotencyResponse)
                .where(
                    IdempotencyResponse.tenant_id == tenant_id,
                    IdempotencyResponse.idempotency_key == idempotency_key,
                    IdempotencyResponse.request_hash == request_hash,
                    IdempotencyResponse.is_pending.is_(True),
                )
                .values(
                    response_body=response_body,
                    status_code=status_code,
                    expires_at=expires_at,
                    is_pending=False,
                )
                .returning(IdempotencyResponse)
            )
            result = await session.execute(update_stmt)
            row = result.scalar_one_or_none()
            if row is not None:
                return row

            insert_stmt = (
                pg_insert(IdempotencyResponse)
                .values(
                    tenant_id=tenant_id,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    response_body=response_body,
                    status_code=status_code,
                    expires_at=expires_at,
                    is_pending=False,
                )
                .on_conflict_do_nothing(constraint="pk_idempotency_responses")
                .returning(IdempotencyResponse)
            )
            result = await session.execute(insert_stmt)
            row = result.scalar_one_or_none()
            if row is not None:
                return row

            existing = await session.execute(
                select(IdempotencyResponse).where(
                    IdempotencyResponse.tenant_id == tenant_id,
                    IdempotencyResponse.idempotency_key == idempotency_key,
                )
            )
            row = existing.scalar_one_or_none()
            if row is None:
                # The daily purge pruned the conflicting row between our
                # INSERT (which got DO NOTHING because the row existed)
                # and this SELECT. Vanishingly rare; raising explicitly
                # gives a 500 with an actionable log line instead of a
                # cryptic NoResultFound traceback.
                raise RuntimeError(
                    f"idempotency row ({tenant_id!r}, {idempotency_key!r}) "
                    "vanished between INSERT conflict and SELECT — "
                    "likely pruned by the daily purge mid-request"
                )
            if row.is_pending:
                # Expiry-reclaim race: our (slow) handler's pending row
                # expired, a fresh request reclaimed the slot with a
                # different hash, and now WE try to record a response
                # against a slot that's no longer ours. The UPDATE
                # missed (hash mismatch in the WHERE), the INSERT
                # conflicted, and the SELECT returned the new claim's
                # pending row (status_code=0, is_pending=True). Returning
                # that to the caller would silently cache zero-state
                # data; raise loudly so the middleware's outer
                # try/except degrades to no-cache instead.
                raise RuntimeError(
                    f"idempotency row ({tenant_id!r}, {idempotency_key!r}) "
                    "is still pending under a different claim — the original "
                    "pending TTL likely elapsed and the slot was reclaimed"
                )
            if row.request_hash != request_hash:
                # Same expiry-reclaim shape as above but the new claim
                # already finished. The SELECT has no ``request_hash``
                # filter (it can't — the new claim's hash is unknown
                # ahead of time), so silently returning would cache the
                # OTHER request's response under the original caller's
                # hash. Raise so the caller sees a clear failure rather
                # than a wrong-data replay.
                raise RuntimeError(
                    f"idempotency row ({tenant_id!r}, {idempotency_key!r}) "
                    "holds a different request hash — slot reclaimed by a "
                    "fresh request that completed before our record() arrived"
                )
            return row

    async def idempotency_upsert(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
        response_body: dict,
        status_code: int,
        expires_at: datetime,
    ) -> IdempotencyResponse:
        """Backwards-compatible alias for :meth:`idempotency_record`.

        Existing callers that do single-shot upsert without a prior
        claim continue to work. New code should use the
        ``claim`` + ``record`` pair to close the concurrent-handler
        race window.
        """
        return await self.idempotency_record(
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response_body=response_body,
            status_code=status_code,
            expires_at=expires_at,
        )

    async def idempotency_release(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
    ) -> bool:
        """Delete a still-PENDING claim so a retry can run afresh.

        Called when the handler that claimed the key failed before
        recording a response. Without it the pending row blocks every
        retry with "still in progress" until its pending TTL lapses,
        masking the real (often deterministic) error. Scoped to
        ``is_pending`` and the claim's ``request_hash`` so a completed
        response is never discarded. Returns whether a row was deleted.
        """
        async with get_session() as session:
            result = await session.execute(
                delete(IdempotencyResponse).where(
                    IdempotencyResponse.tenant_id == tenant_id,
                    IdempotencyResponse.idempotency_key == idempotency_key,
                    IdempotencyResponse.request_hash == request_hash,
                    IdempotencyResponse.is_pending.is_(True),
                )
            )
            return (result.rowcount or 0) > 0  # type: ignore[attr-defined]
