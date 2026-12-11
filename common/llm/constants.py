"""LLM-provider constants — moved from ``core_api.constants`` (CAURA-595).

Mirrors ``common/embedding/constants.py``. core-api's ``constants.py``
keeps re-exports for back-compat; new code should import from here.
"""

from __future__ import annotations

import os
import sys

from common.env_utils import read_float_env as _read_float_env
from common.env_utils import read_int_env

# ── Provider model defaults ──────────────────────────────────────────

VERTEX_LLM_DEFAULT_MODEL = "gemini-2.0-flash-lite"
GEMINI_DEFAULT_MODEL = os.environ.get(
    "GEMINI_DEFAULT_MODEL", "gemini-3.1-flash-lite-preview"
)

# OpenAI's chat-completions base URL — used by ``OpenAILLMProvider``
# (and for openrouter / anthropic compat where the API mirrors OpenAI's
# shape, with the base URL swapped via tenant-config override).
OPENAI_CHAT_BASE_URL = "https://api.openai.com/v1"


def openai_chat_base_url() -> str:
    """The OpenAI chat endpoint this deployment uses.

    ``PLATFORM_LLM_BASE_URL`` (operator env, never tenant config) points every
    OpenAI chat call at an OpenAI-compatible endpoint instead: a metering or
    caching proxy, a gateway, or a self-hosted model server. It mirrors
    ``PLATFORM_EMBEDDING_BASE_URL``. Read at call time, so a restart is not
    needed in tests; unset or blank keeps ``api.openai.com``.
    """
    configured = (os.environ.get("PLATFORM_LLM_BASE_URL") or "").strip().rstrip("/")
    return configured or OPENAI_CHAT_BASE_URL


# Anthropic + OpenRouter base URLs and default models. The
# ``OpenAILLMProvider`` works against any of these endpoints by varying
# ``base_url``; the registry picks the right tuple based on
# ``ProviderName``.
ANTHROPIC_CHAT_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_DEFAULT_MODEL = os.environ.get(
    "ANTHROPIC_DEFAULT_MODEL", "claude-haiku-4-5-20251001"
)  # Anthropic API requires native model IDs
OPENROUTER_CHAT_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_DEFAULT_MODEL = os.environ.get(
    "OPENROUTER_DEFAULT_MODEL", "openai/gpt-5.4-nano"
)
ATLASCLOUD_CHAT_BASE_URL = "https://api.atlascloud.ai/v1"
ATLASCLOUD_DEFAULT_MODEL = os.environ.get(
    "ATLASCLOUD_DEFAULT_MODEL", "openai/gpt-4.1-mini"
)
CHEAPERINFERENCE_CHAT_BASE_URL = "https://api.cheaperinference.com/v1"
CHEAPERINFERENCE_DEFAULT_MODEL = os.environ.get(
    "CHEAPERINFERENCE_DEFAULT_MODEL", "gpt-5.4-nano"
)

# ── Retry policy ─────────────────────────────────────────────────────

# Retries on primary provider before falling back to a secondary
# provider (configured via ``call_with_fallback``). Linear backoff
# rather than exponential because the LLM call is already slow (1-3s)
# and a multi-second backoff would push the request past timeout.
#
# This is the ONLY retry layer, which it previously was not — see
# ``LLM_PROVIDER_MAX_RETRIES``. Worth reading the two together: the
# reason for linear backoff above is the same reason a second, hidden,
# EXPONENTIAL backoff underneath it was wrong.
LLM_RETRY_ATTEMPTS = 2
LLM_RETRY_DELAY_S = 1.0

