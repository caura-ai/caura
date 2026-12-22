"""HTTP client for the core-storage-api service."""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict
from urllib.parse import quote
from uuid import UUID

import httpx

from common import permanent_failure
from common.constants import DOCUMENT_STATUS_CHANGED
from common.events.lifecycle_purge_request import MEMORY_RETENTION_MAX_DAYS
from common.http_retry import CONNECT_PHASE_MAX_ATTEMPTS, with_connect_phase_retry, with_retry
from common.identity_token import evict as _evict_id_token
from common.identity_token import fetch_auth_header
from common.settings_version import SETTINGS_CHANGED
from common.storage_auth import is_storage_shared_secret_rejection
from common.usage import per_tenant
from core_api.clients.defer_batch import DeferBatcher
from core_api.config import settings
from core_api.constants import STORAGE_CONNECT_TIMEOUT_SECONDS, STORAGE_READ_TIMEOUT_SECONDS
from core_api.request_phase import phase
from core_api.services import neo4j_graph

logger = logging.getLogger(__name__)

_DUPLICATE_FALLBACK_DETAIL = "Duplicate memory exists"
# Its own fallback rather than ``_storage_detail``'s: that one says "Duplicate
# memory exists", which would be an actively wrong description of a failure that
# has nothing to do with duplicates.
_PERMANENT_FALLBACK_DETAIL = "storage refused the write; a retry cannot clear it"
# Storage's per-request cap on POST /memories/bulk-get (a longer list is a 422).
_BULK_GET_MAX_IDS = 1000


class DuplicateMemoryError(Exception):
    """Storage refused a memory insert: a live row already holds this content.

    Only raisable since migration 040 gave ``(tenant, fleet, agent,
    content_hash)`` a partial unique index. Before it, an insert of duplicate
    content succeeded and quietly created a second row.

    Carries storage's ``detail`` verbatim, which names the winning row's id — an
    agent told "duplicate" without being told *which* row cannot use the one it
    should have got. Callers that own an HTTP contract map this to 409, matching
    ``CheckExactDuplicate``: that gate answers the duplicate it can see before
    the write, this answers the race it cannot, and callers should not have to
    tell the two apart.

    ``fields`` carries storage's structured half (C29) — the winning id as data
    rather than as a substring, plus its status and the reason. Empty when
    talking to a storage that predates the structured body, which is why every
    consumer must treat it as optional.
    """

    def __init__(self, detail: str, fields: dict | None = None) -> None:
        super().__init__(detail)
        self.fields: dict = fields or {}


class PermanentStorageWriteError(permanent_failure.PermanentWriteFailure):
    """Storage refused a write and said a retry cannot clear it.

    Translated here, at the client boundary, rather than in the route that
    happened to notice first — the same reason ``DuplicateMemoryError`` is: every
    memory insert funnels through this client, so no caller has to know that a
    5xx carrying ``retryable: false`` is a thing this endpoint does.

    Placement is load-bearing, not tidiness. While this stayed an
    ``httpx.HTTPStatusError``, ``app.upstream_http_error_handler`` answered it
    with ``503 "Upstream dependency unavailable; retry."`` for every caller that
    does not catch that type — the MCP bulk tool, ``ingest_service``, and
    ``_insert_children_or_degrade`` — so a failure storage had explicitly marked
    permanent came back as an instruction to retry. Raising a type that handler
    does not recognise is what stops the advice being inverted on the paths
    nobody exercised. The bulk route's own answer is then just one more caller
    of the same classification.

    ``fields`` (inherited) carries storage's structured half — for the row-shape
    cause, the divergent column names. Empty when talking to a storage that
    predates the marker, which is the only reason this stays additive: an old
    storage sends no marker, so nothing is classified permanent and every 5xx
    keeps the retry advice it has today.

    Inherited rather than redeclared, like ``BulkRowShapeError`` on the storage
    side: a second hand-written ``__init__`` in this module would take
    ``scripts/tenant_scope_gate.py`` offline, since it resolves functions by
    bare name and refuses to run when one is defined twice.
    """


def _storage_detail(response: httpx.Response) -> str:
    """Storage's ``detail`` string, or a safe stand-in.

    Defensive about the body because this runs on an error path: a 409 whose body
    is not JSON, or is JSON without ``detail``, must not turn a clean 409 into a
    JSONDecodeError from inside the exception handler.
    """
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return _DUPLICATE_FALLBACK_DETAIL
    return detail if isinstance(detail, str) and detail else _DUPLICATE_FALLBACK_DETAIL


def _storage_duplicate_fields(response: httpx.Response) -> dict:
    """The structured half of storage's 409, or ``{}`` from an older storage.

    C29. Storage now sends ``reason`` / ``existing_id`` / ``existing_status``
    beside ``detail`` instead of only naming the winning row inside an English
    sentence. Returning ``{}`` rather than raising is what lets the two services
    deploy in either order: against a storage that predates this, the caller
    still gets the prose and simply has no fields to forward.

    Same defensiveness as ``_storage_detail`` and for the same reason — this
    runs on an error path, so a non-JSON body must not turn a clean 409 into a
    JSONDecodeError raised from inside an exception handler.
    """
    try:
        body = response.json()
    except (ValueError, AttributeError):
        return {}
    if not isinstance(body, dict):
        return {}
    return {k: body[k] for k in ("reason", "existing_id", "existing_status") if k in body}


class StorageSettingsChangedError(Exception):
    """Storage refused a live memory insert: the settings it was decided under changed (g2.8).

    The write said which organization settings it was decided under, and the
    settings row no longer matches (``common.settings_version``). Nothing was
    written. Not the caller's to resolve, unlike ``DuplicateMemoryError``, the
    other 409 these routes answer: the writer reloads the settings, decides the
    hold again, and writes once more.
    """


def _storage_settings_changed(response: httpx.Response) -> StorageSettingsChangedError | None:
    """The typed error for storage's ``SETTINGS_CHANGED`` 409, or ``None`` for a duplicate."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return None
    if not isinstance(detail, dict) or detail.get("error") != SETTINGS_CHANGED:
        return None
    message = detail.get("message")
    return StorageSettingsChangedError(
        message if isinstance(message, str) and message else "the organization settings changed"
    )


class DocumentStatusChangedError(Exception):
    """Storage refused a document write: the stored document was not in a status
    the write named in ``expected_status`` (L-24).

    The caller read the document, decided on its status, and another writer
    moved it before the write. Nothing was written; the caller reloads and
    decides again.
    """


def _storage_document_status_changed(response: httpx.Response) -> DocumentStatusChangedError | None:
    """The typed error for storage's ``DOCUMENT_STATUS_CHANGED`` 409, or ``None``."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return None
    if not isinstance(detail, dict) or detail.get("error") != DOCUMENT_STATUS_CHANGED:
        return None
    message = detail.get("message")
    return DocumentStatusChangedError(
        message if isinstance(message, str) and message else "the document's status changed"
    )


class StoragePointerRejectedError(permanent_failure.PermanentWriteFailure):
    """Storage refused a write: a pointer it carried names no row of the tenant.

    ``subject_entity_id`` / ``supersedes_id`` / ``evidence_memory_id`` arrive
    from public request bodies (create, bulk, PATCH, relation upsert), so this
    is the caller's mistake and ``app`` answers it 422. Translated here, at the
    one boundary every write crosses, for the reason ``PermanentStorageWriteError``
    is: left an ``httpx.HTTPStatusError``, a storage 4xx reaches
    ``upstream_http_error_handler``, which re-raises it as a 500.

    ``fields["field"]`` names the pointer. Nothing says whether the row is
    absent or another tenant's — storage gives one answer for both.
    """


def _storage_pointer_rejected(response: httpx.Response) -> StoragePointerRejectedError | None:
    """The typed error for storage's pointer refusal, or ``None`` for anything else."""
    if response.status_code != 422:
        return None
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return None
    if not isinstance(detail, dict) or detail.get("error") != permanent_failure.CAUSE_POINTER_NOT_IN_TENANT:
        return None
    message = detail.get("message")
    return StoragePointerRejectedError(
        message if isinstance(message, str) and message else "a pointer names no row in this tenant",
        {k: v for k, v in detail.items() if k == "field"},
    )


def _storage_permanent(response: httpx.Response) -> tuple[str, dict] | None:
    """Storage's permanence marker as ``(message, fields)``, or ``None``.

    ``None`` means storage did not claim permanence — which is the answer for a
    storage that predates the marker, and the reason this whole mechanism is
    additive: no marker, no classification, and every 5xx keeps the retry advice
    it has today. Fail-open is the right direction here, because the costs are
    not symmetric: a wrong "retry" is a no-op (the per-attempt unique index
    resolves an already-committed row to ``duplicate_attempt``), while a wrong
    "do not retry" strands committed rows with nothing to recover them.

    Same defensiveness as ``_storage_detail`` and for the same reason — this
    runs on an error path, so a non-JSON body must not turn a clean failure into
    a JSONDecodeError raised from inside the translation.
    """
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return None
    if not permanent_failure.is_permanent(detail):
        return None
    message = detail.get("message")
    # Everything except the prose travels as fields, ``error`` (the cause)
    # included — a consumer branching on WHICH permanent failure this was needs
    # it as data, not as a substring of the message.
    fields = {k: v for k, v in detail.items() if k != "message"}
    return (message if isinstance(message, str) and message else _PERMANENT_FALLBACK_DETAIL), fields


def _path_segment(value: str | UUID) -> str:
    value = str(value)
    if value in {".", ".."}:
        raise ValueError("identifier must not be a dot segment")
    return quote(value, safe="")


def _agent_path(agent_id: str) -> str:
    """``/agents/<agent_id>``, with the id escaped as one path segment (M-13).

    Interpolated raw, ``?`` and ``#`` end the path: httpx reads ``bot?v2`` as
    agent ``bot`` with a query, so a lookup returned another agent's row. An
    escaped ``/`` does not survive routing, since the server decodes it first;
    ``get_or_create_agent`` refuses such an id before it gets here.
    """
    return f"/agents/{_path_segment(agent_id)}"


def _reject_reserved_write_id(agent_id: str | None) -> None:
    """Storage-boundary reserved-id backstop. No-op under ``allow``/``warn``;
    only under ``reject`` does it raise ``ReservedAgentIdError`` for a reserved
    id (the service maps it to HTTP 409).

    Gated on ``reject`` on purpose: this runs on the normal service→storage
    path, and the service layer has *already* called ``enforce_reserved_write_id``
    (which logs one ``reserved_agent_write`` event under warn/reject). Calling it
    again here would emit a duplicate log on every write, inflating the counter
    ops uses to decide when to flip warn→reject. Under ``reject`` the service
    path 409s before reaching storage, so this only fires for a *direct-storage*
    caller that skipped the service guard — exactly the bypass we defend against,
    and the single log/raise there is correct. ``main-<install_id>`` and named
    ids are never reserved, so they pass.
    """
    from core_api.config import settings

    if settings.reserved_agent_id_policy != "reject":
        return
    from core_api.services.agent_identity import enforce_reserved_write_id

    enforce_reserved_write_id(agent_id)


# Retry policy (F5 + the 2026-06-11 connect-timeout incident) lives in
# ``common/http_retry.py``, shared with core-worker's storage client:
# GET/PATCH/DELETE retry the full transient set + retryable 5xx;
# POSTs retry connection-phase failures only (request provably never
# sent, so a retry cannot double-insert).


# Idempotent reads (GET) ride out a storage cold start / instance recycle on
# the connection-phase retry budget (CONNECT_PHASE_MAX_ATTEMPTS) — a connect
# failure is provably never sent, so the extra attempts add no load — while
# ReadTimeout/5xx stay at the default 3. Without this, a multi-second storage
# blip exhausted the 3 GET attempts and surfaced on the Pub/Sub enrichment
# path as a handler failure → nack → redelivery (the "pubsub handler raised"
# tail; the POST connect-phase path was already on this budget).
async def _read_retry(do_request: Callable[[], Awaitable[httpx.Response]], *, label: str) -> httpx.Response:
    return await with_retry(do_request, label=label, connect_phase_max_attempts=CONNECT_PHASE_MAX_ATTEMPTS)


class KeystoneUpsertPayload(TypedDict):
    """Shape of the body POSTed to ``/keystones`` on core-storage.

    Required fields match the storage-side validator's required set
    (storage 422s on any missing one). Optional fields use
    ``NotRequired`` so callers can omit them — both surfaces strip
    ``None`` before posting because storage distinguishes a present
    ``"fleet_id": null`` from an absent key.
    """

    tenant_id: str
    doc_id: str
    title: str
    content: str
    scope: Literal["tenant", "fleet", "agent"]
    weight: Literal["low", "med", "high"]
    fleet_id: NotRequired[str]
    agent_id: NotRequired[str]
    author_user_id: NotRequired[str]
    # Who made the change, for its version: the calling agent and the person
    # the gateway vouched for. ``author_user_id`` above is the body's claim.
    actor_agent_id: NotRequired[str]
    actor_user_id: NotRequired[str]


_client: CoreStorageClient | None = None


def _deferral_outcome(outcome: object) -> BaseException | None:
    """One ``/defer`` answer as a batch outcome: ``None`` if it was saved."""
    if isinstance(outcome, BaseException):
        return outcome
    if isinstance(outcome, dict) and outcome.get("queued") is True:
        return None
    return RuntimeError("retry was not acknowledged")


def get_storage_client() -> CoreStorageClient:
    """Return the singleton storage client."""
    global _client
    if _client is None:
        _client = CoreStorageClient()
    return _client


def _entity_reader_params(reader: dict | None) -> dict[str, Any]:
    """Query-string form of an agent reader scope (``entity_reader_scope``).

    A query string cannot carry an empty list, so "bound to no fleet" travels
    as ``caller_fleet_bound=true`` with no ``caller_fleet_ids``.
    """
    if not reader:
        return {}
    params: dict[str, Any] = {
        "caller_agent_id": reader["caller_agent_id"],
    }
    if reader.get("caller_tenant_id"):
        params["caller_tenant_id"] = reader["caller_tenant_id"]
    fleets = reader.get("caller_fleet_ids")
    if fleets is not None:
        params["caller_fleet_bound"] = "true"
        if fleets:
            params["caller_fleet_ids"] = list(fleets)
    return params


