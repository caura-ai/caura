"""Centralised constants for the Caura API."""

import importlib.metadata
import os
import re
from pathlib import Path

# Re-export DB-query constants from common (shared with core-storage-api).
from common.constants import (  # noqa: F401
    CONTRADICTED_STATUSES,
    CONTRADICTION_CANDIDATE_MAX,
    CONTRADICTION_SIMILARITY_THRESHOLD,
    CRYSTALLIZER_SHORT_CONTENT_CHARS,
    DEFAULT_RELATION_TYPE_WEIGHT,
    ENTITY_RESOLUTION_CANDIDATE_LIMIT,
    GRAPH_MAX_EXPANDED_ENTITIES,
    GRAPH_MAX_HOPS,
    LIFECYCLE_STALE_ARCHIVE_WEIGHT,
    MAX_SEARCH_TOP_K,
    RECALL_BOOST_SCALE,
    RELATION_TYPE_WEIGHTS,
    SEMANTIC_DEDUP_CANDIDATE_LIMIT,
    SEMANTIC_DEDUP_THRESHOLD,
    SINGLE_VALUE_PREDICATES,
    SQL_SCORING_PARAM_KEYS,
    TYPE_DECAY_DAYS,
    VECTOR_DIM,
    VERIFIED_BOOST_DEFAULT_FACTORS,
)

# The embedding concurrency-gate timeout, which the bulk strong-embed budget
# below must stay ordered above — see BULK_STRONG_EMBED_TIMEOUT_SECONDS.
from common.embedding.constants import EMBEDDING_GATE_TIMEOUT_SECONDS

# Re-export memory-vocabulary constants from common.enrichment (CAURA-595).
# common is the source of truth so core-api and core-worker stay in sync.
from common.enrichment.constants import (  # noqa: F401
    CLASSIFIER_DEPRECATED_MEMORY_TYPES,
    DEFAULT_MEMORY_TYPE,
    DEFAULT_MEMORY_WEIGHT,
    MEMORY_STATUSES,
    MEMORY_TYPE_DESCRIPTIONS,
    MEMORY_TYPES,
    SERVER_RESERVED_MEMORY_TYPES,
    MemoryType,
)
from common.env_utils import read_float_env, read_int_env

# Re-export LLM provider constants from common.llm (CAURA-595).
from common.llm.constants import (  # noqa: F401
    ANTHROPIC_CHAT_BASE_URL,
    ANTHROPIC_DEFAULT_MODEL,
    GEMINI_DEFAULT_MODEL,
    LLM_FALLBACK_MODEL_OPENAI,
    LLM_RETRY_ATTEMPTS,
    LLM_RETRY_DELAY_S,
    OPENAI_CHAT_BASE_URL,
    OPENAI_REQUEST_TIMEOUT_SECONDS,
    OPENROUTER_CHAT_BASE_URL,
    OPENROUTER_DEFAULT_MODEL,
    VERTEX_LLM_DEFAULT_MODEL,
)


def is_mcp_path(path: str) -> bool:
    """True for requests routed to the MCP mount (/mcp, /mcp/*).

    Middlewares that need to opt out of MCP's long-lived streaming
    semantics (security headers, request-wide timeouts) gate on this.
    """
    return path == "/mcp" or path.startswith("/mcp/")


# ── Version ──
def _resolve_version() -> str:
    """Resolve the running service version.

    Precedence (most to least authoritative):

    1. ``CAURA_VERSION`` env, or its legacy alias below — explicit deploy /
       ad-hoc override. The first non-empty value wins, with the new name
       checked first.
    2. ``VERSION`` file baked into the image at build time from
       ``pyproject.toml`` (see ``core-api/Dockerfile``). Deterministic and
       independent of installed-package metadata — the prod Dockerfile
       installs deps via ``uv export --no-emit-project`` (the project
       itself is never installed), so ``importlib.metadata`` finds no
       ``core-api`` dist and the endpoint silently served ``"dev"``.
    3. Installed package metadata — editable dev installs (``pip install -e``).
    4. ``"dev"`` — source-only checkout with none of the above.
    """
    for name in (
        "CAURA_VERSION",
        "MEMCLAW_VERSION",  # legacy-name-ok: rule 3 dual-read alias
    ):
        if version := os.environ.get(name, "").strip():
            return version
    # constants.py → core_api → src → core-api → repo root (image: /app).
    version_file = Path(__file__).resolve().parents[3] / "VERSION"
    try:
        stamped = version_file.read_text().strip()
        if stamped:
            return stamped
    except OSError:
        pass
    try:
        return importlib.metadata.version("core-api")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


VERSION = _resolve_version()
OPENAI_EMBEDDING_MODEL = os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
EMBEDDING_RETRY_ATTEMPTS = 2
EMBEDDING_RETRY_DELAY_S = 1.0
EMBEDDING_REEMBED_DELAY_S = 30.0
EMBEDDING_CACHE_TTL = 259200  # 3 days — embeddings are deterministic per model+query

# ── Memory ──
# Types a caller may CREATE: the full vocabulary minus server-reserved types
# (outcome/rule/insight — authored only by internal flows and rejected at the
# write boundary) and classifier-deprecated types (semantic — folded into
# ``fact``; CAURA-701/702). Kept in ``MEMORY_TYPES`` order.
MEMORY_TYPES_WRITE = tuple(
    t
    for t in MEMORY_TYPES
    if t not in SERVER_RESERVED_MEMORY_TYPES and t not in CLASSIFIER_DEPRECATED_MEMORY_TYPES
)
# Shown on WRITE fields (create/update): only the types a caller may set. Keeps
# deprecated/reserved values out of the schema so agents stop picking them.
MEMORY_TYPES_WRITE_DESCRIPTION = (
    "Memory type. Auto-classified by LLM if omitted. Valid values: " + ", ".join(MEMORY_TYPES_WRITE) + "."
)
# Shown on the recall/list FILTER field: any type that may EXIST in storage,
# including historical rows written before a type was reserved/deprecated
# (legacy ``semantic``/``insight``/… rows stay queryable).
MEMORY_TYPES_FILTER_DESCRIPTION = (
    "Filter results to a single memory type. Valid values: " + ", ".join(MEMORY_TYPES) + "."
)

# Shown on every WRITE field that accepts it. States the guarantee exactly,
# because the guarantee is weaker than the field name suggests: the lifecycle
# sweep moves the row to ``outdated``, so it stays readable until the next tick. A
# caller needing it to disappear AT the timestamp is asking for a read-time
# filter, which this is not (caura#1637). ``outdated``, not ``archived``: that is
# what the archive-expired job sets, and a retention audit filtering on
# ``archived`` would find nothing (L-99).
EXPIRES_AT_DESCRIPTION = (
    "Optional retention hint. Once this time passes, the row moves to status "
    "outdated on the next lifecycle tick and drops out of default search results. "
    "Not a hard cutoff: the row remains readable until that tick runs. Distinct "
    "from ts_valid_end, which closes a temporal-validity interval rather than "
    "expressing retention."
)