# Longest ``Retry-After`` this layer will actually wait out.
#
# Pinning the SDK's retries (below) also dropped its ``Retry-After``
# compliance, so ``call_with_retry`` honours the header itself now — but it
# cannot honour it unconditionally, because every budget above it is small
# and fixed:
#
#   dedup_judge            per-attempt wait_for   10 s
#   recall_service         per-attempt wait_for   15 s
#   BULK_ENRICHMENT_TOTAL_TIMEOUT_SECONDS         30 s
#   enrichment_inline_timeout_seconds             35 s
#
# A provider saying "come back in 60 s" is entirely normal, and sleeping
# that out inside a 15 s budget is strictly worse than not retrying: the
# outer timeout fires having spent the whole window asleep. So a hint over
# this cap ends the retry loop instead, which hands the call to
# ``call_with_fallback``'s second provider — the right response to "this
# provider is rate-limited for the next minute", and one the old hidden
# SDK retries could never make because they had no idea a fallback
# existed.
#
# 5 s because it must leave room for the retry it precedes: the tightest
# budget is 10 s and a request can take ``OPENAI_REQUEST_TIMEOUT_SECONDS``,
# so anything much larger cannot fit a wait AND an attempt.
LLM_MAX_RETRY_AFTER_S = _read_float_env("LLM_MAX_RETRY_AFTER_S", 5.0)

# Fraction of the delay added as random jitter, so concurrent callers stop
# retrying in lockstep.
#
# The lockstep is real, not theoretical: ``BULK_ENRICHMENT_CONCURRENCY``
# is 10, so a bulk write fires ten enrichment calls at once. With a purely
# linear delay, a provider that rate-limits the batch gets all ten back at
# the same instant, one second later — which is how a rate limit sustains
# itself. Jitter is part of the same fix as the header handling above:
# both are about not hammering a provider that just said no.
#
# Additive only (see ``call_with_retry``), so it can never undercut a
# ``Retry-After``. ``random`` rather than ``secrets`` is deliberate — this
# schedules a sleep, it does not protect anything.
#
# Floored at 0 rather than trusted, because "additive only" is an
# invariant this value can break: ``read_float_env`` deliberately permits
# negatives, and a negative fraction makes ``random.uniform`` return an
# offset that SUBTRACTS from the delay — sleeping less than a provider's
# ``Retry-After`` asked for, which is the one thing the ordering in
# ``call_with_retry`` exists to prevent. An env var must not be able to
# invert a documented guarantee silently.
_jitter_requested = _read_float_env("LLM_RETRY_JITTER_FRACTION", 0.25)
LLM_RETRY_JITTER_FRACTION = max(0.0, _jitter_requested)
if _jitter_requested != LLM_RETRY_JITTER_FRACTION:
    # stderr, not a logger: structured logging is not wired up at import
    # time, and this is the same channel ``read_int_env`` uses.
    print(
        f"WARN: LLM_RETRY_JITTER_FRACTION ({_jitter_requested}) cannot be "
        "negative — jitter may only lengthen a retry delay, never shorten it; "
        "clamping to 0.0",
        file=sys.stderr,
    )

