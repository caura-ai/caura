import asyncio
import logging
import re
import time
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import JSONResponse

from common import permanent_failure
from common.constants import (
    QUARANTINE_EXITS,
    QUARANTINE_REJECT_ACTION,
    QUARANTINE_RELEASE_ACTION,
    QUARANTINED_MEMORY_STATUS,
    SESSION_ROLLBACK_ACTION,
)
from common.embedding import embedding_configured
from common.enrichment.constants import SERVER_RESERVED_MEMORY_TYPES
from core_api import openapi_responses as _oar
from core_api import request_phase
from core_api.agent_ids import (
    ALWAYS_RESERVED_AGENT_IDS,
    DEFAULT_AGENT_ID,
    AgentIdentity,
    canonical_service_agent_id,
    effective_write_agent_id,
)
from core_api.auth import AuthContext, get_auth_context
from core_api.clients.storage_client import PermanentStorageWriteError, get_storage_client
from core_api.config import settings as app_settings
from core_api.constants import (
    DEFAULT_LIST_LIMIT,
    MAX_LIST_LIMIT,
    MEMORY_STATUSES_PATTERN,
)
from core_api.errors import (
    AUTH_AGENT_TRUST_TOO_LOW,
    AUTH_FLEET_SCOPE_FORBIDDEN,
    AUTH_PERSON_REQUIRED,
    AUTH_TARGET_AGENT_RESTRICTED,
    REQUEST_BUDGET_EXCEEDED,
    coded_detail,
)
from core_api.middleware.idempotency import (
    IDEMPOTENCY_HEADER,
    IdempotencyGuard,
    idempotency_for,
    idempotency_key_from_metadata,
    release_claim_on_error,
)
from core_api.middleware.per_tenant_concurrency import per_tenant_slot
from core_api.middleware.rate_limit import llm_limit, search_limit, write_bulk_limit, write_limit
from core_api.pagination import cursor_sortable, decode_cursor, encode_cursor
from core_api.schemas import (
    BatonNotice,
    BulkMemoryCreate,
    BulkMemoryItem,
    BulkMemoryResponse,
    CorrectionNotice,
    EmptyRecallHint,
    HeldMemoryPage,
    IngestCommitRequest,
    IngestRequest,
    MemoryCreate,
    MemoryDetailResponse,
    MemoryOut,
    MemoryUpdate,
    PaginatedMemoryResponse,
    RecallRequest,
    RedistributeRequest,
    RedistributeResponse,
    SearchDiagnostic,
    SearchRequest,
    SearchResponse,
    SearchWarning,
    SessionRollbackRequest,
    SessionRollbackResponse,
    STMWriteResponse,
    UsageSummary,
)
from core_api.services import baton_notices
from core_api.services.agent_identity import reserved_write_refusal
from core_api.services.agent_scope import explain_agent_scope
from core_api.services.agent_service import (
    authorize_memory_access,
    bound_to_no_fleet,
    broker_label,
    broker_owned_agent_id,
    enforce_delete,
    enforce_fleet_read_many,
    enforce_fleet_write,
    enforce_transition,
    enforce_verify,
    enforce_visibility_write,
    get_or_create_agent,
    lookup_agent,
    memory_reader,
    readable_without_a_fleet,
    refuse_restricted_reader,
    resolve_read_fleet_gate,
    resolve_write_agent,
)
from core_api.services.audit_service import (
    log_action,
    log_cross_tenant_read,
    log_pinned_cross_tenant_read,
    log_widened_cross_tenant_read,
    rows_per_tenant,
)
from core_api.services.caller_identity import enforce_named_agent_ownership, missing_agent_id_error
from core_api.services.correction_notices import finish_notices, start_notices
from core_api.services.ingest_service import (
    ALLOWED_INGEST_MIME_TYPES,
    BINARY_INGEST_MIME_TYPES,
    INGEST_DOCUMENTS_COLLECTION,
    INGEST_MAX_INPUT_BYTES,
    TEXT_INGEST_MIME_TYPES,
    _extract_with_kreuzberg,
    decode_text_body,
    ingest_commit,
    ingest_preview,
)
from core_api.services.memory_corrections import on_status_corrected
from core_api.services.memory_exposure import schedule_exposure
from core_api.services.memory_field import (
    FIELD_DEFAULT_LIMIT,
    FIELD_MAX_LIMIT,
    SINCE_MAX,
    FieldBusyError,
    FieldPreparingError,
    get_memory_field,
)
from core_api.services.memory_service import (
    _memory_to_out,
    create_memories_bulk,
    create_memory,
    search_memories,
    soft_delete_memory,
    update_memory,
)
from core_api.services.receipt_validation import annotate_memory_receipts
from core_api.services.release_replay import REPLAY_TASK, replay_released_write
from core_api.services.system_metadata import extract_system_metadata
from core_api.services.task_tracker import tracked_task
from core_api.services.tenants import list_active_tenant_ids
from core_api.services.trust_service import parse_trust_error, require_trust
from core_api.services.usage_service import (
    bulk_check_and_increment,
    charges_write_quota,
    check_and_increment,
    plan_limit_gated,
    recall_operation,
    set_usage_headers,
)
from core_api.services.verification import change_verification, verifier_id
from core_api.tasks import track_task

logger = logging.getLogger(__name__)


def _require_uuid_list(values: object, field: str) -> list:
    """Return ``values`` once it is a list of parseable UUIDs, else 422 (OSS 09/02 L-24).

    Owns the shape check as well as the element check so a caller cannot honour
    one and forget the other — that split is what let ``{"ids": "abc"}`` through
    as a 3-item iterable of characters. Validates at the boundary rather than at
    the storage call, so a caller's typo is their 422 instead of our 500, and
    names the offending value because these lists run to hundreds of ids and
    "one of them is bad" is not an actionable error message.

    Only ``ValueError`` is caught: ``str(value)`` always yields a ``str`` for any
    JSON-representable input, and ``UUID(<str>)`` raises nothing else.
    """
    if not isinstance(values, list):
        raise HTTPException(status_code=422, detail=f"'{field}' must be a list")
    for value in values:
        try:
            UUID(str(value))
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail=f"'{field}' must contain only UUID strings (got {value!r})",
            ) from None
    return values


router = APIRouter(tags=["Memory"])

_REST_RESERVED_CREDENTIAL_MESSAGE = (
    'Verified agent identity "{agent_id}" is reserved and cannot authenticate '
    "a REST write. Re-provision the credential with a unique home agent identity "
    '(for example, "main-<install_id>") and retry; a body agent_id cannot override '
    "an authenticated credential."
)


def _resolve_rest_write_agent_id(auth: AuthContext, claimed_id: str) -> str:
    """Apply REST binding with the staged reserved-``main`` migration.

    The feature flag remains a deliberate emergency rollback. A reserved
    verified identity follows the existing allow → warn → reject rollout: the
    caller-named escape hatch survives during observation, including its spoof
    risk, then fails closed when the reserved-id policy reaches reject.
    """
    if not app_settings.bind_write_identity_to_auth or not auth.agent_id:
        return canonical_service_agent_id(claimed_id)
    verified_id = auth.agent_id
    if verified_id in ALWAYS_RESERVED_AGENT_IDS:
        # Reject is deterministic and must precede idempotency, but a rejected
        # attempt is not a write and must not increment the rollout counter.
        if app_settings.reserved_agent_id_policy == "reject":
            raise HTTPException(
                status_code=409,
                detail=_REST_RESERVED_CREDENTIAL_MESSAGE.format(agent_id=verified_id),
            )
        return effective_write_agent_id(verified_id, claimed_id) or claimed_id
    return canonical_service_agent_id(verified_id)


def _credential_write_agent_id(auth: AuthContext) -> str | None:
    """The write identity an omitted body ``agent_id`` falls back to, or None.

    ax-0917-m-16. ``agent_id`` was mandatory in the body on every non-standalone
    write — including for a credential whose agent identity the gateway had
    already verified and injected as ``X-Agent-ID``. So an agent-scoped caller
    had to repeat its own name in every request, and
    ``_resolve_rest_write_agent_id`` then DISCARDED what it sent and wrote under
    the verified id anyway: a required field whose value never reached a row.
    The MCP plane never asked for it (``_refuse_default_agent_on_gateway``
    returns early once ``X-Agent-ID`` resolved), so the two transports disagreed
    about the same credential.

    THIS WIDENS NOTHING, and that is the point rather than a hope. It returns
    only the identity that already wins, under the same flag that makes it win,
    so an omitted field resolves to exactly what repeating the credential's own
    id resolves to. It is a default, not a trust decision: the body value stays
    unable to override the credential, and a credential carrying no agent
    identity still gets the 422 — defaulting THAT would collapse every anonymous
    write onto one shared identity, which is the whole reason the 422 exists.

    A reserved verified id (``main``) is deliberately excluded rather than
    forgotten. The ``reserved_agent_id_policy`` migration relies on the BODY
    naming a real identity for those credentials — that is the escape hatch
    ``effective_write_agent_id`` keeps open while the policy is allow/warn — so
    there is nothing here worth falling back to, and filling one in would
    attribute the write to ``main``. They keep the 422 and its instruction to
    name a real agent.
    """
    # Gated on the same flag as the binding it mirrors: with the emergency
    # rollback thrown, this route resolves exactly as it did before.
    if not app_settings.bind_write_identity_to_auth:
        return None
    verified_id = auth.agent_id
    if not verified_id or verified_id in ALWAYS_RESERVED_AGENT_IDS:
        return None
    return canonical_service_agent_id(verified_id)


def _observe_rest_reserved_write(auth: AuthContext, chosen_id: str) -> None:
    """Emit one warn event for a gated write that escaped reserved ``main``.

    A reserved final identity is observed by the shared service-layer guard;
    a unique fallback bypasses that guard, so observe it here instead, alongside
    the service call and after the same ownership/fleet gates.
    """
    if (
        app_settings.reserved_agent_id_policy == "warn"
        and auth.agent_id in ALWAYS_RESERVED_AGENT_IDS
        and chosen_id not in ALWAYS_RESERVED_AGENT_IDS
    ):
        reserved_write_refusal(auth.agent_id)


def _reject_reserved_memory_type(memory_type: str | None, *, index: int | None = None) -> None:
    """C3/C8 — reject agent-supplied reserved memory types at the API boundary.

    Reserved types (``outcome``, ``rule``, ``insight``) are emitted by the
    server's internal write paths — evolve_service for outcome/rule,
    insights_service for insight. Agents writing them explicitly creates
    rows that downstream queries treat as system-authored, polluting
    insights / RL signals. Internal callers go through
    ``services.memory_service.create_memory`` directly and bypass this
    check; only the REST + MCP entry points are gated.

    ``index`` names the offending row in a bulk request so the operator
    can find it; absent on the single-write path.
    """
    if memory_type is None or memory_type not in SERVER_RESERVED_MEMORY_TYPES:
        return
    # ``memory_type`` is a ``MemoryType`` str-Enum value; ``!r`` would render
    # ``<MemoryType.INSIGHT: 'insight'>`` which leaks the wrapper into the
    # operator-facing message. ``.value`` (when present) gives the raw slug
    # the API actually accepts; plain ``str(...)`` is the fallback.
    slug = memory_type.value if hasattr(memory_type, "value") else str(memory_type)
    detail = (
        f"memory_type='{slug}' is server-reserved and cannot be "
        "supplied on writes. Use caura_evolve for outcome/rule or "
        "caura_insights for insight; for agent-authored reflections, "
        "use memory_type='fact' (or omit memory_type to auto-classify)."
    )
    if index is not None:
        detail = f"items[{index}]: {detail}"
    raise HTTPException(status_code=422, detail=detail)


@router.get("/tenants", responses={200: {"model": list[str]}})
async def list_tenants(
    auth: AuthContext = Depends(get_auth_context),
):
    """Return distinct tenant IDs that have memories."""
    auth.enforce_admin()
    return sorted(await get_storage_client().list_active_tenants())