# Evidence contract v1 (docs/plans/evidence-contract-v1.md): where a memory came
# from, on every write surface that accepts it.
OBSERVED_AT_DESCRIPTION = (
    "When the fact was observed, if earlier than the write (e.g. when a tool returned it). "
    "Leave unset when unknown; created_at is the write time."
)
TRACE_ID_DESCRIPTION = (
    "Session or trace this write belongs to. Omit it and the server stamps the MCP session "
    "id, the X-Caura-Session-Id header, or an id for this request. Distinct from run_id."
)
TOOL_CALL_ID_DESCRIPTION = "Id of the tool call whose result this memory records."

# oss-0814-l-08. The C25 caller/platform metadata boundary, stated on the surface
# a caller actually reads.
#
# The rule itself is old — "LLM fills gaps; agent-provided values always win" has
# sat in ``MergeEnrichmentFields`` since the first public release, and C25 made
# the metadata half of it true. But it was only ever written in source comments:
# this field carried no description at all, and ``caura_write``'s said "Metadata
# (single only)." An agent deciding whether it is safe to send its own ``summary``
# had nothing to read, and the safe assumption from the outside — that a field
# the platform also writes will be overwritten — is the wrong one.
#
# Named keys rather than "some keys": ``summary`` and ``tags`` are the entire
# ``CALLER_OWNABLE_KEYS`` set, and a caller cannot act on a rule whose scope is
# left vague.
CALLER_METADATA_DESCRIPTION = (
    "Free-form metadata stored with the memory. Keys you send are yours: "
    "enrichment never overwrites a `summary` or `tags` you supply here, on this "
    "write or on any later one — the platform's own versions go to "
    "`system_metadata` instead. Platform-reserved keys (timings, governance "
    "verdicts, provenance) are stripped from this dict; send them and they are "
    "dropped, not stored."
)

# ── Memory status lifecycle ──
MEMORY_STATUSES_PATTERN = (
    r"^(active|pending|confirmed|cancelled"
    r"|outdated|conflicted|archived|deleted)$"
)

# ── Health / status probe timeouts ──
# The storage pool's per-attempt connect ceiling (``storage_client._make_pool``
# reads it from here). Named rather than inlined because PROBE_TIMEOUT_SECONDS
# below has to stay ordered against it, and an ordering between two literals in
# different modules is one nobody can see. It lives in this file, not beside the
# pool, because ``storage_client`` imports ``config.settings`` at module scope —
# so the validator that enforces the ordering cannot import from there without a
# cycle (``config`` builds ``Settings()`` at import).
#
# NB both sibling HTTP clients sit at 15.0 (``OPENAI_HTTPX_CONNECT_TIMEOUT_SECONDS``,
# ``EMBEDDING_HTTPX_CONNECT_TIMEOUT_SECONDS``), each raised from 5.0 after Cloud Run
# VPC-connector cold connects overran it — the same failure class as the probe
# flapping below. Whether storage should follow is deliberately NOT settled here:
# this value governs every storage call, not just the probe.
STORAGE_CONNECT_TIMEOUT_SECONDS = 5.0

# httpx read ceiling on every storage call (``StorageClient._make_pool``). See
# that docstring for why it sits above the bulk route's own budget rather than
# level with it.
#
# Named rather than inline because it is now a CONSTRAINT as well as a setting:
# an application-level budget that means to cancel a slow storage call itself
# has to fire before this, or httpx fires first and the caller gets an opaque
# ``ReadTimeout('')`` instead of an error naming the tenant and the budget.
# ``Settings._validate_timeout_ordering`` enforces that at startup.
#
# It is NOT ``PLATFORM_REQUEST_CEILING_SECONDS``. Both are 120.0 today and the
# equality is a coincidence -- one is this process's client, the other is what
# Cloud Run/nginx sever inbound. Raising either alone must not be read as
# raising the other, which is why the validator checks against both.
# Only ``read`` is named: ``write`` happens to share the value and has no
# ordering contract to enforce.
STORAGE_READ_TIMEOUT_SECONDS = 120.0

# Upper bound on a single dependency probe (storage / redis / event_bus).
# Shared between ``/health`` (binary 503 deploy gate) and ``/stats`` /
# ``/status`` (public endpoints with the same posture — return ``0`` /
# "unreachable" rather than block landing-page hits).
#
# MUST stay strictly above STORAGE_CONNECT_TIMEOUT_SECONDS, enforced at startup
# by ``Settings._validate_timeout_ordering``. At 5.0 the two were EQUAL, so the
# probe could absorb none of the five connect retries ``CONNECT_PHASE_MAX_ATTEMPTS``
# deliberately grants — one slow connection setup and ``wait_for`` lost the race
# by construction. In prod that reported ``storage: unreachable`` on ~0.8% of
# probes while storage was healthy: the abandoned request, kept alive by
# ``_cancel_safe``'s shield, completed 200 in ~30ms about 10ms after the probe
# had already given up.
#
# 12.0 clears one connect attempt, a backoff and a second attempt (5.0 + ~0.22
# + 5.0), so the probe reflects the resilience the client actually has instead
# of failing ahead of its own first retry. That is above the 10s edge of the
# "Cloud Run gives health checks 10-30s" window this comment used to cite as a
# reason to stay well below it — which was never the operative constraint here:
# this deployment configures no Cloud Run liveness or readiness probe at all
# (TCP startupProbe only), so the consumers are the deploy gate, the compose
# healthcheck (whose own ``timeout`` must exceed this — see docker-compose.yml)
# and an external uptime monitor. The two I/O probes run concurrently, so this
# is the ceiling for the whole call rather than a per-dependency budget to be
# summed.
PROBE_TIMEOUT_SECONDS = 12.0

# Probe route paths, declared here rather than inline in ``routes/health.py``
# so that exactly one string backs both the route decorator and the
# access-log suppression in ``middleware/request_observation.py``. Those two
# have to agree or successful-probe traffic silently returns to the logs, and
# a shared constant makes disagreement impossible instead of merely
# detectable — renaming the endpoint moves the suppression with it.
#
# These are ROUTER-RELATIVE, which is what ``scope["route"].path`` carries and
# therefore what the access log's ``http_route`` label is. ``app.py`` serves
# them under ``include_router(prefix="/api/v1")``, so the URL a caller hits is
# ``/api/v1/health`` while the label is ``/health``. Keep that distinction:
# writing the prefixed form here would match nothing.
HEALTH_PATH = "/health"
VERSION_PATH = "/version"
PROBE_ROUTES = frozenset({HEALTH_PATH, VERSION_PATH})