# Retries the OpenAI-compatible SDK performs INSIDE one provider call.
# Zero, so ``call_with_retry`` above is the whole retry policy.
#
# Left unset, the SDK applies ``DEFAULT_MAX_RETRIES = 2`` — three HTTP
# requests per call, on 429/408/409/5xx and connection errors. Nothing
# pinned it, so the real request count was the PRODUCT of every layer:
#
#   call_with_fallback (2 providers)
#     x call_with_retry (LLM_RETRY_ATTEMPTS = 2)
#       x the SDK (3 requests)
#   = up to 12 HTTP requests for one logical LLM call, where the code
#     reads as 4.
#
# Invisible at every level that could have caught it: SDK retries emit no
# log line, so ``call_with_retry``'s "attempt 1/2 failed" covered up to
# three real requests, and the two are indistinguishable in any provider
# dashboard or spend report.
#
# Three concrete harms, not tidiness:
#
#  1. It overrode callers that had explicitly opted OUT of retrying.
#     ``recall_service`` passes ``max_attempts=1`` precisely to fail fast
#     to the fallback provider rather than retry a slow primary — and
#     then got three tries anyway, with exponential backoff, inside a
#     15 s budget.
#  2. It broke the timeout arithmetic that the inline and bulk ceilings
#     were derived from. ``OPENAI_REQUEST_TIMEOUT_SECONDS`` is per
#     REQUEST, so one "attempt" is up to 75 s — over
#     ``enrichment_inline_timeout_seconds`` (35 s) and
#     ``BULK_ENRICHMENT_TOTAL_TIMEOUT_SECONDS`` (30 s) on the FIRST
#     attempt, when both were sized believing an attempt was one request.
#  3. Its backoff contradicts the documented policy directly. The comment
#     above chose linear delay because "a multi-second backoff would push
#     the request past timeout" — while the SDK was applying exactly that
#     underneath, inside the budget the choice was protecting.
#
# Accepted cost, stated plainly: the SDK honours ``Retry-After`` and
# jitters its backoff, and ``call_with_retry`` does neither. That matters
# more here than on the embedding side, because this client serves three
# HOSTED APIs with real per-org rate limits (OpenAI, Anthropic,
# OpenRouter) rather than a self-hosted backend. It is still the right
# trade today: callers wrap each attempt in ``asyncio.wait_for`` at 10-15 s,
# which cancels a respectful ``Retry-After`` wait long before it
# completes, so the compliance was mostly theoretical. The real fix is to
# teach ``call_with_retry`` about ``Retry-After`` — where it is visible
# and inside the budget accounting — not to keep a second retry layer
# that no caller can see.
#
# ``minimum=0`` because 0 is the intended value and ``read_int_env``'s
# usual floor of 1 would make it arrive by FALLING BACK rather than by
# being accepted. Env-tunable purely so an incident can restore the old
# behaviour without a deploy.
LLM_PROVIDER_MAX_RETRIES = read_int_env("LLM_PROVIDER_MAX_RETRIES", 0, minimum=0)

# Output-token ceiling for JSON completions (``complete_json``). Legit
# outputs are small — enrichment ~150 tokens, entity graphs a few
# thousand — but prod 2026-08-26 saw gemini-2.5-flash-lite emit runaway
# ~50k-token JSON that the API truncated mid-string, surfacing as a
# JSONDecodeError deep inside a 200KB partial payload (~7% of entity
# extractions fell back to the keyword heuristic). The cap makes a
# runaway fail fast and cheap; the truncation itself is detected via
# ``finish_reason`` and raised as a clear, retryable ValueError instead
# of a parse error (see providers/_truncation.py).
LLM_JSON_MAX_OUTPUT_TOKENS = read_int_env("LLM_JSON_MAX_OUTPUT_TOKENS", 8192)

# Fallback model for OpenAI-compatible providers when the tenant's
# configured model is not set — env-overridable so on-call can swap to
# a cheaper / different family without a redeploy.
LLM_FALLBACK_MODEL_OPENAI = os.environ.get("LLM_FALLBACK_MODEL_OPENAI", "gpt-5.4-nano")


# Per-call timeout passed to the OpenAI/Anthropic/Openrouter SDK.
# Without an explicit value the SDK rides httpx's default — long
# enough that a single hung upstream call eats the whole enrichment
# budget silently. 25s gives the provider room to respond while still
# leaving budget for one retry under the inline ceiling.
#
# That last clause only holds now that ``LLM_PROVIDER_MAX_RETRIES`` is
# pinned. This value is per REQUEST, and the SDK's own default made one
# ATTEMPT up to three of them — 75 s, past the 35 s inline ceiling on the
# first attempt, so the budget for a retry never existed.
OPENAI_REQUEST_TIMEOUT_SECONDS = _read_float_env("OPENAI_REQUEST_TIMEOUT_SECONDS", 25.0)

# The same per-request bound for the google-genai SDK (Vertex and Gemini).
# Its default is no timeout at all, and the providers run the SDK in
# ``asyncio.to_thread``: one stalled upstream call held a worker's enrich loop
# and a core-api executor thread until Google's side gave up, if ever.
GOOGLE_GENAI_REQUEST_TIMEOUT_SECONDS = _read_float_env(
    "GOOGLE_GENAI_REQUEST_TIMEOUT_SECONDS", 25.0
)