class CoreStorageClient:
    """Async HTTP client for core-storage-api CRUD operations."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        read_url: str | None = None,
        http: httpx.AsyncClient | None = None,
        read_http: httpx.AsyncClient | None = None,
    ) -> None:
        """Construct a client. All arguments are optional and default to
        what ``settings`` and ``_make_pool()`` provide; tests use the
        overrides to inject an ASGI-bridged httpx pool instead of the
        real HTTP one. A unified constructor (rather than a separate
        ``__new__``-based test builder) means any new attribute added
        here is automatically populated in both prod and test paths.
        """
        self._base_url = (base_url or settings.core_storage_api_url).rstrip("/")
        self._prefix = f"{self._base_url}/api/v1/storage"
        self._http = http or self._make_pool()

        # Optional separate endpoint for reads — point reader-role
        # core-storage instances at a Postgres read replica so the writer
        # fleet stays small and connection-pool contention on the primary
        # stays low. Empty = no split; reads and writes share ``_http``
        # and behaviour is unchanged.
        configured_read_url = read_url if read_url is not None else settings.core_storage_read_url
        self._read_base_url = (configured_read_url or self._base_url).rstrip("/")
        self._read_prefix = f"{self._read_base_url}/api/v1/storage"
        if read_http is not None:
            self._read_http: httpx.AsyncClient = read_http
        elif configured_read_url and self._read_base_url != self._base_url:
            self._read_http = self._make_pool()
        else:
            # Share one pool when the split isn't configured — or when an
            # operator accidentally points both URLs at the same upstream.
            # Otherwise we'd double the connection budget (400 vs 200 max)
            # against a single service for no benefit.
            self._read_http = self._http

        # Pool self-healing (incident 2026-06-16): the singleton pool could
        # leak connection slots when in-flight calls were cancelled and never
        # recovered without a process restart. ``_pool_generation`` lets
        # concurrent ``PoolTimeout``s collapse into exactly one rebuild.
        self._pool_lock = asyncio.Lock()
        self._pool_generation = 0
        # Anchor fire-and-forget pool-close tasks so they aren't GC'd while
        # pending (Python 3.12+ warns otherwise); discard on completion.
        self._background_tasks: set[asyncio.Task] = set()
        # Retry references wait here to be saved together; see defer_batch.
        self._defer_batcher: DeferBatcher | None = None

    @staticmethod
    def _make_pool() -> httpx.AsyncClient:
        """Construct an httpx pool with the tuned timeouts + limits.

        Per-phase timeouts: connect/pool are short (5s) to fail fast on
        network issues; read/write are generous (120s) for heavy bulk
        writes where storage-side commits can be slow under load.

        The 120s read budget is deliberately ABOVE the bulk route's own
        90s ``bulk_request_timeout_seconds`` (CAURA-602) so
        ``asyncio.wait_for`` almost always wins the race against an
        httpx-level timeout: the route layer cancels cleanly, returns
        a 504 with the ``X-Bulk-Attempt-Id`` retry hint, and the
        per-row attempt-id constraint recovers any committed rows.
        Equal values would 50/50 race — if httpx fired first the
        request propagated as 500 with no retry contract, which
        was the silent-create regression mode. The route still
        catches ``httpx.TimeoutException`` as a defence-in-depth
        fallback for the remaining 1%.
        """
        return httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=STORAGE_CONNECT_TIMEOUT_SECONDS,
                read=STORAGE_READ_TIMEOUT_SECONDS,
                write=120.0,
                pool=5.0,
            ),
            # CAURA-682: pre-fix values 100/50 caused TCP ConnectTimeout
            # retries (3x 5s ~= 13s tail per affected request) during
            # noisy-neighbor write storms — concurrent core-api → storage
            # demand exceeded keepalive ceiling, forcing new TCP
            # handshakes that piled up at the Cloud Run frontend.
            # Sized for 20 concurrent storm writes x ~5 storage calls
            # each = 100 in-flight at peak, plus tenant-B probe headroom
            # and a 33% burst margin.
            # ``keepalive_expiry`` defaults to 5s in httpx — too short for the
            # bursty entity-context / enrichment fan-out, whose bursts arrive
            # seconds-to-tens-of-seconds apart. At 5s the warm pool drains
            # between bursts, so the next burst opens cold TCP handshakes that
            # pile up at the Cloud Run VPC connector (the residual ConnectTimeout
            # class). 90s keeps connections warm across the inter-burst gap so the
            # fan-out reuses them instead of re-handshaking.
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=150, keepalive_expiry=90.0),
            follow_redirects=True,
        )

    @classmethod
    def for_testing(cls, base_url: str, http: httpx.AsyncClient) -> CoreStorageClient:
        """Test-only constructor: bind an already-built httpx client
        (usually an ASGI bridge) as both writer and reader pools. Just
        forwards to ``__init__`` so both construction paths share code.

        ``read_url=""`` is passed explicitly so tests never pick up a
        stale ``CORE_STORAGE_READ_URL`` from the surrounding environment —
        otherwise ``_read_prefix`` would point at a staging / prod reader
        while the httpx client is the in-process ASGI bridge.
        """
        return cls(base_url=base_url, read_url="", http=http, read_http=http)

    async def close(self) -> None:
        # try/finally: if the writer pool raises on close, still release
        # the reader pool (otherwise it leaks across test sessions and on
        # crashed-then-restarted app instances).
        try:
            await self._http.aclose()
        finally:
            if self._read_http is not self._http:
                await self._read_http.aclose()

    # -- pool resilience (incident 2026-06-16) ---------------------------

    async def _cancel_safe(self, coro: Awaitable[httpx.Response]) -> httpx.Response:
        """Run an in-flight storage request so cancellation cannot strand its
        pooled connection.

        When the 35s enrichment ``wait_for`` or the 45s request-timeout
        cancels the awaiting task mid-request, httpcore (1.0.9, current)
        does not return the connection to the pool — leaked slots accumulate
        until the ``max_connections=200`` ceiling is hit and every acquire
        ``PoolTimeout``s (incident 2026-06-16). Shielding lets the request
        run to completion (returning its slot) while the caller still
        observes ``CancelledError`` immediately; the orphaned result is
        consumed so it is not logged as never-retrieved.
        """
        task = asyncio.create_task(coro)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:

            def _consume_result(t: asyncio.Task) -> None:
                if t.cancelled():
                    return
                exc = t.exception()
                if exc is not None:
                    logger.debug("storage_client: shielded request failed after caller cancellation: %r", exc)

            task.add_done_callback(_consume_result)
            raise

    @staticmethod
    async def _safe_aclose(client: httpx.AsyncClient) -> None:
        try:
            await client.aclose()
        except Exception as exc:  # pool teardown must never surface to callers
            logger.warning("storage_client: error closing recycled pool: %r", exc)

    async def _recycle_pools(self, *, observed_gen: int, label: str) -> None:
        """Rebuild the httpx pool(s) after exhaustion so a leaked-out singleton
        self-heals in seconds instead of requiring a process restart. The
        generation guard means concurrent ``PoolTimeout``s trigger exactly one
        rebuild; later arrivals see the bumped generation and return."""
        async with self._pool_lock:
            if self._pool_generation != observed_gen:
                return
            old_write, old_read = self._http, self._read_http
            shared = old_read is old_write
            self._http = self._make_pool()
            self._read_http = self._http if shared else self._make_pool()
            self._pool_generation += 1
            logger.error(
                "storage_client.%s: core-storage pool exhausted (PoolTimeout) — "
                "recycled connection pool (generation %d→%d); see incident 2026-06-16",
                label,
                observed_gen,
                self._pool_generation,
            )
        # Force-close the old pool(s) in the background. Safe to drop mid-flight:
        # a pool only reaches this path once it can no longer hand out
        # connections, so there is no healthy in-flight work left to disrupt.
        for old in {old_write, old_read}:
            t = asyncio.create_task(self._safe_aclose(old))
            self._background_tasks.add(t)
            t.add_done_callback(self._background_tasks.discard)

    async def _execute(
        self,
        do_request: Callable[[], Awaitable[httpx.Response]],
        *,
        retry: Callable[..., Awaitable[httpx.Response]],
        label: str,
    ) -> httpx.Response:
        """Run ``do_request`` through the ``retry`` policy, made cancellation-safe
        and pool-self-healing. ``do_request`` must read ``self._http`` /
        ``self._read_http`` lazily so a recycled pool is picked up on retry.
        If ``PoolTimeout`` survives the retry policy the pool is exhausted —
        recycle it once and retry on the fresh pool."""

        def _shielded() -> Awaitable[httpx.Response]:
            return self._cancel_safe(do_request())

        observed_gen = self._pool_generation
        # ``label`` is already ``"<VERB> <route template>"`` — bounded, no path
        # params — so it is safe as a phase name and reads as the hop it is.
        # Wrapping the whole retry policy, not one attempt: a request that
        # burns the budget across three retries spent that time HERE, and
        # per-attempt phases would report the last one's few hundred ms.
        with phase(f"storage.{label}"):
            try:
                return await retry(_shielded, label=label)
            except httpx.PoolTimeout:
                await self._recycle_pools(observed_gen=observed_gen, label=label)
                return await retry(_shielded, label=label)

    # -- internal helpers ------------------------------------------------

    async def _auth_headers(self, *, read: bool) -> dict[str, str]:
        """Storage shared secret plus Cloud Run identity when applicable.

        The shared secret authenticates every in-cluster request. HTTPS Cloud
        Run targets additionally receive an identity-token Authorization
        header for ``--no-allow-unauthenticated`` (CAURA-591 Part B Y3).

        Skip the metadata-server call entirely when the audience is
        plain HTTP — Cloud Run ``--no-allow-unauthenticated`` always
        uses TLS, so an ``http://`` audience is by definition local
        or in-cluster and never needs an ID token. Without this guard,
        the metadata-server fetch's 5 s timeout competes with the health
        probe's own budget; a lost race surfaces ``CancelledError``
        (not ``Exception``) which the inner catch misses, and the
        health endpoint flips to ``storage: unreachable`` for the
        duration of the failure-cache TTL.

        The two budgets are no longer equal — ``PROBE_TIMEOUT_SECONDS`` is
        12 s against this 5 s — so on an HTTPS audience a cold token fetch
        and a connect attempt can now both fit inside one probe rather than
        the fetch alone consuming it. That is headroom, not a guarantee: the
        ID token is cached for 50 min, so this cost lands only on a cache
        miss, and the guard above still matters because it removes the race
        entirely for HTTP audiences."""
        headers: dict[str, str] = {}
        shared_secret = settings.core_storage_shared_secret.get_secret_value()
        if shared_secret:
            headers["X-Storage-Secret"] = shared_secret

        audience = self._read_base_url if read else self._base_url
        if audience.startswith("http://"):
            return headers
        headers.update(await fetch_auth_header(audience))
        return headers

    def _maybe_evict_on_auth_error(self, resp: httpx.Response, *, read: bool) -> None:
        """Evict a rejected ID token, but retain it on secret mismatch.

        Storage's own 401 has a distinct body and cannot be repaired by an ID
        token refresh. Other 401s may come from Cloud Run IAM, where eviction
        self-heals a mid-TTL credential rotation or service-account fix.
        """
        if resp.status_code == 401 and not is_storage_shared_secret_rejection(resp):
            audience = self._read_base_url if read else self._base_url
            _evict_id_token(audience)

    async def _get(self, path: str, *, read: bool = True, **params: Any) -> dict | None:
        prefix = self._read_prefix if read else self._prefix
        headers = await self._auth_headers(read=read)

        def _do() -> Awaitable[httpx.Response]:
            # Read the pool lazily so a mid-call recycle is picked up on retry.
            http = self._read_http if read else self._http
            return http.get(f"{prefix}{path}", params=params, headers=headers)

        resp = await self._execute(_do, retry=_read_retry, label=f"GET {path}")
        if resp.status_code == 404:
            return None
        self._maybe_evict_on_auth_error(resp, read=read)
        resp.raise_for_status()
        return resp.json()

    async def _get_list(self, path: str, *, read: bool = True, **params: Any) -> list[dict]:
        """List GET. ``read=False`` routes to the WRITER, same as :meth:`_get`.

        This used to say "all current callers are pure list/stats endpoints;
        none sit on the write path, so no per-call opt-out is needed yet" — true
        when written, and falsified by the governance cascade
        (``find_children_by_parent_id``), which reads rows it is about to delete
        and reasons about what a retry will find. A replica read cannot support
        that reasoning: under lag a retry sees an already-deleted child as live
        and re-audits it. So the opt-out is here now, and the claim that it was
        unnecessary is gone rather than left standing next to a caller that
        needs it.
        """
        prefix = self._read_prefix if read else self._prefix
        headers = await self._auth_headers(read=read)

        def _do() -> Awaitable[httpx.Response]:
            http = self._read_http if read else self._http
            return http.get(f"{prefix}{path}", params=params, headers=headers)

        resp = await self._execute(_do, retry=_read_retry, label=f"GET-list {path}")
        self._maybe_evict_on_auth_error(resp, read=read)
        resp.raise_for_status()
        return resp.json()

    async def _post(
        self, path: str, data: Any = None, *, read: bool = False, idempotent: bool = False
    ) -> dict | list:
        prefix = self._read_prefix if read else self._prefix
        headers = await self._auth_headers(read=read)

        def _do() -> Awaitable[httpx.Response]:
            http = self._read_http if read else self._http
            return http.post(
                f"{prefix}{path}",
                json=data if data is not None else {},
                headers=headers,
            )

        # Non-idempotent POSTs retry connection-phase failures ONLY (the request
        # was provably never sent). ``idempotent=True`` opts a POST into the full
        # transient set (ReadTimeout + 5xx too) — safe ONLY when the endpoint
        # dedups replays storage-side (e.g. /audit-logs/bulk on client_event_id).
        retry = with_retry if idempotent else with_connect_phase_retry
        resp = await self._execute(_do, retry=retry, label=f"POST {path}")
        self._maybe_evict_on_auth_error(resp, read=read)
        try:
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # Translated here rather than in the two insert methods, because a
            # ``retryable: false`` marker means the same thing on every path —
            # unlike the 409 above, which those methods interpret per endpoint.
            # Every write that goes through ``_post`` inherits the answer.
            #
            # It has to stop being an ``httpx.HTTPStatusError`` at this
            # boundary. While it was one, ``app.upstream_http_error_handler``
            # turned any 5xx no caller caught into ``503 "Upstream dependency
            # unavailable; retry."`` — so the three bulk callers that do not
            # catch that type (the MCP tool, ``ingest_service``,
            # ``_insert_children_or_degrade``) were told to retry a failure
            # storage had explicitly marked permanent.
            #
            # NOTE ``idempotent=True`` callers still burn their 5xx retries
            # inside ``with_retry`` before reaching here. Bounded, so not the
            # unbounded-loop defect, but wasted; the bulk insert is
            # ``idempotent=False`` and is unaffected.
            #
            # The pointer refusal first: it carries the same ``retryable:
            # false`` marker, but it is a 422 the caller fixes, not a 500.
            if (pointer := _storage_pointer_rejected(resp)) is not None:
                raise pointer from exc
            if (permanent := _storage_permanent(resp)) is None:
                raise
            raise PermanentStorageWriteError(*permanent) from exc
        return resp.json()

    async def _patch(self, path: str, data: dict) -> dict | None:
        headers = await self._auth_headers(read=False)

        def _do() -> Awaitable[httpx.Response]:
            return self._http.patch(f"{self._prefix}{path}", json=data, headers=headers)

        resp = await self._execute(_do, retry=with_retry, label=f"PATCH {path}")
        if resp.status_code == 404:
            return None
        self._maybe_evict_on_auth_error(resp, read=False)
        if (pointer := _storage_pointer_rejected(resp)) is not None:
            raise pointer
        resp.raise_for_status()
        return resp.json()

    async def _put(self, path: str, data: dict) -> httpx.Response:
        """PUT, retried only when the request provably never left. The caller
        reads the status, since what a conflict means is the route's own."""
        headers = await self._auth_headers(read=False)

        def _do() -> Awaitable[httpx.Response]:
            return self._http.put(f"{self._prefix}{path}", json=data, headers=headers)

        resp = await self._execute(_do, retry=with_connect_phase_retry, label=f"PUT {path}")
        self._maybe_evict_on_auth_error(resp, read=False)
        return resp

    async def _delete(self, path: str, **params: Any) -> bool:
        headers = await self._auth_headers(read=False)

        def _do() -> Awaitable[httpx.Response]:
            return self._http.delete(f"{self._prefix}{path}", params=params, headers=headers)

        resp = await self._execute(_do, retry=with_retry, label=f"DELETE {path}")
        if resp.status_code == 404:
            return False
        self._maybe_evict_on_auth_error(resp, read=False)
        resp.raise_for_status()
        return True

    async def _post_optional(
        self,
        path: str,
        data: Any = None,
        *,
        read: bool = False,
        retry: Callable[..., Awaitable[httpx.Response]] = with_connect_phase_retry,
    ) -> dict | None:
        """POST that answers ``None`` on a 404. ``retry`` defaults to the POST
        policy; a caller whose POST only names what to read or delete (the
        body-addressed document routes) passes the GET or DELETE policy."""
        prefix = self._read_prefix if read else self._prefix
        headers = await self._auth_headers(read=read)

        def _do() -> Awaitable[httpx.Response]:
            http = self._read_http if read else self._http
            return http.post(
                f"{prefix}{path}",
                json=data if data is not None else {},
                headers=headers,
            )

        resp = await self._execute(_do, retry=retry, label=f"POST {path}")
        if resp.status_code == 404:
            return None
        self._maybe_evict_on_auth_error(resp, read=read)
        resp.raise_for_status()
        return resp.json()

    # =====================================================================
    # Memories
    # =====================================================================

    async def create_memory(self, data: dict) -> dict:
        # Defense-in-depth reserved-id chokepoint. The service layer
        # (memory_service.create_memory / create_memories_bulk) already rejects
        # bare reserved "main" under policy=reject and is the path every current
        # caller takes. Re-asserting it here — the single boundary EVERY memory
        # insert funnels through — guarantees no present or future caller can
        # persist a bare-"main" firehose row by reaching storage directly,
        # skipping the service guard. Only exact ALWAYS_RESERVED_AGENT_IDS
        # ({"main"}) reject; the de-collapsed main-<install_id> form (#507) and
        # every named id pass untouched.
        _reject_reserved_write_id(data.get("agent_id"))
        try:
            return await self._post("/memories", data)
        except httpx.HTTPStatusError as exc:
            # Migration 040's unique index can now REJECT this insert, which
            # storage maps to 409. Recognised here, at the single boundary every
            # memory insert funnels through, so no caller has to know that a
            # storage 409 is a thing this endpoint does.
            #
            # A TYPED error rather than ``HTTPException``: nothing else in
            # ``core_api/clients/`` raises a FastAPI type, and the app-level
            # ``httpx.HTTPStatusError`` handler documents the reason it cannot do
            # this job either — it deliberately re-raises 4xx as "a bug in OUR
            # request shape", which a legitimate duplicate is not. Callers that
            # own an HTTP contract translate it; see ``WriteMemoryRow``.
            if exc.response.status_code != 409:
                raise
            if (changed := _storage_settings_changed(exc.response)) is not None:
                raise changed from exc
            raise DuplicateMemoryError(
                _storage_detail(exc.response), _storage_duplicate_fields(exc.response)
            ) from exc

    async def create_memories(self, data: list[dict]) -> list[dict]:
        """Bulk-insert memories with per-attempt idempotency (CAURA-602).

        Every input item must include ``client_request_id`` — the
        bulk endpoint derives it from ``X-Bulk-Attempt-Id`` upstream;
        in-process callers (auto-chunk) generate a UUID per item.

        Returns one entry per input item, in input order::

            {"client_request_id": str, "id": str | None, "was_inserted": bool}

        ``was_inserted=True`` means this attempt's row newly committed.
        ``False`` means the same ``(tenant_id, fleet_id, client_request_id)``
        was already in the table from a prior attempt — the canonical id
        is returned in ``id``. ``id is None`` is the rare third bucket
        (concurrent soft-delete or a torn write); the upstream caller
        treats it as a per-item error.
        """
        # Defense-in-depth reserved-id chokepoint (see create_memory).
        for item in data:
            _reject_reserved_write_id(item.get("agent_id"))
        try:
            return await self._post("/memories/bulk", data)
        except httpx.HTTPStatusError as exc:
            # Same translation as ``create_memory``, for the same reason — and it
            # has to be here too, not only there: migration 040's constraint can
            # abort a whole batch, and ON CONFLICT cannot arbitrate a second
            # index, so the bulk route answers 409 as well. Without this the two
            # endpoints would disagree about what a duplicate looks like to a
            # core-api caller.
            #
            # NOTE the batch is all-or-nothing: a 409 here means NOTHING in the
            # batch was written, unlike the per-item outcomes a success returns.
            if exc.response.status_code != 409:
                raise
            if (changed := _storage_settings_changed(exc.response)) is not None:
                raise changed from exc
            raise DuplicateMemoryError(
                _storage_detail(exc.response), _storage_duplicate_fields(exc.response)
            ) from exc

    async def list_due_background_tenants(
        self, *, after_tenant: str | None = None, limit: int = 32
    ) -> list[str]:
        params: dict = {"background_due": True, "limit": limit}
        if after_tenant is not None:
            params["after_tenant"] = after_tenant
        result = await self._get("/tenants/active", read=False, **params)
        tenants = result.get("tenant_ids") if isinstance(result, dict) else None
        if (
            not isinstance(tenants, list)
            or len(tenants) > limit
            or any(not isinstance(tenant, str) or not tenant.strip() for tenant in tenants)
            or tenants != sorted(set(tenants))
            or (after_tenant is not None and any(tenant <= after_tenant for tenant in tenants))
        ):
            raise RuntimeError("Invalid background tenant discovery")
        return tenants

    async def reserve_background_attempt(self, **payload) -> dict:
        return await self._post("/background-work/reserve", payload, idempotent=True)  # type: ignore[return-value]

    async def release_background_attempt(self, **payload) -> dict:
        return await self._post("/background-work/release", payload, idempotent=True)  # type: ignore[return-value]

    async def check_background_admission(self, **payload) -> dict:
        # Best effort: its caller ignores a failed check, so retrying a 5xx
        # would only add load to a storage that is already struggling. Only a
        # request that never left is retried (the ``_post`` default).
        return await self._post("/background-work/admission", payload)  # type: ignore[return-value]

    async def defer_background_work(self, payload: dict) -> dict:
        """Save one retry reference, in one request with any deferred alongside it.

        Raises this reference's error if it was not saved. See ``defer_batch``.
        """
        loop = asyncio.get_running_loop()
        if self._defer_batcher is None or self._defer_batcher.loop is not loop:
            self._defer_batcher = DeferBatcher(self._send_deferrals)
        await self._defer_batcher.submit(payload)
        return {"queued": True}

    async def _send_deferrals(self, items: list[dict]) -> list[BaseException | None]:
        # One request per tenant: /defer-batch writes every row under the one
        # tenant the request names. Each reference gets its own tenant's outcome.
        by_tenant: dict[str, list[int]] = {}
        for index, item in enumerate(items):
            by_tenant.setdefault(item.get("tenant_id"), []).append(index)
        results = await asyncio.gather(
            *(
                self._send_tenant_deferrals(tenant_id, [items[i] for i in indexes])
                for tenant_id, indexes in by_tenant.items()
            ),
            return_exceptions=True,
        )
        outcomes: list[BaseException | None] = [None] * len(items)
        for indexes, result in zip(by_tenant.values(), results, strict=True):
            for index, outcome in zip(
                indexes, result if isinstance(result, list) else [result] * len(indexes), strict=True
            ):
                outcomes[index] = outcome
        return outcomes

    async def _send_tenant_deferrals(self, tenant_id: str, items: list[dict]) -> list[BaseException | None]:
        payload = {
            "tenant_id": tenant_id,
            "items": [{key: value for key, value in item.items() if key != "tenant_id"} for item in items],
        }
        try:
            result = await self._post("/background-work/defer-batch", payload, idempotent=True)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            # A writer older than the batch endpoint, as during a rolling
            # deploy: one request per reference, each with its own outcome.
            outcomes = await asyncio.gather(
                *(self._post("/background-work/defer", item, idempotent=True) for item in items),
                return_exceptions=True,
            )
            return [_deferral_outcome(outcome) for outcome in outcomes]
        if not isinstance(result, dict) or result.get("queued") != len(items):
            raise RuntimeError("retry batch was not acknowledged")
        return [None] * len(items)

    async def claim_background_work(self, tenant_id: str, *, limit: int = 1) -> list[dict]:
        result = await self._post("/background-work/claim", {"tenant_id": tenant_id, "limit": limit})
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("items"), list)
            or len(result["items"]) > limit
        ):
            raise RuntimeError("Invalid background work claim")
        return result["items"]

    async def finish_background_work(self, payload: dict) -> dict:
        return await self._post("/background-work/finish", payload, idempotent=True)  # type: ignore[return-value]

    async def get_memory(
        self, memory_id: str, tenant_id: str, *, read: bool = True, include_held: bool = False
    ) -> dict | None:
        """Fetch one memory by id, within ``tenant_id``.

        ``tenant_id`` is required. This method used to take an id alone, and
        eleven call sites used it — none of them passing a tenant, which is what
        an optional scoping argument reliably produces. There was a second,
        correctly scoped ``get_memory``; having both meant the unsafe
        one was always a shorter name away. Now there is one, and the unscoped
        call cannot be written rather than merely being discouraged.

        ``read=False`` routes to the WRITER. Pass it for a read-your-write — a
        read-back of a row this request (or an event's producer) just wrote,
        where replica lag would make the row or the freshly-PATCHed column
        invisible. Same reasoning as the write-path dedup gate below.

        A held memory (``QUARANTINED_MEMORY_STATUS``) comes back as None unless
        ``include_held``, which only a person reviewing it may be given.
        """
        if include_held:
            return await self._get(
                f"/memories/{memory_id}", tenant_id=tenant_id, read=read, include_held=True
            )
        return await self._get(f"/memories/{memory_id}", tenant_id=tenant_id, read=read)

    async def update_memory(self, memory_id: str, tenant_id: str, data: dict) -> dict | None:
        # ``tenant_id`` (the row's home tenant) scopes the by-id UPDATE on
        # the storage side so a content PATCH can't cross tenants; sent in
        # the body and popped there before the remaining keys become the
        # patch. The explicit arg wins over any ``tenant_id`` in ``data``.
        return await self._patch(f"/memories/{memory_id}", {**data, "tenant_id": tenant_id})

    async def soft_delete_memory(self, memory_id: str, tenant_id: str) -> bool:
        """Soft-delete one memory within ``tenant_id``. False when nothing matched.

        ``tenant_id`` is required, not optional: storage scopes the UPDATE by
        it, and without it the delete keyed on the memory UUID alone and
        reached other tenants' rows. Positional and non-defaulted so a caller
        cannot omit it and quietly get the old behaviour back.
        """
        deleted = await self._delete(f"/memories/{memory_id}", tenant_id=tenant_id)
        if deleted:
            await neo4j_graph.mark_memories_deleted(tenant_id, [memory_id])
        return deleted

    async def drop_memory(self, memory_id: str, tenant_id: str) -> bool:
        """A governance drop: soft-delete one memory and clear its text.

        Unlike ``soft_delete_memory``, nothing is kept for an undo window (see
        ``PostgresService.memory_drop``). False when nothing matched: no such
        memory, another tenant's, or held for review. ``idempotent=True``: a
        replay finds the text already cleared and clears nothing more.
        """
        result = await self._post(
            "/memories/drop",
            {"tenant_id": tenant_id, "memory_id": memory_id},
            idempotent=True,
        )
        return isinstance(result, dict) and bool(result.get("dropped"))

    async def set_subject_entity_if_null(
        self, memory_id: str, tenant_id: str, subject_entity_id: str, *, content: str | None = None
    ) -> bool:
        """A63 — conditional subject write-back from the extraction worker.

        Storage-side single UPDATE guarded by ``subject_entity_id IS
        NULL`` (the write-time triple path's value wins), and, with
        ``content``, by the row still holding the text the subject was
        extracted from (M-39). Returns whether the row was actually
        updated; ``False`` is a benign skip."""
        body = {"tenant_id": tenant_id, "subject_entity_id": subject_entity_id}
        if content is not None:
            body["content"] = content
        result = await self._post(f"/memories/{memory_id}/subject-entity", body, read=False)
        return bool(result and result.get("updated"))

    async def set_predicate_if_null(
        self,
        memory_id: str,
        tenant_id: str,
        predicate: str,
        object_value: str,
        *,
        content: str | None = None,
    ) -> bool:
        """A65 — conditional predicate/object write-back from the extraction worker.

        Sibling of ``set_subject_entity_if_null``. Storage-side single UPDATE
        guarded by ``predicate IS NULL`` (the write-time triple path's value
        wins), and, with ``content``, by the row still holding that text
        (M-39). Returns whether the row was actually updated; ``False`` is a
        benign skip."""
        body = {"tenant_id": tenant_id, "predicate": predicate, "object_value": object_value}
        if content is not None:
            body["content"] = content
        result = await self._post(f"/memories/{memory_id}/predicate", body, read=False)
        return bool((result or {}).get("updated"))

    async def set_supersedes_if_null(self, memory_id: str, tenant_id: str, *, supersedes_id: str) -> bool:
        """Point a live row at the memory it supersedes, if it points nowhere yet.

        The near-duplicate merge's link (L-19): a compare-and-set against NULL
        that writes ``supersedes_id`` and nothing else, where
        ``update_memory_status`` also writes a status. Returns whether the link
        landed; ``False`` covers a row that is gone, held, foreign, or already
        supersedes another, and a target outside ``tenant_id``."""
        body = {"tenant_id": tenant_id, "supersedes_id": supersedes_id}
        result = await self._post(f"/memories/{memory_id}/supersedes", body, read=False)
        return bool((result or {}).get("updated"))

    async def update_memory_status(
        self,
        memory_id: str,
        status: str,
        supersedes_id: str | None = None,
        *,
        tenant_id: str,
        unset_supersedes: bool = False,
        expected_supersedes_id: str | None = None,
        release_hold: bool = False,
    ) -> dict | None:
        """Update status and optionally set or clear ``supersedes_id``.

        ``tenant_id`` is the home tenant of the target memory and is REQUIRED:
        the storage route scopes every write to ``tenant_id == memory.tenant_id``
        so a caller in tenant B cannot flip the status of tenant A's memory by
        id (cross-tenant write guard).

        Set path (existing behaviour):
            ``supersedes_id=<uuid>`` sets the row's pointer, guarded by
            a CAS against NULL so the first detection wins.

        Clear path (A4 #10 — retraction):
            ``unset_supersedes=True`` plus ``expected_supersedes_id=<uuid>``
            clears the row's pointer, guarded by a CAS that requires the
            current value to either match the expected uuid or already be
            NULL. A current pointer to *a different* uuid yields a 409 so
            the caller knows another writer took the row.

        Release path:
            ``release_hold=True`` moves a held memory to ``active`` or
            ``cancelled`` and does nothing else. Without it storage never
            moves a held memory, so this is the only way out of quarantine.

        Raises
        ------
        ValueError
            If ``unset_supersedes=True`` without ``expected_supersedes_id`` —
            clearing without a CAS anchor would race concurrent setters.
            If both ``supersedes_id`` (set) and ``unset_supersedes=True``
            (clear) are passed in one call — contradictory intent.
        """
        if unset_supersedes:
            if supersedes_id is not None:
                raise ValueError(
                    "supersedes_id (set) and unset_supersedes=True (clear) "
                    "are mutually exclusive — choose one."
                )
            if expected_supersedes_id is None:
                raise ValueError(
                    "unset_supersedes=True requires expected_supersedes_id "
                    "for the CAS anchor; clearing without one would race "
                    "concurrent setters."
                )
        payload: dict[str, Any] = {"status": status, "tenant_id": tenant_id}
        if supersedes_id is not None:
            payload["supersedes_id"] = supersedes_id
        if unset_supersedes:
            payload["unset_supersedes"] = True
            payload["expected_supersedes_id"] = expected_supersedes_id
        if release_hold:
            payload["release_hold"] = True
        return await self._patch(f"/memories/{memory_id}/status", payload)

    async def list_held_memories(
        self,
        tenant_id: str,
        *,
        session_id: str | None = None,
        limit: int,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> dict:
        """The review queue of held memories, newest first: ``{"items", "total"}``.

        Up to ``limit`` rows after the cursor; ``total`` counts the whole queue,
        or one broker session's part of it. Only for a person reviewing them.
        """
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": limit}
        if session_id is not None:
            params["session_id"] = session_id
        if cursor_ts is not None and cursor_id is not None:
            params["cursor_ts"] = cursor_ts.isoformat()
            params["cursor_id"] = str(cursor_id)
        return await self._get("/memories/held", **params) or {"items": [], "total": 0}

    async def rollback_session(self, tenant_id: str, session_id: str) -> dict:
        """Undo one broker session's writes: ``{"outdated", "restored", "cancelled"}`` ids.

        Its live memories and the rows derived from them become ``outdated``,
        what they had superseded or contradicted ``active`` again, and its held memories
        ``cancelled``, in one storage transaction.
        """
        return await self._post(
            "/memories/rollback-session", {"tenant_id": tenant_id, "session_id": session_id}
        )

    async def find_by_content_hash(
        self,
        tenant_id: str,
        content_hash: str,
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict | None:
        params: dict[str, Any] = {"tenant_id": tenant_id, "content_hash": content_hash}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if agent_id is not None:
            # Per-agent dedup scope (Stage 5 / friction §2.8): cross-agent
            # writes of identical content no longer collide. Omit to
            # preserve legacy fleet-wide dedup.
            params["agent_id"] = agent_id
        # Write-path exact-hash dedup gate — stale replica data here would
        # let a just-written duplicate slip through. Pair with
        # bulk_find_by_content_hashes and find_semantic_duplicate.
        return await self._get("/memories/by-content-hash", read=False, **params)

    async def find_embedding_by_content_hash(
        self,
        tenant_id: str,
        content_hash: str,
    ) -> list[float] | None:
        # Write-path embedding-cache lookup: skips re-embedding identical
        # content. Stale replica would cause a miss and trigger an
        # unnecessary (and expensive) re-embed.
        return await self._get(
            "/memories/embedding-by-content-hash",
            read=False,
            tenant_id=tenant_id,
            content_hash=content_hash,
        )

    async def find_duplicate_hash(
        self,
        tenant_id: str,
        content_hash: str,
        exclude_id: str | None = None,
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict | None:
        """Exact-hash dedup for the UPDATE path. Returns ``{"memory_id": ...}``.

        Note the key: this endpoint answers with ``memory_id``, NOT the ``id``
        its write-path sibling ``find_by_content_hash`` returns. The one caller
        read ``dup["id"]`` and ``dup["status"]``, so on the rare path where it
        did fire, the 409 it raised named ``None`` as the existing row.

        ``fleet_id`` and ``agent_id`` together scope the lookup to what
        ``uq_memories_live_content_hash`` keys on. Pass both or the gate
        disagrees with the constraint it exists to pre-empt: without the fleet,
        storage looks only at the fleetless group and a fleet-scoped memory can
        never match its own duplicate; without the agent, it matches ANY agent's
        row and refuses an edit the index would have admitted.
        """
        params: dict[str, Any] = {"tenant_id": tenant_id, "content_hash": content_hash}
        if exclude_id is not None:
            params["exclude_id"] = exclude_id
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if agent_id is not None:
            params["agent_id"] = agent_id
        # Write-path: called during memory-update dedup. Reader would
        # miss a just-updated row and fail to detect the duplicate.
        return await self._get("/memories/duplicate-hash", read=False, **params)

    async def bulk_find_by_content_hashes(
        self,
        tenant_id: str,
        hashes: list[str],
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict[str, dict]:
        """Look up existing rows by content_hash for the dedup gate.

        Returns ``{content_hash: {"id": str, "client_request_id": str | None}}``.
        ``client_request_id`` lets the bulk path tell ``duplicate_attempt``
        (the caller's own retry) apart from ``duplicate_content``
        (different attempt, same content). ``agent_id`` scopes the lookup
        per-agent (Stage 5) so a batch from agent-A and a batch from
        agent-B in the same fleet don't collide on identical content.

        Explicit ``read=False``: this is the dedup lookup called inline
        during bulk writes. Routing to a read replica risks missing a
        just-written row and re-creating a duplicate. Matches
        postgres_service's get_session() choice for dedup (CAURA-591 A).
        Not relying on the default so a future flip of _post's default
        can't silently re-route it.
        """
        body: dict[str, Any] = {"tenant_id": tenant_id, "hashes": hashes}
        if fleet_id is not None:
            body["fleet_id"] = fleet_id
        if agent_id is not None:
            body["agent_id"] = agent_id
        result = await self._post(
            "/memories/bulk-by-content-hashes",
            body,
            read=False,
        )
        return result  # type: ignore[return-value]

    async def find_semantic_duplicate(self, data: dict) -> dict | None:
        # Explicit ``read=False``: runs inline during writes as a dedup
        # gate. Stale replica data would let a just-written near-dup slip
        # through. See bulk_find_by_content_hashes for the same reasoning.
        return await self._post_optional("/memories/semantic-duplicate", data, read=False)

    async def record_memory_conflict(self, payload: dict) -> dict:
        """A55 — persist a ``memory_conflicts`` classification record. Additive:
        the memory-row status/supersedes effect is applied separately, so this
        never changes retrieval behaviour."""
        return await self._post("/memories/conflicts", payload, read=False)  # type: ignore[return-value]

    async def find_entity_overlap_candidates(self, data: dict) -> list[dict]:
        # Called from contradiction_detector.py as a *post-commit* async
        # background task. Replica lag here only risks missing a
        # contradiction in the current batch — the write has already
        # committed, so there's no duplicate-row race. A missed detection
        # is picked up by a later crystallizer pass.
        return await self._post("/memories/entity-overlap-candidates", data, read=True)  # type: ignore[return-value]

    async def find_by_supersedes_id(
        self, tenant_id: str, supersedes_id: str, *, read: bool = True
    ) -> list[dict]:
        """A53 — rows whose supersedes_id points at ``supersedes_id``.

        Retraction-shaped: unlike ``find_successors`` this applies no status or
        visibility filter, because retraction must reach the row that owns the
        chain edge whatever state it is in. ``read=False`` routes to the WRITER,
        for a caller about to write on what it finds.
        """
        return await self._get_list(
            "/memories/by-supersedes-id", read=read, tenant_id=tenant_id, supersedes_id=supersedes_id
        )

    async def find_children_by_parent_id(self, tenant_id: str, parent_id: str) -> list[dict]:
        """H-10 — live rows whose ``metadata.parent_memory_id`` is ``parent_id``.

        Governance-remediation-shaped: no status or visibility filter, because a
        drop must reach every derived row whatever state it is in. Soft-deleted
        rows are excluded storage-side — one already gone needs no second
        remediation.

        ``read=False`` — the WRITER, not the replica. This is a read-your-write:
        the caller is about to soft-delete what comes back, and on a retry after
        a partial failure it depends on the already-deleted rows being absent.
        A replica cannot honour that under lag; it would hand back a child whose
        delete has committed on the primary, and the cascade would re-audit and
        re-delete it — putting a duplicate destructive entry in a compliance log
        for a row that was already handled. Same reasoning ``get_memory`` records
        for its own ``read=False``.
        """
        return await self._get_list(
            "/memories/by-parent-id", read=False, tenant_id=tenant_id, parent_id=parent_id
        )

    async def reset_entity_artifacts(self, tenant_id: str, memory_id: str) -> dict:
        """Clear the graph rows of a LIVE memory whose content changed.

        The update path's counterpart to ``purge_entity_artifacts`` below.
        Entity extraction only ever adds, so without this an edited memory keeps
        the links and relations of the content it no longer holds — and goes on
        being recalled for names that are gone.

        Links, relations and orphaned entities only. The row's own
        ``subject_entity_id`` is cleared by the update's patch, not here — this
        endpoint takes no memory columns.

        Storage refuses this for a soft-deleted row (that is the purge's job)
        and returns zero counts, so the two cannot be used for each other's
        case. Same ``idempotent=True`` reasoning as the purge: a replay finds
        the rows already gone and removes nothing more.
        """
        return await self._post(  # type: ignore[return-value]
            "/memories/reset-entity-artifacts",
            {"tenant_id": tenant_id, "memory_id": memory_id},
            idempotent=True,
        )

    async def purge_entity_artifacts(self, tenant_id: str, memory_id: str) -> dict:
        """H-02 — remove the graph rows mined out of a dropped memory.

        Returns per-table counts (``links``, ``relations``, ``entities``) so the
        caller can audit what a governance drop actually removed.

        Un-tagged POST, so it lands on the WRITER — it deletes.

        ``idempotent=True``, which this client reserves for endpoints where a
        replay is harmless. The usual justification is a storage-side dedup key;
        this one qualifies for a different reason — a replay finds the rows
        already gone and deletes nothing more. Worth opting in explicitly
        because the caller lets failures propagate: without it a transient 5xx
        aborts a remediation whose soft-delete has ALREADY committed, leaving
        the graph rows behind until someone notices the failed task.

        The one cost of a replay is cosmetic: a lost response followed by a
        successful retry logs zero counts for a purge that did remove rows. A
        wrong number in an INFO line, against leaving forbidden content live.
        """
        return await self._post(  # type: ignore[return-value]
            "/memories/purge-entity-artifacts",
            {"tenant_id": tenant_id, "memory_id": memory_id},
            idempotent=True,
        )

    async def list_memory_conflicts(
        self,
        tenant_id: str,
        review_status: str | None = None,
        limit: int = 50,
        offset: int = 0,
        *,
        memory_id: str | None = None,
        read: bool = True,
    ) -> list[dict]:
        """D11 — the conflict review queue for a tenant.

        ``memory_id`` narrows it to the records naming that memory on either side;
        ``read=False`` routes to the WRITER, for a caller about to write on what it
        finds (the dismissal undo, M-102).
        """
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": limit, "offset": offset}
        if review_status is not None:
            params["review_status"] = review_status
        if memory_id is not None:
            params["memory_id"] = memory_id
        return await self._get_list("/memories/memory-conflicts", read=read, **params)

    async def get_memory_conflict(self, conflict_id: str, tenant_id: str) -> dict | None:
        """One conflict row. ``None`` when absent or owned by another tenant."""
        return await self._get(
            f"/memories/memory-conflicts/{_path_segment(conflict_id)}", tenant_id=tenant_id, read=True
        )

    async def resolve_memory_conflict(self, conflict_id: str, data: dict) -> dict:
        """D11 — record a reviewer's decision. Raises on 409 (already reviewed),
        which the route above turns into the caller's 409."""
        return await self._patch(f"/memories/memory-conflicts/{_path_segment(conflict_id)}/resolve", data)

    async def find_successors(self, data: dict) -> list[dict]:
        return await self._post("/memories/find-successors", data, read=True)  # type: ignore[return-value]

    async def find_similar_candidates(self, data: dict) -> list[dict]:
        # Same reasoning as find_entity_overlap_candidates: contradiction
        # detection runs post-commit and async. Stale replica data means
        # at most a missed contradiction, never a data-integrity issue.
        return await self._post("/memories/similar-candidates", data, read=True)  # type: ignore[return-value]

    async def find_rdf_conflicts(
        self,
        tenant_id: str,
        subject_entity_id: str,
        predicate: str,
        exclude_id: str | None = None,
        fleet_id: str | None = None,
        object_value: str | None = None,
        visibility: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "subject_entity_id": subject_entity_id,
            "predicate": predicate,
        }
        if exclude_id is not None:
            params["exclude_id"] = exclude_id
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if object_value is not None:
            params["object_value"] = object_value
        # A54 — scope RDF candidates the same way the semantic path is scoped.
        if visibility is not None:
            params["visibility"] = visibility
        if agent_id is not None:
            params["agent_id"] = agent_id
        return await self._get_list("/memories/rdf-conflicts", **params)

    async def scored_search(self, data: dict) -> list[dict]:
        return await self._post("/memories/scored-search", data, read=True)  # type: ignore[return-value]

    async def explain_scored_search_filters(self, data: dict) -> dict:
        """EC-06: which ``/scored-search`` filter removes ``data["memory_id"]``.

        ``data`` is a scored-search body plus ``memory_id``; storage evaluates
        the search's own row filters against that one row.
        """
        return await self._post("/memories/scored-search/explain", data, read=True)  # type: ignore[return-value]

    async def load_memories_by_ids(self, data: dict) -> list[dict]:
        """ENTITY_LOOKUP short-circuit endpoint (CAURA-687).

        Skips vector/FTS/freshness scoring — caller supplies memory IDs,
        server applies visibility/fleet/agent filters and returns raw
        memory rows. Pairs with PostgresService.memory_load_by_ids.
        """
        return await self._post("/memories/load-by-ids", data, read=True)  # type: ignore[return-value]

    async def archive_expired(self, tenant_id: str, fleet_id: str | None = None) -> int:
        data: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            data["fleet_id"] = fleet_id
        result = await self._post("/memories/archive-expired", data)
        return result.get("count", 0)  # type: ignore[union-attr]

    async def archive_stale(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        max_weight: float = 0.3,
    ) -> int:
        data: dict[str, Any] = {"tenant_id": tenant_id, "max_weight": max_weight}
        if fleet_id is not None:
            data["fleet_id"] = fleet_id
        result = await self._post("/memories/archive-stale", data)
        return result.get("count", 0)  # type: ignore[union-attr]

    async def purge_soft_deleted(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        retention_days: int = MEMORY_RETENTION_MAX_DAYS,
    ) -> int:
        data: dict[str, Any] = {"tenant_id": tenant_id, "retention_days": retention_days}
        if fleet_id is not None:
            data["fleet_id"] = fleet_id
        result = await self._post("/memories/purge-soft-deleted", data)
        return result.get("deleted", 0)  # type: ignore[union-attr]

    async def purge_tenant_data(self, tenant_id: str) -> dict[str, int]:
        """Hard-delete ALL OSS data for ``tenant_id`` (CAURA-689 org delete).

        Returns the per-table deleted counts. Idempotent at the storage
        layer — a repeat call for an already-purged tenant returns zeros.
        """
        result = await self._post("/purge/tenant-data", {"tenant_id": tenant_id})
        await neo4j_graph.purge(tenant_id)
        return result.get("deleted", {})  # type: ignore[union-attr,return-value]

    async def purge_fleet_data(self, tenant_id: str, fleet_id: str) -> dict[str, int]:
        """Hard-delete all OSS data scoped to ``(tenant_id, fleet_id)`` — the
        per-fleet analogue of ``purge_tenant_data`` for run-scoped test-tenant
        hygiene. Returns the per-table deleted counts. Idempotent at the
        storage layer — a repeat call for an already-purged fleet returns zeros.
        """
        result = await self._post("/purge/fleet-data", {"tenant_id": tenant_id, "fleet_id": fleet_id})
        await neo4j_graph.purge(tenant_id, fleet_id)
        return result.get("deleted", {})  # type: ignore[union-attr,return-value]

    async def count_tenant_data(self, tenant_id: str) -> dict[str, int]:
        """Per-table row count for ``tenant_id`` — drives the
        deletion-preview panel (CAURA-696). Same table set + scoping
        as ``purge_tenant_data`` so the preview is a faithful forecast.
        Read-only.
        """
        result = await self._post("/preview/tenant-counts", {"tenant_id": tenant_id})
        return result.get("counts", {})  # type: ignore[union-attr,return-value]

    async def count_active(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        status: str | None = None,
        exclude_scope_agent: bool = False,
        caller_agent_id: str | None = None,
        caller_tenant_id: str | None = None,
    ) -> int:
        """Live-memory count; ``status`` narrows to one exact status.

        ``exclude_scope_agent`` applies the list route's visibility scoping and
        ``caller_agent_id`` is the identity inside it — an agent's own private
        rows stay counted, its peers' do not. Both default off, keeping the
        whole-corpus system callers' numbers unchanged. ``caller_tenant_id`` is
        that identity's home tenant, when the count is of a sibling (M-94).
        """
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if status is not None:
            params["status"] = status
        if exclude_scope_agent:
            params["exclude_scope_agent"] = True
        if caller_agent_id is not None:
            params["caller_agent_id"] = caller_agent_id
        if caller_tenant_id is not None:
            params["caller_tenant_id"] = caller_tenant_id
        result = await self._get("/memories/count-active", **params)
        return (result or {}).get("count", 0)

    async def count_all(self, tenant_id: str, fleet_id: str | None = None) -> int:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        result = await self._get("/memories/count", **params)
        return (result or {}).get("count", 0)

    async def count_distinct_agents(self) -> int:
        """Global count of distinct agent identities across all memories."""
        result = await self._get("/memories/distinct-agents")
        return (result or {}).get("count", 0)

    async def count_distinct_tenants(self) -> int:
        """Global count of distinct tenants with at least one live memory."""
        result = await self._get("/memories/distinct-tenants")
        return (result or {}).get("count", 0)

    async def update_embedding(
        self,
        memory_id: str,
        tenant_id: str,
        embedding: list[float],
        embedded_content_hash: str | None = None,
    ) -> dict | None:
        # ``tenant_id`` (the row's home tenant) scopes the by-id embedding
        # write so a worker/backfill can't overwrite a foreign tenant's
        # vector.
        #
        # ``embedded_content_hash`` is the hash of the text this caller
        # embedded. Pass it whenever the content is in hand: it is what makes
        # a later content change detectable as a stale vector. Omitting it
        # records provenance as unknown rather than guessing — storage will
        # NOT infer it from the row, because the row can move between the
        # caller's read and this write.
        payload: dict[str, Any] = {"embedding": embedding, "tenant_id": tenant_id}
        if embedded_content_hash is not None:
            payload["embedded_content_hash"] = embedded_content_hash
        return await self._patch(f"/memories/{memory_id}/embedding", payload)

    async def update_memory_entities(
        self,
        memory_id: str,
        tenant_id: str,
        entity_links: list[dict],
    ) -> dict | None:
        # Same contract as ``update_memory`` above, for the same reason: the
        # memory is addressed by bare UUID, so the tenant has to travel with it.
        # Storage scopes the memory AND every named entity to it.
        return await self._patch(
            f"/memories/{memory_id}/entities",
            {"tenant_id": tenant_id, "entity_links": entity_links},
        )

    async def get_entity_links_for_memories(
        self,
        memory_ids: list[str],
        tenant_id: str,
    ) -> dict:
        # Memories are addressed by bare UUID, so the tenant travels with them.
        # Storage restricts each link to rows whose memory AND entity are both
        # in it, so a memory outside the tenant is absent from the result.
        return await self._post(  # type: ignore[return-value]
            "/memories/entity-links",
            {"memory_ids": memory_ids, "tenant_id": tenant_id},
            read=True,
        )

    async def get_memory_stats(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/memories/stats", **params) or {}

    async def get_embedding_coverage(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/memories/embedding-coverage", **params) or {}

    async def get_embedding_coverage_all(self) -> dict:
        """Embedding coverage for every tenant (operator view, one query).

        No ``tenant_id``: this is the cross-tenant aggregate, so callers must
        gate it on the admin key. Counts only.
        """
        return await self._get("/memories/embedding-coverage-all") or {}

    async def get_type_distribution(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/memories/type-distribution", **params) or {}

    async def get_entity_coverage(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> int:
        """Distinct memories with >=1 entity link (crystallizer entity-coverage)."""
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        result = await self._get("/memories/entity-coverage", **params) or {}
        return int(result.get("memories_with_entities", 0))

    async def get_audit_usage(self, tenant_id: str) -> dict:
        """Agent-activity + peak-hours from audit_log (crystallizer usage)."""
        return await self._get("/memories/audit-usage", tenant_id=tenant_id) or {}

    async def find_prior_ingest_by_doc_hash(
        self, tenant_id: str, doc_hash: str, *, fleet_id: str | None, agent_id: str
    ) -> list[dict]:
        """The caller's prior ingest rows for a doc_hash (idempotency cache; write-path read)."""
        result = await self._post(
            "/memories/prior-ingest-by-doc-hash",
            {"tenant_id": tenant_id, "doc_hash": doc_hash, "fleet_id": fleet_id, "agent_id": agent_id},
            read=False,
        )
        return result.get("rows", []) if isinstance(result, dict) else []

    async def get_lifecycle_candidates(self, tenant_id: str, fleet_id: str | None = None) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/memories/lifecycle-candidates", **params) or {}

    async def check_near_duplicates(self, data: dict) -> dict:
        """One batch of the crystallizer dedup sweep.

        Returns ``{"candidate_ids": [...], "pairs": [{"id", "neighbor_id",
        "similarity"}]}``. Audit oss-0814-m-37: the neighbour search used to be
        a second endpoint called once per candidate with that candidate's
        embedding in the body, so the companion
        ``find_neighbors_by_embedding`` is gone — the whole batch resolves here.
        """
        return await self._post("/memories/near-duplicates", data)  # type: ignore[return-value]

    async def mark_dedup_checked(self, memory_ids: list[str], tenant_id: str) -> dict:
        # ``tenant_id`` (the row's home tenant) bounds the bulk dedup-checked
        # stamp to the caller's tenant.
        return await self._post(
            "/memories/mark-dedup-checked",
            {"memory_ids": memory_ids, "tenant_id": tenant_id},
        )  # type: ignore[return-value]

    async def reset_dedup_checked(self, tenant_id: str) -> dict:
        """M-38 — return up to one batch of the tenant's settled rows to the dedup sweep.

        Returns ``{"reset": n, "done": bool}``; repeat the call until ``done``.
        Idempotent: clearing a cleared stamp changes nothing, so a retried POST is
        safe.
        """
        return await self._post("/memories/reset-dedup-checked", {"tenant_id": tenant_id}, idempotent=True)  # type: ignore[return-value]

    async def batch_update_status(self, data: dict, *, tenant_id: str) -> dict:
        """Apply status updates to many memories within one tenant.

        ``tenant_id`` is the trigger tenant shared by every memory in the
        batch and is REQUIRED: the storage route scopes each row's write to
        ``tenant_id == memory.tenant_id`` (cross-tenant write guard). It is
        injected at the batch level rather than per row.
        """
        payload = {**data, "tenant_id": tenant_id}
        return await self._post("/memories/batch-update-status", payload)  # type: ignore[return-value]

    async def bulk_get_memories(
        self,
        ids: list[str],
        tenant_id: str,
        *,
        read: bool = True,
        with_embedding: bool = False,
    ) -> list[dict | None]:
        """Fetch many memories; order matches input ``ids``.

        Missing rows — deleted, nonexistent, or belonging to another tenant —
        come back as ``None`` in the same slot rather than being dropped from
        the list. Lets callers zip the response back to their original id list.
        Storage caps one request at 1000 ids, so a longer list goes out in
        chunks of that size, one after another (M-41: the graph evidence filter
        sent every id at once and answered 500 past the cap).

        ``tenant_id`` is required. As an optional argument it was the client
        half of GHSA-wgvw-28pq-jc36, and one of the two call sites did in fact
        omit it.

        ``read=False`` routes to the WRITER, for a read-back of rows written
        moments ago, as on ``get_memory``.

        The rows carry no vectors (L-189) unless ``with_embedding`` asks for the
        embedding.
        """
        rows: list[dict | None] = []
        for start in range(0, len(ids), _BULK_GET_MAX_IDS):
            payload: dict[str, Any] = {
                "ids": ids[start : start + _BULK_GET_MAX_IDS],
                "tenant_id": tenant_id,
                "with_embedding": with_embedding,
            }
            chunk: list[dict | None] = await self._post(  # type: ignore[assignment]
                "/memories/bulk-get", payload, read=read
            )
            rows.extend(chunk)
        return rows

    # =====================================================================
    # Fix 2 Phase 2 — fleet/admin discovery, detail, bulk mutations
    # =====================================================================
    #
    # The list/dict GET helpers below always return 200 with an envelope
    # (an empty list / zeroed stats when there's no data), so a None / 404
    # from ``_get`` means the endpoint is MISSING (version skew / routing),
    # not "no data" — raise rather than silently degrade (mirrors the
    # Phase 1 tenant-discovery methods). The two by-id reads
    # (``get_memory_detail`` / ``get_memory_contradictions``) DO treat 404
    # as a legitimate "memory not found" and return None for the caller to
    # translate into its own 404.

    async def memory_fleet_distribution(
        self,
        tenant_id: str | None = None,
        *,
        exclude_scope_agent: bool = False,
    ) -> list[dict]:
        """Distinct ``fleet_id`` with memory + agent counts, desc."""
        params: dict[str, Any] = {"exclude_scope_agent": exclude_scope_agent}
        if tenant_id is not None:
            params["tenant_id"] = tenant_id
        return await self._get_list("/memories/fleet-distribution", **params)

    async def get_memory_detail(
        self, tenant_id: str, memory_id: str, *, include_held: bool = False
    ) -> dict | None:
        """Full memory row + entity links + server-computed embedding stats.

        Returns None on 404 (absent / soft-deleted / cross-tenant, or held
        unless ``include_held``) — the caller raises its own 404.
        """
        if include_held:
            return await self._get(f"/memories/{memory_id}/detail", tenant_id=tenant_id, include_held=True)
        return await self._get(f"/memories/{memory_id}/detail", tenant_id=tenant_id)

    async def get_memory_contradictions(self, tenant_id: str, memory_id: str) -> dict | None:
        """Raw contradiction rows ``{memory, supersessors[], older|null}``.

        Returns None on 404 (absent / soft-deleted / cross-tenant) — the
        caller raises its own 404.
        """
        return await self._get(f"/memories/{memory_id}/contradictions", tenant_id=tenant_id)

    async def admin_memory_stats(
        self,
        tenant_id: str | None = None,
        fleet_id: str | None = None,
    ) -> dict:
        """Admin ``{total, by_type, by_agent, by_status}`` (cross-tenant when
        ``tenant_id`` is omitted)."""
        params: dict[str, Any] = {}
        if tenant_id is not None:
            params["tenant_id"] = tenant_id
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        result = await self._get("/memories/admin-stats", **params)
        if result is None:
            raise RuntimeError("core-storage-api /memories/admin-stats returned 404")
        return result

    async def admin_list_memories(self, data: dict) -> list[dict]:
        """Admin cross-tenant memory list (NO visibility scoping).

        ``data`` carries the filter/sort/cursor params plus ``limit`` already
        widened to ``limit+1``; the caller slices + builds the next cursor.
        """
        result = await self._post("/memories/admin-list", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/admin-list returned 404")
        return result  # type: ignore[return-value]

    async def soft_delete_by_filter(self, data: dict) -> int:
        """Soft-delete every matching live memory for a tenant; returns count."""
        result = await self._post("/memories/soft-delete-by-filter", data)
        return (result or {}).get("deleted", 0)  # type: ignore[union-attr]

    async def soft_delete_by_ids(self, tenant_id: str, ids: list[str]) -> int:
        """Soft-delete live memories by id (tenant-scoped); returns count."""
        result = await self._post("/memories/soft-delete-by-ids", {"tenant_id": tenant_id, "ids": ids})
        # Every id, not only the ones this call deleted: one already deleted is
        # deleted in Neo4j too. A no-op unless NEO4J_URI is set; never raises.
        await neo4j_graph.mark_memories_deleted(tenant_id, ids)
        return (result or {}).get("deleted", 0)  # type: ignore[union-attr]

    async def list_memories_by_filters(self, data: dict) -> list[dict]:
        """Non-admin memory list WITH visibility scoping (MCP ``caura_list``).

        ``data`` carries the filter/sort/cursor params (incl. ``caller_agent_id``
        for the scope_agent visibility gate and an optional ``readable_tenant_ids``
        widening) plus ``limit`` (the desired page size). The storage service
        over-fetches ``limit+1`` internally for has_more detection; the caller
        slices to ``limit`` + builds the next cursor. Distinct from
        ``admin_list_memories`` (NO visibility scoping).
        """
        result = await self._post("/memories/list", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/list returned 404")
        return result  # type: ignore[return-value]

    async def memory_field_signature(self, data: dict) -> dict:
        """``{count, embedded, newest, revision}`` over the rows the memory
        field would place — the field layout cache's change-detector.

        ``data`` carries ``{tenant_id, caller_agent_id?, caller_tenant_id?,
        fleet_id?, include_scope_agent?}``, the visibility arguments of
        ``list_memories_by_filters``, plus optional ``window`` (only the newest
        that many rows; adds ``more``) and ``newer_than`` (adds ``newer``).
        """
        result = await self._post("/memories/field-signature", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/field-signature returned 404")
        return result  # type: ignore[return-value]

    async def memory_field_page(self, data: dict) -> dict:
        """One keyset page of compact rows WITH embeddings for the field layout.

        ``data`` is the ``memory_field_signature`` body plus ``limit`` (<= 2000)
        and ``cursor_ts``/``cursor_id`` from the previous page's
        ``next_cursor``. Returns ``{rows, entities, next_cursor}``; each row's
        embedding is ``embedding_b64`` (base64 little-endian float32) or null.
        """
        result = await self._post("/memories/field-page", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/field-page returned 404")
        return result  # type: ignore[return-value]

    # -- saved field layouts (core-storage ``/projections``) -------------

    async def projection_claim(self, tenant_id: str, claim_token: str, lease_seconds: int) -> dict:
        """Claim the tenant's next layout fit: ``{claimed, model_version,
        fitted_at}``, the last two naming the model saved so far."""
        body = {"tenant_id": tenant_id, "claim_token": claim_token, "lease_seconds": lease_seconds}
        return await self._post("/projections/claim", body)  # type: ignore[return-value]

    async def projection_release(self, tenant_id: str, claim_token: str) -> bool:
        """Give up a claim without saving a model."""
        result = await self._post(
            "/projections/release", {"tenant_id": tenant_id, "claim_token": claim_token}
        )
        return bool(result.get("released"))  # type: ignore[union-attr]

    async def projection_model_get(self, tenant_id: str) -> dict:
        """The tenant's saved model and whether a fit is running; every model
        field is null for a tenant never fitted."""
        result = await self._get(f"/projections/model/{_path_segment(tenant_id)}")
        if result is None:
            raise RuntimeError("core-storage-api /projections/model returned 404")
        return result

    async def projection_model_save(
        self,
        tenant_id: str,
        claim_token: str,
        *,
        model_version: str,
        kind: str,
        dim: int,
        n_fit: int,
        params: bytes,
    ) -> bool:
        """Save a fit. False when ``claim_token`` no longer holds the claim."""
        resp = await self._put(
            "/projections/model",
            {
                "tenant_id": tenant_id,
                "claim_token": claim_token,
                "model_version": model_version,
                "kind": kind,
                "dim": dim,
                "n_fit": n_fit,
                "params_b64": base64.b64encode(params).decode("ascii"),
            },
        )
        if resp.status_code == 409:
            return False
        resp.raise_for_status()
        return True

    async def projection_positions_save(
        self, tenant_id: str, model_version: str, items: list[dict], claim_token: str | None = None
    ) -> int | None:
        """Save up to 2,000 ``{memory_id, x, y, cluster, row_version}``. None
        when ``model_version`` is neither the saved model's nor the live
        claim's; storage skips memories that changed since they were read."""
        body: dict[str, Any] = {"tenant_id": tenant_id, "model_version": model_version, "items": items}
        if claim_token is not None:
            body["claim_token"] = claim_token
        try:
            result = await self._post("/projections/positions", body)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 409:
                return None
            raise
        return int(result["saved"])  # type: ignore[call-overload]

    async def memory_stats_breakdown(self, data: dict) -> dict:
        """Visibility-scoped stats breakdown (MCP ``caura_stats``).

        ``data`` carries ``{tenant_id?, fleet_id?, agent_id?, memory_type?,
        status?, include_deleted?, readable_tenant_ids?}``. Returns
        ``{total, by_type, by_agent, by_status}`` plus optional ``by_tenant`` /
        ``deleted`` / ``total_including_deleted``. Distinct from
        ``admin_memory_stats`` (no scoping).
        """
        result = await self._post("/memories/stats-breakdown", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/stats-breakdown returned 404")
        return result  # type: ignore[return-value]

    async def memory_daily_durable_counts(self, data: dict) -> list[dict]:
        """Per-day durable-write counts (report activity-over-time trend)."""
        result = await self._post("/memories/daily-durable-counts", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/daily-durable-counts returned 404")
        return result  # type: ignore[return-value]

    async def memory_quality_metrics(self, data: dict) -> dict:
        """Reuse / recall quality aggregates over a scoped corpus (report Quality section).

        With ``recalled_after`` in ``data``, the result also carries
        ``corpus_total`` / ``recalled_in_window`` (the corpus without the
        ``created_after`` bound or ``outdated`` rows, and its rows recalled
        since then).
        """
        result = await self._post("/memories/quality-metrics", data, read=True)
        if result is None:
            raise RuntimeError("core-storage-api /memories/quality-metrics returned 404")
        return result  # type: ignore[return-value]

    async def soft_delete_by_run(
        self,
        tenant_id: str,
        run_id: str,
        *,
        metadata_source: str = "ingest",
    ) -> int:
        """Soft-delete live memories tagged with ``run_id`` AND
        ``metadata.source = metadata_source``; returns count."""
        result = await self._post(
            "/memories/soft-delete-by-run",
            {"tenant_id": tenant_id, "run_id": run_id, "metadata_source": metadata_source},
        )
        return (result or {}).get("deleted", 0)  # type: ignore[union-attr]

    async def redistribute_memories(
        self,
        tenant_id: str,
        memory_ids: list[str],
        target_agent_id: str,
    ) -> dict:
        """Bulk-reassign memories in ONE storage transaction.

        Returns ``{moved, promoted, skipped, from_agents[], not_found[]}``.
        """
        result = await self._post(
            "/memories/redistribute",
            {"tenant_id": tenant_id, "memory_ids": memory_ids, "target_agent_id": target_agent_id},
        )
        if result is None:
            raise RuntimeError("core-storage-api /memories/redistribute returned 404")
        return result  # type: ignore[return-value]

    # =====================================================================
    # Recall logging + capability usage (Fix 2 final cleanup — the last
    # core-api direct-DB writes, now routed through storage). All three are
    # fire-and-forget background writes, so ``read=False`` (writer fleet).
    # Payloads MUST be JSON-safe: ``_post`` does NOT auto-encode UUIDs /
    # datetimes, so callers stringify UUIDs + ISO-format datetimes first.
    # =====================================================================

    async def increment_recall(self, memory_ids: list[str], *, tenant_id: str) -> int:
        """Bump ``recall_count`` + ``last_recalled_at`` for memories by id.

        ``memory_ids`` must already be stringified (the storage endpoint
        re-parses each as a UUID). ``tenant_id`` binds the update to the
        caller's tenant. Returns the rows-updated count.
        """
        result = await self._post(
            "/memories/increment-recall",
            {"tenant_id": tenant_id, "memory_ids": memory_ids},
        )
        return result.get("updated", 0)  # type: ignore[union-attr]

    async def log_recall(self, event: dict, candidates: list[dict]) -> str:
        """Persist one ``recall_event`` + its ``recall_candidate`` rows, ONE txn.

        ``event`` + every ``candidate`` dict must be JSON-safe — stringify
        UUIDs (e.g. ``candidate["memory_id"]``) and ISO-format any datetimes
        BEFORE calling. Returns the new ``recall_event.id`` as a string.
        """
        result = await self._post("/memories/recall-log", {"event": event, "candidates": candidates})
        return result["recall_event_id"]  # type: ignore[index,return-value]

    async def flush_capability_usage(self, rows: list[dict]) -> int:
        """Bulk-append adoption-counter rows to ``capability_usage``.

        Cross-tenant by design (each row carries its own ``tenant_id``); the
        endpoint applies no per-tenant scoping. ``ts_bucket`` must be an ISO
        string (JSON has no datetime). Returns the rows-inserted count.
        """
        result = await self._post("/capability-usage", {"rows": rows})
        return result.get("inserted", 0)  # type: ignore[union-attr]

    async def flush_usage(self, batch: dict) -> dict:
        """Send one usage-metering batch (``common.usage.UsageAggregator``), a flush per tenant.

        Storage binds each flush to one tenant (``per_tenant``). Each part is
        idempotent by its derived ``batch_id`` — storage claims it once
        (migration 066) — so the batch is safe to retry on any failure, unlike
        ``increment_tenant_usage``. Returns how many parts were newly applied.
        """
        applied = 0
        for tenant_id, part in per_tenant(batch):
            result = await self._post(
                f"/usage/flush?tenant_id={quote(tenant_id, safe='')}", part, idempotent=True
            )
            applied += bool((result or {}).get("applied"))  # type: ignore[union-attr]
        return {"applied": applied}

    async def query_usage(self, tenant_id: str, body: dict) -> dict:
        """One tenant's usage totals: ``{"model_calls": [...], "savings": [...]}``."""
        result = await self._post(
            f"/usage/query?tenant_id={quote(tenant_id, safe='')}", body, read=True, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def value_touch_sessions(self, tenant_id: str, rows: list[dict]) -> dict:
        """Agent sessions seen in one tenant (value metering, migration 067). Additive."""
        result = await self._post(
            f"/value/sessions?tenant_id={quote(tenant_id, safe='')}", {"sessions": rows}
        )
        return result or {}  # type: ignore[return-value]

    async def value_record_origin(self, tenant_id: str, row: dict) -> dict:
        """The work behind one memory; recorded once per memory, so safe to retry."""
        result = await self._post(
            f"/value/origins?tenant_id={quote(tenant_id, safe='')}", row, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def value_record_reuse(self, tenant_id: str, body: dict) -> dict:
        """First recalls by a session of memories from other sessions; insert-or-ignore, so safe to retry."""
        result = await self._post(
            f"/value/reuse?tenant_id={quote(tenant_id, safe='')}", body, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def value_record_outcome(self, tenant_id: str, body: dict) -> dict:
        """A session's reported outcome for memories it reused; the latest wins, so safe to retry."""
        result = await self._post(
            f"/value/outcomes?tenant_id={quote(tenant_id, safe='')}", body, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def value_query(self, tenant_id: str, body: dict) -> dict:
        """One tenant's value figures."""
        result = await self._post(
            f"/value/query?tenant_id={quote(tenant_id, safe='')}", body, read=True, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def evidence_coverage(self, tenant_id: str, body: dict) -> dict:
        """One tenant's evidence coverage counts (``{"start", "end"}``)."""
        result = await self._post(
            f"/value/evidence-coverage?tenant_id={quote(tenant_id, safe='')}",
            body,
            read=True,
            idempotent=True,
        )
        return result or {}  # type: ignore[return-value]

    async def record_exposure(self, tenant_id: str, body: dict) -> int:
        """One read by one agent of some memories (migration 072); returns the rows written.

        ``body`` is ``{agent_id, memory_ids, seen_at, trace_id}``, JSON-safe.
        Not idempotent: each call adds a read to the counts, so it is not
        retried after an ambiguous failure.
        """
        result = await self._post(f"/memory-exposure?tenant_id={quote(tenant_id, safe='')}", body)
        return (result or {}).get("recorded", 0)  # type: ignore[union-attr]

    async def get_memory_exposure(self, tenant_id: str, memory_id: str) -> list[dict]:
        """The agents ``memory_id`` was handed to in this tenant, latest read first."""
        result = await self._get(f"/memory-exposure/{memory_id}", tenant_id=tenant_id)
        return (result or {}).get("agents", [])

    async def record_memory_correction(self, tenant_id: str, body: dict) -> dict:
        """Record one correction and the agents to tell (migration 073).

        ``body`` is :func:`common.events.correction_handlers.correction_body`.
        Idempotent on its ``event_id``, so a retry after an ambiguous failure
        returns the first record instead of writing a second.
        """
        result = await self._post(
            f"/memory-corrections?tenant_id={quote(tenant_id, safe='')}", body, idempotent=True
        )
        return result or {}  # type: ignore[return-value]

    async def get_memory_correction(self, tenant_id: str, correction_id: str) -> dict | None:
        """One correction of this tenant with its recipients; ``None`` when it is not the tenant's."""
        return await self._get(f"/memory-corrections/{correction_id}", tenant_id=tenant_id)

    async def list_memory_corrections(self, tenant_id: str, memory_id: str, *, limit: int = 20) -> list[dict]:
        """The memory's corrections in this tenant, newest first, each with its recipients."""
        result = await self._get(
            f"/memory-corrections/by-memory/{memory_id}", tenant_id=tenant_id, limit=limit
        )
        return (result or {}).get("corrections", [])

    async def begin_correction_send(self, tenant_id: str, correction_id: str, *, sent_by: str) -> dict | None:
        """Move a ``preview`` correction to ``sending`` (migration 074); the record, ``None`` when not the tenant's.

        Idempotent: a correction past ``preview`` comes back unchanged.
        """
        return await self._post_optional(
            f"/memory-corrections/{correction_id}/send?tenant_id={quote(tenant_id, safe='')}",
            {"sent_by": sent_by},
            retry=with_retry,
        )

    async def apply_correction_states(
        self,
        tenant_id: str,
        correction_id: str,
        *,
        recipients: list[dict],
        status: str | None = None,
        bus_checked_at: str | None = None,
    ) -> dict | None:
        """Write each recipient's delivery state and the correction's status; the record.

        Each write sets the recipient's whole state, so a retry writes the same
        thing again.
        """
        return await self._post_optional(
            f"/memory-corrections/{correction_id}/states?tenant_id={quote(tenant_id, safe='')}",
            {"recipients": recipients, "status": status, "bus_checked_at": bus_checked_at},
            retry=with_retry,
        )

    async def confirm_correction(self, tenant_id: str, correction_id: str, *, agent_id: str) -> dict | None:
        """``agent_id`` confirms its notice; the record, ``None`` when it is not a recipient."""
        return await self._post_optional(
            f"/memory-corrections/{correction_id}/confirm?tenant_id={quote(tenant_id, safe='')}",
            {"agent_id": agent_id},
            retry=with_retry,
        )

    async def list_correction_notices(self, tenant_id: str, agent_id: str, *, limit: int = 3) -> list[dict]:
        """Corrections ``agent_id`` still has to hear about on its next recall (CP-13), newest first."""
        result = await self._get(
            "/memory-corrections/notices", tenant_id=tenant_id, agent_id=agent_id, limit=limit
        )
        return (result or {}).get("notices", [])

    async def mark_correction_notices_delivered(
        self, tenant_id: str, agent_id: str, correction_ids: list[str]
    ) -> int:
        """A recall handed ``agent_id`` these notices: ``delivered`` once (CP-13); the rows changed.

        Idempotent (only rows not yet notified move), so a retry is safe.
        """
        result = await self._post(
            f"/memory-corrections/notices/delivered?tenant_id={quote(tenant_id, safe='')}",
            {"agent_id": agent_id, "correction_ids": correction_ids},
            idempotent=True,
        )
        return (result or {}).get("delivered", 0)  # type: ignore[union-attr]

    async def record_baton_recipients(
        self,
        tenant_id: str,
        baton_id: str,
        *,
        from_agent: str,
        goal: str,
        created_at: str,
        recipients: list[dict],
    ) -> int:
        """The bus sent a handoff baton to ``recipients`` (``{agent_id, message_id}``); the new rows.

        Called by the bus (enterprise, in the core-api process) after a baton
        send. Idempotent: a retried send keeps the rows and states it wrote.
        """
        result = await self._post(
            f"/batons/{baton_id}/recipients?tenant_id={quote(tenant_id, safe='')}",
            {"from_agent": from_agent, "goal": goal, "created_at": created_at, "recipients": recipients},
            idempotent=True,
        )
        return (result or {}).get("recorded", 0)  # type: ignore[union-attr]

    async def list_baton_recipients(self, tenant_id: str, baton_id: str) -> list[dict]:
        """One baton's receiver rows (``agent_id, from_agent, state, accepted_at, accepted_via``).

        For the bus's status read, and for checking who may tag a memory with the baton.
        """
        result = await self._get(f"/batons/{baton_id}/recipients", tenant_id=tenant_id)
        return (result or {}).get("recipients", [])

    async def list_baton_notices(self, tenant_id: str, agent_id: str, *, limit: int = 2) -> list[dict]:
        """Handoff batons still waiting on ``agent_id`` (not accepted, < 7 days), newest first."""
        result = await self._get("/batons/notices", tenant_id=tenant_id, agent_id=agent_id, limit=limit)
        return (result or {}).get("notices", [])

    async def accept_baton(
        self, tenant_id: str, baton_id: str, *, agent_id: str, via: str = "recall", state: str = "accepted"
    ) -> dict | None:
        """``agent_id`` took the baton up; its row, ``None`` when it is not a receiver."""
        return await self._post_optional(
            f"/batons/{baton_id}/accept?tenant_id={quote(tenant_id, safe='')}",
            {"agent_id": agent_id, "via": via, "state": state},
            retry=with_retry,
        )

    async def mark_baton_notices_checked(self, tenant_id: str, agent_id: str, baton_ids: list[str]) -> int:
        """core-api just read the bus state of these rows; the rows changed."""
        result = await self._post(
            f"/batons/notices/checked?tenant_id={quote(tenant_id, safe='')}",
            {"agent_id": agent_id, "baton_ids": baton_ids},
            idempotent=True,
        )
        return (result or {}).get("checked", 0)  # type: ignore[union-attr]

    async def increment_tenant_usage(self, rows: list[dict]) -> int:
        """ADD to per-tenant, per-period counters in ``tenant_usage_counters``.

        Cross-tenant by design (each row carries its own ``tenant_id``).
        ``period_start`` must be an ISO string. Additive and applied in the
        database, so concurrent core-api instances metering one tenant all
        land — unlike ``flush_capability_usage``, which appends rows for
        consumers to SUM. Returns the rows-touched count.
        """
        result = await self._post("/tenant-usage/increment", {"rows": rows})
        return result.get("updated", 0)  # type: ignore[union-attr]

    # =====================================================================
    # Entities
    # =====================================================================

    async def create_entity(self, data: dict) -> dict:
        return await self._post("/entities", data)  # type: ignore[return-value]

    async def get_entity(
        self, entity_id: str, tenant_id: str, reader: dict | None = None, *, read: bool = True
    ) -> dict | None:
        # Same contract as ``get_memory``: the row is addressed by a bare UUID,
        # so the tenant has to travel with it or storage has no predicate. An
        # agent ``reader`` (``entity_reader_scope``) gets ``None`` for an entity
        # the list hides from it. ``read=False`` routes to the WRITER, for a
        # read-your-write of an entity this request just upserted.
        return await self._get(
            f"/entities/{entity_id}", read=read, tenant_id=tenant_id, **_entity_reader_params(reader)
        )

    async def get_entities_by_ids(self, entity_ids: list[str], tenant_id: str) -> dict:
        """Batch form of ``get_entity``: ``{entity_id: row}`` for one tenant.

        Ids the tenant does not own (or that do not exist) are simply absent
        from the mapping — the batch analogue of ``get_entity``'s ``None``,
        and the same "filter, not reject" contract
        ``get_entity_links_for_memories`` already has. Callers MUST treat a
        missing key as "no such entity", never as a failure.

        ``read=True``: this is a read, and it pairs with ``get_entity``, which
        has always gone to the read replica.
        """
        return await self._post(  # type: ignore[return-value]
            "/entities/by-ids",
            {"entity_ids": entity_ids, "tenant_id": tenant_id},
            read=True,
        )

    async def update_entity(self, entity_id: str, tenant_id: str, data: dict) -> dict | None:
        # Same contract as ``update_memory`` above, for the same reason.
        # The explicit arg wins over any ``tenant_id`` in ``data``.
        return await self._patch(f"/entities/{entity_id}", {**data, "tenant_id": tenant_id})

    async def merge_entity(
        self,
        entity_id: str,
        tenant_id: str,
        attributes: dict,
        name_embedding: list[float] | None = None,
    ) -> dict | None:
        """Merge an upsert's attributes into an existing entity (L-46).

        Storage merges under a row lock and returns the merged row, read from
        the writer: a key ``attributes`` names takes its value, every other
        stored key stays, ``_aliases`` is the union, and ``name_embedding`` only
        fills a row that has none. ``None`` when the entity is gone or is
        another tenant's. ``update_entity`` is the replacing edit.
        """
        body: dict[str, Any] = {"tenant_id": tenant_id, "attributes": attributes}
        if name_embedding is not None:
            body["name_embedding"] = name_embedding
        return await self._post_optional(f"/entities/{entity_id}/merge", body)

    async def find_exact_entity(
        self,
        tenant_id: str,
        name: str,
        fleet_id: str | None = None,
        entity_type: str | None = None,
    ) -> dict | None:
        params: dict[str, Any] = {"tenant_id": tenant_id, "name": name}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if entity_type is not None:
            params["entity_type"] = entity_type
        return await self._get("/entities/exact", **params)

    async def find_by_embedding_similarity(
        self,
        tenant_id: str,
        embedding: list[float],
        limit: int = 3,
        entity_type: str | None = None,
        fleet_id: str | None = None,
    ) -> list[dict]:
        payload: dict[str, Any] = {
            "tenant_id": tenant_id,
            "name_embedding": embedding,
            "limit": limit,
        }
        if entity_type is not None:
            payload["entity_type"] = entity_type
        if fleet_id is not None:
            payload["fleet_id"] = fleet_id
        return await self._post(  # type: ignore[return-value]
            "/entities/embedding-similarity",
            payload,
        )

    async def bulk_upsert_entities(self, items: list[dict]) -> list[dict]:
        """Apply many entity create / update operations in one round-trip.

        Companion to ``bulk_resolve_entities``. Per-item shape and
        response semantics documented at ``/entities/bulk-upsert``.
        """
        return await self._post(  # type: ignore[return-value]
            "/entities/bulk-upsert", {"items": items}
        )

    async def bulk_resolve_entities(
        self,
        tenant_id: str,
        items: list[dict],
        threshold: float,
        candidate_limit: int = 3,
    ) -> list[dict | None]:
        """Resolve many entities in one round-trip. See
        ``/entities/bulk-resolve`` for the per-item payload + response
        shape. The caller computes attribute merges from the response
        and follows up with ``bulk_upsert_entities``."""
        payload: dict[str, Any] = {
            "tenant_id": tenant_id,
            "items": items,
            "threshold": threshold,
            "candidate_limit": candidate_limit,
        }
        return await self._post(  # type: ignore[return-value]
            "/entities/bulk-resolve", payload, read=True
        )

    async def fts_search_entities(self, data: dict) -> list[str]:
        return await self._post("/entities/fts-search", data, read=True)  # type: ignore[return-value]

    async def expand_graph(self, data: dict) -> dict:
        return await self._post("/entities/expand-graph", data, read=True)  # type: ignore[return-value]

    async def get_full_graph(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        reader: dict | None = None,
        limit: int | None = None,
    ) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id, **_entity_reader_params(reader)}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if limit is not None:
            params["limit"] = limit
        return await self._get("/entities/full-graph", **params) or {}

    async def list_entities(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        entity_type: str | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
        reader: dict | None = None,
    ) -> list[dict]:
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "limit": limit,
            "offset": offset,
            **_entity_reader_params(reader),
        }
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if entity_type is not None:
            params["entity_type"] = entity_type
        if search is not None:
            params["search"] = search
        return await self._get_list("/entities", **params)

    async def count_memories_per_entity(
        self,
        tenant_id: str,
        entity_ids: list[str],
        reader: dict | None = None,
    ) -> dict:
        return await self._post(  # type: ignore[return-value]
            "/entities/count-memories",
            {"tenant_id": tenant_id, "entity_ids": entity_ids, **(reader or {})},
            read=True,
        )

    async def get_entity_with_linked_memories(
        self, entity_id: str, tenant_id: str, reader: dict | None = None
    ) -> dict | None:
        return await self._get(
            f"/entities/{entity_id}/with-memories", tenant_id=tenant_id, **_entity_reader_params(reader)
        )

    async def get_outgoing_relations(self, entity_id: str, tenant_id: str) -> list[dict]:
        # ``tenant_id`` was optional here and storage fell back to the addressed
        # row's own tenant when it was omitted, so the optionality was the hole.
        return await self._get_list(f"/entities/{entity_id}/relations", tenant_id=tenant_id)

    async def create_relation(self, data: dict) -> dict:
        return await self._post("/entities/relations", data)  # type: ignore[return-value]

    async def bulk_upsert_entity_links(self, tenant_id: str, items: list[dict]) -> list[dict]:
        """Idempotently create many memory→entity links in one round-trip.

        Per-item: ``{"input_idx", "memory_id", "entity_id", "role"}``.
        Response aligned to input with ``{"input_idx", "memory_id",
        "entity_id", "role", "created": bool}``. ``created=False`` means
        the link already existed (its prior role preserved).

        ``tenant_id`` binds every item on both ends. An item naming a memory or
        entity outside it comes back as ``error="fk_violation"`` — the same
        answer as an endpoint that does not exist, deliberately.
        """
        return await self._post(  # type: ignore[return-value]
            "/entities/links/bulk", {"tenant_id": tenant_id, "items": items}
        )

    async def get_memory_ids_by_entity_ids(
        self,
        entity_ids: list[str],
        tenant_id: str,
    ) -> list[dict]:
        # The returned memory ids get fetched next, so an unscoped call handed
        # this caller other tenants' rows to look up. Storage restricts each
        # link to rows with both ends in ``tenant_id``.
        #
        # ``read=True``, as the entity FTS and graph expansion beside it on
        # the search path: it reads links earlier requests wrote, never its
        # own, and sent to the writer it put a primary transaction on every
        # entity-shaped search (L-190).
        result = await self._post(
            "/entities/memory-ids-by-entity-ids",
            {"entity_ids": entity_ids, "tenant_id": tenant_id},
            read=True,
        )
        return result  # type: ignore[return-value]

    async def find_orphaned_entities(self, tenant_id: str, fleet_id: str | None = None) -> list[dict]:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get_list("/entities/orphaned", **params)

    async def find_broken_entity_links(self, tenant_id: str, fleet_id: str | None = None) -> list[dict]:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get_list("/entities/broken-links", **params)

    # ---------------------------------------------------------------------
    # Entity-linking pipeline (Fix 2 Ph6) — thin wrappers over the coarse
    # run-op endpoints that fold each entity-linking step into one atomic
    # storage txn. The 4 pipeline steps call these instead of holding a
    # direct DB session; tuning constants are passed from ``core_api.constants``.
    # ---------------------------------------------------------------------

    async def resolve_entities(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        threshold: float,
        candidate_limit: int,
    ) -> dict:
        """Merge duplicate entities (full resolve step, ONE atomic txn with a
        SAVEPOINT per dupe). Returns ``{merge_count, clusters, cluster_errors,
        merged_entity_ids}`` (or ``{error, cluster_errors}`` when every cluster
        failed)."""
        return await self._post(  # type: ignore[return-value]
            "/entities/resolve",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "batch_size": batch_size,
                "threshold": threshold,
                "candidate_limit": candidate_limit,
            },
            read=False,
        )

    async def discover_cross_links(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        threshold: float,
        text_verify: bool,
        target_memory_ids: list | None = None,
    ) -> dict:
        """Link under-connected memories to similar entities (targeted when
        ``target_memory_ids`` is non-empty, else batch). Returns
        ``{links_created}``."""
        return await self._post(  # type: ignore[return-value]
            "/entities/discover-cross-links",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "batch_size": batch_size,
                "threshold": threshold,
                "text_verify": text_verify,
                "target_memory_ids": [str(mid) for mid in target_memory_ids] if target_memory_ids else None,
            },
            read=False,
        )

    async def infer_relations(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        min_cooccurrence: int,
        reinforce_delta: float,
        max_relation_weight: float,
    ) -> dict:
        """Infer 'related_to' relations from co-occurrence (ONE atomic txn).
        Returns ``{relations_created, relations_reinforced}``."""
        return await self._post(  # type: ignore[return-value]
            "/entities/infer-relations",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "batch_size": batch_size,
                "min_cooccurrence": min_cooccurrence,
                "reinforce_delta": reinforce_delta,
                "max_relation_weight": max_relation_weight,
            },
            read=False,
        )

    async def list_null_embedding_entities(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        batch_size: int,
        after_id: str | None = None,
    ) -> list[dict]:
        """Entities needing a name embedding (read half of backfill). Returns a
        list of ``{id, canonical_name}`` dicts for the core-api LLM embed loop,
        ordered by id and resuming after ``after_id`` (L-174)."""
        body: dict[str, Any] = {"tenant_id": tenant_id, "fleet_id": fleet_id, "batch_size": batch_size}
        if after_id is not None:
            body["after_id"] = after_id
        resp = await self._post("/entities/list-null-embeddings", body, read=True)
        return resp["rows"]  # type: ignore[index,return-value]

    async def set_entity_embeddings(
        self,
        *,
        tenant_id: str,
        updates: list[dict],
    ) -> int:
        """Write back computed name embeddings (write half of backfill, ONE
        atomic txn). ``updates`` is ``[{id, embedding:[float,...]}, ...]``.
        Returns the count written."""
        resp = await self._post(
            "/entities/set-embeddings",
            {"tenant_id": tenant_id, "updates": updates},
            read=False,
        )
        return resp["backfill_count"]  # type: ignore[index,return-value]

    # =====================================================================
    # Agents
    # =====================================================================

    async def create_or_update_agent(self, data: dict) -> dict:
        return await self._post("/agents", data)  # type: ignore[return-value]

    async def get_agent(self, agent_id: str, tenant_id: str, *, read: bool = True) -> dict | None:
        """Fetch an agent. ``read=False`` forces the PRIMARY.

        Use it for a re-fetch that follows a write to the same row, and for a
        read whose value is merged back into one. Both were being served from
        the reader: the re-fetches in ``patch_agent_tune`` and
        ``update_trust_level`` would return the agent as it was BEFORE the
        update they exist to report, so a PATCH would answer with the value it
        had just replaced and look like it had not applied.

        The default stays ``True``. Most callers here are plain lookups — trust
        gates, fleet resolution, 404 checks — and sending those to the primary
        would give up the read split entirely to fix four call sites.

        An id with a ``/`` cannot be addressed (see ``_agent_path``), so it
        finds nothing here rather than routing to a sub-resource such as
        ``/fleet`` and failing there.
        """
        if "/" in agent_id:
            return None
        return await self._get(_agent_path(agent_id), read=read, tenant_id=tenant_id)

    async def list_agents(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict]:
        """Every agent of the tenant, newest first, or one page with ``limit``."""
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if limit is not None:
            params["limit"] = limit
            params["offset"] = offset
        return await self._get_list("/agents", **params)

    async def update_trust_level(self, agent_id: str, data: dict) -> dict | None:
        return await self._patch(f"{_agent_path(agent_id)}/trust-level", data)

    async def update_search_profile(
        self,
        agent_id: str,
        tenant_id: str,
        search_profile: dict,
    ) -> dict | None:
        return await self._patch(
            f"{_agent_path(agent_id)}/search-profile",
            {"tenant_id": tenant_id, "search_profile": search_profile},
        )

    async def reset_search_profile(
        self,
        agent_id: str,
        tenant_id: str,
    ) -> dict | None:
        return await self._post_optional(
            f"{_agent_path(agent_id)}/search-profile/reset",
            {"tenant_id": tenant_id},
        )

    async def backfill_from_memories(self, tenant_id: str) -> dict:
        return await self._post(  # type: ignore[return-value]
            "/agents/backfill-from-memories",
            {"tenant_id": tenant_id},
        )

    async def update_agent_fleet(self, agent_id: str, data: dict) -> dict | None:
        return await self._patch(f"{_agent_path(agent_id)}/fleet", data)

    async def delete_agent(self, agent_id: str, tenant_id: str) -> bool:
        return await self._delete(_agent_path(agent_id), tenant_id=tenant_id)

    # =====================================================================
    # Documents
    # =====================================================================

    async def upsert_document(
        self,
        data: dict,
        *,
        expected_status: Sequence[str | None] | None = None,
        expected_content_hash: str | None = None,
        expected_updated_at: str | None = None,
    ) -> dict:
        """Write a whole document.

        ``expected_status`` (L-24) lists the ``data.status`` values the stored
        document may hold for the write to land, ``None`` among them meaning it
        may not exist yet. Otherwise storage writes nothing and this raises
        ``DocumentStatusChangedError``. Optional content-hash and storage
        timestamp predicates bind review writes to an existing version; a
        mismatch also writes nothing. Without predicates the write replaces
        whatever is stored.
        """
        body = dict(data)
        if expected_status is not None:
            body["expected_status"] = list(expected_status)
        if expected_content_hash is not None:
            body["expected_content_hash"] = expected_content_hash
        if expected_updated_at is not None:
            body["expected_updated_at"] = expected_updated_at
        try:
            return await self._post("/documents", body)  # type: ignore[return-value]
        except httpx.HTTPStatusError as exc:
            if (changed := _storage_document_status_changed(exc.response)) is not None:
                raise changed from exc
            raise

    async def upsert_document_xmax(self, data: dict) -> dict:
        return await self._post("/documents/upsert-xmax", data, read=False)  # type: ignore[return-value]

    async def list_document_collections(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
    ) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if readable_tenant_ids is not None:
            params["readable_tenant_ids"] = readable_tenant_ids
        result = await self._get("/documents/collections", read=True, **params)
        if result is None:
            # _get returns None only on 404 — i.e. the endpoint is missing
            # (version skew / undeployed). Surface it instead of masking it as
            # an empty collection list with `or {}`.
            raise RuntimeError("GET /documents/collections returned 404 — core-storage-api version skew?")
        return result

    async def search_documents_vector(self, data: dict) -> list[dict]:
        return await self._post("/documents/search", data, read=True)  # type: ignore[return-value]

    async def get_document(
        self,
        tenant_id: str,
        collection: str,
        doc_id: str,
        *,
        read: bool = True,
        readable_tenant_ids: list[str] | None = None,
    ) -> dict | None:
        # read=False forces the primary — use it for read-after-write re-fetches
        # (e.g. immediately after an upsert) so replication lag can't yield None.
        # ``readable_tenant_ids`` widens the tenant predicate to ANY($readable)
        # for cross-tenant credentials (omit ⇒ home-tenant only).
        # M-14: both names travel in the body. In the path, a ``/`` in the
        # collection, a ``?``, ``#``, ``%XX`` or dot segment in either, reached
        # a different document or route, and storage decodes the path before
        # routing it, so escaping cannot fix the ``/``.
        body: dict[str, Any] = {"tenant_id": tenant_id, "collection": collection, "doc_id": doc_id}
        if readable_tenant_ids is not None:
            body["readable_tenant_ids"] = readable_tenant_ids
        return await self._post_optional("/documents/get", body, read=read, retry=_read_retry)

    async def count_unindexed_documents(self, data: dict) -> int:
        """Documents in scope that vector search cannot see (ax-0917-h-08)."""
        result = await self._post("/documents/count-unindexed", data, read=True)
        return int((result or {}).get("count", 0))  # type: ignore[union-attr]

    async def document_count_in_collection(
        self,
        tenant_id: str,
        collection: str,
        *,
        status: str | None = None,
        fleet_id: str | None = None,
        readable_tenant_ids: list[str] | None = None,
    ) -> int:
        """Count docs in one collection, optionally filtered by
        ``data->>'status'``. Backs the MCP skills active-only count."""
        params: dict[str, Any] = {"tenant_id": tenant_id, "collection": collection}
        if status is not None:
            params["status"] = status
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if readable_tenant_ids is not None:
            params["readable_tenant_ids"] = readable_tenant_ids
        result = await self._get("/documents/collection-count", read=True, **params)
        return (result or {}).get("count", 0)

    async def query_documents(self, data: dict, *, read: bool = True) -> list[dict]:
        """Filtered document query. Replica by default.

        ``read=False`` forces the PRIMARY, for a caller that queries rows it
        wrote earlier in the same request — on the replica those rows may not
        have arrived yet, and the query returns a short list rather than an
        error, so the miss is silent. Default is unchanged, so every existing
        caller keeps reading the replica.
        """
        return await self._post("/documents/query", data, read=read)  # type: ignore[return-value]

    async def update_document_status(
        self,
        *,
        tenant_id: str,
        collection: str,
        doc_id: str,
        new_status: str,
        expected_status: str,
    ) -> dict | None:
        """Conditional (CAS) status flip on a document's ``data`` jsonb.

        Returns ``{"updated": True, "doc_id": ...}`` when the row still
        carried ``expected_status`` and was flipped; returns ``None`` when the
        storage route 404s (CAS miss — a concurrent writer transitioned the
        row, or it never existed). The caller raises ``AlreadyTransitionedError``
        on ``None``. ``read=False`` (writer) — this is a write on the primary.
        """
        return await self._post_optional(
            "/documents/update-status",
            {
                "tenant_id": tenant_id,
                "collection": collection,
                "doc_id": doc_id,
                "new_status": new_status,
                "expected_status": expected_status,
            },
            read=False,
        )

    async def list_documents(
        self,
        tenant_id: str,
        collection: str,
        fleet_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        # Body-addressed, as ``get_document`` is (M-14).
        body: dict[str, Any] = {
            "tenant_id": tenant_id,
            "collection": collection,
            "limit": limit,
            "offset": offset,
        }
        if fleet_id is not None:
            body["fleet_id"] = fleet_id
        docs = await self._post_optional("/documents/list", body, read=True, retry=_read_retry)
        return docs or []  # type: ignore[return-value]

    async def delete_document(
        self,
        tenant_id: str,
        collection: str,
        doc_id: str,
        *,
        require_status: str | None = None,
    ) -> bool:
        # ``require_status`` folds a ``data->>'status' = :status`` guard into the
        # DELETE atomically (the MCP skills active-only gate): a non-matching /
        # missing row deletes nothing and returns False, indistinguishable from
        # a missing one. Home-tenant scoped (deletes never span readable tenants).
        # Body-addressed, as ``get_document`` is (M-14), with the DELETE retry
        # policy: a replay after a committed delete 404s, as a DELETE's does.
        body: dict[str, Any] = {"tenant_id": tenant_id, "collection": collection, "doc_id": doc_id}
        if require_status is not None:
            body["require_status"] = require_status
        return await self._post_optional("/documents/delete", body, retry=with_retry) is not None

    # =====================================================================
    # Skill factory pipeline (Fix 2 Ph5a)
    # =====================================================================
    #
    # Forge poison memory, session-trace upsert, and the bespoke
    # memory-window / outcome-signal analytic reads. Reads route to the
    # replica (post-commit analytic queries — replica lag is harmless);
    # writes hit the primary. Each takes an explicit tenant_id (+ fleet /
    # window / params) — there are no RLS GUCs server-side.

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
        """Insert one ``forge_rejected_fingerprints`` row; return its id."""
        payload: dict[str, Any] = {
            "tenant_id": tenant_id,
            "fleet_id": fleet_id,
            "cluster_fingerprint": cluster_fingerprint,
            "rejected_by_agent": rejected_by_agent,
            "cooloff_days": cooloff_days,
            "reason": reason,
        }
        result = await self._post("/forge/rejected-fingerprints", payload)
        return result["id"]  # type: ignore[index,call-overload]

    async def forge_is_fingerprint_poisoned(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        cluster_fingerprint: str,
    ) -> bool:
        """True iff a live cooloff row exists for this (tenant, fleet, fp)."""
        result = await self._post(
            "/forge/rejected-fingerprints/check",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "cluster_fingerprint": cluster_fingerprint,
            },
            read=True,
        )
        return bool(result.get("poisoned"))  # type: ignore[union-attr]

    async def upsert_session_traces(self, *, tenant_id: str, traces: list[dict]) -> None:
        """Batch-upsert ``session_traces`` rows (ON CONFLICT keyed by
        tenant/run/agent). ``tenant_id`` scopes every row server-side."""
        await self._post(
            "/session-traces/upsert",
            {"tenant_id": tenant_id, "traces": traces},
        )

    async def session_memories_in_window(
        self,
        *,
        tenant_id: str,
        fleet_id: str | None,
        window_start: datetime,
        window_end: datetime,
    ) -> list[dict]:
        """Run-scoped memories in the window for trace enumeration."""
        return await self._post(  # type: ignore[return-value]
            "/session-traces/memories-window",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
            },
            read=True,
        )

    async def session_trace_entity_links(self, *, tenant_id: str, memory_ids: list[str]) -> list[dict]:
        """``(memory_id, entity_id)`` pairs for a batch of memory ids."""
        return await self._post(  # type: ignore[return-value]
            "/session-traces/entity-links",
            {"tenant_id": tenant_id, "memory_ids": memory_ids},
            read=True,
        )

    async def forge_memory_content_by_ids(self, *, tenant_id: str, memory_ids: list[str]) -> list[dict]:
        """Bulk ``(id, content)`` by memory id for the forge memory fetcher."""
        return await self._post(  # type: ignore[return-value]
            "/forge/memories-content",
            {"tenant_id": tenant_id, "memory_ids": memory_ids},
            read=True,
        )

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
        return await self._post(  # type: ignore[return-value]
            "/outcome-signals/contradictions",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "contradicted_statuses": contradicted_statuses,
                "run_id": run_id,
                "agent_id": agent_id,
            },
            read=True,
        )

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
        return await self._post(  # type: ignore[return-value]
            "/outcome-signals/supersessions",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "run_id": run_id,
                "agent_id": agent_id,
            },
            read=True,
        )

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
        return await self._post(  # type: ignore[return-value]
            "/outcome-signals/cross-agent-reuse",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "threshold": threshold,
                "run_id": run_id,
                "agent_id": agent_id,
            },
            read=True,
        )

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
        return await self._post(  # type: ignore[return-value]
            "/outcome-signals/terminal-memory",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "run_id": run_id,
                "agent_id": agent_id,
            },
            read=True,
        )

    # =====================================================================
    # Insights (Fix 2 Ph5b)
    # =====================================================================
    #
    # Analytic memory reads (one per focus), the discover-sample row fetch
    # (embedding included; numpy k-means stays client-side), the
    # supersede/restore priors writes, and the lifecycle activity gate. The 6
    # reads + the gate route to the replica (post-commit analytics — replica
    # lag is harmless); the two priors writes hit the primary. Each takes an
    # explicit tenant_id (+ scope params) — there are no RLS GUCs server-side.
    # ``max_memories`` / ``sample_size`` forward the core-api tuning constants
    # so they stay the single source of truth here.

    async def insights_query_contradictions(
        self, *, tenant_id: str, fleet_id: str | None, agent_id: str, scope: str, max_memories: int
    ) -> list[dict]:
        return await self._post(  # type: ignore[return-value]
            "/insights/contradictions",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "max_memories": max_memories,
            },
            read=True,
        )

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
        """``window_start`` bounds the title-dedup scan (see
        ``INSIGHTS_FAILURES_WINDOW_DAYS``); ``None`` keeps the legacy
        unbounded read."""
        return await self._post(  # type: ignore[return-value]
            "/insights/failures",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "max_memories": max_memories,
                "window_start": window_start.isoformat() if window_start else None,
            },
            read=True,
        )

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
        """``window_start`` bounds the title-dedup scan (see
        ``INSIGHTS_STALE_WINDOW_DAYS`` — wider than the 30-day age threshold
        rows must exceed to qualify); ``None`` keeps the legacy unbounded
        read."""
        return await self._post(  # type: ignore[return-value]
            "/insights/stale",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "thirty_days_ago": thirty_days_ago.isoformat(),
                "fourteen_days_ago": fourteen_days_ago.isoformat(),
                "max_memories": max_memories,
                "window_start": window_start.isoformat() if window_start else None,
            },
            read=True,
        )

    async def insights_query_divergence(
        self, *, tenant_id: str, fleet_id: str | None, agent_id: str, scope: str, max_memories: int
    ) -> list[dict]:
        return await self._post(  # type: ignore[return-value]
            "/insights/divergence",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "max_memories": max_memories,
            },
            read=True,
        )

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
        """``window_start`` bounds the title-dedup scan to a trailing window
        (see ``INSIGHTS_PATTERNS_WINDOW_DAYS``); ``None`` keeps the legacy
        unbounded read."""
        return await self._post(  # type: ignore[return-value]
            "/insights/patterns",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "max_memories": max_memories,
                "window_start": window_start.isoformat() if window_start else None,
            },
            read=True,
        )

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

        ``window_start`` bounds + spreads the draw over a trailing window
        (see the storage router); ``None`` keeps the legacy newest-first."""
        return await self._post(  # type: ignore[return-value]
            "/insights/discover-sample",
            {
                "tenant_id": tenant_id,
                "fleet_id": fleet_id,
                "agent_id": agent_id,
                "scope": scope,
                "sample_size": sample_size,
                "window_start": window_start.isoformat() if window_start else None,
            },
            read=True,
        )

    async def insights_supersede_priors(
        self, *, tenant_id: str, agent_id: str, focus: str, scope: str, fleet_id: str | None = None
    ) -> dict:
        """Atomically select + outdate prior active insights; primary write."""
        return await self._post(  # type: ignore[return-value]
            "/insights/supersede-priors",
            {
                "tenant_id": tenant_id,
                "agent_id": agent_id,
                "focus": focus,
                "scope": scope,
                "fleet_id": fleet_id,
            },
            read=False,
        )

    async def insights_restore_priors(self, *, tenant_id: str, prior_ids: list[str]) -> dict:
        """Restore previously-outdated priors to active; primary write."""
        return await self._post(  # type: ignore[return-value]
            "/insights/restore-priors",
            {"tenant_id": tenant_id, "prior_ids": prior_ids},
            read=False,
        )

    async def crystallizer_activity_gate(self, *, tenant_id: str, fleet_id: str | None) -> dict:
        """MAX(created_at) of live memories vs the last COMPLETED sweep (A72)."""
        return await self._post(  # type: ignore[return-value]
            "/reports/activity-gate",
            {"tenant_id": tenant_id, "fleet_id": fleet_id},
            read=True,
        )

    async def insights_activity_gate(self, *, tenant_id: str, fleet_id: str | None) -> dict:
        """MAX(created_at) for non-insight vs insight memories (lifecycle gate)."""
        return await self._post(  # type: ignore[return-value]
            "/insights/activity-gate",
            {"tenant_id": tenant_id, "fleet_id": fleet_id},
            read=True,
        )

    # =====================================================================
    # Evolve (Fix 2 Ph5b, PR2)
    # =====================================================================
    #
    # The scope-filter SELECT (read → replica; the filter is a pre-write
    # visibility check and replica lag is harmless) and the atomic
    # weight-adjust + rule→outcome backfill (write → primary, ONE txn). Each
    # takes an explicit tenant_id (+ scope params) — there are no RLS GUCs
    # server-side. The dedup / UUID-parse / cap / rounding / skip-reason logic
    # stays client-side in ``evolve_service``; only the DB passes route here.

    async def evolve_filter_by_scope(
        self,
        *,
        tenant_id: str,
        caller_agent_id: str,
        fleet_id: str | None,
        scope: str,
        ids: list[str],
    ) -> list[str]:
        """Return the subset of ``ids`` the caller can touch under ``scope``."""
        resp = await self._post(
            "/evolve/filter-by-scope",
            {
                "tenant_id": tenant_id,
                "caller_agent_id": caller_agent_id,
                "fleet_id": fleet_id,
                "scope": scope,
                "ids": ids,
            },
            read=True,
        )
        return resp["allowed_ids"]  # type: ignore[index,return-value]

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
        """Clamp-adjust weights + (atomically) backfill the rule→outcome link;
        primary write, ONE transaction. ``mark_used=True`` additionally bumps
        each id's confirmed-use counter (``metadata._system.recall_used_count``,
        A41) in the same transaction — an older storage server ignores the
        unknown key, so deploy skew degrades to today's behaviour rather than
        erroring. Returns
        ``{adjustments:[{id, old_weight, new_weight}], backfilled}``."""
        return await self._post(  # type: ignore[return-value]
            "/evolve/apply-weights",
            {
                "tenant_id": tenant_id,
                "ids": ids,
                "delta": delta,
                "floor": floor,
                "cap": cap,
                "rule_id": rule_id,
                "outcome_id": outcome_id,
                "mark_used": mark_used,
            },
            read=False,
        )

    # =====================================================================
    # Keystones (CAURA-000)
    # =====================================================================
    #
    # Thin proxies over the core-storage ``/keystones`` endpoints. The
    # GET path returns a ``(rows, truncated)`` tuple so the upstream
    # caller can surface the ``X-Truncated`` header to MCP/REST clients
    # — silent truncation hides governance gaps.

    async def list_keystones(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> tuple[list[dict], bool]:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        if agent_id is not None:
            params["agent_id"] = agent_id
        headers = await self._auth_headers(read=True)

        def _do() -> Awaitable[httpx.Response]:
            return self._read_http.get(
                f"{self._read_prefix}/keystones",
                params=params,
                headers=headers,
            )

        resp = await self._execute(_do, retry=with_retry, label="GET /keystones")
        self._maybe_evict_on_auth_error(resp, read=True)
        resp.raise_for_status()
        truncated = resp.headers.get("X-Truncated", "").lower() == "true"
        return resp.json(), truncated

    async def upsert_keystone(self, data: KeystoneUpsertPayload) -> dict:
        return await self._post("/keystones", data)  # type: ignore[return-value]

    async def delete_keystone(
        self,
        tenant_id: str,
        doc_id: str,
        *,
        actor_agent_id: str | None = None,
        actor_user_id: str | None = None,
    ) -> bool:
        actor = {"actor_agent_id": actor_agent_id, "actor_user_id": actor_user_id}
        return await self._delete(
            f"/keystones/{doc_id}", tenant_id=tenant_id, **{k: v for k, v in actor.items() if v is not None}
        )

    async def list_keystone_versions(
        self,
        tenant_id: str,
        *,
        fleet_id: str | None = None,
        agent_id: str | None = None,
        limit: int,
        before: int | None = None,
    ) -> dict:
        params = {"fleet_id": fleet_id, "agent_id": agent_id, "before": before}
        return await self._get(  # type: ignore[return-value]
            "/keystones/versions",
            tenant_id=tenant_id,
            limit=limit,
            **{k: v for k, v in params.items() if v is not None},
        )

    async def get_keystone_version(
        self,
        tenant_id: str,
        version: int,
        *,
        fleet_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict | None:
        """One version; ``None`` when the tenant has no such version."""
        params = {"fleet_id": fleet_id, "agent_id": agent_id}
        return await self._get(
            f"/keystones/versions/{version}",
            tenant_id=tenant_id,
            **{k: v for k, v in params.items() if v is not None},
        )

    # =====================================================================
    # Fleet
    # =====================================================================

    async def upsert_node(self, data: dict) -> dict:
        return await self._post("/fleet/nodes", data)  # type: ignore[return-value]

    async def upsert_skill_delivery_record(self, data: dict) -> dict:
        """Publish only through the reserved approval writer, never generic upsert."""
        return await self._post(
            "/skill-delivery/records",
            {
                "tenant_id": data["tenant_id"],
                "doc_id": data["doc_id"],
                "data": data["data"],
            },
        )  # type: ignore[return-value]

    async def read_skill_delivery_records(
        self,
        *,
        tenant_id: str,
        doc_ids: list[str],
        node_id: str,
        owner_principal: str,
    ) -> list[dict]:
        """Only active catalog pointers and this receiver, from the primary."""
        records = await self._post(
            "/skill-delivery/records/read",
            {
                "tenant_id": tenant_id,
                "doc_ids": doc_ids,
                "node_id": node_id,
                "owner_principal": owner_principal,
            },
            read=False,
        )
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise RuntimeError("Invalid skill approval lookup response")
        return records

    async def get_node_binding(self, tenant_id: str, node_id: str) -> dict | None:
        """Credential binding from the primary; never authorize from a replica."""
        return await self._post_optional(
            "/fleet/nodes/get",
            {"tenant_id": tenant_id, "node_id": node_id},
            read=False,
        )

    async def list_nodes(self, tenant_id: str, fleet_id: str | None = None) -> list[dict]:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get_list("/fleet/nodes", **params)

    async def fleet_stats(self, tenant_id: str, fleet_id: str | None = None) -> dict:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id:
            params["fleet_id"] = fleet_id
        return await self._get("/fleet/stats", **params) or {}

    async def release_node(
        self, tenant_id: str, node_id: str, owner_principal: str | None = None
    ) -> dict | None:
        """Clear a node's credential binding, or move it to ``owner_principal`` (M-85).

        None if no such node.
        """
        return await self._post_optional(
            f"/fleet/nodes/{node_id}/release",
            {"tenant_id": tenant_id, "owner_principal": owner_principal},
        )

    async def claim_interview_request(self, tenant_id: str, command_id: str, node_id: str) -> bool:
        """Spend a delivered ``interview_request`` on one window (M-86). False if it admits none."""
        resp = await self._post(
            f"/fleet/commands/{command_id}/claim", {"tenant_id": tenant_id, "node_id": node_id}
        )
        return isinstance(resp, dict) and resp.get("ok") is True

    async def create_command(self, data: dict) -> dict:
        return await self._post("/fleet/commands", data)  # type: ignore[return-value]

    async def list_commands(
        self,
        tenant_id: str,
        node_name: str | None = None,
        status: str | None = None,
        command: str | None = None,
        limit: int = 50,
        node_id: str | None = None,
        owner_principal: str | None = None,
    ) -> list[dict]:
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": limit}
        if owner_principal is not None:
            # M-85 — only commands of nodes bound to this credential.
            params["owner_principal"] = owner_principal
        if node_name is not None:
            params["node_name"] = node_name
        if node_id is not None:
            # OSS 09/02 M-26 — callers holding the id (the public
            # ``GET /fleet/commands?node_id=``) no longer have to resolve it to
            # a name first; storage filters on the id either way.
            params["node_id"] = node_id
        if status is not None:
            params["status"] = status
        if command is not None:
            params["command"] = command
        return await self._get_list("/fleet/commands", **params)

    async def update_command_status(
        self,
        command_id: str,
        data: dict,
    ) -> dict | None:
        return await self._patch(f"/fleet/commands/{command_id}/status", data)

    async def get_pending_commands(
        self,
        tenant_id: str,
        node_name: str,
    ) -> list[dict]:
        return await self._get_list(
            "/fleet/commands/pending",
            tenant_id=tenant_id,
            node_name=node_name,
        )

    async def ack_commands(self, command_ids: list[str], tenant_id: str) -> dict:
        """Ack commands for one tenant. ``tenant_id`` is required, not optional.

        Storage scopes the UPDATE by it; without it the ack keyed on command
        UUIDs alone and reached other tenants' rows. Positional and
        non-defaulted so a caller cannot omit it and silently get the old
        behaviour back.
        """
        return await self._post(  # type: ignore[return-value]
            "/fleet/commands/ack",
            {"command_ids": command_ids, "tenant_id": tenant_id},
        )

    async def agent_scope_probe(self, data: dict) -> dict | None:
        """CAURA-723 — ``{has_memories, agent_registered}`` for one agent id.

        Called only after a search that came back EMPTY, so a successful
        agent-filtered search never pays for it. ``services/agent_scope``
        carries the reasoning for that ordering; note it is not free, and this
        docstring said the opposite until review caught it.

        ``read=True``: the search this explains reads the replica, so answering
        from the same replica keeps the probe's story consistent with the
        result. Reading the primary could report "has memories" for a row the
        search on the replica could not see — the one inconsistency that would
        make the warning misleading rather than merely stale.
        """
        return await self._post_optional("/memories/agent-scope-probe", data, read=True)

    async def fleet_exists(self, tenant_id: str, fleet_id: str) -> bool:
        result = await self._get(
            "/fleet/exists",
            tenant_id=tenant_id,
            fleet_id=fleet_id,
        )
        return bool(result and result.get("exists"))

    async def list_fleets(self, tenant_id: str) -> list[dict]:
        return await self._get_list("/fleet", tenant_id=tenant_id)

    async def count_nodes(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> int:
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        result = await self._get("/fleet/nodes/count", **params)
        return (result or {}).get("count", 0)

    async def fleet_nodes_summary(self, tenant_id: str, *, days: int = 7) -> dict:
        """``{"nodes_7d": int, "plugin_versions": [str]}`` for one tenant.

        Nodes whose ``last_heartbeat`` falls inside the last ``days`` days and
        the distinct raw ``plugin_version`` strings among them. Tenant-scoped
        like every other fleet read; the anonymous heartbeat fans it out over
        the active tenants (``core_api.heartbeat.payload``).
        """
        result = await self._get("/fleet/nodes/summary", tenant_id=tenant_id, days=days)
        if not isinstance(result, dict):
            return {"nodes_7d": 0, "plugin_versions": []}
        return result

    async def delete_fleet(self, tenant_id: str, fleet_id: str) -> bool:
        return await self._delete(f"/fleet/{_path_segment(fleet_id)}", tenant_id=tenant_id)

    async def fleet_in_flight_deploy(self, *, node_id: UUID, tenant_id: str, since: datetime) -> bool:
        result = await self._get(
            "/fleet/commands/in-flight-deploy",
            # primary, not replica: read-after-write deploy-dedup gate — it must see
            # a deploy command queued by a prior heartbeat, or replica lag lets a
            # duplicate through (the acked-stuck-queue storm this gate prevents).
            read=False,
            node_id=str(node_id),
            tenant_id=tenant_id,
            since=since.isoformat(),
        )
        return bool((result or {}).get("in_flight"))

    async def fleet_deploy_attempt_count(
        self, *, node_id: UUID, tenant_id: str, target_version: str, since: datetime
    ) -> int:
        result = await self._get(
            "/fleet/commands/deploy-attempt-count",
            read=False,  # primary: attempt budget must count just-queued deploys (see fleet_in_flight_deploy)
            node_id=str(node_id),
            tenant_id=tenant_id,
            target_version=target_version,
            since=since.isoformat(),
        )
        return int((result or {}).get("count", 0))

    # =====================================================================
    # Idempotency inbox
    # =====================================================================

    async def get_idempotency(
        self,
        tenant_id: str,
        idempotency_key: str,
    ) -> dict | None:
        # Read-before-write guard: if the replica lags, a retry that
        # should replay the cached response would instead re-run the
        # operation. Must hit the writer so we see the row the previous
        # attempt committed.
        return await self._get(
            "/idempotency",
            read=False,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
        )

    async def claim_idempotency(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
        expires_at: str,
    ) -> tuple[bool, dict | None]:
        """Try to claim ``(tenant_id, idempotency_key)``.

        Returns ``(True, row)`` if the caller won the race and should
        proceed with the handler. Returns ``(False, existing_row_or_None)``
        when another caller already holds the key — caller polls
        :meth:`get_idempotency` until the existing row's ``is_pending``
        flips to False. Existing row may be ``None`` if it expired
        between the conflicting INSERT and our follow-up SELECT.
        """
        headers = await self._auth_headers(read=False)

        def _do() -> Awaitable[httpx.Response]:
            return self._http.post(
                f"{self._prefix}/idempotency/claim",
                json={
                    "tenant_id": tenant_id,
                    "idempotency_key": idempotency_key,
                    "request_hash": request_hash,
                    "expires_at": expires_at,
                },
                headers=headers,
            )

        resp = await self._execute(_do, retry=with_connect_phase_retry, label="POST /idempotency/claim")
        self._maybe_evict_on_auth_error(resp, read=False)
        if resp.status_code == 201:
            return True, resp.json()
        if resp.status_code == 409:
            body = resp.json()
            # Storage-api signals row presence via an explicit ``found``
            # field on the 409 body so we don't infer it from incidental
            # keys (the previous ``"tenant_id" in body`` check would
            # silently break the moment the error body gained a
            # tenant_id field). ``found is False`` only on the
            # vanished-row branch; a real conflicting row sets
            # ``found: True`` alongside the row payload.
            return False, body if body.get("found") is not False else None
        # Any status not caught above propagates as ``HTTPStatusError``.
        resp.raise_for_status()
        # Unreachable — included so mypy sees a return path matching
        # the declared ``tuple[bool, dict | None]`` signature.
        return False, None  # pragma: no cover

    async def upsert_idempotency(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
        response_body: dict,
        status_code: int,
        expires_at: str,
    ) -> dict:
        return await self._post(  # type: ignore[return-value]
            "/idempotency",
            {
                "tenant_id": tenant_id,
                "idempotency_key": idempotency_key,
                "request_hash": request_hash,
                "response_body": response_body,
                "status_code": status_code,
                "expires_at": expires_at,
            },
        )

    async def release_idempotency_claim(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request_hash: str,
    ) -> bool:
        """Delete a still-pending claim; ``False`` if none was pending."""
        return await self._delete(
            "/idempotency/claim",
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )

    # =====================================================================
    # Audit
    # =====================================================================

    async def record_keystone_fetch(self, data: dict) -> dict:
        """A bounded direct write; the caller coalesces attempts and sets its deadline."""
        return await self._post("/keystone-fetches", data)  # type: ignore[return-value]

    async def match_keystone_fetches(self, data: dict) -> dict:
        """Read the writer for immediate evidence; this POST never mutates rows."""
        from common.keystone_fetches import MAX_CHECKS

        checks = data["checks"]
        if not 1 <= len(checks) <= MAX_CHECKS:
            raise ValueError("expected 1 to 100 checks")
        groups: dict[str, list[tuple[int, dict]]] = {}
        for i, check in enumerate(checks):
            groups.setdefault(check["tenant_id"], []).append((i, check))
        results: list[dict] = [{} for _ in checks]
        for tenant_id, group in groups.items():
            response = await self._post(
                "/keystone-fetches/match",
                {"tenant_id": tenant_id, "checks": [check for _, check in group]},
                idempotent=True,
            )
            if not isinstance(response, dict) or not isinstance(response.get("results"), list):
                raise ValueError("invalid storage match response")
            if len(response["results"]) != len(group):
                raise ValueError("incomplete storage match response")
            if any(not isinstance(result, dict) for result in response["results"]):
                raise ValueError("invalid storage match result")
            for (i, _), result in zip(group, response["results"], strict=True):
                results[i] = result
        return {"results": results}

    async def purge_expired_keystone_fetches(self, tenant_id: str, limit: int) -> dict:
        """Delete one bounded batch of a tenant's fetch records past retention."""
        return await self._post(  # type: ignore[return-value]
            "/keystone-fetches/purge-expired", {"tenant_id": tenant_id, "limit": limit}
        )

    async def create_audit_log(self, data: dict) -> dict:
        return await self._post("/audit-logs", data)  # type: ignore[return-value]

    async def create_audit_logs_bulk(self, events: list[dict]) -> dict:
        """Batched audit insert (CAURA-628). One HTTP POST + one
        multi-row INSERT regardless of batch size, vs N round-trips +
        N table-lock acquisitions on the legacy single-event path.

        ``idempotent=True``: each event carries a ``client_event_id`` (minted in
        ``log_action``) and storage dedups on it under the per-tenant chain-head
        lock, so a retry on ReadTimeout / 5xx re-sends the same ids and any
        already-committed events are skipped — no double-append to the
        tamper-evident chain. This recovers the lost-ack case that previously
        dropped a whole tenant's audit slice (connect-phase-only retry)."""
        return await self._post(  # type: ignore[return-value]
            "/audit-logs/bulk", {"events": events}, idempotent=True
        )

    async def list_audit_logs(
        self,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        action: str | None = None,
        resource_type: str | None = None,
        since: datetime | None = None,
        agent_id: str | None = None,
        resource_id: UUID | None = None,
        cursor_ts: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[dict]:
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "limit": limit,
            "offset": offset,
        }
        if action is not None:
            params["action"] = action
        if resource_type is not None:
            params["resource_type"] = resource_type
        if agent_id is not None:
            params["agent_id"] = agent_id
        if resource_id is not None:
            params["resource_id"] = str(resource_id)
        if since is not None:
            # OSS 08/14 M-11 — forwarded as ISO-8601; the storage route parses
            # it back to a datetime and the filter runs in SQL.
            params["since"] = since.isoformat()
        if cursor_ts is not None and cursor_id is not None:
            params["cursor_ts"] = cursor_ts.isoformat()
            params["cursor_id"] = str(cursor_id)
        return await self._get_list("/audit-logs", **params)

    async def verify_audit_chain(self, tenant_id: str, limit: int = 100_000, start_seq: int = 1) -> dict:
        """Verify a tenant's tamper-evident audit hash chain.

        Returns ``{tenant_id, valid, verified_count, head_seq, truncated}``
        (or ``first_broken`` on a detected break). Backs ``GET
        /api/v1/audit-log/verify`` (L-207).

        **``valid: true`` alone does not mean the chain is intact.** A result
        with ``truncated: true`` covers only ``limit`` rows starting at
        ``start_seq`` and SKIPS the tail-vs-head check, so a caller that renders
        "chain intact" from ``valid`` alone reports a chain with rows deleted
        off its end as sound. Check ``truncated`` and, when set, resume from the
        returned ``next_seq`` until a window comes back un-truncated. Note that
        such a walk is weaker than one un-truncated pass — each window is read
        in its own snapshot; see the service method for why.
        """
        result = await self._get("/audit-logs/verify", tenant_id=tenant_id, limit=limit, start_seq=start_seq)
        # Propagate failures: a None here means a network/5xx error. Returning
        # {} would hand callers a dict with no "valid" key, turning the real
        # error into a confusing KeyError downstream.
        if result is None:
            raise RuntimeError("verify_audit_chain: empty response from storage service")
        return result

    # =====================================================================
    # Lifecycle audit (CAURA-655)
    # =====================================================================

    async def create_lifecycle_audit_row(
        self,
        *,
        org_id: str,
        action: str,
        triggered_by: str,
    ) -> int:
        """Pre-publish a ``pending`` audit row for one Pub/Sub message.

        The fanout endpoint calls this immediately before each per-org
        publish so the consumer has a stable id to finalise.
        """
        result = await self._post(
            "/lifecycle-audit",
            {"org_id": org_id, "action": action, "triggered_by": triggered_by},
        )
        return result["audit_id"]  # type: ignore[index]

    async def get_lifecycle_audit_row(
        self,
        audit_id: int,
        *,
        org_id: str,
    ) -> dict | None:
        """Read one row from the writer for exact post-publish polling.

        The normal GET path may use a replica. A smoke probe polling a newly
        created id needs read-after-write behaviour, otherwise replica lag can
        manufacture a transient 404 unrelated to lifecycle delivery.
        """
        return await self._get(
            f"/lifecycle-audit/{audit_id}",
            read=False,
            org_id=org_id,
        )

    async def get_lifecycle_audit_summary(
        self,
        *,
        since_hours: int,
        triggered_by: str | None = None,
    ) -> dict:
        """Return uncapped recent status counts grouped by action."""
        params: dict[str, Any] = {"since_hours": since_hours}
        if triggered_by is not None:
            params["triggered_by"] = triggered_by
        result = await self._post(
            "/lifecycle-audit/summary",
            {"org_id": None, **params},
            read=True,
            idempotent=True,
        )
        if not isinstance(result, dict):
            raise RuntimeError("lifecycle audit summary endpoint returned a non-object")
        return result

    async def update_lifecycle_audit_row(
        self,
        audit_id: int,
        *,
        org_id: str,
        status: str,
        stats: dict | None = None,
        error_message: str | None = None,
        claim_token: str | None = None,
    ) -> dict:
        """Flip the row to ``in_progress``, ``success``, or ``failure``.

        Returns the storage response. ``claim_conflict`` true means an
        ``in_progress`` request lost the claim to a live consumer and the
        caller must not run the primitive. Existing callers that ignore the
        return value keep their present behaviour.
        """
        body: dict[str, Any] = {"org_id": org_id, "status": status}
        if stats is not None:
            body["stats"] = stats
        if error_message is not None:
            body["error_message"] = error_message
        if claim_token is not None:
            body["claim_token"] = claim_token
        result = await self._patch(f"/lifecycle-audit/{audit_id}", body)
        return result if isinstance(result, dict) else {}

    async def has_recent_lifecycle_success(
        self,
        *,
        org_id: str,
        action: str,
        since_hours: float,
    ) -> bool:
        """CAURA-657 dedup gate. The pipeline-op consumers (crystallize,
        entity-link) check this before invoking the primitive — skip the
        run when a recent successful audit row exists for the same
        org+action.
        """
        result = await self._get(
            "/lifecycle-audit/has-recent-success",
            org_id=org_id,
            action=action,
            since_hours=since_hours,
        )
        return bool((result or {}).get("has_recent_success"))

    async def list_stranded_lifecycle_audits(
        self,
        *,
        triggered_by: str,
        older_than_minutes: int,
        limit: int,
    ) -> list[dict]:
        """Rows the fanout wrote but never published a message for.

        Read path. Returns oldest-first so the caller republishes in
        arrival order when the backlog exceeds ``limit``.
        """
        result = await self._post(
            "/lifecycle-audit/stranded",
            {
                # Explicit admin-wide: a fanout drop is not confined to one
                # tenant, and the endpoint requires the scope to be written
                # rather than omitted.
                "org_id": None,
                "triggered_by": triggered_by,
                "older_than_minutes": older_than_minutes,
                "limit": limit,
            },
            read=True,
            idempotent=True,
        )
        rows = (result or {}).get("rows")
        if not isinstance(rows, list):
            # A non-list here means schema drift or an error envelope. Fail
            # with a diagnostic rather than letting the caller iterate a dict
            # and republish messages keyed on its string keys.
            raise RuntimeError("stranded lifecycle audit endpoint returned a non-list 'rows'")
        return rows

    # =====================================================================
    # Organization settings (Fix 2 Phase 0)
    # =====================================================================

    async def get_org_settings(self, org_id: str) -> dict:
        """Return the org's raw setting overrides (``{}`` when unset).

        Explicit ``read=False``, hardcoded rather than offered as a parameter,
        the same way the three content-hash lookups above state it: there is one
        caller and no correct way to route this to a replica.

        core-api fronts this with a 5-min TTL cache, so it is hit only on a
        cache miss — which is what makes the primary affordable. A miss
        immediately after a write is the dangerous one: served by the replica it
        re-caches the PRE-update settings for the full TTL, so a tightened
        governance control silently does not apply for five more minutes.
        """
        settings, _ = await self.get_org_settings_versioned(org_id)
        return settings

    async def get_org_settings_versioned(self, org_id: str) -> tuple[dict, str | None]:
        """``get_org_settings`` and the settings' version (``common.settings_version``).

        The version is ``None`` from a storage that predates it; writes decided
        under those settings then go unchecked, as they did before.
        """
        result = await self._get(f"/organization-settings/{org_id}", read=False) or {}
        version = result.get("version")
        return result.get("settings", {}), version if isinstance(version, str) else None

    async def update_org_settings(
        self,
        org_id: str,
        settings: dict,
        *,
        changed_by: str | None = None,
        actor_kind: str | None = None,
        actor_credential_id: str | None = None,
    ) -> dict:
        """Transactional upsert + audit, server-side. Returns
        ``{"settings": <merged overrides>, "changed": bool}``.

        A storage build without the actor columns ignores the two actor keys.

        Non-idempotent ``_post`` (connection-phase retry only): a write whose
        response was lost is never replayed. Re-applying the same payload is a
        no-op anyway — the server diffs it to empty and writes nothing.
        """
        result = await self._post(
            f"/organization-settings/{org_id}",
            {
                "settings": settings,
                "changed_by": changed_by,
                "actor_kind": actor_kind,
                "actor_credential_id": actor_credential_id,
            },
        )
        # _post is typed dict | list; the endpoint always returns an object.
        # Guard so an unexpected shape (error envelope, schema drift) fails with
        # a diagnostic here rather than a bare TypeError on result["settings"]
        # in the caller — and the narrowing lets us drop the return-value ignore.
        if not isinstance(result, dict):
            raise ValueError(
                f"core-storage-api returned unexpected type for org-settings update: "
                f"{type(result).__name__!r}"
            )
        return result

    async def encrypt_org_api_keys(
        self, org_id: str, *, expected: dict[str, str], encrypted: dict[str, str], changed_by: str
    ) -> list[str]:
        """Swap each key for its ciphertext while it still holds ``expected`` (M-99).

        Returns the names swapped. Non-idempotent ``_post``, though a replay is
        harmless: a swapped key no longer matches ``expected``.
        """
        result = await self._post(
            f"/organization-settings/{org_id}/encrypt-api-keys",
            {"expected": expected, "encrypted": encrypted, "changed_by": changed_by},
        )
        if not isinstance(result, dict):
            raise ValueError(
                f"core-storage-api returned unexpected type for api-key encryption: {type(result).__name__!r}"
            )
        return result.get("swapped", [])

    # =====================================================================
    # Tenant discovery (Fix 2 Phase 1) — lifecycle-fanout target lists
    # =====================================================================

    # ``_get`` returns None on HTTP 404. These endpoints always return 200 with
    # an envelope (an empty list when there are no tenants), so None means the
    # endpoint is MISSING (wrong prefix / version skew / routing). Raise rather
    # than degrade to [] — a silent empty list would make the lifecycle fanout
    # publish zero messages and report success, hiding the misconfiguration.
    async def list_active_tenants(self) -> list[str]:
        """Orgs with at least one live (non-soft-deleted) memory, less suppressed ones."""
        result = await self._get("/tenants/active")
        if result is None:
            raise RuntimeError("core-storage-api /tenants/active returned 404")
        return result.get("tenant_ids", [])

    async def list_purgeable_tenants(self) -> list[str]:
        """Orgs with anything for the purge: see storage ``tenants_list_purgeable``."""
        result = await self._get("/tenants/purgeable")
        if result is None:
            raise RuntimeError("core-storage-api /tenants/purgeable returned 404")
        return result.get("tenant_ids", [])

    async def list_skills_factory_enabled_orgs(self) -> list[str]:
        """Orgs whose ``skills_factory.enabled`` setting is True."""
        result = await self._get("/tenants/skills-factory-enabled")
        if result is None:
            raise RuntimeError("core-storage-api /tenants/skills-factory-enabled returned 404")
        return result.get("org_ids", [])

    async def list_agent_digest_enabled_orgs(self) -> list[str]:
        """Orgs whose ``agent_digest.enabled`` setting is True."""
        result = await self._get("/tenants/agent-digest-enabled")
        if result is None:
            raise RuntimeError("core-storage-api /tenants/agent-digest-enabled returned 404")
        return result.get("org_ids", [])

    async def list_interviewer_enabled_orgs(self, *, read: bool = True) -> list[str]:
        """Orgs whose ``interviewer.enabled`` setting is True.

        ``read`` defaults to True — the replica is right for anything merely
        displaying the set. The interviewer sweep passes ``read=False``: it is
        the entry point that decides which tenants get looked at *at all*, so
        replica lag there does not delay one record, it drops a whole tenant
        from the tick and everything under it. A tenant that enables the
        interviewer and is swept before the row replicates is skipped
        entirely, with a summary that reports success. Same reason the sweep
        already pins the writer for its watermark read.
        """
        result = await self._get("/tenants/interviewer-enabled", read=read)
        if result is None:
            raise RuntimeError("core-storage-api /tenants/interviewer-enabled returned 404")
        return result.get("org_ids", [])

    async def list_interviewer_disabled_orgs(self) -> list[str]:
        """Orgs with an ``interviewer`` settings block that is not enabled."""
        result = await self._get("/tenants/interviewer-enabled", enabled="false")
        if result is None:
            raise RuntimeError("core-storage-api /tenants/interviewer-enabled returned 404")
        return result.get("org_ids", [])

    # =====================================================================
    # Reports
    # =====================================================================

    async def create_report(self, data: dict) -> dict:
        return await self._post("/reports", data)  # type: ignore[return-value]

    async def get_report(self, report_id: str, tenant_id: str, *, read: bool = True) -> dict | None:
        """Fetch one analysis report, within a tenant.

        ``tenant_id`` is positional and required, matching ``update_report``
        below: a report id alone used to be enough to READ any tenant's report,
        as it once was to finalize one (#1082 / #1167). Positional rather than
        keyword-only because there is no ``data`` dict here for a stray copy to
        hide in.

        ``read`` defaults to True — the replica is right for the read paths that
        display a report. Pass ``read=False`` for a read-your-write, where replica
        lag would answer with a state the writer has already moved past: the
        crystallize-on-demand idempotency check does, because it is asking
        "did a previous delivery already finish this?" and a stale 'running'
        there re-runs a multi-minute LLM job. Same reason
        ``find_by_content_hash`` pins the writer.
        """
        return await self._get(f"/reports/{report_id}", read=read, tenant_id=tenant_id)

    async def update_report(self, report_id: str, data: dict, *, tenant_id: str) -> dict | None:
        """Finalize a report. ``tenant_id`` scopes the UPDATE and is required.

        Keyword-only and outside ``data`` so every caller is checked statically
        rather than at the 422: a report id alone used to be enough to finalize
        any tenant's report. It is merged last so a stray ``tenant_id`` left in
        ``data`` cannot override the one the caller passed deliberately.
        """
        return await self._patch(f"/reports/{report_id}", {**data, "tenant_id": tenant_id})

    async def find_running_report(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> dict | None:
        """09/02 L-48 — ``report_type`` dropped: storage never filtered on it.

        ``analysis_reports`` has no such column, so forwarding it advertised a
        scope neither lookup applied.
        """
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/reports/running", **params)

    async def get_latest_report(
        self,
        tenant_id: str,
        fleet_id: str | None = None,
    ) -> dict | None:
        """``fleet_id`` now reaches a WHERE clause — see ``/reports/latest``."""
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if fleet_id is not None:
            params["fleet_id"] = fleet_id
        return await self._get("/reports/latest", **params)

    async def list_reports(self, tenant_id: str, *, limit: int = 10, offset: int = 0) -> list[dict]:
        """Crystallization reports, newest first.

        ``limit``/``offset`` are forwarded (09/02 M-12). Keyword-only and
        defaulted to the storage service's own values, so existing callers that
        pass neither keep the exact window they had.
        """
        return await self._get_list("/reports", tenant_id=tenant_id, limit=limit, offset=offset)

    async def get_agent_activity_digest(
        self,
        tenant_id: str,
        period: str,
        *,
        agent_id: str | None = None,
        as_of: str | None = None,
    ) -> list[dict]:
        """Latest run's per-agent digest rows for a tenant/period ([] if none)."""
        params: dict[str, Any] = {"tenant_id": tenant_id, "period": period}
        if agent_id is not None:
            params["agent_id"] = agent_id
        if as_of is not None:
            params["as_of"] = as_of
        return await self._get_list("/reports/agent-activity", **params)

    async def upsert_agent_activity_digest(self, data: dict) -> dict:
        """Insert/replace one agent-activity digest row (digest generator writes)."""
        return await self._post("/reports/agent-activity", data)  # type: ignore[return-value]

    async def prune_agent_activity_digests(self, tenant_id: str, older_than: str) -> int:
        """Delete a tenant's digest rows older than ``older_than`` (ISO); count."""
        result = await self._post(
            "/reports/agent-activity/prune", {"tenant_id": tenant_id, "older_than": older_than}
        )
        return result.get("deleted", 0) if isinstance(result, dict) else 0

    # =====================================================================
    # Tasks
    # =====================================================================

    async def add_task_failure(self, data: dict) -> dict:
        return await self._post("/tasks/failures", data)  # type: ignore[return-value]

    async def list_open_task_failures(
        self,
        tenant_id: str,
        task_names: Sequence[str],
        *,
        since: datetime,
        limit: int,
        memory_id: str | None = None,
        max_reruns_per_memory: int | None = None,
    ) -> list[dict]:
        """A tenant's task rows still ``failed`` or ``cancelled``, oldest first."""
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "task_name": list(task_names),
            "since": since.isoformat(),
            "limit": limit,
        }
        if memory_id is not None:
            params["memory_id"] = memory_id
        if max_reruns_per_memory is not None:
            params["max_reruns_per_memory"] = max_reruns_per_memory
        return await self._get_list("/tasks/failures", **params)

    async def mark_task_failures_handled(self, tenant_id: str, ids: Sequence[str], status: str) -> int:
        """Move open task rows to a handled status (``rerun`` / ``skipped``); returns how many moved."""
        result = await self._post(
            "/tasks/failures/handled", {"tenant_id": tenant_id, "ids": list(ids), "status": status}
        )
        return int(result.get("updated", 0)) if isinstance(result, dict) else 0

    # =====================================================================
    # Tenant suppression (CAURA-694)
    # =====================================================================

    async def is_tenant_suppressed(self, tenant_id: str) -> bool:
        """Boundary-guard read for the auth layer.

        Hot path: called on every authenticated request (behind a small
        in-process TTL cache in ``core_api.suppression``). The storage
        endpoint returns ``{tenant_id, is_suppressed}``; a missing /
        unknown tenant is the same as ``False`` (live), which matches
        the pure-OSS shape where the table is empty.

        Re-raises on transport failure rather than failing open here —
        the caller decides whether the open-fail-or-block trade-off is
        appropriate. The boundary cache currently fails open with a
        warning (preserve uptime over hardening) but a different
        caller (e.g. an admin pre-check) might want the raise.
        """
        result = await self._get(f"/tenant-suppression/{tenant_id}")
        if result is None:
            # Storage routes return 200 with ``is_suppressed: False`` for
            # unknown tenants, so ``None`` here means a 404 only the
            # ``_get`` wrapper recognises — treat it as ``live`` rather
            # than blocking, so a bad URL doesn't cause a global outage.
            return False
        return bool(result.get("is_suppressed", False))