# ── Memory visibility levels ──
# Named constants are the SoT — ``MEMORY_VISIBILITIES`` and the regex below
# derive from them so a rename here propagates to membership checks and
# the Pydantic pattern automatically. SQL filters and any other call
# site should import the named constant rather than the bare string so
# a typo turns into a NameError at import time, not a silent miss.
MEMORY_VISIBILITY_SCOPE_AGENT = "scope_agent"
MEMORY_VISIBILITY_SCOPE_TEAM = "scope_team"
MEMORY_VISIBILITY_SCOPE_ORG = "scope_org"
MEMORY_VISIBILITIES = (
    MEMORY_VISIBILITY_SCOPE_AGENT,
    MEMORY_VISIBILITY_SCOPE_TEAM,
    MEMORY_VISIBILITY_SCOPE_ORG,
)
MEMORY_VISIBILITIES_PATTERN = (
    f"^({MEMORY_VISIBILITY_SCOPE_AGENT}|{MEMORY_VISIBILITY_SCOPE_TEAM}|{MEMORY_VISIBILITY_SCOPE_ORG})$"
)

# The refusal both STM doors give when ``use_stm`` is off — the read/clear/
# promote routes (``routes.stm._check_stm_enabled``) and the write path
# (``services.memory_service``, reached by POST /memories with
# write_mode='stm').
#
# ONE constant because the two had drifted. The read door's text was rewritten
# once already, on the grounds that "Set USE_STM=true" is advice the reader it
# reaches cannot act on — USE_STM is a server setting and the caller hitting
# this is a hosted one. The write door kept the old wording, so a single
# capability had two doors telling the caller different things to do next.
# Sharing the string is what stops that recurring; agreement enforced by
# comparing two copies of the text can only ever notice the drift after it
# happens.
# How short-term memory is written over REST — one sentence, because it was
# three, and two of them were wrong.
#
# "There is no REST write route for STM at all" was published in the OpenAPI
# TAG (app.py, what a reader sees in the sidebar before opening an operation),
# in the per-operation description (routes/stm.py) and in a test's own
# docstring. It was true of the dedicated routes and false of the capability:
# POST /memories with write_mode='stm' runs the STM write pipeline. It is gated
# on the same USE_STM setting, so the claim held for the hosted deployment and
# was false for exactly the self-hosted readers its last sentence addressed.
#
# app.py's SAFE-01 note already argues this case for its own text: "the same
# fact written twenty-five times has twenty-five chances to go stale, and the
# copy that gets forgotten is the one someone reads."
STM_WRITE_ROUTE_NOTE = (
    "There are no dedicated STM write routes (`POST /stm/notes` and "
    "`POST /stm/bulletin` return 405). Short-term memory is written over REST "
    "with `POST /memories` and `write_mode='stm'`, which returns an "
    "`STMWriteResponse` rather than a `MemoryOut`, and is gated on the same "
    "`USE_STM` setting as these operations."
)

STM_DISABLED_DETAIL = (
    "Short-term memory is not available on this deployment. STM is "
    "plugin-only: it is served by the OpenClaw plugin, and the hosted "
    "REST API cannot enable it (USE_STM is a server setting, not a "
    "per-tenant one). Self-hosted operators can set USE_STM=true; "
    "hosted callers should use the durable memory endpoints "
    "(/memories, /search) instead."
)

MAX_CONTENT_LENGTH = 10000
CHUNKING_THRESHOLD_CHARS = 2000  # content above this triggers auto-chunking
MAX_QUERY_LENGTH = 5000

# ── Doc-derived memories ──
# ``caura_doc(op="write")`` mints a memory carrying the document body so the
# body becomes reachable by MEANING (recall / recall-brief read
# ``memories.content`` directly). Docs themselves are only searchable via their
# ``data["summary"]`` embedding, and ``caura_recall`` never returns documents.
#
# The memory content is the whole ``data`` payload rendered as text (CAURA-717),
# so the cutoff is simply the memory schema ceiling: mint whenever the RENDER
# fits in a memory at all. Note the render is slightly longer than any one field
# — ``key: `` labels and blank-line separators — so a doc can be under the cap
# on its body and over it once rendered. Over-cutoff payloads are SKIPPED rather
# than truncated: a truncated payload reads as complete and would produce
# confidently wrong downstream conclusions.
DOC_MEMORY_MAX_CHARS = MAX_CONTENT_LENGTH

# NOTE: there is deliberately no ``DOC_MEMORY_TYPE``. Doc-derived memories pass
# no ``memory_type`` at all, so the enrichment classifier assigns one per
# document — a decision record becomes ``decision``, a runbook ``rule``, an
# incident writeup ``episode``. Pinning every document to a single type would
# throw that away. (And ``reference`` was never an option: it is not a
# MemoryType, and the ``memories_memory_type_check`` CHECK constraint from
# migration 013 would reject it.)

# Provenance only — written to ``memories.source_uri`` as
# ``caura-doc://<collection>/<doc_id>``. Nothing queries it yet (that would
# need a storage-side filter + index); it exists so a later reconciliation
# mechanism has a stable key to match a doc to the memories minted from it.
DOC_MEMORY_URI_SCHEME = "caura-doc"

# Rows minted before the rename carry the old scheme in ``source_uri`` and are
# never rewritten (rule 2 — customer data is not migrated for a brand). All
# minting uses ``DOC_MEMORY_URI_SCHEME``; anything that ever grows a
# recognizer for doc-memory URIs (the reconciliation pass above) must accept
# these schemes alongside it.
LEGACY_DOC_MEMORY_URI_SCHEMES = (
    "memclaw-doc",  # legacy-name-ok: compat scheme persisted in customers' memories.source_uri
)

assert DOC_MEMORY_MAX_CHARS <= MAX_CONTENT_LENGTH, (
    "DOC_MEMORY_MAX_CHARS must not exceed MemoryCreate.content max_length "
    f"({MAX_CONTENT_LENGTH}) — an over-cap spec would fail schema validation."
)

# ── Document search (``caura_doc op=search`` / ``POST /documents/search``) ──
# Deliberately NOT ``MAX_SEARCH_TOP_K``, which bounds MEMORY search. A memory
# row is an enriched, summarised row; a document row is the caller's own body,
# returned whole and bounded only by ``MAX_CONTENT_LENGTH``, so a page of 50
# can already be ~500 KB. The two ceilings have never been equal and coupling
# them would import a limit chosen for a different payload — but each was a
# bare literal repeated across its surfaces, which is the drift both constants
# exist to remove. Raise this only alongside a projected result shape
# (``summary`` + ``doc_id``); on the current shape a bigger page is a bigger
# blob, not better retrieval.
#
# Both surfaces must agree on the number and enforce it DIFFERENTLY: REST
# rejects an over-cap ``top_k`` (422, via ``DocSearchRequest``'s ``le=``) while
# MCP clamps silently, because a tool signature is read by a model that never
# sees the validation error. Same ceiling, two behaviours — so the ceiling has
# to come from one place, and the MCP parameter description (published to
# callers in ``plugin/tools.json``) is interpolated from it rather than typed
# out beside it.
DEFAULT_DOC_SEARCH_TOP_K = 5
MAX_DOC_SEARCH_TOP_K = 50