# Hard ceiling on the *whole* business/personal pre-gate classification —
# across retries and any provider fallback — enforced by the classifier itself
# (``classify_business_personal`` wraps the call in ``asyncio.wait_for``). The
# pre-gate is a fast, fail-open go/no-go that runs inline on the write path
# BEFORE the row is written, so a slow or unreachable provider must never stall
# a write: exceeding this ceiling fails open (the post-enrichment gate remains
# the backstop). Deliberately aggressive — much tighter than the per-call SDK
# read timeout above — because the cost of a too-low value is only a missed
# early-reject, never a blocked write. Env-tunable per deployment.
PREGATE_CLASSIFIER_TIMEOUT_SECONDS = _read_float_env(
    "PREGATE_CLASSIFIER_TIMEOUT_SECONDS", 5.0
)


# ── httpx pool sizing for OpenAI-compatible providers ────────────────
#
# CAURA-627: the SDK rides httpx's default (100 max_connections / 20
# keepalive). Under bulk-write storms — 100-item batches with
# ``BULK_ENRICHMENT_CONCURRENCY=10`` x ``per_tenant_write_concurrency=16``
# in flight per worker — the pool saturates and queues subsequent
# requests, including other tenants'. The defaults were sized for
# request/response patterns where one user's bursty fan-out doesn't
# sit on top of another tenant's traffic; our hot-path enrichment is
# exactly that pattern.
#
# Sized for headroom over the worst-case fan-out per process. Env-
# tunable so an operator can adjust during an incident (e.g. if the
# upstream provider's per-IP cap is hit) without a redeploy.
from common.env_utils import (  # noqa: E402 — intentional late import, see module docstring
    clamp_keepalive,
)

OPENAI_HTTPX_MAX_CONNECTIONS = read_int_env("OPENAI_HTTPX_MAX_CONNECTIONS", 200)
OPENAI_HTTPX_MAX_KEEPALIVE_CONNECTIONS = clamp_keepalive(
    OPENAI_HTTPX_MAX_CONNECTIONS,
    read_int_env("OPENAI_HTTPX_MAX_KEEPALIVE_CONNECTIONS", 50),
)


# ── httpx per-phase timeouts for OpenAI-compatible providers ─────────
#
# Passing a bare float to ``AsyncOpenAI(timeout=...)`` keeps httpx's
# default 5 s connect/pool phases. On Cloud Run with a VPC connector in
# ``all-traffic`` egress mode, EVERY outbound call (including public
# LLM APIs) rides the connector + Cloud NAT, and a cold connection —
# first call after idle, keepalive pool drained, NAT state churn —
# intermittently exceeds 5 s. Observed in prod as a steady trickle of
# ``httpcore.ConnectTimeout`` from the enrichment / entity-extraction
# handlers ("pubsub handler raised; nacking for redelivery" +
# "Entity extraction failed" — the latter permanently skips entity
# links for that memory). The read phase stays governed by
# ``OPENAI_REQUEST_TIMEOUT_SECONDS``; only connect/pool get headroom.
OPENAI_HTTPX_CONNECT_TIMEOUT_SECONDS = _read_float_env(
    "OPENAI_HTTPX_CONNECT_TIMEOUT_SECONDS", 15.0
)
# None ⇒ the pool phase tracks the per-instance request budget
# (``request_timeout_seconds``), keeping exact parity with the
# bare-float behaviour this replaced for EVERY configuration — a
# deployment running OPENAI_REQUEST_TIMEOUT_SECONDS=60 previously got a
# 60 s pool wait and still does. Set the env var only to decouple them
# (e.g. fail-fast under pool pressure).
OPENAI_HTTPX_POOL_TIMEOUT_SECONDS: float | None = _read_float_env(
    "OPENAI_HTTPX_POOL_TIMEOUT_SECONDS", None
)