@router.get("/fleets", responses={200: {"model": list[_oar.FleetDistributionItem]}})
async def list_fleets(
    tenant_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """Return distinct fleet_ids with memory counts."""
    if tenant_id:
        # Read endpoint — honors cross-tenant readable set.
        auth.enforce_readable_tenant(tenant_id)
    elif not auth.is_admin:
        # Non-admin must specify a tenant_id
        if not auth.tenant_id:
            raise HTTPException(status_code=400, detail="tenant_id is required")
        tenant_id = auth.tenant_id
    # No ``agent_id`` accepted on this route, so there's no caller identity
    # that could legitimately see ``scope_agent`` rows — exclude them the same
    # way ``memory_repository.list_by_filters`` and ``/memories/stats`` do, so
    # the counts don't overstate what ``GET /api/v1/memories?fleet_id=X`` would
    # actually return. The storage endpoint applies this exclusion server-side
    # when ``exclude_scope_agent=True``. A person sees every scope there, so
    # their counts keep them (``AuthContext.is_person``).
    return await get_storage_client().memory_fleet_distribution(
        tenant_id, exclude_scope_agent=not auth.is_person
    )


async def _gate_fleet_read(
    auth: AuthContext,
    tenant_id: str | None,
    caller_agent_id: AgentIdentity | None,
    fleet_id: str | None,
) -> None:
    """Apply the read trust gates, under the condition they need to be
    meaningful — in one place, because four read routes had to agree on it.

    The condition is not a style choice. The gates resolve a trust ladder for a
    *verifiable* caller, so they need an authenticated tenant, a resolved tenant
    to check against, and an agent identity to resolve. A tenant/user credential
    that names no agent is tenant-wide by design; there is nothing to rank.

    Two gates. An agent at trust 0 reads nothing, with or without a fleet
    (``refuse_restricted_reader``), unless the caller is a signed-in person: a
    person's ``agent_id`` filters the rows, it does not choose what the person
    may see, so a disabled agent's rows stay listable from the dashboard. And a
    named fleet goes through the cross-fleet ladder (``enforce_fleet_read_many``).

    ``_resolve_scoped_read`` below states this same condition in prose as the
    thing its callers are expected to match. This makes the prose executable:
    the list, stats, count and map routes match it by calling one function
    rather than by copies staying in step. Count is the route that proves the
    point — it is the neighbour that never got the gate at all.
    """
    if not (auth.tenant_id and tenant_id and caller_agent_id):
        return
    if auth.is_person and not fleet_id:
        return
    # The primary, as for every trust decision: trust 0 disables an agent, and
    # a replica that lags would let a just-disabled one keep reading.
    agent = await lookup_agent(tenant_id, caller_agent_id, read=False)
    if not auth.is_person:
        refuse_restricted_reader(agent, caller_agent_id)
    if fleet_id and agent is not None:
        await enforce_fleet_read_many(tenant_id, caller_agent_id, [fleet_id], agent=agent)


async def _effective_include_deleted(auth: AuthContext, include_deleted: bool) -> bool:
    """``include_deleted`` as the caller is allowed to have it.

    Soft-deleted rows are a trust-3 read for an agent credential, the rule MCP
    ``caura_list`` / ``caura_stats`` already apply (``include_deleted and trust
    >= 3``): below that the flag is silently ignored, so a retracted row stays
    retracted for the agents a delete was meant to hide it from. Tenant keys
    and sessions carry no trust level and keep the flag as sent. An
    unregistered agent identity has no trust row and resolves to False.
    """
    if not include_deleted or not auth.agent_id or not auth.tenant_id:
        return include_deleted
    agent = await lookup_agent(auth.tenant_id, auth.agent_id)
    return agent is not None and agent.get("trust_level", 0) >= 3


async def _resolve_scoped_read(
    scope: str,
    *,
    auth_tenant_id: str | None,
    tenant_id: str | None,
    caller_agent_id: str | None,
    fleet_id: str | None,
    written_by: str | None,
) -> tuple[str | None, str | None]:
    """Resolve ``(author_filter, effective_fleet_id)`` for an explicit ``scope``
    on the read-enumeration routes, and enforce the trust ladder.

    ``scope`` is opt-in: the routes only call this when the caller supplied it,
    so an omitted ``scope`` leaves the historical REST behaviour untouched (the
    dashboard passes none). It exists because the plugin and the MCP tools
    advertise a ``scope``/``written_by`` contract that GET /memories previously
    dropped on the floor — FastAPI ignores undeclared query params, so
    ``caura_list {agent_id:'me', written_by:'agent-b'}`` silently answered with
    the caller's OWN memories instead of agent-b's.

    The ladder itself is ``resolve_read_fleet_gate`` — the same implementation
    the MCP ``caura_list`` / ``caura_stats`` handlers call — so a scoped read
    over REST cannot be a cheaper way to reach rows the MCP surface gates.
    Without that, ``scope='all'`` would be a trust-1 tenant-wide read here while
    MCP requires trust ≥ 2.

    The gate needs a *verifiable* caller to resolve against, so it runs under
    the same condition ``enforce_fleet_read`` already uses on these routes
    (``auth.tenant_id and tenant_id and caller_agent_id``). A tenant/user
    credential has no agent identity and is tenant-wide by design; the trust
    ladder is an agent-scoped concept and does not apply to it. ``scope='agent'``
    is the exception — it names an identity it cannot resolve — so it is
    rejected outright rather than silently degrading to "no author filter",
    which would widen the very read the caller asked to narrow.
    """
    if scope == "agent":
        if not caller_agent_id:
            raise HTTPException(
                status_code=400,
                detail="scope='agent' requires an agent identity: authenticate with an agent credential or pass agent_id.",
            )
        if written_by is not None and written_by != caller_agent_id:
            raise HTTPException(
                status_code=400,
                detail=f"written_by must be omitted or match your own agent_id ('{caller_agent_id}') when scope='agent'.",
            )
        # Mirrors the MCP handlers' ``effective_written_by``: scope='agent'
        # pins the author filter to the caller regardless of other filters.
        author_filter: str | None = caller_agent_id
    else:
        author_filter = written_by

    if auth_tenant_id and tenant_id and caller_agent_id:
        min_level, fleet_id = await resolve_read_fleet_gate(tenant_id, caller_agent_id, scope, fleet_id)
        # Read-only path: gate on ``terr`` only. ``caura_list`` is the canonical
        # "soft-pass OK" call site (see require_trust's warning) — an
        # unregistered agent_id is cosmetic here because nothing is persisted.
        _, _, terr = await require_trust(tenant_id, caller_agent_id, min_level=min_level)
        if terr:
            raise HTTPException(
                status_code=403,
                detail=coded_detail(AUTH_AGENT_TRUST_TOO_LOW, parse_trust_error(terr)),
            )
    return author_filter, fleet_id


@router.get("/memories", response_model=PaginatedMemoryResponse)
@search_limit
async def list_memories(
    request: Request,
    response: Response,
    tenant_id: str | None = Query(default=None),
    fleet_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    scope: str | None = Query(
        default=None,
        pattern=r"^(agent|fleet|all)$",
        description=(
            "Opt-in read scope, mirroring the MCP/plugin contract. 'agent' = your own "
            "memories (trust >= 1); 'fleet' = cross-agent within a fleet (own fleet "
            "trust >= 1, a different fleet trust >= 2); 'all' = tenant-wide (trust >= 2). "
            "Omit for the historical behaviour, where `agent_id` is the author filter. "
            "Unrelated to the `visibility` parameter despite the shared word: this "
            "selects how wide to look at read time, `visibility=scope_*` filters on "
            "the tier a writer stamped on the row. Keystone routes spell their own "
            "scope with a different enum again ('tenant' where this says 'all')."
        ),
    ),
    written_by: str | None = Query(
        default=None,
        description=(
            "Author filter. Distinct from `agent_id`, which also serves as the "
            "visibility identity; falls back to `agent_id` when omitted."
        ),
    ),
    memory_type: str | None = Query(default=None),
    exclude_memory_types: list[str] | None = Query(default=None),
    created_after: datetime | None = Query(default=None),
    created_before: datetime | None = Query(default=None),
    status: str | None = Query(default=None),
    visibility: str | None = Query(
        default=None,
        description=(
            "Filter on the write-time visibility tier stamped on the row "
            "(`scope_agent`, `scope_team`, `scope_org`). Not the `scope` "
            "parameter above, which chooses read breadth — the two words look "
            "alike and control different things."
        ),
    ),
    run_id: str | None = Query(default=None),
    baton_id: str | None = Query(
        default=None,
        max_length=128,
        description=(
            "Only memories linked to this handoff baton (`metadata.baton_id`). "
            "Narrows the caller's visibility; never widens it."
        ),
    ),
    weight_min: float | None = Query(default=None, ge=0, le=1),
    weight_max: float | None = Query(default=None, ge=0, le=1),
    cursor: str | None = Query(default=None),
    sort: str = Query(
        default="created_at",
        pattern=r"^(created_at|weight|memory_type|agent_id|status|recall_count|fleet_id|tenant_id|expires_at|deleted_at)$",
    ),
    order: str = Query(default="desc", pattern=r"^(asc|desc)$"),
    offset: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(
        default=DEFAULT_LIST_LIMIT,
        ge=1,
        le=MAX_LIST_LIMIT,
        description=(
            f"Items per page, 1-{MAX_LIST_LIMIT}. A value above {MAX_LIST_LIMIT} is rejected "
            "with 422 (not silently clamped); page via `cursor`/`offset` for more."
        ),
    ),
    include_deleted: bool = Query(
        default=False,
        description=(
            "Include soft-deleted rows. Honoured for tenant credentials; an agent "
            "credential needs trust >= 3, below which it is ignored (as on MCP "
            "`caura_list`)."
        ),
    ),
    auth: AuthContext = Depends(get_auth_context),
):
    """List memories with filtering, sorting, and pagination.

    **Visibility scoping:** When ``agent_id`` is provided, the caller can see
    their own ``scope_agent`` memories plus all ``scope_team``/``scope_org``
    memories. When ``agent_id`` is omitted, ``scope_agent`` memories are hidden
    (safe default). This means memory types like ``insight`` that are typically
    created with agent-scoped visibility will only appear when ``agent_id`` is
    passed. A signed-in person (a dashboard session or JWT through the gateway)
    sees every scope, whatever ``agent_id`` says, as ``GET /memories/{id}``
    already lets them open any row.

    **Author filter:** ``written_by`` selects the authoring agent. It is separate
    from ``agent_id`` (the visibility identity) so a caller can ask for a peer's
    authored rows without claiming that peer's identity; ``agent_id`` remains the
    author filter when ``written_by`` is omitted. Filtering by author only ever
    narrows the caller's existing visibility — it cannot surface a row an
    unfiltered list would have hidden.

    **Scope:** ``scope`` is optional and mirrors the MCP / plugin ``caura_list``
    contract, including its trust ladder (see ``_resolve_scoped_read``). Omit it
    and the route behaves exactly as before.

    **Pagination:** Both cursor-based and offset-based pagination are supported.
    Cursor pagination (via ``cursor``) is recommended for large datasets and only
    works with ``sort=created_at&order=desc``. Offset pagination works with any
    sort order.
    """
    # Capture whether the caller explicitly pinned tenant_id BEFORE we
    # default it to home below. This drives the cross-tenant widening
    # decision: pinned → single-tenant scope; omitted + cross-tenant
    # credential → widen across the readable set.
    tenant_id_explicit = bool(tenant_id)
    if tenant_id:
        auth.enforce_readable_tenant(tenant_id)
    elif not auth.is_admin:
        if not auth.tenant_id:
            raise HTTPException(status_code=400, detail="tenant_id is required")
        tenant_id = auth.tenant_id
    if not tenant_id:
        # An admin naming no tenant. Storage reads one tenant here, and
        # forwarding none came back as a 500 (audit 10/01 L-23);
        # ``/memories/count`` below already answers this 400.
        raise HTTPException(status_code=400, detail="tenant_id is required")
    # Visibility/fleet identity: prefer the gateway-authenticated agent over the
    # caller-supplied query param so an agent credential can't widen its view by
    # passing a peer's agent_id (which would expose that peer's scope_agent rows)
    # or by omitting it. The query param stays the AUTHOR filter (written_by).
    # A tenant/user credential (auth.agent_id None) keeps using the param, as the
    # dashboard intends.
    if agent_id is not None:
        agent_id = canonical_service_agent_id(agent_id)
    if written_by is not None:
        written_by = canonical_service_agent_id(written_by)
    caller_agent_id = auth.effective_agent_id(agent_id)
    await enforce_named_agent_ownership(auth, caller_agent_id)
    # ``written_by`` is the author filter; ``agent_id`` keeps serving as that
    # filter when ``written_by`` is omitted, so existing callers are unaffected.
    author_filter = written_by if written_by is not None else agent_id
    if scope is not None:
        # An explicit scope decides the author filter and the trust bar, and may
        # PIN fleet_id to the caller's home fleet (the L1 case). enforce_fleet_read
        # below then re-checks the pinned value, which is by definition the
        # caller's own fleet and passes.
        author_filter, fleet_id = await _resolve_scoped_read(
            scope,
            auth_tenant_id=auth.tenant_id,
            tenant_id=tenant_id,
            caller_agent_id=caller_agent_id,
            fleet_id=fleet_id,
            written_by=written_by,
        )
    # Not redundant with the ladder above: scope='agent' resolves to L1 WITHOUT
    # inspecting the fleet it was handed, so this is the only thing standing
    # between a constrained caller and `scope=agent&fleet_id=<someone else's>`.
    await _gate_fleet_read(auth, tenant_id, caller_agent_id, fleet_id)

    # An inverted range matches nothing. Say so rather than serving an empty
    # page the caller reads as "no such memories".
    if weight_min is not None and weight_max is not None and weight_min > weight_max:
        raise HTTPException(
            status_code=422,
            detail=f"weight_min ({weight_min}) must not exceed weight_max ({weight_max}).",
        )

    # Cursor-based pagination (only applies to created_at descending sort)
    if cursor and not cursor_sortable(sort, order):
        raise HTTPException(
            status_code=400,
            detail="Cursor pagination is only supported with sort=created_at and order=desc",
        )
    c_ts = c_id = None
    if cursor:
        try:
            c_ts, c_id = decode_cursor(cursor)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")

    # `agent_id` in the REST route is both the author filter AND the
    # visibility-scoping identity. When present, the caller can see their
    # own scope_agent memories. When absent, scope_agent memories are
    # hidden (safe default — fixes the scope_agent visibility gap).
    # ``written_by`` splits the two apart when a caller needs a different
    # author than itself; ``author_filter`` above holds the resolved value.
    # A person has no visibility identity and keeps every scope_agent row
    # (``AuthContext.is_person``); ``caller_agent_id`` still drives the fleet
    # gate and the scope ladder above.
    # Cross-tenant widening: when the caller's credential carries a
    # readable set wider than home AND didn't pin tenant_id, storage
    # widens to ``tenant_id = ANY($readable)``. Pinning to one tenant
    # keeps the result scoped (the gate above already verified access).
    # Routed through core-storage-api (same visibility predicate + cursor
    # + readable-set widening the MCP list path uses).
    list_payload: dict = {
        "tenant_id": tenant_id or "",
        # visibility scoping (authenticated identity); none for a person
        "caller_agent_id": None if auth.is_person else caller_agent_id,
        "include_scope_agent": auth.is_person,
        "caller_tenant_id": auth.tenant_id,  # ...matched in the caller's home tenant only
        "fleet_id": fleet_id,
        "written_by": author_filter,  # author filter (written_by, else agent_id)
        "memory_type": memory_type,
        "exclude_memory_types": exclude_memory_types,
        "created_after": created_after.isoformat() if created_after else None,
        "created_before": created_before.isoformat() if created_before else None,
        "status": status,
        "run_id": run_id,
        # Handoff batons (HB-10) — narrowing, ANDed after the scoping predicate.
        "baton_id": baton_id,
        "weight_min": weight_min,
        "weight_max": weight_max,
        "include_deleted": await _effective_include_deleted(auth, include_deleted),
        "sort": sort,
        "order": order,
        "limit": limit,
        "offset": offset,
        "cursor_ts": c_ts.isoformat() if c_ts else None,
        "cursor_id": str(c_id) if c_id else None,
        # OSS 09/02 M-27 — declared on this route since it was written and
        # never put in the payload, so ``?visibility=scope_org`` returned the
        # unfiltered page. Narrowing only: storage ANDs it onto a query the
        # visibility-scoping predicate has already bounded, so it cannot reach
        # a row the caller could not already see.
        "visibility": visibility,
        # scope='agent' never widens across tenants — it means "my own memories",
        # which live in the home tenant. Mirrors the MCP handler, which passes
        # ``readable_tenant_ids`` only when scope != 'agent'.
        "readable_tenant_ids": (
            auth.readable_tenant_ids
            if auth.is_cross_tenant_read and not tenant_id_explicit and scope != "agent"
            else None
        ),
    }
    async with per_tenant_slot("search", tenant_id):
        rows = await get_storage_client().list_memories_by_filters(list_payload)

    has_more = len(rows) > limit
    items = [_memory_to_out(m) for m in rows[:limit]]
    items = await annotate_memory_receipts(
        items, authorized_tenant_ids=set(list_payload["readable_tenant_ids"] or [tenant_id])
    )

    next_cursor = None
    # OSS 09/02 L-23 — only mint a cursor this endpoint would accept back.
    # The gate above 400s a cursor unless ``sort=created_at`` and
    # ``order=desc``, but the mint was unconditional, so any other sort handed
    # the caller a token and then refused it on the very next request. Following
    # the documented pagination contract was the way to hit it.
    if has_more and items and cursor_sortable(sort, order):
        last = rows[limit - 1]
        next_cursor = encode_cursor(datetime.fromisoformat(last["created_at"]), UUID(last["id"]))

    # Cross-tenant audit (F2): count per-tenant from served rows. Conditioned on
    # the same expression as ``readable_tenant_ids`` above — scope='agent' does
    # not widen, so logging it as a cross-tenant read would be a false entry.
    source_tenants = auth.source_tenants_for_audit()
    if source_tenants and auth.is_cross_tenant_read and not tenant_id_explicit and scope != "agent":
        counts: dict[str, int] = {}
        for row in rows[:limit]:
            rt = row.get("tenant_id")
            if rt:
                counts[rt] = counts.get(rt, 0) + 1
        await log_cross_tenant_read(
            home_tenant_id=auth.tenant_id,
            home_agent_id=auth.agent_id,
            source_tenants=source_tenants,
            surface="rest_memories_list",
            result_count_by_tenant=counts,
        )
    if tenant_id_explicit:
        # A list pinned to a sibling tenant reads that tenant alone.
        await log_pinned_cross_tenant_read(
            auth, tenant_id, surface="rest_memories_list", result_count=len(items)
        )

    return PaginatedMemoryResponse(items=items, next_cursor=next_cursor)


@router.get("/memories/stats", responses={200: {"model": _oar.MemoryStatsResponse}})
async def memory_stats(
    tenant_id: str | None = Query(default=None),
    fleet_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    scope: str | None = Query(
        default=None,
        pattern=r"^(agent|fleet|all)$",
        description=(
            "Opt-in aggregate scope, mirroring the MCP/plugin contract. 'agent' = your "
            "own memories (trust >= 1); 'fleet' = cross-agent within a fleet (own fleet "
            "trust >= 1, a different fleet trust >= 2); 'all' = tenant-wide (trust >= 2). "
            "Omit for the historical behaviour. Unrelated to `visibility=scope_*`, "
            "which is the tier a writer stamped on the row rather than a read breadth."
        ),
    ),
    memory_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    exclude_memory_types: list[str] | None = Query(default=None),
    created_after: datetime | None = Query(default=None),
    created_before: datetime | None = Query(default=None),
    include_deleted: bool = Query(
        default=False,
        description=(
            "Also count soft-deleted rows. Honoured for tenant credentials; an "
            "agent credential needs trust >= 3, below which it is ignored (as on "
            "MCP `caura_stats`)."
        ),
    ),
    auth: AuthContext = Depends(get_auth_context),
):
    """Aggregate counts: total plus breakdowns by type, agent, and status.

    Also reports ``pending`` (live rows in the same scope still owed an
    embedding, an LLM enrichment, or an atomic-fact fan-out) and ``settled``
    (none of the three). Poll until ``settled`` is true before measuring a
    freshly ingested store.

    Mirrors ``GET /memories``: same visibility scoping, same fleet-read gate, and
    the same optional ``scope`` ladder, so a count can never disagree with the
    list it summarises or be reachable at a lower trust level than the rows it
    counts.
    """
    tenant_id_explicit = bool(tenant_id)
    if tenant_id:
        auth.enforce_readable_tenant(tenant_id)
    elif not auth.is_admin:
        if not auth.tenant_id:
            raise HTTPException(status_code=400, detail="tenant_id is required")
        tenant_id = auth.tenant_id
    if not tenant_id:
        # An admin naming no tenant. Storage reads one tenant here, and
        # forwarding none came back as a 500 (audit 10/01 L-23);
        # ``/memories/count`` below already answers this 400.
        raise HTTPException(status_code=400, detail="tenant_id is required")

    # ``agent_id`` is the author filter. It used to be the visibility identity
    # too, so an agent credential naming a PEER would have learned that peer's
    # private per-type/status counts, and a conflicting value is refused rather
    # than overridden: omit it for the wider aggregate, or name yourself.
    # Visibility now follows the caller (``caller_agent_id`` below, M-104); the
    # refusal stays, since an explicit ``?agent_id=`` is an assertion, not an
    # omission — see ``enforce_self_agent``.
    auth.enforce_self_agent(
        agent_id,
        message=f"agent_id must be omitted or match the authenticated agent ('{auth.agent_id}').",
    )
    if agent_id is not None:
        agent_id = canonical_service_agent_id(agent_id)
    # Was the bare ``auth.agent_id or agent_id``. That is exactly the
    # expression ``effective_agent_id`` exists to name (see its docstring:
    # the bare form is indistinguishable from an audit-attribution line of
    # the same shape), and this is the authorization identity — it gates
    # ``enforce_fleet_read`` below. Same value, via the audited helper. It is
    # also the visibility identity storage counts for, so an agent's own
    # private rows count, as its GET /memories lists them (M-104).
    caller_agent_id = auth.effective_agent_id(agent_id)
    await enforce_named_agent_ownership(auth, caller_agent_id)
    effective_agent_id = agent_id
    if scope is not None:
        # scope='fleet'/'all' drops the per-caller filter so cross-agent
        # aggregates surface; scope='agent' keeps it. Mirrors the MCP handler's
        # ``effective_agent_id``. The returned author filter is unused here —
        # ``effective_agent_id`` is the author filter — but the call still
        # enforces the trust ladder and may pin fleet_id.
        _, fleet_id = await _resolve_scoped_read(
            scope,
            auth_tenant_id=auth.tenant_id,
            tenant_id=tenant_id,
            caller_agent_id=caller_agent_id,
            fleet_id=fleet_id,
            written_by=None,
        )
        effective_agent_id = caller_agent_id if scope == "agent" else None
    # Previously absent here, which let a trust-1 agent read another fleet's
    # breakdown that the list route would have refused.
    await _gate_fleet_read(auth, tenant_id, caller_agent_id, fleet_id)

    # Type/agent/status breakdown (GROUPING SETS) via core-storage-api. Aggregates
    # across the readable set when the caller has cross-tenant read AND didn't pin
    # tenant_id; pinning to a specific tenant returns just that tenant's stats.
    # scope='agent' is home-tenant by definition — same rule as the list route.
    widened = auth.is_cross_tenant_read and not tenant_id_explicit and scope != "agent"
    stats = await get_storage_client().memory_stats_breakdown(
        {
            "tenant_id": tenant_id,
            "fleet_id": fleet_id,
            "agent_id": effective_agent_id,
            # A person counts every scope, as GET /memories lists them.
            "caller_agent_id": None if auth.is_person else caller_agent_id,
            "include_scope_agent": auth.is_person,
            "memory_type": memory_type,
            "status": status,
            # The list's filters too (ENT2-013), so a count summarises the view
            # it labels rather than the coarse set around it. One edge differs:
            # stats' window is half-open, so a row created at exactly
            # ``created_before`` is listed but not counted.
            "run_id": run_id,
            "exclude_memory_types": exclude_memory_types,
            "created_after": created_after.isoformat() if created_after else None,
            "created_before": created_before.isoformat() if created_before else None,
            "include_deleted": await _effective_include_deleted(auth, include_deleted),
            # lme-0929-m-03: additive ``pending`` / ``settled`` block so a caller
            # can tell whether background work (embed / enrich / fan-out) is
            # still due to change the store. REST-only; MCP ``caura_stats``
            # keeps its shape.
            "include_pending": True,
            "readable_tenant_ids": auth.readable_tenant_ids if widened else None,
            # M-94: the agent's own private rows are those in its home tenant,
            # which ``tenant_id`` is not on a read pinned to a sibling.
            "caller_tenant_id": auth.tenant_id,
        }
    )
    if widened:
        await log_widened_cross_tenant_read(
            auth, surface="rest_memories_stats", result_count_by_tenant=stats.get("by_tenant")
        )
    elif tenant_id_explicit:
        await log_pinned_cross_tenant_read(
            auth, tenant_id, surface="rest_memories_stats", result_count=stats.get("total")
        )
    return await _settle_without_an_embedder(stats, tenant_id)


async def _settle_without_an_embedder(stats: dict, tenant_id: str) -> dict:
    """Say whether an embedder is configured, and settle without one (L-224).

    With no embedding provider, every row is stored ``embedding=NULL`` and stays
    so, so ``pending.embedding`` can never reach zero and ``settled`` never
    flipped, though docs/api-reference.md tells callers to poll for it. The
    count stays (those rows are unembedded); ``settled`` then waits only for
    enrichment and fan-out. Resolved for ``tenant_id``, the tenant a
    cross-tenant aggregate is read as.
    """
    pending = stats.get("pending")
    if not isinstance(pending, dict):
        return stats
    from core_api.services.organization_settings import resolve_config

    try:
        tenant_config = await resolve_config(tenant_id)
    except Exception:
        # The same degrade-to-process-provider idiom as the search paths.
        logger.warning("stats: failed to resolve tenant config (tenant=%s)", tenant_id, exc_info=True)
        tenant_config = None
    configured = embedding_configured(tenant_config)
    stats["embedding_configured"] = configured
    if not configured:
        stats["settled"] = not any(count for axis, count in pending.items() if axis != "embedding")
    return stats


@router.get("/memories/count", responses={200: {"model": _oar.MemoryCountResponse}})
async def memory_count(
    tenant_id: str | None = Query(default=None),
    fleet_id: str | None = Query(default=None),
    status: str | None = Query(default=None, pattern=MEMORY_STATUSES_PATTERN),
    auth: AuthContext = Depends(get_auth_context),
):
    """Count live (non-deleted) memories for a tenant, optionally a fleet.

    "Live" is the whole ``LIVE_MEMORY_STATUSES`` set (``active``,
    ``confirmed``, ``pending``) — NOT just the literal ``active`` value, which
    is what this counted before and why tenants whose rows enrichment had
    promoted to ``confirmed``/``pending`` saw 0 while ``GET /memories`` listed
    them. Pass ``status`` to count exactly one status instead.

    A lightweight operational primitive — for type/agent/status breakdowns use
    ``GET /memories/stats``. Declared BEFORE ``/memories/{memory_id}`` so the
    literal ``count`` segment resolves here instead of being parsed as a UUID
    (which previously returned a confusing 422).
    """
    # Tenant resolution mirrors memory_stats: a tenant_id must ALWAYS be
    # resolvable, so an admin omitting it gets 400 — count_active(tenant_id=None)
    # is meaningless to storage (the /count-active endpoint requires tenant_id).
    # memory_stats and list_memories answer the same 400 (audit 10/01 L-23).
    if tenant_id:
        auth.enforce_readable_tenant(tenant_id)
    elif not auth.is_admin:
        if not auth.tenant_id:
            raise HTTPException(status_code=400, detail="tenant_id is required")
        tenant_id = auth.tenant_id
    if not tenant_id:
        raise HTTPException(status_code=400, detail="tenant_id is required")
    # This route sat beside stats and list without the gate, so a trust-1 agent
    # could count another fleet's rows the list route would have refused to show
    # it — the same hole that was closed on stats and missed here.
    caller_agent_id = auth.effective_agent_id(None)
    await _gate_fleet_read(auth, tenant_id, caller_agent_id, fleet_id)
    # Visibility, scoped exactly as ``GET /memories`` scopes the rows this
    # number summarises: ``scope_agent`` rows count only for their own author.
    # Counting them all handed back, as a number, what the list route withholds
    # — peers' private row counts. Excluding them all was the equal and
    # opposite error: an agent credential's own count would then come in UNDER
    # the list it can see.
    #
    # This route takes no ``agent_id`` param, so there is nothing to forge: the
    # identity is the authenticated one or nothing. Its own rows are those in
    # its home tenant, which ``tenant_id`` is not on a count of a sibling (M-94).
    # A person's count keeps every scope, as their list does.
    count = await get_storage_client().count_active(
        tenant_id,
        fleet_id,
        status=status,
        exclude_scope_agent=not auth.is_person,
        caller_agent_id=caller_agent_id,
        caller_tenant_id=auth.tenant_id,
    )
    return {"count": count}


@router.get("/memories/field", responses={200: {"model": _oar.MemoryFieldResponse}})
async def memory_field(
    tenant_id: str = Query(..., min_length=1),
    fleet_id: str | None = Query(default=None),
    agent_id: str | None = Query(
        default=None,
        description=(
            "Visibility identity for a tenant credential, as on `GET /memories`. "
            "An agent credential always reads as itself."
        ),
    ),
    limit: int = Query(
        default=FIELD_DEFAULT_LIMIT,
        ge=1,
        le=FIELD_MAX_LIMIT,
        description=f"Most recent memories to place, 1-{FIELD_MAX_LIMIT}.",
    ),
    since: datetime | None = Query(
        default=None,
        description=(
            "Only memories created after this time (ISO 8601 with a timezone), newest first, "
            f"at most {SINCE_MAX}, positioned on the saved layout for an open map to merge in. "
            "`clusters` is then empty, and `truncated` asks for a full reload. Poll with the "
            "response's `next_since`, which holds back for memories not placed yet."
        ),
    ),
    auth: AuthContext = Depends(get_auth_context),
):
    """A 2D map layout of the caller's memories, computed from their embeddings.

    Each point carries normalised ``x``/``y`` in ``[0, 1]``, its ``cluster``
    (``-1`` when the memory has no embedding yet; those sit near the centre),
    and the list fields a map needs. ``clusters`` carries an anchor, a size and
    a short label per cluster; ``entities`` resolves the ``entity_ids`` on the
    returned points. Superseded and archived memories are included (as on
    ``GET /memories``); deleted ones are not. ``total`` is how many memories
    the caller can see; ``points`` holds the newest ``limit`` of them.

    Same tenant check, fleet-read gate and visibility scoping as
    ``GET /memories``, so the map never places a memory the caller's list would
    not show.

    Positions come from the tenant's saved layout, fitted once and placed
    with the saved model as memories arrive, so a new memory appears without
    a rebuild and no point moves. ``layout_version`` names that layout and
    changes only when it is refitted, which happens in the background once the
    tenant has grown by a quarter; an open map polls with ``since`` for the
    memories written after it, passing each response's ``next_since``, and
    reloads when ``layout_version`` changes or ``truncated`` is set. A tenant's first request fits it: inline
    for a tenant with up to a few thousand embedded memories, and in the
    background for a larger one, when requests answer 429 with
    ``Retry-After`` until the layout is saved. Responses are cached
    in-process for a few minutes and rebuilt when a memory is written,
    edited, embedded, deleted or changes status. Declared before
    ``/memories/{memory_id}`` so ``field`` is not parsed as an id.
    """
    auth.enforce_readable_tenant(tenant_id)
    if agent_id is not None:
        agent_id = canonical_service_agent_id(agent_id)
    # Same identity resolution and fleet gate as ``list_memories``.
    caller_agent_id = auth.effective_agent_id(agent_id)
    await enforce_named_agent_ownership(auth, caller_agent_id)
    await _gate_fleet_read(auth, tenant_id, caller_agent_id, fleet_id)
    scope_body = {
        "tenant_id": tenant_id,
        "caller_agent_id": None if auth.is_person else caller_agent_id,
        "include_scope_agent": auth.is_person,
        "caller_tenant_id": auth.tenant_id,
        "fleet_id": fleet_id,
    }
    if since is not None and since.tzinfo is None:
        raise HTTPException(status_code=422, detail="since must include a timezone")
    try:
        return await get_memory_field(scope_body, limit=limit, since=since)
    except FieldPreparingError:
        raise HTTPException(
            status_code=429,
            detail="The memory map is being prepared; retry shortly.",
            headers={"Retry-After": "5"},
        ) from None
    except FieldBusyError:
        raise HTTPException(
            status_code=429,
            detail="The memory map is busy building; retry shortly.",
            headers={"Retry-After": "2"},
        ) from None


def _require_person(auth: AuthContext, what: str) -> None:
    """Held memories and their review are a person's (g2.7, g2.9): 403 to anyone else."""
    if not auth.is_person:
        raise HTTPException(
            status_code=403,
            detail=coded_detail(
                AUTH_PERSON_REQUIRED, f"{what} is for a signed-in person, not an agent or an API key."
            ),
        )


@router.get("/memories/held", response_model=HeldMemoryPage)
async def list_held_memories(
    tenant_id: str = Query(...),
    session_id: str | None = Query(
        default=None, min_length=1, max_length=200, description="Only what this broker session had held."
    ),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """The memories held for a person's review, newest first, and how many.

    The write gate's queue (g2.9). A held memory shows here, and in the
    inspector opened from here, and nowhere else. A person releases or rejects
    one with ``PATCH /memories/{id}/status``. Pass ``next_cursor`` back as
    ``cursor``; ``total`` counts the whole queue, not only the page. Declared
    BEFORE ``/memories/{memory_id}`` so ``held`` isn't read as an id.
    """
    auth.enforce_tenant(tenant_id)
    _require_person(auth, "The held-memory queue")
    cursor_ts = cursor_id = None
    if cursor:
        try:
            cursor_ts, cursor_id = decode_cursor(cursor)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")
    page = await get_storage_client().list_held_memories(
        tenant_id, session_id=session_id, limit=limit + 1, cursor_ts=cursor_ts, cursor_id=cursor_id
    )
    rows = page["items"]
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = encode_cursor(datetime.fromisoformat(last["created_at"]), UUID(last["id"]))
    items = await annotate_memory_receipts(
        [_memory_to_out(m) for m in rows[:limit]], authorized_tenant_ids={tenant_id}
    )
    return HeldMemoryPage(items=items, next_cursor=next_cursor, total=page["total"])


@router.post("/memories/rollback-session", response_model=SessionRollbackResponse)
async def rollback_session(
    body: SessionRollbackRequest,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Undo what an agent wrote in one broker session (g2.9).

    Its live memories, and the rows derived from them, become ``outdated``, and
    what they had superseded or contradicted ``active`` again; the ones held for review become
    ``cancelled``, as a reject would make them. A person only. Each memory
    changed gets its own ``session.rollback`` audit row naming that person, so
    the trail shows it on the memory. A second rollback of the same session
    changes nothing.
    """
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    _require_person(auth, "Rolling back a session")
    changed = await get_storage_client().rollback_session(tenant_id, body.session_id)
    # Storage has committed the rollback, and a second one changes nothing, so a
    # row missed here is never written. Each is ``critical``: a full audit queue
    # writes it straight to storage instead of dropping it. A write that still
    # fails (no queue, storage down) is logged and the rest go on, so it costs
    # its own row only, and the response still says what changed.
    for kind, new_status in (("outdated", "outdated"), ("restored", "active"), ("cancelled", "cancelled")):
        for memory_id in changed[kind]:
            try:
                await log_action(
                    tenant_id=tenant_id,
                    action=SESSION_ROLLBACK_ACTION,
                    resource_type="memory",
                    resource_id=memory_id,
                    detail={"session_id": body.session_id, "new_status": new_status, **auth.audit_actor()},
                    critical=True,
                )
            except Exception:
                logger.exception(
                    "session.rollback audit row not written for memory %s (session %s)",
                    memory_id,
                    body.session_id,
                )
    return SessionRollbackResponse(
        session_id=body.session_id,
        outdated=changed["outdated"],
        restored=changed["restored"],
        cancelled=changed["cancelled"],
    )


@router.delete("/memories", status_code=204)
async def delete_all_memories(
    tenant_id: str = Query(...),
    fleet_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    memory_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    exclude_memory_types: list[str] | None = Query(default=None),
    created_after: datetime | None = Query(default=None),
    created_before: datetime | None = Query(default=None),
    confirm_scope: str | None = Query(
        default=None,
        description=(
            "Required, with the value 'tenant', when this call would delete an "
            "entire tenant corpus — i.e. no fleet_id and no other narrowing "
            "filter. Ignored otherwise."
        ),
    ),
    auth: AuthContext = Depends(get_auth_context),
    body: dict | None = Body(default=None),
):
    """Soft-delete all matching memories for a tenant.

    Body fields (all optional):

    * ``exclude_ids``: list of UUID strings to skip from the soft-delete.
    * ``metadata_filter``: dict of equality matches against
      ``metadata->>key``. Lets clients (most concretely the load-test
      harness, tagging rows with ``metadata.load_test_run_id``) clean
      up by tag in one round-trip instead of paginated enumerate +
      per-row delete. All entries combine with AND.

    **Blast radius.** With no ``fleet_id`` and no other narrowing filter this
    deletes EVERY memory the tenant has. That is a supported operation — it is
    the dashboard's "reset workspace" — but it was reachable by omission: leave
    one query parameter off a fleet-scoped call and the same request wipes the
    tenant, with nothing in the request to distinguish the two intents. Agent
    credentials have been gated at trust >= 3 since the BFLA fix below; tenant
    and user credentials were not gated at all.

    So the unbounded case now requires ``confirm_scope=tenant`` (SAFE-03 /
    C28). Every narrowed call is unaffected: pass a ``fleet_id``, ``agent_id``,
    ``memory_type``, ``status``, ``run_id``, ``created_after``,
    ``created_before``, ``exclude_memory_types``, ``exclude_ids`` or
    ``metadata_filter`` and nothing changes. The middle four are the list's
    filters (ENT2-013): undeclared, they were dropped, and a delete narrowed by
    fleet and run removed the whole fleet. This deliberately does not widen
    C13 — the trust ladder is untouched, and the confirmation is a statement
    of intent, not a permission.

    **Recovery.** Deletes here are SOFT: rows are marked deleted, not removed,
    and stay readable with ``include_deleted=true``. There is no self-serve
    restore endpoint today (API-08), so undoing a mistaken tenant-wide delete
    is an operator task against the store. Treat the confirmation as the last
    cheap step before an expensive one.
    """
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    # Filtered or not (``?fleet_id=`` included), this is the tenant admin's
    # bulk delete; an install or cross-tenant credential is neither.
    auth.enforce_tenant_admin_credential("bulk-delete memories")
    # BFLA gate: a bulk/whole-tenant delete by an *agent* credential requires
    # admin-trust (>= 3), matching single-delete (enforce_delete) and the trust
    # ladder — a routine trust-1 write key must not be able to wipe a fleet or
    # the tenant. Tenant/user credentials (no gateway X-Agent-ID → the tenant
    # owner) keep full reach (dashboard reset, tagged cleanup) unchanged.
    if auth.tenant_id and auth.agent_id:
        await enforce_delete(tenant_id, auth.agent_id)
    if agent_id is not None:
        agent_id = canonical_service_agent_id(agent_id)
    # OSS 09/02 L-24 — the same validation ``bulk_delete_by_ids`` applies below.
    # This one also feeds the ``is_tenant_wide`` test further down, so a
    # malformed value did not merely 500 later: a non-empty string counted as
    # "narrowed", quietly disarming the unbounded-delete guard.
    exclude_ids = _require_uuid_list((body or {}).get("exclude_ids", []), "exclude_ids")
    metadata_filter = (body or {}).get("metadata_filter") or {}
    # SAFE-03 / C28. "Unbounded" means every narrowing input is absent, so the
    # filter set degenerates to the tenant alone. Listed explicitly rather than
    # inferred, because a new filter parameter added later must be a deliberate
    # entry here: forgetting it would silently classify a narrowed call as
    # unbounded (annoying), while inferring from ``locals()`` would silently do
    # the reverse the day someone adds a non-filter parameter (dangerous).
    is_tenant_wide = not any(
        (
            fleet_id,
            agent_id,
            memory_type,
            status,
            run_id,
            exclude_memory_types,
            created_after,
            created_before,
            exclude_ids,
            metadata_filter,
        )
    )
    if is_tenant_wide and confirm_scope != "tenant":
        logger.warning(
            "Refused unconfirmed tenant-wide delete",
            extra={
                "tenant_id": tenant_id,
                "principal_agent_id": auth.agent_id,
                "confirm_scope": confirm_scope,
            },
        )
        raise HTTPException(
            status_code=400,
            detail=(
                "This request would soft-delete every memory in the tenant. "
                "No fleet_id and no other narrowing filter was supplied. "
                "Pass confirm_scope=tenant to proceed, or narrow the request "
                "with fleet_id / agent_id / memory_type / status / run_id / "
                "created_after / created_before / exclude_memory_types / "
                "exclude_ids / metadata_filter."
            ),
        )
    if metadata_filter:
        # Validation stays in core-api so the exact 400 messages are preserved;
        # the storage endpoint builds the JSONB predicate via SQLAlchemy bound
        # params from the validated dict.
        if not isinstance(metadata_filter, dict):
            raise HTTPException(
                status_code=400,
                detail="metadata_filter must be an object of {key: value} equality matches",
            )
        if len(metadata_filter) > 20:
            raise HTTPException(
                status_code=400,
                detail="metadata_filter supports at most 20 key/value pairs",
            )
        for key, value in metadata_filter.items():
            # PG ``metadata->>'key'`` returns JSON text — ``"true"`` for
            # booleans, ``"null"`` for None, ``'{"k":"v"}'`` for nested
            # objects. Comparing against Python ``str(value)`` would
            # produce the repr (``"True"``, ``"None"``, ``"{'k': 'v'}"``)
            # and silently match nothing. Reject non-string values
            # outright so the caller learns immediately rather than
            # debugging an empty result set.
            if not isinstance(value, str):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "metadata_filter values must be strings "
                        f"(got {type(value).__name__!r} for key {key!r})"
                    ),
                )
    deleted_count = await get_storage_client().soft_delete_by_filter(
        {
            "tenant_id": tenant_id,
            "fleet_id": fleet_id,
            "agent_id": agent_id,
            "memory_type": memory_type,
            "status": status,
            "run_id": run_id,
            "exclude_memory_types": exclude_memory_types,
            "created_after": created_after.isoformat() if created_after else None,
            "created_before": created_before.isoformat() if created_before else None,
            "exclude_ids": exclude_ids,
            "metadata_filter": metadata_filter or None,
        }
    )
    # Audit stays a decoupled async POST (not folded into the storage txn).
    await log_action(
        tenant_id=tenant_id,
        action="bulk_delete",
        resource_type="memory",
        detail={
            "count": deleted_count,
            "fleet_id": fleet_id,
            "agent_id": agent_id,
            "memory_type": memory_type,
            "status_filter": status,
            "run_id": run_id,
            "exclude_memory_types": exclude_memory_types,
            "created_after": created_after.isoformat() if created_after else None,
            "created_before": created_before.isoformat() if created_before else None,
            "metadata_filter": metadata_filter or None,
            # Without this the audit row for a tenant wipe is shaped exactly
            # like the row for a narrow delete that happened to match a lot.
            "tenant_wide": is_tenant_wide,
            "confirm_scope": confirm_scope,
            **auth.audit_actor(),
        },
    )


@router.post("/memories/bulk-delete", responses={200: {"model": _oar.BulkDeleteResponse}})
async def bulk_delete_by_ids(
    body: dict = Body(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Soft-delete memories by a list of IDs."""
    tenant_id = body.get("tenant_id")
    ids = body.get("ids", [])
    if not tenant_id:
        raise HTTPException(status_code=400, detail="tenant_id required")
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    auth.enforce_tenant_admin_credential("bulk-delete memories")
    # BFLA gate (parity with delete_all_memories / single-delete): an agent
    # credential must be admin-trust (>= 3) to bulk-delete by id; this also
    # closes the cross-fleet/agent delete (the ids are otherwise unscoped).
    if auth.tenant_id and auth.agent_id:
        await enforce_delete(tenant_id, auth.agent_id)
    # OSS 09/02 L-24 — shape and elements, not just size. ``len()`` answers for
    # a str as readily as for a list, so ``{"ids": "abc"}`` passed the size gate
    # and reached storage as a 3-item iterable of characters; a non-UUID element
    # got as far as ``UUID(...)`` storage-side. Both surfaced to the caller as a
    # gateway 500 for what is plainly their own malformed input.
    ids = _require_uuid_list(ids, "ids")
    if not ids or len(ids) > 1000:
        raise HTTPException(status_code=400, detail="ids must be 1-1000 items")

    deleted = await get_storage_client().soft_delete_by_ids(tenant_id, ids)
    # Audit stays a decoupled async POST (not folded into the storage txn).
    await log_action(
        tenant_id=tenant_id,
        action="bulk_delete",
        resource_type="memory",
        detail={"count": deleted, "method": "by_ids", **auth.audit_actor()},
    )
    return {"deleted": deleted}


# Returns a plain dict, NOT a ``JSONResponse`` — deliberately, and the docstring
# below stays a single line because it becomes the operation's public OpenAPI
# description. FastAPI skips response validation entirely for a handler that returns
# a ``Response`` object, so pairing one with ``response_model`` documents a shape
# nothing enforces; that is worse than untyped, and is why this route sat in
# ``tests/test_broker_contract._UNTYPED_200`` until the dict return landed.
@router.get("/memories/{memory_id}", response_model=MemoryDetailResponse)
async def get_memory(
    memory_id: UUID,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Get a single memory with full details including embedding and entity links."""
    auth.enforce_readable_tenant(tenant_id)

    t_start = time.perf_counter()
    hit = False
    error = False
    try:
        # Storage bundles the row + entity-link outerjoin + server-computed
        # embedding stats (raw pgvector never crosses the wire) in one call.
        # A held memory opens for a person reviewing it and is a 404 to
        # everyone else, agents and machine keys included.
        detail = await get_storage_client().get_memory_detail(
            tenant_id, str(memory_id), include_held=auth.is_person
        )
        if detail is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        memory = detail["memory"]

        # Fleet/agent-scope authorization: a by-id read must honor the same
        # scope_agent + cross-fleet trust ladder the list/search paths enforce,
        # so a same-tenant agent credential can't read a peer's scoped row by id.
        # 404 (not 403), as on the list and search paths — out-of-scope rows
        # simply don't exist for the caller. ``authorize_memory_access`` no
        # longer issues a DB query (its agent lookup routes through the storage
        # client), so ``db`` is threaded through but unused here; the ``get_db``
        # dependency stays only until the authz-helper ``db`` params are dropped
        # in the dedicated cleanup phase (then this read opens no connection).
        allowed = await authorize_memory_access(
            tenant_id,
            auth.agent_id,
            visibility=memory.get("visibility"),
            owner_agent_id=memory.get("agent_id"),
            fleet_id=memory.get("fleet_id"),
            caller_tenant_id=auth.tenant_id,
            is_install_credential=auth.is_install_credential,
            install_uuid=auth.install_uuid,
        )
        if not allowed:
            raise HTTPException(status_code=404, detail="Memory not found")

        hit = True
        # Correction propagation: this agent now holds the memory (or, for a
        # chunk, its parent). Skipped for a person or a credential naming no agent.
        schedule_exposure([memory], agent_id=auth.agent_id, tenant_id=tenant_id)
    except HTTPException:
        # 404 (and any other HTTPException) is an expected outcome — not an
        # observability-level error. `hit=False` already signals the miss.
        raise
    except Exception:
        error = True
        raise
    finally:
        if logger.isEnabledFor(logging.INFO):
            logger.info(
                "memory-get request completed",
                extra={
                    "path": "memory-get",
                    "tenant_id": tenant_id,
                    "total_ms": (time.perf_counter() - t_start) * 1000,
                    "hit": hit,
                    "error": error,
                },
            )

    result = {
        "id": memory["id"],
        "tenant_id": memory["tenant_id"],
        "fleet_id": memory["fleet_id"],
        "agent_id": memory["agent_id"],
        "agent_display_name": memory.get("agent_display_name"),
        "agent_trust_level": memory.get("agent_trust_level"),
        "memory_type": memory["memory_type"],
        "title": memory["title"],
        "content": memory["content"],
        "weight": float(memory["weight"]) if memory["weight"] is not None else None,
        "source_uri": memory["source_uri"],
        "run_id": memory["run_id"],
        # Evidence contract v1 (migration 071).
        "observed_at": memory.get("observed_at"),
        "trace_id": memory.get("trace_id"),
        "tool_call_id": memory.get("tool_call_id"),
        "verification_status": memory.get("verification_status") or "unverified",
        "verified_by": memory.get("verified_by"),
        "verified_at": memory.get("verified_at"),
        # Storage serialises the JSONB column under ``metadata_``; the API
        # response exposes it as ``metadata``.
        "metadata": memory.get("metadata_"),
        # C25 — platform-written view (derived for historical rows too).
        "system_metadata": extract_system_metadata(memory.get("metadata_")),
        "content_hash": memory["content_hash"],
        "created_at": memory["created_at"],
        "expires_at": memory["expires_at"],
        "deleted_at": memory["deleted_at"],
        "subject_entity_id": memory["subject_entity_id"],
        "predicate": memory["predicate"],
        "object_value": memory["object_value"],
        "ts_valid_start": memory["ts_valid_start"],
        "ts_valid_end": memory["ts_valid_end"],
        "status": memory["status"],
        "visibility": memory["visibility"],
        "recall_count": memory["recall_count"],
        "last_recalled_at": memory["last_recalled_at"],
        "supersedes_id": memory["supersedes_id"],
        "entity_links": detail["entity_links"],
        "embedding_preview": detail["embedding_preview"],
        "embedding_stats": detail["embedding_stats"],
    }
    [result] = await annotate_memory_receipts([result], authorized_tenant_ids={tenant_id})
    await log_pinned_cross_tenant_read(auth, tenant_id, surface="rest_memory_get", result_count=1)
    return result


@router.get("/memories/{memory_id}/exposure", responses={200: {"model": _oar.MemoryExposureResponse}})
async def get_memory_exposure(
    memory_id: UUID,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Which agents this memory was handed to: every read that returned it, or a chunk of it, to an agent.

    Correction propagation (``docs/plans/correction-propagation.md``): the
    agents to tell when the memory is corrected. The same access rule as
    ``GET /memories/{id}``; a memory the caller cannot read is a 404.
    """
    auth.enforce_readable_tenant(tenant_id)
    sc = get_storage_client()
    memory = await sc.get_memory(str(memory_id), tenant_id, include_held=auth.is_person)
    if memory is None or not await authorize_memory_access(
        tenant_id,
        auth.agent_id,
        visibility=memory.get("visibility"),
        owner_agent_id=memory.get("agent_id"),
        fleet_id=memory.get("fleet_id"),
        caller_tenant_id=auth.tenant_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
    ):
        raise HTTPException(status_code=404, detail="Memory not found")
    agents = await sc.get_memory_exposure(tenant_id, str(memory_id))
    return {
        "memory_id": str(memory_id),
        "agents": agents,
        "total_reads": sum(int(a.get("count") or 0) for a in agents),
    }


@router.get(
    "/memories/{memory_id}/contradictions",
    responses={200: {"model": _oar.MemoryContradictionsResponse}},
)
async def get_contradictions(
    memory_id: UUID,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Return contradiction detector findings for this memory.

    The contradiction detector (services/contradiction_detector.py) runs
    fire-and-forget post-commit on writes and persists its findings via
    two side-effects on the memories table:

    1. Conflicted/outdated rows get ``status`` set to ``"conflicted"`` or
       ``"outdated"``.
    2. The newer (winning) row's ``supersedes_id`` is set to the older
       (losing) row's id.

    There is no separate ``contradictions`` table — the supersedes chain
    + status fields ARE the persisted detector output (CAURA-604).

    Response fields (``superseded_by``, ``superseded_memories``) are kept
    intact for back-compat. New fields added in CAURA-604:

    - ``detection_status``: ``"completed"`` if any contradiction evidence
      exists for this memory (it has ``supersedes_id`` set, or another
      row supersedes it, or its own status is outdated/conflicted),
      otherwise ``"pending"``. ``"pending"`` means "no contradictions
      have been recorded" — it covers both "detector ran and found
      nothing" and "detector hasn't run yet"; the API has no way to
      distinguish those without re-running detection synchronously,
      which would side-effect from a GET. We chose the cheap, no-side-
      effect path (return pending) over an inline re-run.
    - ``contradictions``: detector-shaped findings derived from the
      persisted chain (id, status, reason, content_preview, direction,
      created_at). ``reason`` is inferred from the status of the
      conflicting row: ``outdated`` -> ``rdf_conflict``,
      ``conflicted`` -> ``semantic_conflict``. ``direction`` is
      ``superseded_by`` (this memory was replaced by a newer row) or
      ``supersedes`` (this memory replaced an older row).
    """
    auth.enforce_readable_tenant(tenant_id)

    # Storage bundles the 3 reads (target row, supersessors, older) in one
    # round-trip and applies the cross-tenant ``older`` guard server-side.
    bundle = await get_storage_client().get_memory_contradictions(tenant_id, str(memory_id))
    if bundle is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    memory = bundle["memory"]

    # Fleet/agent-scope authorization (mirrors GET /memories/{id}): the
    # supersession chain below would otherwise leak a scoped row's contradiction
    # metadata to a same-tenant caller outside its fleet/agent scope.
    # ``authorize_memory_access`` issues no DB query (its agent lookup routes
    # through the storage client), so ``db`` is threaded through but unused; the
    # ``get_db`` dependency stays only until the authz-helper ``db`` params are
    # dropped in the dedicated cleanup phase.
    allowed = await authorize_memory_access(
        tenant_id,
        auth.agent_id,
        visibility=memory.get("visibility"),
        owner_agent_id=memory.get("agent_id"),
        fleet_id=memory.get("fleet_id"),
        caller_tenant_id=auth.tenant_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
    )
    if not allowed:
        raise HTTPException(status_code=404, detail="Memory not found")

    supersessors = bundle["supersessors"]

    # The older row this memory replaced (if any). Despite the field
    # name, ``memory.supersedes_id`` points at the OLDER memory (the
    # detector's loser); this memory was the winner. The variable name
    # ``superseded_by`` in the response is preserved as-is for
    # back-compat; ``contradictions`` below uses unambiguous direction
    # labels. The cross-tenant guard already ran server-side; here we keep
    # the soft-deleted ``older`` filter (storage returns it regardless of
    # ``deleted_at`` so we can decide per-field).
    older = bundle["older"]
    # M-124 — every linked row gets the check this memory just got, or a link
    # shows its content to a caller who may not read it by id.
    if supersessors or older is not None:
        can_read = await memory_reader(
            tenant_id,
            auth.agent_id,
            caller_tenant_id=auth.tenant_id,
            is_install_credential=auth.is_install_credential,
            install_uuid=auth.install_uuid,
            rows=[*supersessors, *([older] if older is not None else [])],
        )
        supersessors = [m for m in supersessors if can_read(m)]
        older = older if older is not None and can_read(older) else None
    older_live = older is not None and older.get("deleted_at") is None
    superseded_by = None
    if older_live:
        superseded_by = {
            "id": older["id"],
            "content_preview": older["content"][:200],
            "status": older["status"],
            "created_at": older["created_at"],
        }

    def _reason_for(status: str | None) -> str:
        if status == "outdated":
            return "rdf_conflict"
        if status == "conflicted":
            return "semantic_conflict"
        return "unknown"

    contradictions: list[dict] = []
    # Direction "superseded_by": newer rows that supersede THIS memory.
    # ``reason`` derives from ``memory.status`` (the loser's status carries
    # the conflict label), with ``m.status`` as fallback for the async-lag
    # window where the supersessor exists but ``memory.status`` hasn't been
    # updated yet.
    for m in supersessors:
        primary = _reason_for(memory.get("status"))
        reason = primary if primary != "unknown" else _reason_for(m.get("status"))
        contradictions.append(
            {
                "memory_id": m["id"],
                "status": m["status"],
                "reason": reason,
                "content_preview": m["content"][:200],
                "direction": "superseded_by",
                "created_at": m["created_at"],
            }
        )
    # Direction "supersedes": the older row THIS memory replaced.
    if older_live:
        contradictions.append(
            {
                "memory_id": older["id"],
                "status": older["status"],
                "reason": _reason_for(older["status"]),
                "content_preview": older["content"][:200],
                "direction": "supersedes",
                "created_at": older["created_at"],
            }
        )

    # ``detection_status="completed"`` iff the response carries actionable
    # contradiction evidence. ``contradictions`` is appended above for both
    # supersessor rows AND the older row (when ``older`` survived the
    # cross-tenant + soft-deleted guards), so ``bool(contradictions)`` is
    # the single authoritative signal. The earlier ``memory.status`` and
    # ``supersedes_id`` arms could fire when every related row was excluded
    # from ``contradictions``, yielding the ``{completed, []}`` ambiguous
    # state — collapse to the single check.
    detection_status = "completed" if contradictions else "pending"

    # The memory itself, plus each linked row whose content preview is served.
    await log_pinned_cross_tenant_read(
        auth, tenant_id, surface="rest_memory_contradictions", result_count=1 + len(contradictions)
    )
    return {
        "memory_id": str(memory_id),
        "status": memory.get("status"),
        "superseded_by": superseded_by,
        "superseded_memories": [
            {
                "id": m["id"],
                "content_preview": m["content"][:200],
                "status": m["status"],
                "created_at": m["created_at"],
            }
            for m in supersessors
        ],
        # CAURA-604: detector-result fields. See docstring above for semantics.
        "detection_status": detection_status,
        "contradictions": contradictions,
    }


# Two shapes, and the document now says so. The STM branch returns
# ``STMWriteResponse`` through a raw ``JSONResponse``, which bypasses
# ``response_model`` — so the SERVER was always right here and only the
# published contract was wrong: it advertised one 201 shape for an endpoint
# with two, which a generated client discovers by failing to parse a
# SUCCESSFUL write.
#
# Written as a union on ``response_model`` rather than an extra ``responses``
# entry. Both produce an anyOf, but adding it alongside ``response_model``
# leaves FastAPI emitting a ``$ref`` WITH an ``anyOf`` sibling, which
# generators are free to read either way — replacing one ambiguity with
# another is not a fix. The LTM path still validates: a ``MemoryOut`` cannot
# satisfy ``STMWriteResponse``, which requires target/ttl/posted_at.
@router.post("/memories", response_model=MemoryOut | STMWriteResponse, status_code=201)
@write_limit
async def write_memory(
    request: Request,
    body: MemoryCreate,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    idempotency_key: str | None = Header(None, alias=IDEMPOTENCY_HEADER),
):
    auth.enforce_read_only()
    if plan_limit_gated("create"):
        auth.enforce_usage_limits()
    auth.enforce_tenant(body.tenant_id)
    _reject_reserved_memory_type(body.memory_type)
    # Resolve a missing agent_id. An agent-scoped credential supplies its own
    # verified identity (ax-0917-m-16) — the value the binding below would
    # impose anyway, so asking for it in the body bought nothing. On the
    # standalone single-tenant path there is one stable identity, so default to
    # the reserved DEFAULT_AGENT_ID (mirrors the evolve/insights REST routes) —
    # this is what makes the documented quickstart curl work without an
    # agent_id. Everywhere else (tenant-scoped key / enterprise gateway, both of
    # which authenticate NO agent) the caller MUST name a real agent, or every
    # anonymous write would collapse onto one shared identity — the same footgun
    # mcp_server._refuse_default_agent_on_gateway guards against. Keep that as an
    # explicit 422 rather than a silent default.
    #
    # Bound to a local so the narrowing SURVIVES: ``model_copy`` rebinds
    # ``body`` and the field stays ``str | None`` on the model, so re-reading
    # ``body.agent_id`` in the inner function threw the guarantee away and
    # needed a ``type: ignore`` there. Passed down instead — see
    # ``_write_memory_inner``'s ``chosen_agent_id``.
    chosen_agent_id = body.agent_id or _credential_write_agent_id(auth)
    if not chosen_agent_id:
        if app_settings.is_standalone:
            chosen_agent_id = DEFAULT_AGENT_ID
            body = body.model_copy(update={"agent_id": chosen_agent_id})
        else:
            raise missing_agent_id_error()
    # Deterministic auth rejection must happen before claiming idempotency, or
    # a bad credential leaves a pending receipt that masks the stable 409.
    chosen_agent_id = _resolve_rest_write_agent_id(auth, chosen_agent_id)
    body.agent_id = chosen_agent_id
    # Idempotency replay is short-circuited BEFORE the per-tenant slot —
    # a cached retry must not consume a write-concurrency slot, or a
    # tenant retry storm starves its own legitimate new writes.
    # ``idempotency_for`` handles transport-prefixing (``header:`` /
    # ``body:``) and length validation; each transport gets a disjoint
    # cache namespace, and each writing agent its own (L-12).
    if idempotency_key:
        _idem = await idempotency_for(
            request, body.tenant_id, idempotency_key, agent_id=chosen_agent_id, source="header"
        )
    else:
        _idem = await idempotency_for(
            request,
            body.tenant_id,
            idempotency_key_from_metadata(body.metadata),
            agent_id=chosen_agent_id,
            source="body",
        )
    if _idem and (_replay := _idem.cached_replay):
        _body, _status = _replay
        # Replays bypass the per-tenant slot AND the
        # ``check_and_increment`` quota call below, so ``response.headers``
        # is empty here — emit no quota headers rather than
        # passing empties. Acceptable trade-off: a replayed request
        # didn't consume quota, so there's no fresh ``remaining`` value
        # to publish.
        return JSONResponse(content=_body, status_code=_status)
    # Per-tenant in-flight cap fails fast with 429 if a single tenant is
    # already saturating its slot budget on this instance, instead of
    # queueing requests until they time out at the worker layer. Only
    # the new-write path is gated; replays returned above bypass it.
    # A failure from here on (including that 429) releases the claim so the
    # retry sees the real outcome, not a synthetic "still in progress" 409.
    async with release_claim_on_error(_idem), per_tenant_slot("write", body.tenant_id):
        return await _write_memory_inner(body, response, auth, _idem, chosen_agent_id)


async def _write_memory_inner(
    body: MemoryCreate,
    response: Response,
    auth: AuthContext,
    idem: IdempotencyGuard | None,
    # Non-null write identity, already preflighted against the credential by
    # ``write_memory`` before it claims idempotency.
    chosen_agent_id: str,
):
    from core_api.services.organization_settings import resolve_config

    write_config = await resolve_config(body.tenant_id)
    # Ownership boundary (gate + owner stamp + post-create re-check), shared
    # with the bulk path so a broker single-write can't attribute a memory to
    # an agent owned by a different install.
    agent, body.agent_id = await resolve_write_agent(
        chosen_agent_id,
        body.tenant_id,
        body.fleet_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
        require_approval=write_config.require_agent_approval,
    )
    if agent.get("trust_level", 0) == 0:
        raise HTTPException(
            status_code=403,
            detail=coded_detail(
                AUTH_AGENT_TRUST_TOO_LOW,
                f"Agent '{body.agent_id}' is not approved. Contact tenant admin to set trust_level >= 1.",
            ),
        )
    # Resolve fleet_id from agent's home fleet if not provided
    if not body.fleet_id and agent.get("fleet_id"):
        body.fleet_id = agent["fleet_id"]
    usage = None
    if auth.tenant_id:  # skip enforcement + metering for admin
        await enforce_fleet_write(body.tenant_id, body.agent_id, body.fleet_id, agent=agent)
        # scope_org reaches every fleet, so it needs what a cross-fleet write needs.
        await enforce_visibility_write(body.tenant_id, body.agent_id, body.visibility, agent=agent)
    _observe_rest_reserved_write(auth, body.agent_id or chosen_agent_id)
    result = await create_memory(body)
    # Metered only after the write succeeded, like the bulk route: a write that
    # raised wrote nothing, and a client retrying it must not pay per attempt.
    # The meter only records (enforcement travels via ``x-org-read-only``), so
    # moving it past the write gates nothing.
    if auth.tenant_id and charges_write_quota("create"):
        usage = await check_and_increment(body.tenant_id, "write")
    set_usage_headers(response, usage)
    # STM writes return STMWriteResponse (different shape from MemoryOut)
    if isinstance(result, STMWriteResponse):
        stm_body = result.model_dump(mode="json")
        if idem:
            await idem.record(stm_body, 201)
        return JSONResponse(content=stm_body, status_code=201)
    if usage:
        result.usage = UsageSummary(
            writes_remaining=usage.get("remaining"),
            memories_limit=usage.get("limit"),
        )
    # Cache AFTER attaching usage so replays return a structurally
    # identical response. The usage snapshot is stale in the replay
    # (bounded by idempotency_ttl_seconds, default 24h) — callers who
    # need live quota should consult a fresh endpoint, not a replay.
    if idem:
        await idem.record(result.model_dump(mode="json"), 201)
    return result


BULK_ATTEMPT_ID_HEADER = "X-Bulk-Attempt-Id"
# Tighter than ``MAX_IDEMPOTENCY_KEY_LEN`` (255) because the token is
# concatenated with ``:{i}`` to form the per-row ``client_request_id``
# stored on every memory; 128 leaves comfortable room for a 100-item
# batch (``:99`` adds 3 chars) while keeping the partial-unique index
# leaves narrow.
MAX_BULK_ATTEMPT_ID_LEN = 128
_BULK_ATTEMPT_ID_PATTERN = re.compile(rf"^[A-Za-z0-9._:\-]{{1,{MAX_BULK_ATTEMPT_ID_LEN}}}$")


@router.post(
    "/memories/bulk",
    status_code=200,
    # The route returns ``JSONResponse`` directly so it can vary the
    # status code between 200 and 207, which strips FastAPI's automatic
    # response-model inference. Declare both shapes explicitly so the
    # OpenAPI doc keeps documenting the body for SDK generators.
    responses={
        200: {"model": BulkMemoryResponse},
        207: {"model": BulkMemoryResponse},
    },
)
@write_bulk_limit
async def write_memories_bulk(
    request: Request,
    body: BulkMemoryCreate,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    idempotency_key: str | None = Header(None, alias=IDEMPOTENCY_HEADER),
    bulk_attempt_id: str | None = Header(None, alias=BULK_ATTEMPT_ID_HEADER),
):
    """Write up to 100 memories with per-attempt idempotency (CAURA-602).

    Required header ``X-Bulk-Attempt-Id`` identifies the *attempt*. A
    retry of the same logical batch reuses the same value; storage's
    per-item unique constraint then converts each row into either
    ``created`` or ``duplicate_attempt`` deterministically.

    A retry may carry the WHOLE batch or only the items that did not
    succeed — both are safe, because the per-item key is derived from the
    item's content rather than its position in the body (H-08; the
    derivation in ``create_memories_bulk`` records what positional keys did
    to a trimmed retry). Since the 207 below hands back per-item results
    naming exactly which items failed, trimming is the obvious thing for a
    client to do, and it now behaves as a smaller batch rather than as a
    body whose every index means something else.

    The route returns:

    - ``200`` when every item resolved as ``created``,
      ``duplicate_attempt``, or ``duplicate_content``.
    - ``207 Multi-Status`` when at least one item has ``status="error"``
      (validation, enrichment timeout, missing storage id) AND at least
      one item succeeded — partial outcomes are explicit, never inferred
      from a 5xx with side effects.
    - ``200`` when every item is an error too — the request was processed
      successfully; per-item ``status`` carries the rejection. We
      deliberately don't reuse 422 here because FastAPI already emits
      422 for request-body Pydantic validation, and clients that branch
      on status code alone shouldn't have to disambiguate "request was
      malformed" from "request parsed and every item was rejected on
      merit."
    - ``504`` when the bulk-only budget burns before storage commits;
      the response carries no per-item state, so a retry with the same
      attempt id is the recovery path.

    The pre-existing ``Idempotency-Key`` header still controls
    *response*-level replay; ``X-Bulk-Attempt-Id`` is a separate
    contract operating one layer down. Both are honoured: the header
    cache short-circuits when the receipt is final, the per-row
    constraint resolves the slow path when the receipt is missing or
    pending.
    """
    auth.enforce_read_only()
    auth.enforce_usage_limits()
    auth.enforce_tenant(body.tenant_id)
    if body.agent_id:
        body.agent_id = canonical_service_agent_id(body.agent_id)
    for _idx, _item in enumerate(body.items):
        _reject_reserved_memory_type(_item.memory_type, index=_idx)

    # Broker (kind=install_credential, ``mci_v1_…`` wire prefix) calls
    # don't carry an attempt id header or an ``agent_id`` body field
    # — the broker's own per-
    # session ``client_hash`` de-dup is the design contract per
    # cloud-data-plane.md §2.4 (gap G3). Server-derive a per-request
    # attempt id and attribute the write to the agent the batch's per-item
    # metadata names (caura-daemon Layer 1 stamps ``metadata.agent_id``); a mixed
    # or pre-Layer-1 batch falls back to the install. Non-broker
    # callers (dashboard, SDK) keep the CAURA-602 invariants in full.
    if auth.is_install_credential:
        if not bulk_attempt_id:
            import uuid as _uuid

            bulk_attempt_id = f"broker-{auth.install_uuid or 'unknown'}-{_uuid.uuid4()}"
        if not body.agent_id:
            body.agent_id = _broker_write_agent_id(body.items, auth.install_uuid)
        # The ownership gate + owner stamp + post-create re-check run in
        # ``resolve_write_agent`` inside ``_write_memories_bulk_inner`` (shared
        # with the single-write path). This block only does the bulk-specific
        # fan-in (derive the batch's agent from item metadata); the safety
        # gate applies to that result — and to an explicitly-supplied
        # ``agent_id`` — there.
    # Resolve a missing agent_id (mirrors write_memory). Install-credential
    # callers were already attributed above; an agent-scoped credential supplies
    # its own verified identity (ax-0917-m-16); everyone else either gets the
    # reserved standalone identity or must name a real agent. Defaulting for a
    # credential that authenticates no agent would silently collapse anonymous
    # writes onto one shared identity — see
    # mcp_server._refuse_default_agent_on_gateway.
    #
    # Bound to a local so the narrowing SURVIVES: ``model_copy`` rebinds
    # ``body`` and the field stays ``str | None`` on the model, so re-reading
    # ``body.agent_id`` in the inner function threw the guarantee away and
    # needed a ``type: ignore`` there. Passed down instead — see
    # ``_write_memories_bulk_inner``'s ``chosen_agent_id``.
    chosen_agent_id = body.agent_id or _credential_write_agent_id(auth)
    if not chosen_agent_id:
        if app_settings.is_standalone:
            chosen_agent_id = DEFAULT_AGENT_ID
            body = body.model_copy(update={"agent_id": chosen_agent_id})
        else:
            raise missing_agent_id_error()
    if not bulk_attempt_id:
        # Required as of CAURA-602 — without it we can't make the bulk
        # write retry-safe, and silent-create regressions reappear under
        # any storage-side cancellation. Reject with a 4xx so SDKs see
        # the breaking change, not a soft-fallback that masks the bug.
        raise HTTPException(
            status_code=400,
            detail=f"Missing required {BULK_ATTEMPT_ID_HEADER} header",
        )
    if not _BULK_ATTEMPT_ID_PATTERN.match(bulk_attempt_id):
        raise HTTPException(
            status_code=400,
            detail=(f"Invalid {BULK_ATTEMPT_ID_HEADER}: must match ^[A-Za-z0-9._:\\-]{{1,128}}$"),
        )

    # As on the single route, fail deterministic credential errors before an
    # idempotency receipt is claimed and can be left pending.
    chosen_agent_id = _resolve_rest_write_agent_id(auth, chosen_agent_id)
    body.agent_id = chosen_agent_id

    # Idempotency replay short-circuits BEFORE the per-tenant slot — a
    # cached retry must not consume a write-concurrency slot. The claim
    # outlasts the bulk budget, which is armed only after the agent and fleet
    # checks below: an expired claim let a same-key retry run the bulk a second
    # time, metered twice, while the first was still in flight (L-07).
    _idem = await idempotency_for(
        request,
        body.tenant_id,
        idempotency_key,
        agent_id=chosen_agent_id,
        pending_ttl_seconds=(
            app_settings.bulk_request_timeout_seconds + app_settings.idempotency_pending_ttl_seconds
        ),
    )
    if _idem and (_replay := _idem.cached_replay):
        _body, _status = _replay
        # Replays bypass the per-tenant slot and the bulk
        # quota-increment, so no rate-limit headers are available to
        # carry on the cached response.
        return JSONResponse(content=_body, status_code=_status)
    async with release_claim_on_error(_idem), per_tenant_slot("write", body.tenant_id):
        return await _write_memories_bulk_inner(body, response, auth, _idem, bulk_attempt_id, chosen_agent_id)


def _broker_write_agent_id(items: list[BulkMemoryItem], install_uuid: str | None) -> str:
    """Attribute a broker (install-credential) bulk write to the agent that
    produced it, when the batch unambiguously names one.

    Each item's ``metadata.agent_id`` is stamped by the broker from the
    capturing agent (caura-daemon Layer 1). When every item that carries an
    agent_id agrees on a single value, the write is attributed to that agent —
    so the memory view names the agent, not the bare install. Items with no
    agent_id abstain rather than veto, so a mixed pre-Layer-1/Layer-1 batch that
    still names a single agent attributes to it. A batch where named items
    disagree, or where no item carries an agent_id at all, falls back to the
    install identity; a write is never mis-attributed to the wrong agent.
    """
    agent_ids: set[str] = set()
    for item in items:
        aid = (item.metadata or {}).get("agent_id")
        if isinstance(aid, str) and aid:
            agent_ids.add(aid)
    if len(agent_ids) == 1:
        return next(iter(agent_ids))
    return broker_label(install_uuid)


def _bulk_response(result: BulkMemoryResponse) -> JSONResponse:
    """Pick HTTP status per CAURA-602 contract:

    - 200 when there are no errors at all, OR every item is an error
      (the request was processed; rejections are per-item business
      logic, not a transport-level failure). Avoiding 422 here keeps
      the route's response space disjoint from FastAPI's automatic
      422-on-body-validation.
    - 207 Multi-Status when the batch is mixed — at least one error
      AND at least one resolved row. ``duplicate_attempt`` and
      ``duplicate_content`` both count as resolved (they carry an
      ``id``), so a batch of ``[error, duplicate_attempt]`` (i.e.
      ``created=0, duplicates=1, errors=1``) is 207, not 200 — the
      condition tests ``created == 0 and duplicates == 0`` *together*
      so any duplicate keeps the response in the mixed bucket.

    Always returns the body verbatim; per-item ``status`` carries the
    real outcome, so the HTTP code is purely a hint for clients that
    can branch on 2xx / 207.
    """
    if result.errors == 0 or (result.created == 0 and result.duplicates == 0):
        status_code = 200
    else:
        status_code = 207
    return JSONResponse(content=result.model_dump(mode="json"), status_code=status_code)


async def _write_memories_bulk_inner(
    body: BulkMemoryCreate,
    response: Response,
    auth: AuthContext,
    idem: IdempotencyGuard | None,
    bulk_attempt_id: str,
    # Non-null write identity, already preflighted against the credential by
    # ``write_memories_bulk`` before it claims idempotency.
    chosen_agent_id: str,
):
    # Ownership boundary (gate + owner stamp + post-create re-check), shared
    # with the single-write path.
    #
    # NOTE: unlike single-write (_write_memory_inner) and the MCP write tool,
    # bulk deliberately does NOT enforce the per-agent approval gate
    # (require_agent_approval / trust_level==0): it passes require_approval=False
    # and has no trust==0 check. Bulk is the broker (caura-daemon) fan-in path that
    # auto-registers many agents from item metadata; gating each on admin
    # approval would create trust-0 rows and 403 whole batches, breaking capture.
    # Per-agent approval is an interactive / single-agent concern. The explicit
    # False matters: omitting it now means "read the tenant setting".
    agent, body.agent_id = await resolve_write_agent(
        chosen_agent_id,
        body.tenant_id,
        body.fleet_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
        require_approval=False,
    )
    if not body.fleet_id and agent.get("fleet_id"):
        body.fleet_id = agent["fleet_id"]
    if auth.tenant_id:  # skip enforcement for admin
        await enforce_fleet_write(body.tenant_id, body.agent_id, body.fleet_id, agent=agent)
        # The batch's one visibility, as on the single write.
        await enforce_visibility_write(body.tenant_id, body.agent_id, body.visibility, agent=agent)

    # Metering deliberately does NOT happen here — see after the write. This
    # used to be ``usage = await bulk_check_and_increment(...)`` on this line,
    # before the try, and no failure path gave it back.
    _observe_rest_reserved_write(auth, body.agent_id or chosen_agent_id)
    # ax-0917-h-01/h-02 follow-up. This route opts OUT of
    # ``RequestTimeoutMiddleware`` (see ``_TIMEOUT_OPT_OUT_PATHS``) and
    # enforces the budget below instead — which also opted it out of the
    # phase attribution the middleware arms, leaving this 504 saying exactly
    # what the middleware's used to say before #1707: the deadline passed,
    # and nothing about which layer passed it. The recorder is armed here so
    # the answer is the same one ``/search`` now gives. Bulk is the route
    # most able to need it: 90s of budget across embed, enrich, an unbounded
    # ``per_tenant_storage_slot`` acquire and the storage roundtrip, on the
    # path a customer's bulk ingest runs.
    bulk_budget = app_settings.bulk_request_timeout_seconds
    timeout_started_at = time.monotonic()
    try:
        with request_phase.own_deadline(bulk_budget) as phases:
            result = await asyncio.wait_for(
                # g2.8, g2.5 — the rules receipts on the items and the holds
                # the write gate asks for are the broker's word, so only the
                # broker's credential is taken at it.
                create_memories_bulk(
                    body,
                    bulk_attempt_id=bulk_attempt_id,
                    from_broker=auth.is_install_credential,
                    broker_install_uuid=auth.install_uuid if auth.is_install_credential else None,
                ),
                timeout=bulk_budget,
            )
    except (TimeoutError, httpx.TimeoutException):
        # ``asyncio.wait_for`` documents raising ``asyncio.TimeoutError``,
        # which Python 3.11 aliased to the builtin ``TimeoutError``.
        # Project floor is 3.12 (``requires-python = ">=3.12"``), so the
        # builtin form is correct everywhere we run; ruff UP041 also
        # mandates this shape. Anyone porting back to Python 3.10 must
        # change this to ``except asyncio.TimeoutError:`` first.
        #
        # ``httpx.TimeoutException`` is the base for ReadTimeout /
        # WriteTimeout / ConnectTimeout / PoolTimeout. The storage
        # client's pool sets ``read=120s`` deliberately above the 90s
        # ``bulk_request_timeout_seconds`` so the asyncio cancellation
        # almost always wins the race, but we catch httpx timeouts here
        # as a defence-in-depth fallback. Either path means the storage
        # call may have committed without surfacing an id; the
        # ``X-Bulk-Attempt-Id`` retry contract recovers it.
        #
        # The per-phase ``storage_bulk_timeout_seconds`` deadline (raised
        # from ``asyncio.timeout`` inside ``create_memories_bulk``) also
        # lands here as a plain ``TimeoutError`` — same recovery contract.
        # Both caps are logged as static config values so the access-log
        # entry is self-explanatory; the actual elapsed time on the
        # request line distinguishes which timer fired (storage cap at
        # ~25s elapsed vs umbrella at ~90s elapsed).
        attribution = phases.snapshot()
        elapsed = round(time.monotonic() - timeout_started_at, 3)
        logger.warning(
            "bulk write timed out (storage cap %ss / request cap %ss); client should retry with same %s",
            app_settings.storage_bulk_timeout_seconds,
            bulk_budget,
            BULK_ATTEMPT_ID_HEADER,
            # Flat and top-level, matching the middleware's budget log, so
            # "which layer is eating bulk budgets, how often" is one
            # group-by rather than a grep of two differently-shaped lines.
            extra={
                "budget_seconds": bulk_budget,
                "elapsed_seconds": elapsed,
                "path": "/api/v1/memories/bulk",
                "phase": attribution["phase"],
                "phases_cancelled": attribution["phases_cancelled"],
                "phases_completed": attribution["phases_completed"],
            },
        )
        # No per-item state to surface — the storage call may have
        # committed some rows, none, or be still in flight. Do NOT
        # record the idempotency receipt so a retry doesn't replay an
        # incomplete answer; the per-item attempt-id is the recovery
        # contract and a retry will resolve every committed row to
        # ``duplicate_attempt`` with its canonical id.
        #
        # ``coded_detail`` rather than a bare string for the same reason the
        # middleware does not reuse ``code_for_status(504)``: that maps to
        # ``UPSTREAM_TIMEOUT``, a claim that a backend reported a failure.
        # Nothing did — WE cancelled the handler at our own budget, and a
        # caller sent after the wrong system by the code is the failure
        # ``REQUEST_BUDGET_EXCEEDED`` was minted for. Top-level ``detail``
        # stays the same plain sentence, including the header name the
        # retry contract turns on.
        raise HTTPException(
            status_code=504,
            detail=coded_detail(
                REQUEST_BUDGET_EXCEEDED,
                (
                    "bulk write timed out before completing"
                    + (f" while running {attribution['phase']}" if attribution["phase"] else "")
                    + f"; retry with the same {BULK_ATTEMPT_ID_HEADER} to recover any "
                    "committed items."
                ),
                budget_seconds=bulk_budget,
                elapsed_seconds=elapsed,
                path="/api/v1/memories/bulk",
                **attribution,
            ),
        )
    except PermanentStorageWriteError as exc:
        # Storage said this failure cannot clear, so the 504 branch below is
        # exactly the wrong answer: its retry contract rests on the failure
        # being transient, and a compliant client obeying it against a
        # deterministic fault retries forever. That ran in prod at ~680
        # requests/hour for 29 hours against a batch that could never compile.
        #
        # ``coded_detail`` rather than a bare string, because the entire point
        # of this branch is that the caller's next action differs from every
        # other 500 — and a bare detail collapses into the status-derived
        # ``INTERNAL_ERROR``, leaving a client to tell them apart by grepping
        # English. The code and storage's fields ride alongside; top-level
        # ``detail`` stays the plain message for anyone already reading it.
        #
        # Deliberately silent on what was committed. The marker claims "will
        # not clear", which is a different claim from "nothing was written" —
        # only storage knows the latter for its own failure, and guessing here
        # is exactly the kind of assertion a client would act on.
        logger.error("bulk write permanently refused by storage; NOT advising retry: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=coded_detail(
                permanent_failure.PERMANENT_WRITE_FAILURE_CODE,
                f"{exc}. Do NOT retry with the same {BULK_ATTEMPT_ID_HEADER}; "
                "this batch cannot succeed unchanged.",
                **exc.fields,
            ),
        ) from exc
    except httpx.HTTPStatusError as exc:
        # Storage 5xx (raised by ``resp.raise_for_status()`` in the storage
        # client) may have committed rows before failing — same shape as
        # the timeout branch — so map to 504 to keep the
        # ``X-Bulk-Attempt-Id`` retry contract intact. 4xx escapes here
        # intentionally: it signals a request-shape problem the client
        # must fix, not transient noise the retry path can recover from.
        if not (500 <= exc.response.status_code < 600):
            # Log so the 4xx path is observable in structured logs;
            # without this, only FastAPI's generic unhandled-exception
            # log surfaces and it has no bulk context.
            logger.warning(
                "bulk write got unexpected %s from storage; this is a request-shape bug",
                exc.response.status_code,
                exc_info=True,
            )
            raise
        logger.warning(
            "bulk write got %s from storage; client should retry with same %s",
            exc.response.status_code,
            BULK_ATTEMPT_ID_HEADER,
        )
        raise HTTPException(
            status_code=504,
            detail=(
                "bulk write upstream error before completing; retry with "
                f"the same {BULK_ATTEMPT_ID_HEADER} to recover any "
                "committed items."
            ),
        )
    except httpx.RequestError:
        # Network-level error reaching storage (DNS failure, connect
        # refused, broken pipe). Note that ``httpx.PoolTimeout`` IS a
        # ``TimeoutException`` and is already handled by the earlier
        # ``except (TimeoutError, httpx.TimeoutException)`` clause —
        # it never reaches this branch.
        #
        # Surface as 503 with ``Retry-After`` so the client can back off
        # cleanly. Same recovery shape as the timeout/5xx branches: no
        # idempotency receipt, attempt-id resolves any committed rows.
        logger.warning(
            "bulk write got network error reaching storage; client should retry with same %s",
            BULK_ATTEMPT_ID_HEADER,
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "bulk write upstream unreachable; retry with the same "
                f"{BULK_ATTEMPT_ID_HEADER} to recover any committed items."
            ),
            headers={
                "Retry-After": str(app_settings.storage_network_error_retry_after_seconds),
            },
        )

    # Meter here, AFTER the write, because every failure path above raises and
    # so charges nothing. Charging up front meant a batch that wrote nothing was
    # billed anyway, and the retry contract makes that compound rather than
    # merely round: core-api answers a storage failure by telling the client to
    # retry with the same ``X-Bulk-Attempt-Id``, so one un-writable batch was
    # charged once per attempt, indefinitely. Measured on the 2026-09-02
    # incident: ~648 attempts/hour for 41 hours against a 100-item batch that
    # never wrote a row.
    #
    # Nothing here is an enforcement gate, which is what makes moving it safe.
    # ``allowed`` has no reader in core-api (see ``usage_service._meter``) —
    # enforcement travels via ``x-org-read-only`` — so this call only records.
    # ``enforce_fleet_write`` above IS a gate and stays before the write.
    #
    # Still ``len(body.items)`` rather than ``result.created``, deliberately.
    # That keeps the amount charged for a successful batch identical to before,
    # so this fixes charging on FAILURE and is not a repricing of per-item
    # duplicates or errors. Those are a billing decision, and
    # ``meters_mcp_bulk_write``'s docstring is the precedent for treating one as
    # such rather than shipping it as a deploy side effect.
    usage = None
    if auth.tenant_id:
        usage = await bulk_check_and_increment(body.tenant_id, len(body.items))

    bulk_resp = _bulk_response(result)
    # Onto ``bulk_resp``, NOT the injected ``response`` param. This route
    # RETURNS a Response, and FastAPI only merges the param's headers into a
    # response it built itself from a returned model — ``if isinstance(
    # raw_response, Response): response = raw_response``, with no
    # ``headers.raw.extend``. So the quota headers set on ``response`` here
    # were dropped on the floor and no bulk caller has ever seen them. (The
    # throttle headers survive because slowapi's decorator injects into
    # whatever the handler RETURNS when that is a Response.)
    set_usage_headers(bulk_resp, usage)
    if idem:
        # Replay the live status code, not a hardcoded 200 — a 207
        # batch with mixed errors must replay AS 207, not as a 200
        # that hides the partial failure from the retried client.
        await idem.record(result.model_dump(mode="json"), bulk_resp.status_code)
    return bulk_resp


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: UUID,
    tenant_id: str = Query(...),
    agent_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    # AUTHORIZATION PRINCIPAL — the authenticated agent identity ONLY (gateway
    # X-Agent-ID). Never the ``agent_id`` query param: the param is caller-
    # asserted data, and treating it as a principal let a tenant key choose
    # whether the trust gate applied at all — omit it and the gate was skipped,
    # or name any trust>=3 agent in the tenant and it passed. The only caller it
    # reliably stopped was the honest one naming a low-trust identity.
    #
    # ``None`` here means the credential carries no agent identity (a tenant
    # key). That is not a missing check — see the gate's contract in
    # ``enforce_delete``: the trust ladder governs AGENT credentials; a tenant
    # key is authorized by tenant scope and holds no trust level to compare.
    # This matches MCP, where the same distinction is already load-bearing on
    # read / update / lineage / bulk_delete (mcp_server.py:1359-1365).
    caller_agent_id = auth.agent_id
    # ATTRIBUTION — deliberately NOT the same value. The audit row records who
    # the caller says performed the delete, so the query param still counts
    # here: dropping it would attribute a tenant key's deletes to ``None`` and
    # lose the only identity the request carried. Authorization must not trust
    # this value; the audit log must not discard it.
    attribution_agent_id = auth.agent_id or agent_id
    # An install credential names no agent either, but it is not the tenant's
    # own key: another install's agents' private rows are not its to delete.
    if auth.tenant_id and (caller_agent_id or auth.is_install_credential):
        if caller_agent_id:
            await enforce_delete(tenant_id, caller_agent_id)
        # Cross-fleet / scope_agent row authorization (write threshold).
        # ``get_memory`` already filters out soft-deleted /
        # cross-tenant rows server-side, so a returned row is live + owned.
        target = await get_storage_client().get_memory(str(memory_id), tenant_id)
        if target:
            allowed = await authorize_memory_access(
                tenant_id,
                caller_agent_id,
                visibility=target.get("visibility"),
                owner_agent_id=target.get("agent_id"),
                fleet_id=target.get("fleet_id"),
                write=True,
                is_install_credential=auth.is_install_credential,
                install_uuid=auth.install_uuid,
            )
            if not allowed:
                raise HTTPException(
                    status_code=403,
                    detail=coded_detail(
                        AUTH_FLEET_SCOPE_FORBIDDEN,
                        f"Agent '{caller_agent_id}' cannot delete memory in fleet '{target.get('fleet_id')}'."
                        if caller_agent_id
                        else "Install credential does not own the agent this memory is private to.",
                    ),
                )
    # ``soft_delete_memory`` already routes the fetch + delete through the
    # storage client (and logs its own ``soft_delete`` audit row).
    deleted = await soft_delete_memory(memory_id, tenant_id)
    await log_action(
        tenant_id=tenant_id,
        # Attribute to the effective identity (gateway X-Agent-ID wins over
        # the query param) — logging the raw param attributed a gateway
        # agent's deletes to None whenever it omitted ``agent_id``.
        agent_id=attribution_agent_id,
        action="delete",
        resource_type="memory",
        resource_id=memory_id,
        detail=auth.audit_actor(),
    )
    # CP-08: a delete is the status ``deleted`` by another verb.
    if deleted:
        on_status_corrected(
            tenant_id=tenant_id,
            memory=deleted,
            old_status=deleted.get("status"),
            new_status="deleted",
            agent_id=attribution_agent_id,
        )


@router.patch(
    "/memories/{memory_id}/status",
    responses={200: {"model": _oar.MemoryStatusPatchResponse}},
)
async def update_memory_status(
    memory_id: UUID,
    body: dict,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Update memory status (e.g., active → confirmed).

    A memory held for review leaves quarantine here, and only here: a person
    releases it (``active``) or rejects it (``cancelled``). A reject also
    deletes it, so no read returns it, search and recall included. To anyone
    else a held memory is a 404, as on every other read.
    """
    auth.enforce_read_only()
    # Asked, not assumed. ``transition`` is not in ``PLAN_LIMIT_GATED_OPS``, so
    # this is a no-op today — deliberately written as a lookup rather than as an
    # absent call, because "free" expressed by omission is invisible in review
    # and is how this route and MCP drifted: the same tenant at its cap was
    # refused a transition over REST and allowed one over MCP. Flipping the
    # table now changes behaviour here instead of doing nothing.
    #
    # ``enforce_read_only()`` above STAYS — that is the demo-mode gate, a
    # different question from plan limits.
    if plan_limit_gated("transition"):
        auth.enforce_usage_limits()
    auth.enforce_tenant(tenant_id)
    from core_api.constants import MEMORY_STATUSES

    status = body.get("status")
    if status not in MEMORY_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Must be one of: {', '.join(MEMORY_STATUSES)}",
        )
    sc = get_storage_client()
    # ``get_memory`` filters out soft-deleted / cross-tenant rows
    # server-side, so a returned row is live + owned. A held one comes back
    # for a person only.
    memory = await sc.get_memory(str(memory_id), tenant_id, include_held=auth.is_person)
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    held = memory.get("status") == QUARANTINED_MEMORY_STATUS
    if held and status not in QUARANTINE_EXITS:
        raise HTTPException(
            status_code=409,
            detail="A held memory is released (status 'active') or rejected (status 'cancelled'), nothing else.",
        )
    if held and (memory.get("metadata_") or {}).get("parent_memory_id"):
        # g2.8 — an auto-chunk of a held write: it moves with that write, and
        # the review queue lists only the write.
        raise HTTPException(
            status_code=409,
            detail="This memory is part of a held write: release or reject that write instead.",
        )
    # Trust for an agent credential: a status change is an edit of the row, and
    # one that leaves the live statuses is a delete by another verb, so the edit
    # and delete gates apply as they do on those routes, except that an agent
    # may retire its own row (``enforce_transition`` names the statuses). A
    # tenant key, a person and an install credential carry no trust level; the
    # row check below still holds them.
    if auth.agent_id:
        await enforce_transition(tenant_id, auth.agent_id, memory.get("agent_id"), status)
    # Cross-fleet / scope_agent row authorization for the authenticated agent
    # (no-op for tenant-scoped dashboard credentials, where auth.agent_id is None),
    # and for an install credential, which may not touch another install's
    # agents' private rows.
    if auth.agent_id or auth.is_install_credential:
        allowed = await authorize_memory_access(
            tenant_id,
            auth.agent_id,
            visibility=memory.get("visibility"),
            owner_agent_id=memory.get("agent_id"),
            fleet_id=memory.get("fleet_id"),
            write=True,
            is_install_credential=auth.is_install_credential,
            install_uuid=auth.install_uuid,
        )
        if not allowed:
            raise HTTPException(
                status_code=403,
                detail=coded_detail(
                    AUTH_FLEET_SCOPE_FORBIDDEN,
                    f"Agent '{auth.agent_id}' cannot modify memory in fleet '{memory.get('fleet_id')}'."
                    if auth.agent_id
                    else "Install credential does not own the agent this memory is private to.",
                ),
            )
    old_status = memory.get("status")
    updated = await sc.update_memory_status(str(memory_id), status, tenant_id=tenant_id, release_hold=held)
    if held and updated is None:
        # Another reviewer released or rejected it first.
        raise HTTPException(status_code=409, detail="This memory is no longer held.")

    # Audit stays a decoupled async POST (not folded into the storage txn).
    # A release or reject names the person who decided it.
    await log_action(
        tenant_id=tenant_id,
        # Whoever acted, not the row's owner, which goes in ``detail`` (L-09). A
        # tenant credential carries no agent, so it logs none rather than the
        # owner's; the actor fields name the person on a release or reject.
        agent_id=auth.agent_id,
        action=(QUARANTINE_RELEASE_ACTION if status == "active" else QUARANTINE_REJECT_ACTION)
        if held
        else "status_update",
        resource_type="memory",
        resource_id=memory_id,
        detail={
            "old_status": old_status,
            "new_status": status,
            "owner_agent_id": memory.get("agent_id"),
            **(auth.audit_actor() if held else {}),
        },
    )
    if not held:
        # CP-08. A held row was never served to an agent, so rejecting it
        # corrects nothing anyone read.
        on_status_corrected(
            tenant_id=tenant_id,
            memory=memory,
            old_status=old_status,
            new_status=status,
            agent_id=auth.agent_id,
        )
    if held and status == "active":
        # g2.8 — the work the held write skipped (enrichment, governance, its
        # atomic facts, the near-duplicate merge, entities, contradictions)
        # runs now, after the answer, as it does after a write.
        track_task(
            tracked_task(replay_released_write(str(memory_id), tenant_id), REPLAY_TASK, memory_id, tenant_id)
        )
    return {"memory_id": str(memory_id), "old_status": old_status, "new_status": status}


async def _change_verification(memory_id: UUID, tenant_id: str, auth: AuthContext, *, verify: bool) -> dict:
    """Shared body of ``POST /memories/{id}/verify`` and ``/unverify`` (EC-14).

    Who may: a signed-in person, the admin key, a tenant key (the OSS contract:
    tenant key = tenant admin), and an agent at ``trust_level >= 3`` that may
    write the row (``enforce_verify``, then the cross-fleet check transitions
    use). An install or cross-tenant credential may not: those are machine
    credentials of a fleet, not the tenant's own. A ``disputed`` memory is
    verified by a person or an admin credential only.
    """
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    auth.enforce_tenant_admin_credential("verify memories" if verify else "unverify memories")
    sc = get_storage_client()
    memory = await sc.get_memory(str(memory_id), tenant_id)
    if not memory:
        raise HTTPException(status_code=404, detail="Memory not found")
    if auth.agent_id:
        await enforce_verify(
            tenant_id,
            auth.agent_id,
            disputed=memory.get("verification_status") == "disputed",
            verify=verify,
        )
        allowed = await authorize_memory_access(
            tenant_id,
            auth.agent_id,
            visibility=memory.get("visibility"),
            owner_agent_id=memory.get("agent_id"),
            fleet_id=memory.get("fleet_id"),
            write=True,
        )
        if not allowed:
            raise HTTPException(
                status_code=403,
                detail=coded_detail(
                    AUTH_FLEET_SCOPE_FORBIDDEN,
                    f"Agent '{auth.agent_id}' cannot modify memory in fleet '{memory.get('fleet_id')}'.",
                ),
            )
    result = await change_verification(
        tenant_id=tenant_id,
        memory=memory,
        verify=verify,
        verified_by=verifier_id(
            agent_id=auth.agent_id, user_id=auth.user_id, credential_kind=auth.actor_kind
        ),
        audit_agent_id=auth.agent_id,
        audit_detail={"via": "rest", **auth.audit_actor()},
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return result


@router.post(
    "/memories/{memory_id}/verify",
    responses={200: {"model": _oar.MemoryVerificationResponse}},
)
async def verify_memory(
    memory_id: UUID,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Mark a memory ``human_verified`` (evidence contract v1, EC-14).

    Sets ``verified_by`` to the caller (a person's user id, ``agent:<id>``, or
    the credential kind) and ``verified_at`` to now, and writes an audit entry.
    Open to a signed-in person, an admin or tenant key, and an agent at
    ``trust_level >= 3``; anyone else gets 403. Only a person or an admin
    credential may verify a ``disputed`` memory.
    """
    return await _change_verification(memory_id, tenant_id, auth, verify=True)


@router.post(
    "/memories/{memory_id}/unverify",
    responses={200: {"model": _oar.MemoryVerificationResponse}},
)
async def unverify_memory(
    memory_id: UUID,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """Withdraw a memory's verification (EC-14).

    Clears ``verified_by``/``verified_at``. The state returns to what the row's
    own evidence says (``tool_observed`` or ``unverified``); a ``disputed``
    memory stays ``disputed``. Same callers as ``/verify``, audited the same way.
    """
    return await _change_verification(memory_id, tenant_id, auth, verify=False)


@router.patch("/memories/{memory_id}", response_model=MemoryOut)
async def update_memory_endpoint(
    memory_id: UUID,
    body: MemoryUpdate,
    tenant_id: str = Query(...),
    agent_id: str | None = Query(default=None),
    metadata_mode: str | None = Query(
        default=None,
        pattern="^(merge|replace)$",
        description=(
            "C7: alias for the body field of the same name. Body wins on "
            "conflict. When supplied as a query param without a matching "
            "``metadata`` field in the body, returns 422 (same contract "
            "as the body-side validator). Provided so SDK callers that "
            "thread the toggle through a URL query don't silently get "
            "the default merge behaviour."
        ),
    ),
    auth: AuthContext = Depends(get_auth_context),
):
    """Update a memory. Only provide fields you want to change.

    If content changes, embedding and entity extraction are re-run automatically.

    Concurrency contract (intentional, not a bug):

    - Each top-level column is **last-write-wins**. Two concurrent PATCHes that
      set the same column (e.g. ``title``) will both return 200 and the row
      will hold whichever update commits second. There is no compare-and-swap
      and no optimistic-lock token — callers that need that must coordinate
      externally or use ``If-Match`` semantics layered on top.
    - ``metadata`` defaults to a **JSONB top-level merge** (``||``): keys not
      present in the patch are preserved, keys present in both patches resolve
      last-write-wins per key. Pass ``metadata_mode: "replace"`` for a full
      overwrite. Two concurrent PATCHes that each set a distinct metadata key
      will therefore leave **both keys present** on the row — that is the
      defined behaviour, not a partial-merge anomaly.
    - ``entity_links`` is **add-only**, and has no replace mode. Links already
      on the memory survive a PATCH that does not name them, and re-sending a
      pair already present keeps its existing ``role`` rather than overwriting
      it (the insert is ``ON CONFLICT DO NOTHING``). So concurrent PATCHes
      naming different entities leave **both links present**, and there is no
      request through this endpoint that removes one.
    """
    auth.enforce_tenant(tenant_id)
    # The capability gate every other mutating memory route already applies.
    # ``enforce_tenant`` above checks tenant binding and the admin bypass — it
    # never looks at capabilities, so without this a credential minted
    # read-only (capabilities={'read'}) could rewrite the content, title,
    # metadata and weight of any memory in its tenant, while the DELETE
    # sibling refused it. Same shape as the H-12/H-13/H-15 findings.
    auth.enforce_read_only()
    # Asked, not assumed, per the table added in #1196: ``update`` is not in
    # ``PLAN_LIMIT_GATED_OPS`` (an update adds no row, so it does not grow the
    # store), making this a no-op today. Written as a lookup rather than left
    # absent because "free" expressed by omission is invisible in review — the
    # missing gate above is exactly what that costs.
    if plan_limit_gated("update"):
        auth.enforce_usage_limits()
    # C3/C8: server-reserved types (outcome/rule/insight) are authored only by
    # internal flows — reject agent-supplied values on update too, mirroring the
    # create (POST /memories) and bulk-create handlers.
    _reject_reserved_memory_type(body.memory_type)
    # C7: propagate ``?metadata_mode=...`` query param into the body when
    # body didn't supply its own. Body wins on conflict, so a caller who
    # sends both ?metadata_mode=replace AND {"metadata_mode": "merge"} in
    # the body gets merge — the body field is the canonical write
    # payload, the query is a convenience shim. Mirror the body-side
    # validator (``metadata_mode_requires_metadata``) by rejecting the
    # query param when body has no ``metadata`` patch — sending only the
    # mode flag is a real-value no-op the validator already rejects.
    if metadata_mode is not None and body.metadata_mode is None:
        if "metadata" not in body.model_fields_set:
            raise HTTPException(
                status_code=422,
                detail="metadata_mode is only valid when metadata is also provided",
            )
        body.metadata_mode = metadata_mode
    # Authenticated agent identity (gateway X-Agent-ID) takes precedence over
    # the caller-supplied query param for trust/fleet enforcement. An install
    # credential may name only an agent its install owns.
    caller_agent_id = auth.effective_agent_id(agent_id) if auth.tenant_id else None
    await enforce_named_agent_ownership(auth, caller_agent_id)
    if auth.tenant_id and charges_write_quota("update"):  # skip usage metering for admin
        await check_and_increment(tenant_id, "write")
    return await update_memory(
        memory_id,
        tenant_id,
        body,
        agent_id=caller_agent_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
    )


def _resolve_read_identity(auth: AuthContext, body: SearchRequest) -> tuple[AgentIdentity | None, bool]:
    """Resolve the identity a search-shaped read runs as, refusing a spoof.

    Returns ``(eff_agent_id, identity_asserted)``.

    An agent credential may only name ITSELF. ``eff_agent_id`` is body-first,
    and it feeds BOTH the visibility identity (which ``scope_agent`` rows are
    readable) AND the trust/fleet enforcement at the callsite, so a
    caller-asserted id bought two escalations at once:

      1. Disclosure — naming a peer made that peer the visibility identity, so
         its scope_agent memories (and private STM notes surfaced through
         search) came back with full content, not just ids.
      2. Gate evasion — the trust < 2 fleet forcing runs against this same id,
         so naming a trust-3 peer skipped the forcing entirely. That is the
         identical escalation /memories/redistribute was fixed for in the
         2026-06-11 audit, which ran its trust gate against a caller-supplied
         agent_id.

    A tenant/user credential (``auth.agent_id`` is None) is unaffected and may
    still name any agent — the restriction is on agent-scoped credentials,
    which is where the threat is.

    L-124 narrowed it to ``caller_agent_id``. ``auth.effective_agent_id``
    makes an agent credential read as itself whatever the body names, so for
    one ``filter_agent_id`` reaches neither escalation: it is only the author
    filter, narrowing to a peer's rows among those the caller may already
    read, as MCP ``caura_recall`` allows. Refusing it made the same request
    answer 403 on REST and 200 on MCP.

    SHARED because ``/recall`` shipped without any of it. It re-derived the
    identity itself, straight from ``body.filter_agent_id``, so both
    escalations above were live on that route while ``/search`` refused them —
    and ``caller_agent_id``, which the schema documents as the way to assert an
    identity, was silently dropped there. Two routes parsing the same
    ``SearchRequest`` must not disagree about what the fields mean; one
    implementation is the only way that stays true.
    """
    # ``caller_agent_id`` feeds the visibility identity directly, so an agent
    # credential may name only itself there. ``filter_agent_id`` is not refused
    # (L-124, above): for an agent credential it is only the author filter.
    auth.enforce_self_agent(body.caller_agent_id, field="caller_agent_id")
    if body.filter_agent_id is not None:
        body.filter_agent_id = canonical_service_agent_id(body.filter_agent_id)
    if body.caller_agent_id is not None:
        body.caller_agent_id = canonical_service_agent_id(body.caller_agent_id)
    # Identity, in precedence order: an authenticated agent always wins, then an
    # explicit assertion, then the legacy derivation from the filter so existing
    # callers are untouched. The filter itself is passed separately at the
    # callsite and is unchanged — it was already a distinct parameter all the way
    # down to the storage predicate; only the identity was derived from it.
    asserted = body.caller_agent_id or body.filter_agent_id
    # ``is not None`` keeps this an exact passthrough of the original
    # ``auth.agent_id or body.caller_agent_id or body.filter_agent_id``.
    eff_agent_id = auth.effective_agent_id(asserted)
    # True when the identity was ASSERTED by a tenant-scoped caller rather than
    # authenticated. Gates the recall_count bump — see the note at the callsite.
    identity_asserted = bool(not auth.agent_id and body.caller_agent_id)
    return eff_agent_id, identity_asserted


def _filter_to_explain(auth: AuthContext, body: SearchRequest, eff_agent_id: str | None) -> str | None:
    """The ``filter_agent_id`` CAURA-723's probe explains on an empty page, or None.

    Every one a tenant-scoped caller sends. From an agent credential, a peer's:
    since L-124 that is only a filter (``_resolve_read_identity``), so a typo'd
    peer empties the page as it does for a tenant key and gets the same warning.
    Never the agent's own id, the authenticated identity the probe stays off.
    """
    if auth.agent_id and body.filter_agent_id == eff_agent_id:
        return None
    return body.filter_agent_id


# ax-0917-h-05 — a stable slug, same contract as SUCCESSOR_ENRICHMENT_INCOMPLETE.
UNRECOGNIZED_PARAMETERS = "unrecognized_parameters"
SUPERSEDED_PARAMETER_ALIAS = "superseded_parameter_alias"


def _declared_alias_spellings(model: type[SearchRequest]) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Map every declared spelling of an aliased field to that field.

    ``{alias -> (field_name, all spellings in priority order)}``. Built by
    introspection rather than a hand-kept list, so a field that gains an alias
    later cannot quietly start being reported as junk.
    """
    spellings: dict[str, tuple[str, tuple[str, ...]]] = {}
    for name, field in model.model_fields.items():
        alias = field.validation_alias
        choices = getattr(alias, "choices", None)
        if not choices:
            continue
        # ``AliasChoices.choices`` may hold alias PATHS (lists) for nested
        # lookups; only flat string spellings can collide with an extra key.
        flat = tuple(c for c in choices if isinstance(c, str))
        for c in flat:
            spellings[c] = (name, flat)
    return spellings


# Computed once per model: the classes are static, and this runs on every
# search request. Keyed by class because ``RecallRequest`` subclasses
# ``SearchRequest`` and may declare aliases of its own.
_ALIAS_SPELLINGS_CACHE: dict[type, dict[str, tuple[str, tuple[str, ...]]]] = {}


def _alias_spellings_for(model: type[SearchRequest]) -> dict[str, tuple[str, tuple[str, ...]]]:
    cached = _ALIAS_SPELLINGS_CACHE.get(model)
    if cached is None:
        cached = _declared_alias_spellings(model)
        _ALIAS_SPELLINGS_CACHE[model] = cached
    return cached


def _superseded_winner(choices: tuple[str, ...], extras: dict) -> str | None:
    """Which spelling pydantic actually used — or None when that is unknowable.

    ``AliasChoices`` resolution takes the FIRST choice present in the input, so
    every other spelling the caller sent lands in ``model_extra``. Two facts
    follow, and together they bound what can be inferred from ``extras`` alone:

    * the winner outranks every loser, so it sits strictly above the
      highest-priority spelling found in ``extras``;
    * exactly one spelling above that point was sent — the winner — but
      ``extras`` cannot say WHICH, because a spelling that was never sent is
      absent from ``extras`` for the same reason a consumed one is.

    So the answer is exact only when one candidate remains above the first
    loser. With two spellings that is always the case. With three or more it
    may not be: given ``("a", "b", "c")`` and a caller who sent only ``b`` and
    ``c``, pydantic used ``b`` while ``a`` and ``b`` are indistinguishable from
    here — and the earlier ``next(c for c in choices if c not in extras)``
    answered ``a``, confidently and wrongly.

    Returning None there is the honest answer; the caller is told the field was
    superseded without being told a spelling it may never have sent. Naming it
    exactly for N >= 3 needs the raw request keys (a ``mode="wrap"`` validator
    recording them), which is not worth putting on this path for a case no
    field currently has.
    """
    lost = [i for i, c in enumerate(choices) if c in extras]
    if not lost:
        return None
    candidates = choices[: min(lost)]
    return candidates[0] if len(candidates) == 1 else None


_MAX_REPORTED_UNKNOWN = 20


def _request_ranking_knobs(body: SearchRequest, config, *, allow_recall_bump: bool) -> dict:
    """Fold the per-request ranking opt-outs into the tenant's resolved values.

    lme-0929-h-01 (SIDE-54). ``SearchRequest.recall_boost`` / ``entity_boost``
    are opt-out only: ``False`` neutralises the factor for this call, anything
    else leaves the tenant's value untouched (so every existing caller, which
    sends neither, gets exactly what it got before).

    ``recall_boost=False`` also withholds the ``recall_count`` bump — a "plain"
    read must not mutate the state that ranks the next one. The bump gate is
    AND-ed with the route's own ``allow_recall_bump`` decision (#1197), never
    widened by it.

    Returned as ``search_memories`` kwargs so /search and /recall, which share
    the body, cannot drift on how the knobs are applied — both search paths
    (pipeline and legacy) already honour these three kwargs.
    """
    plain_recall = body.recall_boost is False
    return {
        "recall_boost": config.recall_boost and not plain_recall,
        "entity_retrieval": config.entity_retrieval and body.entity_boost is not False,
        "allow_recall_bump": allow_recall_bump and not plain_recall,
    }


def _unknown_param_warnings(body: SearchRequest, *, route: str) -> list[dict]:
    """Report the request keys this surface accepted and then ignored.

    ax-0917-h-05. The search/filter/query bodies accept unknown fields on
    purpose (SAFE-01: a misspelled filter returns the wrong rows, not a wrong
    write, and the permissiveness is a compatibility promise to integrators).
    What was never deliberate is that the caller is told NOTHING: ``limit: 2``
    and ``bogus_param_xyz: 2`` produced byte-identical responses to sending
    neither, so an agent that asked for 2 rows got the default 5 and 3.5x the
    payload with no signal anywhere that its parameter had not been read.

    So the field survives (still 2xx, still no rejection) and the silence does
    not. Two channels, because they answer to different people: a
    ``logger.warning`` for the operator watching an integration, and an A28
    ``warnings`` entry for the caller, which is the only one an autonomous agent
    can act on — it does not read our logs.

    Two kinds of key end up in ``model_extra``, and they need different answers.
    A declared alias sent ALONE is absorbed and never reaches here — but a caller
    who sends both spellings (``top_k`` and ``limit``, or ``status_filter`` and
    ``status``) leaves the losing one behind, and it is a name this endpoint
    knows. Reporting that as "not read by this endpoint" is false: it was read
    and then superseded, and for ``status`` / ``memory_type`` it would send an
    integrator looking for a typo that is not there. So the two are split, and
    the alias case is named for what it is.

    Capped at ``_MAX_REPORTED_UNKNOWN`` names. A caller that sends two hundred
    junk keys should not get a warning bigger than the result set it asked
    for — in a change whose whole point is payload size, an unbounded echo of
    caller input would be its own bug.
    """
    extras = body.model_extra or {}
    if not extras:
        return []

    # An extra key is not automatically an unknown one. ``extra="allow"`` keeps
    # whatever pydantic did not bind, and when a caller sends BOTH spellings of
    # an aliased field the losing spelling lands here even though it is a name
    # this endpoint knows — it was read, then superseded. Calling that "not read
    # by this endpoint" is simply false, and for ``status`` / ``memory_type`` it
    # would send an integrator hunting a typo that does not exist.
    alias_spellings = _alias_spellings_for(type(body))
    superseded: list[tuple[str, str, str | None]] = []
    unknown: list[str] = []
    for key in sorted(extras):
        entry = alias_spellings.get(key)
        if entry is None:
            unknown.append(key)
            continue
        field_name, choices = entry
        # ``None`` when the winning spelling cannot be known from extras alone.
        # The two cases get different sentences: naming a field where a reader
        # expects a spelling would be its own small lie.
        superseded.append((key, field_name, _superseded_winner(choices, extras)))

    warnings: list[dict] = []

    if superseded:
        capped = superseded[:_MAX_REPORTED_UNKNOWN]
        logger.warning(
            "request sent two spellings of the same parameter",
            extra={
                "path": route,
                "tenant_id": body.tenant_id,
                "superseded_parameters": [k for k, _, _ in capped],
            },
        )
        warnings.append(
            {
                "code": SUPERSEDED_PARAMETER_ALIAS,
                "message": (
                    "These request parameters are accepted aliases, but another "
                    "spelling of the same field was also sent and won: "
                    + ", ".join(
                        f"'{k}' superseded by '{w}'"
                        if w
                        else f"'{k}' superseded by another spelling of '{f}'"
                        for k, f, w in capped
                    )
                    + "."
                ),
                "details": {
                    "superseded_parameters": {k: f for k, f, _ in capped},
                    # The spelling that won, where it is knowable. Absent for an
                    # alias whose winner cannot be identified from the request.
                    "superseded_by": {k: w for k, _, w in capped if w},
                },
            }
        )

    if unknown:
        capped_unknown = unknown[:_MAX_REPORTED_UNKNOWN]
        logger.warning(
            "request carried parameters this route does not read",
            extra={
                "path": route,
                "tenant_id": body.tenant_id,
                "unknown_parameters": capped_unknown,
            },
        )
        # No result-count sentence here. ``limit`` is a DECLARED alias of
        # ``top_k``: sent alone it is absorbed and never reaches this branch,
        # sent alongside ``top_k`` it is reported as superseded above. So the
        # count hint could only ever be attached to keys it has nothing to do
        # with — it was accurate when ``limit`` was genuinely unread, and the
        # alias is what made it unreachable.
        warnings.append(
            {
                "code": UNRECOGNIZED_PARAMETERS,
                "message": (
                    "These request parameters are not read by this endpoint and had no effect: "
                    + ", ".join(capped_unknown)
                    + "."
                ),
                "details": {"unknown_parameters": capped_unknown},
            }
        )

    return warnings


# SIDE-59 — cheap, always-on retrieval signal for ``POST /search``. Before this
# the resolved strategy was visible only through ``diagnostic=true``, which also
# dumps every candidate; a caller wondering why a "most recent ..." query came
# back with 5 rows had no lighter way to find out.
RETRIEVAL_STRATEGY_HEADER = "X-Caura-Retrieval-Strategy"
EFFECTIVE_TOP_K_HEADER = "X-Caura-Effective-Top-K"


def _set_retrieval_headers(response: Response, retrieval_ctx: dict) -> None:
    """Expose the resolved strategy and any strategy-applied top_k cap as headers.

    Header-only on purpose: ``SearchResponse`` is the /search body contract
    (OpenAPI, SDKs), and the MCP tools build their own envelopes, so a header
    changes neither. The strategy header is omitted when no strategy was
    resolved (legacy search path); the top_k header only appears when a
    strategy actually cut the caller's budget.
    """
    strategy = retrieval_ctx.get("retrieval_strategy")
    if strategy:
        response.headers[RETRIEVAL_STRATEGY_HEADER] = str(strategy)
    effective_top_k = retrieval_ctx.get("effective_top_k")
    if effective_top_k is not None:
        response.headers[EFFECTIVE_TOP_K_HEADER] = str(effective_top_k)


@router.post("/search", response_model=SearchResponse)
@search_limit
async def search(
    request: Request,
    body: SearchRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
):
    # Read endpoint — honors cross-tenant readable set. The SQL
    # widens to readable_tenant_ids inside search_memories so the
    # body.tenant_id can be any tenant the caller may read from
    # (typically home, but explicit source queries work too).
    auth.enforce_readable_tenant(body.tenant_id)
    async with per_tenant_slot("search", body.tenant_id):
        return await _search_inner(body, response, auth)


async def _search_inner(
    body: SearchRequest,
    response: Response,
    auth: AuthContext,
):
    usage = None
    _agent = None
    # Effective caller identity for scope/fleet enforcement: an explicit
    # filter_agent_id, else the gateway-authenticated agent (auth.agent_id).
    # Falling back to auth.agent_id closes the search side of the BOLA chain —
    # a constrained agent that OMITS filter_agent_id must still be fleet- and
    # scope_agent-bound, not handed tenant-wide content (search returns full
    # content, so this is a direct disclosure, not just id harvesting). A
    # tenant/user credential (auth.agent_id None, no filter) keeps full-tenant
    # search, unchanged.
    eff_agent_id, identity_asserted = _resolve_read_identity(auth, body)
    await enforce_named_agent_ownership(auth, eff_agent_id)
    # CAURA-723 — filled by the ``get_or_create_agent`` call below, which does
    # the ``agents`` lookup anyway. Captured because that call REGISTERS the
    # asserted id, so after it the row exists whether or not it did before, and
    # asking later would report every typo as a known agent. Stays empty for an
    # admin credential, which skips the block entirely.
    _agent_reg: dict = {}
    _fleetless = False
    if auth.tenant_id:  # skip for admin
        if eff_agent_id:
            fleet_id_hint = body.fleet_ids[0] if body.fleet_ids and len(body.fleet_ids) == 1 else None
            _agent = await get_or_create_agent(
                body.tenant_id, eff_agent_id, fleet_id_hint, registration_ctx=_agent_reg
            )
            # Trust 0 reads nothing; a person reading as a named agent is not
            # that agent (see ``_gate_fleet_read``).
            if not auth.is_person:
                refuse_restricted_reader(_agent, eff_agent_id)
            # No fleet to pin to: filtered after the search instead (as MCP recall).
            _fleetless = not auth.is_person and bound_to_no_fleet(_agent, body.fleet_ids)
            if not body.fleet_ids and _agent.get("fleet_id") and _agent.get("trust_level", 0) < 2:
                body.fleet_ids = [_agent["fleet_id"]]  # Force fleet scoping for trust < 2
            # EVERY requested fleet, not just the single-fleet case. Gating only
            # ``len == 1`` meant a trust-1 agent could read a fleet it has no
            # rights to simply by naming a second one: the forcing branch above
            # is skipped (the list is non-empty) and the ladder was skipped
            # (length != 1), so the list reached storage unchecked and came back
            # with full ``scope_team`` content.
            if body.fleet_ids:
                await enforce_fleet_read_many(body.tenant_id, eff_agent_id, body.fleet_ids, agent=_agent)
        usage = await check_and_increment(body.tenant_id, "search")
    set_usage_headers(response, usage)
    from core_api.services.organization_settings import resolve_config

    t_start = time.perf_counter()
    success = True
    results: list = []
    # D12 — the pipeline fills this when ``body.diagnostic`` is set; it feeds
    # the typed ``SearchResponse.diagnostic`` block below. Results themselves
    # are unchanged by diagnostic mode, and no recall_count is bumped.
    diagnostic_ctx: dict = {}
    # Filled by TrackRecalls (via search_memories) with whether this search
    # dispatched a recall_count bump — reported to the caller below.
    recall_ctx: dict = {}
    # SIDE-59 — the resolved retrieval strategy (and any strategy-applied
    # top_k cap), filled on every pipeline search and surfaced below as
    # response headers. Headers rather than a ``SearchResponse`` field: the
    # body schema stays untouched for integrators and the OpenAPI contract,
    # and the full picture is still in ``diagnostic`` for callers who ask.
    retrieval_ctx: dict = {}
    # A28 — always collected (no request flag gates it); only serialized below
    # when a step actually put something in it.
    # ax-0917-h-05 seeds it with any parameter the body carried and this route
    # does not read — the same silent-drop that hid ``limit`` on /recall is live
    # on /search, which shares this body.
    search_warnings: list = _unknown_param_warnings(body, route="memory-search")
    # EC-05 — the closest below-cut-off memory, filled only on an empty result.
    empty_hint_ctx: dict = {}
    # CP-13 — corrections this agent has not confirmed, looked up beside the
    # search: the same identity exposure records as the reader.
    notices_task = start_notices(body.tenant_id, eff_agent_id, surface="rest")
    # HB-09 — handoff batons waiting on this agent, the same way.
    batons_task = baton_notices.start_notices(body.tenant_id, eff_agent_id, surface="rest")
    try:
        config = await resolve_config(body.tenant_id)
        # Widen the read predicate when the caller authenticated with
        # a cross-tenant key. Single-tenant keys leave
        # ``readable_tenant_ids = [tenant_id]`` so this is a no-op.
        results = await search_memories(
            tenant_id=body.tenant_id,
            query=body.query,
            fleet_ids=body.fleet_ids,
            filter_agent_id=body.filter_agent_id,
            # Visibility identity is the authenticated agent (not just an
            # explicit filter) so the caller sees its own scope_agent rows and
            # nobody else's, even when filter_agent_id is omitted.
            caller_agent_id=eff_agent_id,
            caller_tenant_id=auth.tenant_id,
            # An identity the caller ASSERTED does not move recall_count unless
            # the tenant opted in. Ranking is the reason: recall_boost defaults
            # to True, so without this gate one integration adding
            # caller_agent_id would reshuffle results for every other caller in
            # the tenant. An authenticated agent identity is unaffected.
            #
            # Resolved here rather than in the step because the tenant config
            # lives at the route; the pipeline gets the decision, not the inputs.
            #
            # lme-0929-h-01 — the per-request ranking opt-outs are folded in by
            # ``_request_ranking_knobs`` (recall_boost / entity_retrieval /
            # allow_recall_bump), never widening the tenant or #1197 gates.
            **_request_ranking_knobs(
                body,
                config,
                allow_recall_bump=(not identity_asserted) or config.recall_for_asserted_identity,
            ),
            memory_type_filter=body.memory_type_filter,
            status_filter=body.status_filter,
            valid_at=body.valid_at,
            top_k=body.top_k,
            graph_expand=config.graph_expand,
            tenant_config=config,
            search_profile=_agent.get("search_profile") if _agent else None,
            readable_tenant_ids=auth.readable_tenant_ids if auth.is_cross_tenant_read else None,
            diagnostic=body.diagnostic,
            diagnostic_ctx=diagnostic_ctx if body.diagnostic else None,
            warnings_ctx=search_warnings,
            min_similarity=body.min_similarity,
            recall_ctx=recall_ctx,
            # pm-0918-c-03 — the REQUEST layer, passed through as the tri-state
            # it is. ``None`` here means the caller did not ask, and
            # ``resolve_include_derived`` then consults the tenant's
            # ``search.include_derived`` before the global default. Coercing it
            # to a bool at this boundary would make every request an explicit
            # vote and the tenant setting could never take effect.
            include_derived=body.include_derived,
            # SIDE-57 — ``limit`` is an alias of ``top_k``, and pydantic records
            # the FIELD name in ``model_fields_set`` for either spelling.
            top_k_explicit="top_k" in body.model_fields_set,
            retrieval_ctx=retrieval_ctx,
            empty_hint_ctx=empty_hint_ctx,
            verified_only=body.verified_only,
            baton_id=body.baton_id,
        )
        if _fleetless and results:
            results = [hit for hit in results if readable_without_a_fleet(hit)]
    except HTTPException:
        # Auth / tenant errors raised downstream are expected outcomes,
        # not DB/network failures — don't flag them as ``error=True``.
        raise
    except BaseException:
        # ``BaseException``, not ``Exception``: the request budget kills this
        # handler with ``CancelledError``, which is neither — so a search the
        # server gave up on logged ``error=false`` with ``row_count=0`` and
        # a duration exactly equal to the budget. In this route's own
        # telemetry a timed-out search was indistinguishable from a search
        # that legitimately matched nothing, which put every 45s timeout into
        # the empty-result rate and none into the error rate.
        success = False
        raise
    finally:
        if logger.isEnabledFor(logging.INFO):
            cancelled = request_phase.past_deadline()
            logger.info(
                "search request completed",
                extra={
                    "path": "memory-search",
                    "tenant_id": body.tenant_id,
                    "top_k": body.top_k,
                    # Meaningless on a cancelled request — the pipeline never
                    # filled it — and reported anyway so the pair
                    # (row_count=0, cancelled=true) reads as one fact rather
                    # than as an empty result set.
                    "row_count": len(results),
                    "total_ms": (time.perf_counter() - t_start) * 1000,
                    "error": not success,
                    "cancelled": cancelled,
                },
            )
    # A cross-tenant credential searches every tenant it can read, whichever
    # ``tenant_id`` the body names (``readable_tenant_ids`` above).
    await log_widened_cross_tenant_read(
        auth, surface="rest_search", result_count_by_tenant=rows_per_tenant(results)
    )
    # CAURA-723 — after the search, so a successful one pays nothing: the
    # storage probe fires only when ``results`` came back empty, and the
    # deregistered case is answered from ``_agent_reg`` with no query at all.
    search_warnings.extend(
        await explain_agent_scope(
            tenant_id=body.tenant_id,
            # Both fields, not the resolved identity. ``_resolve_read_identity``
            # prefers ``caller_agent_id``, but ``filter_agent_id`` is the one
            # that becomes a SQL predicate — so keying on the identity reported
            # the wrong id when a caller sent a valid ``caller_agent_id`` beside
            # a typo'd filter, and the typo went unwarned. ``caller_agent_id``
            # is ``None`` under an authenticated agent identity, where naming
            # anything but itself is refused with a 403; a peer
            # ``filter_agent_id`` is explained since L-124 (``_filter_to_explain``).
            filter_agent_id=_filter_to_explain(auth, body, eff_agent_id),
            caller_agent_id=body.caller_agent_id if not auth.agent_id else None,
            had_results=bool(results),
            agent_preexisted=_agent_reg.get("preexisted"),
            # ``registration_ctx`` was filled for the RESOLVED identity, which
            # is not always the id explained above.
            preexistence_of=eff_agent_id,
            fleet_ids=body.fleet_ids,
            readable_tenant_ids=auth.readable_tenant_ids if auth.is_cross_tenant_read else None,
        )
    )
    recall_tracked = bool(recall_ctx.get("recall_tracked"))
    _set_retrieval_headers(response, retrieval_ctx)
    # A28 — null when empty (matches ``diagnostic``); purely additive.
    warn_out = [SearchWarning(**w) for w in search_warnings] or None
    hint_out = EmptyRecallHint(**empty_hint_ctx["hint"]) if "hint" in empty_hint_ctx else None
    notices_out = [CorrectionNotice(**n) for n in await finish_notices(notices_task)] or None
    batons_out = [BatonNotice(**n) for n in await baton_notices.finish_notices(batons_task)] or None
    if not body.diagnostic:
        return SearchResponse(
            items=results,
            recall_tracked=recall_tracked,
            warnings=warn_out,
            empty_hint=hint_out,
            correction_notices=notices_out,
            baton_notices=batons_out,
        )
    counts = diagnostic_ctx.get("counts", {}) or {}
    return SearchResponse(
        items=results,
        recall_tracked=recall_tracked,
        warnings=warn_out,
        empty_hint=hint_out,
        correction_notices=notices_out,
        baton_notices=batons_out,
        diagnostic=SearchDiagnostic(
            retrieval_strategy=diagnostic_ctx.get("retrieval_strategy"),
            top_k_requested=diagnostic_ctx.get("diagnostic_original_top_k"),
            min_similarity_applied=diagnostic_ctx.get("min_similarity_applied"),
            candidates_considered=counts.get("candidates_considered", 0),
            returned=counts.get("returned", len(results)),
            excluded_below_min_similarity=counts.get("excluded_below_min_similarity", 0),
            excluded_by_top_k_trim=counts.get("excluded_by_top_k_trim", 0),
            search_params={
                k: (float(v) if isinstance(v, (int, float)) else v)
                for k, v in (diagnostic_ctx.get("search_params", {}) or {}).items()
            },
            all_candidates=diagnostic_ctx.get("all_candidates", []) or [],
            # CAURA-722 — no `or` fallback on the count: `0` is a real,
            # different answer from `None` here (see SearchDiagnostic).
            entity_matches=diagnostic_ctx.get("entity_matches"),
            entity_match_declined=diagnostic_ctx.get("entity_match_declined", False),
        ),
    )


async def _ingest_preview_agent_id(auth: AuthContext, tenant_id: str, claimed_id: str) -> str:
    """The agent whose prior ingests a preview may serve from the doc-hash cache.

    L-74: the cache is the caller's own, so this is the identity the request
    acts as: the verified credential over the body, and for a broker credential
    an agent ``/ingest/commit`` would let it write as. Read precedence rather
    than commit's write binding, so where the two differ (a reserved ``main``
    credential naming an agent while the reserved-id policy allows it) preview
    misses the cache instead of reading the named agent's. Nothing is
    registered or stamped.
    """
    # ``or``: for the type only; a non-None assertion always resolves.
    agent_id = auth.effective_agent_id(claimed_id) or claimed_id
    if auth.is_install_credential:
        agent_id = await broker_owned_agent_id(agent_id, auth.install_uuid, tenant_id)
    return agent_id


async def _run_preview(auth: AuthContext, body: IngestRequest) -> dict:
    """Run a preview in one of the tenant's model slots and meter its model calls.

    One ``ingest`` unit per extraction call, which is one per section; a cached
    or too-short preview makes none. Skipped for the admin key, as every other
    meter in this module is.
    """
    async with per_tenant_slot("llm", body.tenant_id):
        result = await ingest_preview(body)
    if auth.tenant_id and (calls := result.get("sections")):
        await check_and_increment(body.tenant_id, "ingest", calls)
    return result


@router.post("/ingest/preview", responses={200: {"model": _oar.IngestPreviewResponse}})
@llm_limit
async def ingest_preview_endpoint(
    request: Request,
    body: IngestRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
):
    """Extract facts from a URL or text for preview (no writes).

    Body size cap: enforced upstream by ``IngestBodySizeMiddleware`` (PR #9).
    """
    auth.enforce_read_only()
    auth.enforce_usage_limits()
    auth.enforce_tenant(body.tenant_id)
    body.agent_id = await _ingest_preview_agent_id(auth, body.tenant_id, body.agent_id)
    return await _run_preview(auth, body)


@router.post("/ingest/commit", responses={200: {"model": _oar.IngestCommitResponse}})
@write_bulk_limit
async def ingest_commit_endpoint(
    request: Request,
    body: IngestCommitRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
):
    """Write previewed facts as memories.

    Identity resolves exactly as on ``POST /memories/bulk``: an agent-scoped
    credential writes as its own verified identity whatever ``agent_id`` says
    (``agent_id`` keeps its ``"ingest-agent"`` default for credentials that
    carry none), the agent is registered on first contact, the broker
    ownership boundary applies to install credentials, an omitted ``fleet_id``
    resolves to the agent's home fleet, and a cross-fleet ``fleet_id`` needs
    trust >= 3.
    """
    auth.enforce_read_only()
    auth.enforce_usage_limits()
    auth.enforce_tenant(body.tenant_id)
    # The bulk route's write-identity chain (``ingest_commit`` takes no
    # AuthContext, so it has to run here). Binding first: a verified agent
    # identity wins over the body, so ``agent_id`` can't name a peer.
    chosen_agent_id = _resolve_rest_write_agent_id(auth, body.agent_id)
    # Ownership boundary (gate + owner stamp + post-create re-check) and
    # registration. Like bulk, a multi-item write with no trust==0 refusal;
    # registration still honours the tenant's approval setting (the default).
    agent, body.agent_id = await resolve_write_agent(
        chosen_agent_id,
        body.tenant_id,
        body.fleet_id,
        is_install_credential=auth.is_install_credential,
        install_uuid=auth.install_uuid,
    )
    if not body.fleet_id and agent.get("fleet_id"):
        body.fleet_id = agent["fleet_id"]
    if auth.tenant_id:  # skip enforcement for admin
        await enforce_fleet_write(body.tenant_id, body.agent_id, body.fleet_id, agent=agent)
    result = await ingest_commit(body)
    if auth.tenant_id:  # skip for admin
        # One unit PER FACT, not one per request. A commit writes
        # ``len(body.facts)`` memories, and every other multi-item write path
        # meters the count — ``caura_write``'s bulk branch calls
        # ``bulk_check_and_increment(tenant_id, len(bulk_items))``. Charging a
        # flat 1 here made a 50-fact ingest cost the same as a 1-fact one,
        # which is both a billing gap and a plan-limit hole: the recalls/writes
        # counter feeds ``_is_over_plan_limits``, so the cheapest way past a
        # write cap was to ingest in bulk.
        #
        #
        # AFTER the write, the ordering every write surface now shares (REST
        # single and bulk, MCP single and batch): a commit that raised wrote
        # nothing, and a client retrying it must not pay once per attempt.
        await bulk_check_and_increment(body.tenant_id, len(body.facts))
    # One row for the commit, the twin of ``ingest_undo``'s. Each memory it
    # wrote already has a ``create`` row, but none of those says who ran the
    # ingest or from where. ``.get``: the facts are written and metered by now,
    # so a reshaped result must cost the row a field, not the caller a 500.
    await log_action(
        tenant_id=body.tenant_id,
        agent_id=body.agent_id,
        action="ingest_commit",
        resource_type="memory",
        detail={
            "run_id": result.get("run_id"),
            "count": result.get("memories_created"),
            "skipped_duplicates": result.get("skipped_duplicates"),
            "errored": result.get("errored"),
            **auth.audit_actor(),
        },
    )
    return result


@router.post("/ingest/file", responses={200: {"model": _oar.IngestPreviewResponse}})
@llm_limit
async def ingest_file_endpoint(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    tenant_id: str = Form(...),
    focus: str | None = Form(None),
    fleet_id: str | None = Form(None),
    agent_id: str | None = Form(None),
    auth: AuthContext = Depends(get_auth_context),
):
    """PR #9: multipart file upload entry point.

    Accepts the same 3 MB cap as JSON / URL ingest. Supported MIMEs:
    - Text formats (md, txt, csv, html): decoded directly.
    - Binary formats (pdf, docx, pptx, xlsx, epub, rtf, odt): routed
      through Kreuzberg for text extraction.

    The uploaded file's ``Content-Type`` drives dispatch. The Content-Length
    cap is enforced upstream by ``IngestBodySizeMiddleware``; we re-check
    the extracted payload size here for defense in depth (multipart envelope
    overhead can hide the real payload size from the request header).
    """
    auth.enforce_read_only()
    auth.enforce_usage_limits()
    auth.enforce_tenant(tenant_id)

    body = await file.read()
    if len(body) > INGEST_MAX_INPUT_BYTES:
        max_mb = INGEST_MAX_INPUT_BYTES // 1_000_000
        raise HTTPException(
            status_code=413,
            detail=f"File must be {max_mb} MB or under (got {len(body):,} bytes).",
        )

    mime = (file.content_type or "").split(";")[0].strip().lower()
    if mime in BINARY_INGEST_MIME_TYPES:
        text = await _extract_with_kreuzberg(body, mime)
    elif mime in TEXT_INGEST_MIME_TYPES:
        text = decode_text_body(body, mime)
    else:
        raise HTTPException(
            status_code=422,
            detail=(f"Unsupported content type: {mime}. Allowed: {sorted(ALLOWED_INGEST_MIME_TYPES)}"),
        )

    # IngestRequest.agent_id has a non-None default ("ingest-agent"); pass
    # only when the form actually carried one to avoid clobbering the default.
    kwargs: dict = {"tenant_id": tenant_id, "content": text, "focus": focus, "fleet_id": fleet_id}
    if agent_id is not None:
        kwargs["agent_id"] = agent_id
    # Preserve the original filename as ``upload:<filename>`` so each
    # resulting memory's ``source_uri`` says where it came from instead
    # of the generic ``"text-input"`` marker. ``file.filename`` can be
    # absent / empty when the client doesn't send a multipart name, in
    # which case we fall back to a generic ``"upload"`` label.
    filename = (file.filename or "").strip() or None
    kwargs["source_uri"] = f"upload:{filename}" if filename else "upload"
    req = IngestRequest(**kwargs)
    req.agent_id = await _ingest_preview_agent_id(auth, tenant_id, req.agent_id)
    return await _run_preview(auth, req)


@router.post("/ingest/undo/{run_id}", responses={200: {"model": _oar.IngestUndoResponse}})
async def ingest_undo_endpoint(
    run_id: str,
    tenant_id: str = Query(...),
    auth: AuthContext = Depends(get_auth_context),
):
    """A3 (PR #6): soft-delete every memory tagged with the given run_id.

    The undo lever for an entire ingest batch. Filters by the top-level
    ``Memory.run_id`` column (indexed as of the parent-doc PR) AND
    ``metadata.source = "ingest"`` (belt-and-braces — prevents non-ingest
    memories sharing a run_id from being touched) AND tenant_id ownership.

    Also deletes the parent ``documents`` row for the batch
    (``collection='ingest-sources'``, ``doc_id=<run_id>``) on a best-effort
    basis — a missing parent isn't an error since older batches predate
    the parent-doc PR.

    Returns ``{"deleted": N, "run_id": "..."}``. ``deleted=0`` is a valid
    response (no rows matched — already cleaned up or never existed).

    Agent-scoped credentials need trust >= 3, as on every other delete route.
    """
    auth.enforce_read_only()
    auth.enforce_tenant(tenant_id)
    auth.enforce_tenant_admin_credential("undo an ingest batch")
    # A batch undo is a bulk delete: an agent credential needs the trust every
    # other delete route requires (trust >= 3). Tenant keys are unaffected —
    # see ``enforce_delete`` for the contract.
    if auth.tenant_id and auth.agent_id:
        await enforce_delete(tenant_id, auth.agent_id)

    sc = get_storage_client()
    # Soft-delete the memory rows server-side (filters by run_id AND
    # ``metadata.source = "ingest"`` AND tenant ownership, same predicate as
    # the prior inline UPDATE).
    deleted_count = await sc.soft_delete_by_run(tenant_id, run_id, metadata_source="ingest")

    # Delete the parent Document for this batch (introduced by the
    # parent-doc PR). Best-effort: older batches predate the parent-doc
    # write and won't have one, which is fine — undo on those still
    # soft-deletes the memories, just without a parent record to drop.
    # Kept as a separate storage call in the same order as before.
    try:
        await sc.delete_document(tenant_id=tenant_id, collection=INGEST_DOCUMENTS_COLLECTION, doc_id=run_id)
    except Exception:
        logger.info(
            "ingest_undo: parent Document delete failed or no-op (run_id=%s) — "
            "memories soft-deleted regardless",
            run_id,
            exc_info=False,
        )

    # Audit stays a decoupled async POST (not folded into the storage txn).
    await log_action(
        tenant_id=tenant_id,
        action="ingest_undo",
        resource_type="memory",
        detail={"run_id": run_id, "count": deleted_count, **auth.audit_actor()},
    )
    return {"deleted": deleted_count, "run_id": run_id}


@router.post("/recall", responses={200: {"model": _oar.RecallResponse}})
@search_limit
async def recall_endpoint(
    request: Request,
    body: RecallRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
):
    """Search memories and return an LLM-synthesized context summary.

    Audit P3 (extended to REST): the legacy ``recall(...)`` wrapper
    held the FastAPI-injected DB session across the multi-second LLM
    brief, pinning a pooled connection. Load-test gate flagged
    ``slo-p95-recall_brief`` (6.9 s vs 5 s target) and
    ``noisy-neighbor-write`` (6.49x regression under search storm) —
    both rooted in the same pool-pinning pattern.

    Mitigation: do the DB-bound search inside the request session,
    explicitly ``await db.close()`` to return the connection to the
    pool, then call ``summarize_memories`` (the no-DB LLM helper from
    PR #228). ``AsyncSession.close()`` is idempotent, so FastAPI's
    dependency cleanup at request end runs harmlessly.
    """
    # Read endpoint — readable set widening applies (see /search).
    auth.enforce_readable_tenant(body.tenant_id)
    # Identity resolved by the SAME rule as /search. This route used to run the
    # trust gate, the fleet forcing and the visibility identity all off the raw
    # ``body.filter_agent_id``, so an agent-scoped credential naming a peer read
    # that peer's private rows and inherited its trust level for the fleet
    # forcing — the escalation /search already refuses.
    eff_agent_id, identity_asserted = _resolve_read_identity(auth, body)
    await enforce_named_agent_ownership(auth, eff_agent_id)
    _agent = None
    _agent_reg: dict = {}  # CAURA-723 — see /search
    _fleetless = False
    if auth.tenant_id:
        if eff_agent_id:
            fleet_id_hint = body.fleet_ids[0] if body.fleet_ids and len(body.fleet_ids) == 1 else None
            _agent = await get_or_create_agent(
                body.tenant_id, eff_agent_id, fleet_id_hint, registration_ctx=_agent_reg
            )
            # Trust 0 reads nothing, as on /search.
            if not auth.is_person:
                refuse_restricted_reader(_agent, eff_agent_id)
            # No fleet to pin to: filtered after the search instead (as MCP recall).
            _fleetless = not auth.is_person and bound_to_no_fleet(_agent, body.fleet_ids)
            if not body.fleet_ids and _agent.get("fleet_id") and _agent.get("trust_level", 0) < 2:
                body.fleet_ids = [_agent["fleet_id"]]
            # Both halves matter and they are independent: EVERY requested
            # fleet is gated (#1267), against the RESOLVED identity rather than
            # the raw ``filter_agent_id`` (this change). Gating every fleet
            # against a spoofable principal would still let an agent inherit a
            # peer's trust level; gating the right principal on only the
            # single-fleet case would still let it widen by naming two.
            if body.fleet_ids:
                await enforce_fleet_read_many(body.tenant_id, eff_agent_id, body.fleet_ids, agent=_agent)
        # D13 — a recall is a recall, not a search: plans meter them separately
        # and the recalls counter never moved because this site (and the MCP
        # twin) billed "search". Flag-gated; see ``recall_operation``.
        await check_and_increment(body.tenant_id, recall_operation())

    from core_api.services.memory_service import search_memories
    from core_api.services.organization_settings import resolve_config
    from core_api.services.recall_service import summarize_memories

    t0 = time.perf_counter()

    # D12 — same wiring as /search: the pipeline fills the ctx when
    # ``body.diagnostic`` is set, and ``summarize_memories`` folds it into the
    # response's ``diagnostic`` block (the recall-flavoured shape, which also
    # carries the prompt/model/provider fields).
    diagnostic_ctx: dict = {}
    # A28 / CAURA-723 — same collect-then-serialize shape /search uses.
    recall_warnings: list = []
    # EC-05 — same channel /search uses; filled only on an empty recall.
    empty_hint_ctx: dict = {}

    # CP-13 — same lookup /search runs beside its search.
    notices_task = start_notices(body.tenant_id, eff_agent_id, surface="rest")
    # HB-09 — likewise for handoff batons.
    batons_task = baton_notices.start_notices(body.tenant_id, eff_agent_id, surface="rest")

    # ── Phase 1: DB-bound — config + search ──────────────────────
    config = await resolve_config(body.tenant_id)
    memories = await search_memories(
        tenant_id=body.tenant_id,
        query=body.query,
        fleet_ids=body.fleet_ids,
        filter_agent_id=body.filter_agent_id,
        # The IDENTITY, not the filter. Hardwiring this to ``filter_agent_id``
        # is what made a named peer the visibility identity, and it silently
        # dropped ``caller_agent_id`` — a field the schema documents as
        # "assert the agent identity this search runs as", honoured on /search
        # and no-op'd here, so the same body returned different rows on the two
        # routes with no error. The filter above stays a separate parameter.
        caller_agent_id=eff_agent_id,
        caller_tenant_id=auth.tenant_id,
        # Same ranking guard /search applies: an ASSERTED identity must not move
        # recall_count unless the tenant opted in, or one integration adding
        # caller_agent_id reshuffles results for every other caller. Carried
        # here because honouring the field without this would fix a dropped
        # knob by giving it a side effect /search deliberately suppresses.
        # lme-0929-h-01 — same per-request ranking opt-outs as /search (the
        # body is shared, so honouring them on one route only would repeat
        # the ``caller_agent_id`` divergence).
        **_request_ranking_knobs(
            body,
            config,
            allow_recall_bump=(not identity_asserted) or config.recall_for_asserted_identity,
        ),
        memory_type_filter=body.memory_type_filter,
        status_filter=body.status_filter,
        top_k=body.top_k,
        valid_at=body.valid_at,
        graph_expand=config.graph_expand,
        tenant_config=config,
        # M-32 — the agent's tuned knobs, as on /search and MCP caura_recall.
        # Without it /recall ranked with the tenant's untuned defaults.
        search_profile=_agent.get("search_profile") if _agent else None,
        readable_tenant_ids=auth.readable_tenant_ids if auth.is_cross_tenant_read else None,
        diagnostic=body.diagnostic,
        diagnostic_ctx=diagnostic_ctx if body.diagnostic else None,
        # CAURA-723 — the pipeline fills this first; the agent-scope warning is
        # appended after the call returns, so it lands LAST. (An earlier draft
        # said the reverse, from when the probe ran before the search.) Sharing
        # the list rather than keeping a second one is what makes
        # ``RecallResponse.warnings`` mean what /search's does instead of
        # carrying only this one code.
        warnings_ctx=recall_warnings,
        min_similarity=body.min_similarity,
        # pm-0918-c-03 — /recall inherits the field from ``SearchRequest`` and
        # has to pass it on. Honouring it on /search alone is the divergence
        # ``caller_agent_id`` already paid for once: the same body returned
        # different rows on the two routes with no error.
        include_derived=body.include_derived,
        # SIDE-57 — same body as /search, same rule: a named top_k is honoured.
        top_k_explicit="top_k" in body.model_fields_set,
        empty_hint_ctx=empty_hint_ctx,
        verified_only=body.verified_only,
        baton_id=body.baton_id,
    )
    if _fleetless and memories:
        memories = [hit for hit in memories if readable_without_a_fleet(hit)]
    # Widened exactly as /search is, so audited the same way.
    await log_widened_cross_tenant_read(
        auth, surface="rest_recall", result_count_by_tenant=rows_per_tenant(memories)
    )

    # CAURA-723 — same shape as /search, and before the LLM brief so a
    # misconfigured recall still gets its explanation.
    recall_warnings.extend(
        await explain_agent_scope(
            tenant_id=body.tenant_id,
            filter_agent_id=_filter_to_explain(auth, body, eff_agent_id),
            caller_agent_id=body.caller_agent_id if not auth.agent_id else None,
            had_results=bool(memories),
            agent_preexisted=_agent_reg.get("preexisted"),
            # ``registration_ctx`` was filled for the RESOLVED identity, which
            # is not always the id explained above.
            preexistence_of=eff_agent_id,
            fleet_ids=body.fleet_ids,
            readable_tenant_ids=auth.readable_tenant_ids if auth.is_cross_tenant_read else None,
        )
    )

    # Release the pooled DB connection before the LLM round-trip.
    # FastAPI's outer ``get_db`` ``async with`` will re-close on exit —
    # idempotent, so it's a no-op there.

    # ── Phase 2: LLM brief (no DB held) ──────────────────────────
    brief = await summarize_memories(
        memories,
        body.query,
        config,
        valid_at=body.valid_at,
        diagnostic=body.diagnostic,
        diagnostic_ctx=diagnostic_ctx,
        top_k=body.top_k,
        t0=t0,
        items_alias=body.items_alias,
        tenant_id=body.tenant_id,
    )
    # ax-0917-h-05 — same A28 channel /search uses, and the reason this route
    # needed it most: ``limit`` is now an alias of ``top_k`` (schemas.py), but
    # the NEXT plausible guess an agent makes still has to arrive as something
    # other than silence.
    #
    # CAURA-723 joins the same channel rather than opening a second one: its
    # codes answer "why is this result set empty", ax-0917-h-05's answer "which
    # of your parameters did nothing", and both are the A28 shape — the call
    # succeeded, but something you would assume happened did not.
    #
    # Still added only when non-empty, which is ax-0917-h-05's call and stands:
    # unlike ``SearchResponse`` this envelope is a plain dict, so an
    # always-present ``"warnings": null`` would be new bytes on every recall
    # for the case where there is nothing to say.
    recall_warnings.extend(_unknown_param_warnings(body, route="memory-recall"))
    if recall_warnings:
        brief["warnings"] = recall_warnings
    # EC-05 — added only when present, for the same plain-dict reason as above.
    if "hint" in empty_hint_ctx:
        brief["empty_hint"] = empty_hint_ctx["hint"]
    # CP-13 — added only when present, for the same plain-dict reason as above.
    if notices := await finish_notices(notices_task):
        brief["correction_notices"] = notices
    # HB-09 — likewise.
    if batons := await baton_notices.finish_notices(batons_task):
        brief["baton_notices"] = batons
    return brief


# ---------------------------------------------------------------------------
# Redistribute
# ---------------------------------------------------------------------------


@router.post("/memories/redistribute", response_model=RedistributeResponse)
async def redistribute_memories(
    body: RedistributeRequest,
    tenant_id: str = Query(...),
    agent_id: str = Query(..., description="Requesting agent (must be trust_level >= 3)"),
    auth: AuthContext = Depends(get_auth_context),
):
    """Bulk-reassign memories to a different agent.

    Admin-only (trust_level >= 3).  Moves memories to ``target_agent_id``,
    auto-promoting ``scope_agent`` → ``scope_team`` to prevent data loss.

    Cross-fleet moves are intentionally allowed — a primary use case is
    reassigning memories from a central orchestrator to domain specialists
    that may reside in different fleets.  The admin trust-level requirement
    (>= 3) is the authorization gate instead of fleet scoping.
    """
    t0 = time.perf_counter()

    auth.enforce_read_only()
    auth.enforce_usage_limits()
    auth.enforce_tenant(tenant_id)

    # The query param must MATCH the authenticated agent identity (gateway
    # X-Agent-ID): running the trust gate below against a caller-asserted
    # ``agent_id`` would let a low-trust agent credential clear it by naming
    # some trust-3 agent in the query string (privilege escalation).
    auth.enforce_self_agent(agent_id)

    # Verify requesting agent is admin
    caller = await lookup_agent(tenant_id, agent_id)
    if caller is None or caller.get("trust_level", 0) < 3:
        raise HTTPException(
            status_code=403,
            detail=coded_detail(
                AUTH_AGENT_TRUST_TOO_LOW, f"Agent '{agent_id}' requires trust_level >= 3 for redistribute."
            ),
        )

    # Verify target agent exists and is not restricted. Persist only the
    # canonical identity even when an older client supplies a retired alias.
    body.target_agent_id = canonical_service_agent_id(body.target_agent_id)
    target = await lookup_agent(tenant_id, body.target_agent_id)
    if target is None:
        raise HTTPException(
            status_code=404,
            detail=f"Target agent '{body.target_agent_id}' not found in tenant '{tenant_id}'.",
        )
    if target.get("trust_level", 0) < 1:
        raise HTTPException(
            status_code=403,
            detail=coded_detail(
                AUTH_TARGET_AGENT_RESTRICTED,
                f"Target agent '{body.target_agent_id}' is restricted (trust_level=0). "
                "Cannot assign memories to a restricted agent.",
            ),
        )

    # Usage quota
    if auth.tenant_id:  # skip usage metering for admin tokens
        await bulk_check_and_increment(tenant_id, len(body.memory_ids))

    # The SELECT … FOR UPDATE, the moved/promoted/skipped/from_agents loop,
    # the scope_agent→scope_team auto-promotion, and the not_found computation
    # all run server-side in ONE storage transaction (NOT N per-row HTTP
    # calls). The trust gates + agent_id==auth precedence above stay in
    # core-api, BEFORE the call.
    outcome = await get_storage_client().redistribute_memories(
        tenant_id,
        [str(mid) for mid in body.memory_ids],
        body.target_agent_id,
    )

    # Audit stays a decoupled async POST (not folded into the storage txn).
    await log_action(
        tenant_id=tenant_id,
        agent_id=agent_id,
        action="redistribute",
        resource_type="memory",
        detail={
            "target_agent_id": body.target_agent_id,
            "from_agents": outcome["from_agents"],
            "moved": outcome["moved"],
            "promoted": outcome["promoted"],
            "skipped": outcome["skipped"],
            "requested": len(body.memory_ids),
        },
    )

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return RedistributeResponse(
        moved=outcome["moved"],
        promoted=outcome["promoted"],
        skipped=outcome["skipped"],
        errors=outcome["not_found"],
        redistribute_ms=elapsed_ms,
    )


# ---------------------------------------------------------------------------
# Admin global-view endpoints (requires enforce_admin)
# ---------------------------------------------------------------------------

admin_memories_router = APIRouter(tags=["Admin"])


@admin_memories_router.get("/admin/tenants")
async def admin_list_tenants(
    auth: AuthContext = Depends(get_auth_context),
):
    """Admin: list all tenant IDs that have memories."""
    auth.enforce_admin()
    return await list_active_tenant_ids()


@admin_memories_router.get("/admin/fleets")
async def admin_list_fleets(
    tenant_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """Admin: list distinct fleet_ids with memory counts."""
    auth.enforce_admin()
    # Admin view: no ``scope_agent`` exclusion (admins see everything), and
    # cross-tenant when ``tenant_id`` is omitted.
    return await get_storage_client().memory_fleet_distribution(tenant_id, exclude_scope_agent=False)


@admin_memories_router.get("/admin/memories", response_model=PaginatedMemoryResponse)
async def admin_list_memories(
    tenant_id: str | None = Query(default=None),
    fleet_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    memory_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    sort: str = Query(
        default="created_at",
        pattern=r"^(created_at|weight|memory_type|agent_id|status|recall_count|fleet_id|tenant_id|expires_at|deleted_at)$",
    ),
    order: str = Query(default="desc", pattern=r"^(asc|desc)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(
        default=DEFAULT_LIST_LIMIT,
        ge=1,
        le=MAX_LIST_LIMIT,
        description=(
            f"Items per page, 1-{MAX_LIST_LIMIT}. A value above {MAX_LIST_LIMIT} is rejected "
            "with 422 (not silently clamped); page via `cursor`/`offset` for more."
        ),
    ),
    include_deleted: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
):
    """Admin: list memories across all tenants with full pagination."""
    auth.enforce_admin()

    if cursor and not cursor_sortable(sort, order):
        raise HTTPException(
            status_code=400,
            detail="Cursor pagination is only supported with sort=created_at and order=desc",
        )
    cursor_ts = cursor_id = None
    if cursor:
        try:
            cursor_ts, cursor_id = decode_cursor(cursor)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid cursor")

    # Request ``limit + 1`` rows from storage so we can detect ``has_more``
    # and build the next cursor here; storage applies the same filter,
    # cursor predicate, and ``(sort, id)`` tiebreaker the prior inline query
    # used. NO visibility scoping (admin view).
    payload: dict = {
        "include_deleted": include_deleted,
        "sort": sort,
        "order": order,
        "offset": offset,
        "limit": limit + 1,
    }
    if tenant_id:
        payload["tenant_id"] = tenant_id
    if fleet_id:
        payload["fleet_id"] = fleet_id
    if agent_id:
        payload["agent_id"] = canonical_service_agent_id(agent_id)
    if memory_type:
        payload["memory_type"] = memory_type
    if status:
        payload["status"] = status
    if cursor_ts is not None and cursor_id is not None:
        payload["cursor_ts"] = cursor_ts.isoformat()
        payload["cursor_id"] = str(cursor_id)

    rows = await get_storage_client().admin_list_memories(payload)

    has_more = len(rows) > limit
    page = rows[:limit]
    # ``_memory_to_out`` accepts either an ORM row or a storage dict.
    items = [_memory_to_out(r) for r in page]
    # enforce_admin above authorizes every served tenant.
    items = await annotate_memory_receipts(items, authorized_tenant_ids={row["tenant_id"] for row in page})

    next_cursor = None
    # OSS 09/02 L-23 — same pairing as ``GET /memories``: mint only what the
    # gate above would take back.
    if has_more and page and cursor_sortable(sort, order):
        last = page[limit - 1]
        next_cursor = encode_cursor(
            datetime.fromisoformat(last["created_at"]),
            UUID(last["id"]),
        )

    return PaginatedMemoryResponse(items=items, next_cursor=next_cursor)


@admin_memories_router.get("/admin/memories/stats")
async def admin_memory_stats(
    tenant_id: str | None = Query(default=None),
    fleet_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """Admin: memory stats across all tenants (or filtered by tenant_id)."""
    auth.enforce_admin()
    # Single GROUPING SETS scan server-side (storage-api), shaped as
    # {total, by_type, by_agent, by_status}. The prior inline 4-query
    # implementation + transient-DB fallback are gone — storage-api owns the
    # DB and the storage client carries its own retry budget for transient
    # blips.
    return await get_storage_client().admin_memory_stats(tenant_id, fleet_id)