# ── Tool surface bookkeeping ──
# Tool descriptions live inline in `core_api/tools/caura_*.py` spec
# modules (the SoT). Nothing else should hold a copy.
# STM tools were dropped in 6fea229; STM_ONLY_TOOLS constant removed.

# ── Search / ranking ──
DEFAULT_SEARCH_TOP_K = 5
# MAX_SEARCH_TOP_K is imported from common.constants (single source of truth,
# shared with the SEARCH_KNOBS bounds) and re-exported here for existing imports.
MIN_SEARCH_SIMILARITY = 0.3
# A49: cosine-dominant candidate selection. 0 = OFF (the first-stage candidate pool
# is selected by the boost-distorted ``score`` — current behaviour). >0 = select the
# candidate pool by semantic relevance (``similarity``, boost-free) at this size, so
# boost-demoted-but-strong matches survive the LIMIT into the ranking/rerank (A50)
# stage instead of being evicted by the boost stack. Enable per-tenant via
# ``default_search_profile.candidate_pool_size``; keep 0 globally until the A49/A50
# A/B validates it. Offline ceiling (LongMemEval): pool=50 recovers 95% of the gold
# production dropped from top-20; >70 adds nothing. See benchmark/a49_ceiling_check.py.
CANDIDATE_POOL_SIZE = 0
# Ranking formula selector (A50 unified). 0 = LEGACY multiplicative boost stack
# (score = base_score x freshness x recall x temporal x date x currency x status --
# current behaviour). 1 = UNIFIED relevance-dominant formula: score = similarity plus
# BOUNDED, query-gated ADDITIVE nudges (freshness gated to temporal queries, date/entity
# gated to their triggers), minus a staleness penalty, times status_penalty; drops the
# 0.15·weight floor (A46) and popularity recall_boost (A41). Off by default; flip per
# tenant via default_search_profile.score_formula to A/B old vs new on the benchmark.
# Rationale + offline calibration: docs/ranking/unified-ranking-formula.md.
SCORE_FORMULA = 0
# HNSW two-stage retrieval (PR2, docs/plans/hnsw-two-stage-retrieval.md).
# 0 = OFF: storage keeps the full-scan candidate window (current behaviour).
# >0 = storage admits candidates through index-served pool arms (ANN top-N by
# cosine via the memories HNSW index, plus FTS / recency / date-window /
# entity-boosted arms) and runs the scoring formula over that pool only —
# O(log N + pool) instead of O(tenant rows) per search. Needs pgvector >= 0.8
# at runtime; storage probes once and silently keeps the full scan below that.
# Enable per-tenant via ``default_search_profile.ann_pool_size``; keep 0
# globally until the offline harness validates result parity (see the plan
# doc's crowding-regime analysis). Mutually exclusive with
# ``candidate_pool_size`` — storage lets ann win if both arrive.
ANN_POOL_SIZE = 0
# Shadow-compare for the ANN pool: serve legacy, run pooled in the background,
# log the comparison (see ExecuteScoredSearch). Enable per-tenant together with
# ann_pool_size via default_search_profile; inert while ann_pool_size is 0.
ANN_POOL_SHADOW = 0
# Reference clock for freshness when the request carries ``valid_at`` (see
# ``common.constants.SEARCH_KNOBS["freshness_reference"]`` for the full
# contract). 0 = now(); 1 = the request's ``valid_at``, with the row anchored to
# ``coalesce(ts_valid_start, created_at)``. Off by default; enable per tenant via
# ``default_search_profile.freshness_reference`` for corpora whose
# ``ts_valid_start`` is EVENT time — a backfilled history, a benchmark whose
# questions ask "as of" a date. Without it a corpus ingested in one sitting has
# every row the same age, so the time signal is uniform noise and "last month"
# resolves against the ingest date rather than the question's.
FRESHNESS_REFERENCE = 0
# EC-19 verified-memory ranking boost (``common.constants.SEARCH_KNOBS
# ["verified_boost"]``). Off by default; enable per tenant via
# ``default_search_profile.verified_boost`` once the EC-18 A/B clears it. The
# factor defaults live in ``common.constants.VERIFIED_BOOST_DEFAULT_FACTORS``.
VERIFIED_BOOST = 0
FRESHNESS_DECAY_DAYS = 90
FRESHNESS_FLOOR = 0.7
ENTITY_TOKEN_MIN_LENGTH = 2  # A7: was 3; lowered to retain 2-char acronym
# entities (``AI`` / ``ML`` / ``PR`` / ``UI`` / ``QA`` / ``HR`` /
# ``UK`` / ``US``…). 2-char English fillers (``in`` / ``on`` / ``to``
# / ``be`` / ``is``…) are already in ENTITY_STOPWORDS so the noise
# floor is unchanged; single-letter tokens still drop via the >=2
# check.
ENTITY_STOPWORDS: frozenset[str] = frozenset(
    {
        # ── Determiners / articles ──
        "the",
        "a",
        "an",
        "this",
        "that",
        "these",
        "those",
        "my",
        "your",
        "his",
        "her",
        "its",
        "our",
        "their",
        "some",
        "any",
        "each",
        "every",
        "all",
        "both",
        # ── Pronouns ──
        "i",
        "me",
        "we",
        "us",
        "you",
        "he",
        "him",
        "she",
        "they",
        "them",
        "it",
        "who",
        "whom",
        "what",
        "which",
        "whose",
        "myself",
        "yourself",
        "itself",
        # Indefinite pronouns (common in queries, never entity names)
        "something",
        "anything",
        "everything",
        "nothing",
        "someone",
        "anyone",
        "everyone",
        "nobody",
        "somebody",
        "whatever",
        "whoever",
        "whenever",
        "wherever",
        "however",
        # ── Prepositions ──
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "about",
        "into",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "between",
        "under",
        "over",
        "against",
        "along",
        "around",
        "among",
        "within",
        "without",
        # ── Conjunctions / connectors ──
        "and",
        "but",
        "or",
        "nor",
        "so",
        "yet",
        "because",
        "although",
        "while",
        "whether",
        "unless",
        "if",
        "than",
        # ── Auxiliary / modal verbs ──
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "done",
        "will",
        "would",
        "shall",
        "should",
        "may",
        "might",
        "can",
        "could",
        "must",
        # ── Common verbs (query fillers, never entity names) ──
        "tell",
        "show",
        "give",
        "get",
        "let",
        "make",
        "know",
        "think",
        "want",
        "need",
        "find",
        "say",
        "said",
        "look",
        "see",
        "use",
        "help",
        "explain",
        "describe",
        "list",
        "summarize",
        "go",
        "going",
        "went",
        "gone",
        "come",
        "came",
        "keep",
        "kept",
        "got",
        "took",
        "taken",
        "try",
        "tried",
        "happen",
        "happened",
        "seem",
        "seems",
        "feel",
        "mean",
        "means",
        "become",
        "became",
        "bring",
        "brought",
        "put",
        "set",
        "sent",
        "run",
        "left",
        "ask",
        "asked",
        "call",
        "called",
        # ── Adverbs / fillers ──
        "not",
        "no",
        "very",
        "just",
        "also",
        "too",
        "how",
        "when",
        "where",
        "why",
        "here",
        "there",
        "then",
        "now",
        "well",
        "still",
        "already",
        "please",
        "really",
        "actually",
        "basically",
        "probably",
        "maybe",
        "perhaps",
        "definitely",
        "certainly",
        "simply",
        "usually",
        "often",
        "sometimes",
        "always",
        "never",
        "ever",
        "likely",
        "enough",
        "rather",
        "quite",
        "pretty",
        "even",
        "only",
        "almost",
        "nearly",
        # ── Quantifiers / degree ──
        "more",
        "less",
        "much",
        "many",
        "most",
        "least",
        "few",
        "several",
        "lot",
        "lots",
        # ── Temporal (query modifiers, never entity names) ──
        "today",
        "yesterday",
        "tomorrow",
        "week",
        "month",
        "year",
        "ago",
        "recently",
        "soon",
        "later",
        "earlier",
        "currently",
        "previous",
        "recent",
        "last",
        "next",
        # ── Generic nouns (too vague for entity names) ──
        # Mirrors ENTITY_NAME_BLOCKLIST — these words are blocked from
        # becoming entity names, so searching for them is wasted work.
        "team",
        "meeting",
        "project",
        "system",
        "process",
        "approach",
        "update",
        "issue",
        "change",
        "result",
        "group",
        "company",
        "person",
        "user",
        "client",
        "thing",
        "stuff",
        "idea",
        "work",
        "code",
        # Additional vague nouns common in queries
        "way",
        "bit",
        "kind",
        "type",
        "sort",
        "information",
        "question",
        "answer",
        "detail",
        "details",
        "example",
        "problem",
        "point",
        "case",
        "status",
        "report",
        "data",
        "overview",
        "summary",
        "topic",
        # ── Generic adjectives (query modifiers, not entity names) ──
        "different",
        "same",
        "other",
        "another",
        "good",
        "bad",
        "best",
        "worst",
        "new",
        "old",
    }
)
GRAPH_HOP_BOOST = {
    0: 1.3,
    1: 1.2,
    2: 1.1,
}  # boost factor per hop distance (0 = direct match)
GRAPH_MAX_BOOSTED_MEMORIES = 50  # cap on memories receiving graph boost (prevents popular-entity fan-out)
# CAURA-698: cap on entity FTS matches that triggers the ENTITY_LOOKUP
# short-circuit. Above this, the query almost certainly did not name a
# specific entity (it matched broadly against a dense entity index); the
# precision argument for entity_lookup breaks down at high match counts,
# so fall through to keyword/semantic search instead.
#
# Calibrated against etoro prod data (2026-06-02, 6h, 98 user_or_assistant
# queries). The distribution is bimodal with a wide empty gap between
# ~75 and ~500 matches, so any threshold in that range is equivalent on
# this dataset. Sampling the actual queries in each band revealed they
# are all multi-keyword topical searches (e.g., "DeFi web3 smart contract",
# "docker caddy dns", "marketing campaign email creative") — none name a
# specific entity. T=20 lands the entity_lookup rate in the 20-30% target
# band on user traffic while still allowing low-count cases that might
# represent legitimate "name a thing" queries on other tenants' data.
# Tune via prod measurement, not bench alone.
ENTITY_LOOKUP_MAX_MATCHES = 20

FTS_WEIGHT = 0.3  # blend: (1 - FTS_WEIGHT) * vector + FTS_WEIGHT * keyword
# Scale applied to ts_rank_cd BEFORE the saturating map, putting fts_score on the
# same scale as cosine so FTS_WEIGHT above bites in effect and not just in name
# (#687). Division of labour: FTS_WEIGHT is the *preference* between the two
# signals; this is the *unit conversion* that makes the preference meaningful.
#
# The input to the derivation: migration 001 builds ``search_vector`` as a bare
# ``to_tsvector('english', content)`` with no ``setweight``, so every lexeme is
# weight D = 0.1 and a modal single-occurrence match scores ts_rank_cd = 0.1 →
# 0.0909, against measured cosine of 0.35-0.39. Re-derive if that trigger starts
# weighting lexemes; changing FTS_WEIGHT alone does NOT require it.
#
# Why 6: derived, not tuned. k*0.1/(1+k*0.1) ≈ 0.37 lands a modal match in the
# cosine range. Do not treat it as a free dial.
#
# Calibrated at the MODE, not across the distribution: ts_rank_cd's cover-density
# penalty is not a constant factor, so a spread-out multi-term match still lands
# well below the band. That residual is arguably right — spread terms are a worse
# match — but it means "effective ≈ nominal weight" describes the typical query,
# not a global property. A corpus of spread-term queries will measure lower; that
# is not the scale being broken.
#
# Measured before shipping — see BENCHMARKS.md § First-stage retrieval, and note
# there that the effect rises monotonically across the whole range swept, so the
# benchmark does NOT locate an optimum. 6 is the derivation's answer, not the
# sweep's. 1.0 reproduces the pre-#687 formula exactly; per-tenant override lives
# at ``search.default_profile.fts_rank_scale``.
FTS_RANK_SCALE = 6.0
FTS_WEIGHT_BOOSTED = 0.6  # for short specific queries (1-3 proper nouns / identifiers)
FTS_BOOST_MAX_TOKENS = 3  # queries with more meaningful tokens than this stay at FTS_WEIGHT
FTS_BOOST_SPECIFICITY_RATIO = 0.4  # strict >; at N=2 this means >=1 specific token triggers boost
SIMILARITY_BLEND = 0.85  # base_score = SIMILARITY_BLEND * similarity + (1 - SIMILARITY_BLEND) * weight (raised from 0.75 — LoCoMo sweep showed +13pp recall)
SEARCH_OVERFETCH_FACTOR = 2  # fetch top_k * N candidates from storage, trim to top_k after min_similarity filter — gives post-filter headroom
FTS_RESERVED_RESULTS = 1  # result slots held for full-text matches; includes #687's transient rows whose embedding is still pending

# pm-0918-c-03 — whether ``/search`` returns atomic-fact fan-out children
# alongside the rows a caller wrote. TRUE is today's behaviour and is the GLOBAL
# floor of a three-layer resolution: request flag beats ``search.include_derived``
# beats this. See ``core_api.search_trim.resolve_include_derived``.
#
# Deliberately a named constant rather than a literal in the resolver, so the
# test that pins it (``test_pm_c03_include_derived.py``) asserts against
# something a refactor has to delete rather than something it can quietly edit.
# The row that produced it recommended revisiting this default at the next
# minor, on a second store's evidence; changing it here is a BREAKING change to
# a frozen-contract endpoint that no CI gate catches — see
# docs/atomic-fact-fanout/pm-c03-include-derived-blast-radius.md §4.
INCLUDE_DERIVED_DEFAULT = True
# ``SQL_SCORING_PARAM_KEYS`` — the set both search-path builders project through
# before sending ``search_params`` — is re-exported from ``common.constants``
# above, because storage reads the same set and the drift that matters is
# set-against-SQL.
# A26: recall_count is bumped for every RETURNED row, used or not (see
# TrackRecalls + memory_increment_recall), and feeds recall_boost back into the
# rank score — a self-reinforcing "returned → boosted → returned" loop with no
# usefulness signal. The cap stays dialed down so the boost cannot hijack
# rankings while the counter is return-fed: at cap=1.1 a popular-but-useless row
# can only overtake a more-relevant one whose base score is <10% higher (was
# <50% at cap=1.5), and the shorter decay window lets stale popularity fade in
# ~2 weeks instead of a quarter.
#
# A41 — the confirmation-gated path the A26 interim pointed at now exists,
# behind ``recall_boost_source`` (below / SEARCH_KNOBS): 1 feeds the boost from
# ``metadata._system.recall_used_count`` — bumped only when an agent reports an
# outcome naming the memory in ``related_ids`` (evolve, the platform's explicit
# "I acted on these memories" signal) — instead of from recall_count. The
# returned counter keeps accruing under either source (lifecycle/insights
# consumers read it as "was returned", and it is the counterfactual for the
# returned-vs-used measurement), so the flip is measured, not assumed, and
# reversible. Held at 0 until that measurement validates it per tenant.
RECALL_BOOST_CAP = 1.1  # max multiplier from frequent recall (A26: dialed down from 1.5)
RECALL_DECAY_WINDOW_DAYS = 14  # only recalls within this window contribute to boost (A26: from 90)
# A41: which counter feeds recall_boost. 0 = recall_count (bump-on-return —
# current behaviour, byte-identical scoring SQL). 1 = the confirmed-use counter
# (see the block above). Global default; flip per tenant via
# ``search.default_profile.recall_boost_source``, or fleet-wide for an on-prem
# install via the env var (defensive parse — a garbage value falls back to the
# default with a stderr WARN instead of crashing import, #1441 pattern; any
# value other than 1 keeps the return-fed source, mirroring storage's own
# ``== 1`` read so a typo fails closed to today's behaviour).
RECALL_BOOST_SOURCE = 1 if read_int_env("CAURA_RECALL_BOOST_SOURCE", 0, minimum=0) == 1 else 0

# ── Recall summary ──
MEMORY_RECALL_SUMMARY_TEMPERATURE = 0.3
# Hard cap on recall-summary generation. The recall LLM call is non-streaming and
# output-bound, so the full generation time is exposed to the caller; this ceiling
# bounds the worst-case p95+ tail (prod /recall was routinely 5-15s, traced to long
# summary generations on the recall model). Halved from 1000 to 500: kept at 500
# rather than lower because RECALL_PROMPT still emits step-by-step reasoning BEFORE
# the answer, so too tight a cap would truncate the answer itself. If that
# chain-of-thought is later trimmed from the prompt, this can drop toward ~400.
# A thinking model's thoughts count against this cap too, and a completion cut at
# it raises in ``complete_text``, so recall falls back rather than serving it.
MEMORY_RECALL_SUMMARY_MAX_TOKENS = 500

# ── Insights ──
INSIGHTS_MAX_MEMORIES = 50  # max memories per analysis pass (token budget ~10k)
INSIGHTS_TEMPERATURE = 0.3  # analytical, not creative
INSIGHTS_DISCOVER_SAMPLE_SIZE = 200  # memories to sample for vector clustering
# Trailing window the discover sample is spread over. Without it the sample is
# "newest N", which on a busy tenant spans hours — discover then clusters
# yesterday's activity instead of the corpus, and consecutive nightly runs
# re-find the same shapes in near-identical slices.
INSIGHTS_DISCOVER_WINDOW_DAYS = 30
INSIGHTS_DISCOVER_CLUSTERS = 6  # k-means cluster count for discover mode
# Trailing window for the patterns read. Semantically aligned with the mode
# (the prompt analyzes "recent" memories) — but primarily a cost bound: the
# title-dedup subquery computes window functions over every row matching the
# filters, so an unbounded patterns read would scan the tenant's whole active
# history to return 50 deduped rows (pre-dedup it early-terminated on the
# (tenant_id, created_at DESC) index). Separate from the discover window so
# the two modes stay independently tunable.
INSIGHTS_PATTERNS_WINDOW_DAYS = 30
# Same cost bound for the failures and stale reads (their weight/recall
# predicates prune less and less as the corpus grows; the dedup subquery has
# no inner LIMIT). 90 days — deliberately wider than the stale mode's own
# 30/14-day age thresholds, which rows must EXCEED to qualify: stale now
# surfaces the 30-90-day "recently became stale" band instead of perpetually
# re-reporting the same ancient tail (which is the archive-stale lifecycle
# job's business, not nightly reporting's).
INSIGHTS_FAILURES_WINDOW_DAYS = 90
INSIGHTS_STALE_WINDOW_DAYS = 90
INSIGHTS_FOCUS_MODES = ("contradictions", "failures", "stale", "divergence", "patterns", "discover")

# Shared scope enum used by caura_list, caura_insights, caura_evolve and
# their REST counterparts. Trust-level gating per scope lives in the individual
# handlers (trust_service.require_trust); this tuple is the single source of
# truth for "what values are accepted".
VALID_SCOPES = ("agent", "fleet", "all")

# ── Evolve (Karpathy Loop) ──
EVOLVE_SUCCESS_DELTA = 0.1  # weight increase on success
EVOLVE_FAILURE_DELTA = -0.15  # weight decrease on failure (asymmetric — failures propagate faster)
EVOLVE_PARTIAL_DELTA = 0.03  # slight nudge for partial outcomes
EVOLVE_WEIGHT_FLOOR = 0.05  # never reduce weight below this (archival value)
EVOLVE_WEIGHT_CAP = 1.0  # never increase weight above this
EVOLVE_RULE_CONFIDENCE_THRESHOLD = 0.5  # min LLM confidence to persist a generated rule
EVOLVE_RULE_TEMPERATURE = 0.3  # analytical rule generation
EVOLVE_OUTCOME_TYPES = ("success", "failure", "partial")
EVOLVE_MAX_RELATED_IDS = 50  # cap on memories touched per evolve call

# ── Pagination ──
DEFAULT_LIST_LIMIT = 50
MAX_LIST_LIMIT = 500
DEFAULT_AUDIT_LIMIT = 50
MAX_AUDIT_LIMIT = 200
# GET /audit-log answers a bare list, so its keyset cursor travels in a
# response header: a body envelope would break every existing caller.
AUDIT_NEXT_CURSOR_HEADER = "X-Next-Cursor"
DEFAULT_ENTITY_LIMIT = 100
# GET /agents (L-186): a page of at most this many, and by default this many,
# meant to hold a whole tenant. Also a bare list, so the next page's offset
# travels in a header when there is one.
MAX_AGENT_LIST_LIMIT = 1_000
AGENT_NEXT_OFFSET_HEADER = "X-Next-Offset"

# ── Agent trust levels ──
DEFAULT_TRUST_LEVEL = 1
MIN_TRUST_LEVEL = 0
MAX_TRUST_LEVEL = 3

# ── Auth ──
API_KEY_HEADER = "X-API-Key"
API_KEY_PREFIX = "mc_"

# ── Fleet heartbeat ──
NODE_STALE_SECONDS = 90
NODE_OFFLINE_SECONDS = 300

# ── Memory Crystallizer ──
CRYSTALLIZER_STALE_DAYS = 180
CRYSTALLIZER_STALE_MAX_WEIGHT = 0.3
CRYSTALLIZER_DEDUP_THRESHOLD = 0.95
# CRYSTALLIZER_SHORT_CONTENT_CHARS now lives in common/ (re-exported above) —
# core-storage-api needs the same bound to list short-content candidates.
CRYSTALLIZER_LOW_EMBEDDING_COVERAGE_PCT = 90
CRYSTALLIZER_HIGH_PENDING_PCT = 20
CRYSTALLIZER_HIGH_PII_COUNT = 10
CRYSTALLIZER_MAX_BATCH_SIZE = 50  # max memories per crystallization batch
CRYSTALLIZER_MIN_CLUSTER_SIZE = 3  # min memories in a cluster to trigger crystallization
CRYSTALLIZER_DEDUP_BATCH_SIZE = 500  # memories per ANN batch during dedup scan
# A batch that times out is retried at this size, and a window that times out
# at this size is skipped for this run. Straight here rather than halving: the
# batch that timed out in prod needed ~13x storage's 60s statement timeout
# (770s, ~1.5s per row), and every halving step on the way down would cost
# another timeout on the primary. 25 rows at that rate is ~40s.
CRYSTALLIZER_DEDUP_RETRY_BATCH_SIZE = 25
# Wall-clock budget for one dedup sweep. No batch starts after it is spent; the
# rows swept so far are kept and the next run carries on from them.
CRYSTALLIZER_DEDUP_SWEEP_BUDGET_SECONDS = 300.0
CRYSTALLIZER_DEDUP_NEIGHBORS = 5  # top-K neighbors to check per memory
CRYSTALLIZER_MAX_DEDUP_PAIRS = 1000  # safety valve: cap total near-dup pairs per run

# ── Interviewer (Phase 1) ──
# Scheduled reflective work-reports (docs/plans/interviewer-phase1-decisions.md).
INTERVIEW_MAX_EVENTS_PER_SUBMIT = (
    500  # plugin-side submit cap; the cursor-driven catch-up loop drains any backlog
)
INTERVIEW_EVENT_MAX_CHARS = 8_000  # per-event content truncation before masking/prompting
# Furthest one submit may move a node's watermark past its committed cursor.
# The watermark is max-preserving, so an over-long jump is unrecoverable: the
# scheduler asks from ``last_seq + 1`` and every real event below it is never
# interviewed. A legitimate gap comes only from the plugin compacting its
# buffer (oldest half dropped at 50 MB, ``INTERVIEW_BUFFER_MAX_BYTES`` in
# plugin/src/env.ts), and even 50 MB of the smallest possible event lines
# (~80 bytes) is ~625k seqs — so a jump beyond this is never a real backlog.
INTERVIEW_MAX_CURSOR_ADVANCE = 1_000_000
INTERVIEW_CHUNK_MAX_CHARS = 96_000  # ~24k tokens per map-phase chunk
INTERVIEW_MAX_ITEMS_PER_SECTION = 15  # 6 sections x 15 = 90, safely under BULK_MAX_ITEMS
INTERVIEW_MAX_KEYSTONES_IN_PROMPT = 8
INTERVIEW_TEMPERATURE = 0.2

# ── Bulk write ──
BULK_MAX_ITEMS = 100  # max memories per bulk request
BULK_ENRICHMENT_CONCURRENCY = 10  # max parallel enrichment calls in bulk mode
BULK_REEMBED_PATCH_CONCURRENCY = 8  # max parallel embedding PATCHes after a bulk re-embed (L-184)
# Outer cap on the whole enrichment gather. One hung provider call would
# otherwise stall the batch; on timeout, completed slots keep their values
# and pending ones stay None (same as a per-item provider error). Should
# stay below `settings.request_timeout_seconds` in config.py so this fires
# before the outer request budget.
BULK_ENRICHMENT_TOTAL_TIMEOUT_SECONDS = 30.0
# Outer cap on the embedding-batch call in the bulk path. Embed runs
# *before* enrichment in ``create_memories_bulk`` (CAURA-595 sequencing),
# so the worst-case time-to-storage is ``embed + enrich``. The validator
# in config.py uses both this and the enrichment cap to prove the
# ``storage_bulk_timeout_seconds`` per-phase deadline can fire before the
# umbrella ``bulk_request_timeout_seconds``.
BULK_EMBEDDING_TIMEOUT_SECONDS = 30.0

# Margin over the concurrency gate for the opportunistic embed's default budget,
# and the floor that margin can't take it below.
_STRONG_EMBED_GATE_MARGIN_SECONDS = 3.0
_STRONG_EMBED_MIN_SECONDS = 8.0


def _default_strong_embed_timeout(gate_seconds: float, required_seconds: float) -> float:
    """Default budget for the opportunistic bulk embed.

    Derived from the gate rather than fixed, so raising
    ``EMBEDDING_GATE_TIMEOUT_SECONDS`` — an operator's env var — can never leave a
    deployment unable to start. A fixed literal here would do exactly that: any
    install that had already raised the gate past it would fail the startup
    ordering check on upgrade, fixable only by a code change.

    Must land STRICTLY between the two, since that is what the startup validator
    enforces: ``gate < budget < required``. Clamping to ``required_seconds`` is not
    enough — for a gate within the margin of the cap that clamp lands exactly ON
    the cap, and the validator then refuses to start for an operator who only
    raised the gate to a legitimate value below it. So when the full margin doesn't
    fit, take the midpoint of the remaining room, which is strictly inside the
    bound for any ``gate < required``.

    A gate at or above the cap has no such room, and is incoherent on its own terms
    — it would outlive the embed it gates. That returns ``required_seconds`` and
    lets the validator say so rather than papering over it.
    """
    preferred = max(_STRONG_EMBED_MIN_SECONDS, gate_seconds + _STRONG_EMBED_GATE_MARGIN_SECONDS)
    if preferred < required_seconds:
        return preferred
    if gate_seconds < required_seconds:
        return (gate_seconds + required_seconds) / 2.0
    return required_seconds


# Cap on the *opportunistic* bulk embed — the one a ``write_mode="strong"`` item
# triggers on a deployment that otherwise defers. Much tighter than the required
# cap above, because this branch's documented fallback is "defer to the backfill
# anyway": spending 30s to reach an outcome that was free is latency charged to
# every other item in the batch, none of which asked for inline embedding.
#
# Must stay ABOVE ``EMBEDDING_GATE_TIMEOUT_SECONDS``, which is deliberately set
# below callers' deadlines so a saturated concurrency gate surfaces as
# attributable backpressure rather than an anonymous caller timeout. Drop below it
# and every gate-saturated strong write is reported as a generic embed failure.
#
# The default is derived from that gate so the ordering holds however the operator
# tunes it, and is env-overridable so a deployment that needs a specific value has
# a config-only lever rather than a code change. ``_validate_timeout_ordering`` in
# config.py still rejects an explicit override that conflicts with the gate.
BULK_STRONG_EMBED_TIMEOUT_SECONDS = read_float_env(
    "BULK_STRONG_EMBED_TIMEOUT_SECONDS",
    _default_strong_embed_timeout(EMBEDDING_GATE_TIMEOUT_SECONDS, BULK_EMBEDDING_TIMEOUT_SECONDS),
)

# ── Lifecycle automation ──
# ``LIFECYCLE_STALE_ARCHIVE_WEIGHT`` is re-exported from
# ``common.constants`` (see top of this file) — canonical location is
# ``common`` so core-worker can read the same value without depending
# on core-api.

# ── Entity extraction: asking again after every provider failed ──
# Seconds to wait before each further run of the whole provider chain, when every
# provider was reached and failed on something asking again may fix (a 429, a
# 5xx, a timeout), before extraction settles for the regex heuristic. A per-minute
# quota like Vertex's clears in about a minute; the second wait covers a longer
# burst. Extraction runs in a background task, so no request waits on these.
ENTITY_EXTRACTION_PROVIDER_RETRY_DELAYS_S: tuple[float, ...] = (60.0, 300.0)

# ── Entity extraction quality filter ──
MIN_ENTITY_NAME_LENGTH = 2  # single-char "entities" are never meaningful
ENTITY_NAME_BLOCKLIST: frozenset[str] = frozenset(
    {
        "team",
        "meeting",
        "project",
        "system",
        "process",
        "approach",
        "update",
        "issue",
        "change",
        "result",
        "group",
        "company",
        "person",
        "user",
        "client",
        "thing",
        "stuff",
        "idea",
        "work",
        "code",
    }
)

# ── Entity resolution (embedding-based) ──
ENTITY_RESOLUTION_THRESHOLD = 0.85  # cosine similarity above this → same entity

# ── Cross-memory entity linking ──
ENTITY_EMBEDDING_BACKFILL_BATCH_SIZE = 100
# Unchecked entities per ``POST /entities/resolve``. The resolve step sends
# batches until one comes back short or the budget below is spent; each batch
# is stamped, so the next night starts past it. 500 lookups at ~12ms through
# the name index plus their merges fit well inside the 120s storage budget.
ENTITY_RESOLUTION_BATCH_SIZE = 500
# Wall-clock budget for one tenant's resolve step. No batch starts after it is
# spent, as with ``CRYSTALLIZER_DEDUP_SWEEP_BUDGET_SECONDS``.
ENTITY_RESOLUTION_SWEEP_BUDGET_SECONDS = 300.0
CROSS_LINK_SIMILARITY_THRESHOLD = 0.75
CROSS_LINK_TEXT_VERIFY = True
# Halved from 200 on 2026-09-18. ``LifecycleAudit.entity_link`` runs the
# pipeline ONCE per org per tick with no batch loop, so this is the entire
# per-run budget for the sweep, and 200 candidates x a per-candidate ANN
# search over the tenant's entities outran the 120s storage budget on the
# largest staging tenant. The other consumer
# (``_discover_cross_links_for_memory``) passes a single
# ``target_memory_ids``, so this cap never binds there.
#
# The cost is convergence, not coverage: a tenant with more than this many
# under-linked memories now needs more nightly ticks to finish. Acceptable
# for a daily janitor whose activity gate already no-ops idle tenants.
CROSS_LINK_MEMORY_BATCH_SIZE = 100
MIN_COOCCURRENCE_FOR_RELATION = 2
RELATION_REINFORCE_DELTA = 0.1
MAX_RELATION_WEIGHT = 1.0
RELATION_INFERENCE_BATCH_SIZE = 500


def _relation_weight(relation_type: str, row_weight: float) -> float:
    """Compute effective weight for a relation edge.

    Combines the per-type semantic weight (from RELATION_TYPE_WEIGHTS) with the
    per-row weight stored in the DB (default 1.0). Relocated here from the
    deleted ``repositories`` package (Fix 2 final cleanup).
    """
    type_w = RELATION_TYPE_WEIGHTS.get(relation_type.lower(), DEFAULT_RELATION_TYPE_WEIGHT)
    return type_w * row_weight


# F9 — what an empty keystone set should say. Shared by the REST envelope and
# the MCP tool so the two surfaces cannot drift into saying different things
# about the same state.
#
# Agents are taught to call keystones at every session start and obey what comes
# back. A tenant that never authored a rule pays that round-trip and receives
# ``count: 0`` — which is indistinguishable, to the caller, from "this tenant
# has no standing policy", from "authoring failed", and from "you asked the
# wrong scope". The agent's reasonable inference is the first, so it stops
# asking and carries standing constraints in recall instead, which is the exact
# thing keystones exist to prevent.
#
# Emitted ONLY on the empty result, so tenants with rules pay nothing, and it is
# a RESPONSE field rather than schema — it does not touch the ``tools/list``
# token ceiling that ``_AGENT_ID_DESC`` had to respect
# (tests/test_mcp_token_budget.py).
KEYSTONES_EMPTY_HINT = (
    "No keystone rules are authored for this scope. Authoring is a separate, "
    "trust-gated step (caura_keystones_set, trust >= 1 for a self-authored "
    "agent-scoped rule, >= 2 otherwise) — an empty result does not mean the "
    "call failed. Until rules exist, standing constraints have to travel in "
    "recall instead of being pinned here."
)


# A ``skills`` doc_id, on REST ``POST /documents`` and MCP ``caura_doc`` alike
# (L-105: MCP kept its own copy without the prefix). Slugs become directory
# names on plugin-side reconciliation, so the shape is filesystem-safe. The
# optional ``forge/`` or ``agent/`` prefix is the Skill Factory's doc_id
# namespacing: Forge candidates land as ``forge/<slug>`` and agent-direct
# writes as ``agent/<slug>``; ``manual``/``imported`` rows keep plain ``<slug>``.
SKILL_SLUG_RE = re.compile(r"^(?:forge/|agent/)?[a-z0-9][a-z0-9._-]{0,99}$")
