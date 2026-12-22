"""Background worker: extract entities from a memory and upsert them."""

import asyncio
import logging
import random
import re
import traceback
from collections.abc import Sequence
from typing import Any, Final, Literal
from uuid import UUID

from common import entity_naming as _entity_naming
from common.background_work import BackgroundWorkDeferred
from common.constants import SINGLE_VALUE_PREDICATES
from common.embedding import get_embedding, get_embeddings_batch
from common.entity_naming import canonical_match_key
from common.llm.constants import LLM_RETRY_JITTER_FRACTION
from common.usage import scoped
from core_api.clients.storage_client import get_storage_client
from core_api.constants import (
    CROSS_LINK_MEMORY_BATCH_SIZE,
    CROSS_LINK_SIMILARITY_THRESHOLD,
    CROSS_LINK_TEXT_VERIFY,
    ENTITY_EXTRACTION_PROVIDER_RETRY_DELAYS_S,
    ENTITY_NAME_BLOCKLIST,
    ENTITY_RESOLUTION_THRESHOLD,
    MIN_ENTITY_NAME_LENGTH,
)
from core_api.schemas import RelationUpsert
from core_api.services import neo4j_graph
from core_api.services.abbreviations import defined_abbreviations, initials, looks_like_abbreviation
from core_api.services.audit_service import log_action
from core_api.services.background_retry import defer_work
from core_api.services.entity_extraction import (
    ExtractedGraph,
    ProvidersUnavailableError,
    UnretryableProviderFailureError,
    degraded_graph,
    extract_entities_from_content,
)
from core_api.services.entity_service import upsert_relation
from core_api.services.task_tracker import record_task_failure

logger = logging.getLogger(__name__)

# 09/02 L-37. Relation upserts are one HTTP POST each and run concurrently;
# this bounds the fan-out so a memory with a large graph cannot open dozens of
# simultaneous connections to core-storage-api. Matches the order of magnitude
# of the other per-item caps in this codebase (ingest preview 4, A19 admission
# 16) — high enough that the serial round-trips stop dominating, low enough
# that one memory's extraction is not a load event.
_RELATION_UPSERT_CONCURRENCY = 8

# A65 — map the extractor's free-form ``relation_type`` onto the canonical
# predicate vocabulary, so two rows that state the same attribute in different
# words compare equal on the deterministic RDF path.
#
# The extractor is asked for "a short verb phrase like works_on, uses,
# belongs_to" and answers in whatever shape it likes: "Managed By", "reports-to",
# "is located in". None of those equal ``managed_by`` / ``reports_to`` /
# ``located_in`` as strings, so without normalisation the write-back below would
# populate ``predicate`` with values that never match another row's.
#
# Deliberately conservative. It normalises SHAPE (case, spaces, hyphens, a
# leading "is_"/"has_" where the bare form is canonical) and nothing else — no
# synonym table, no stemming, no inference. A predicate that does not land in
# ``SINGLE_VALUE_PREDICATES`` after that is returned as None and the row keeps a
# NULL predicate, because a wrong predicate is worse than none: the RDF path
# treats (subject, predicate) as authoritative and would compare two unrelated
# attributes as if they were the same one.
_PREDICATE_PREFIXES: Final[tuple[str, ...]] = ("is_", "has_", "was_", "the_")


def _canonical_predicate(raw: str | None) -> str | None:
    """The canonical single-value predicate for an extracted relation, or None."""
    if not raw:
        return None
    norm = re.sub(r"[\s\-]+", "_", str(raw).strip().lower())
    norm = re.sub(r"[^a-z0-9_]", "", norm).strip("_")
    if not norm:
        return None
    # Strip FIRST, not last. The canonical set contains both spellings of
    # several predicates — ``is_located_in`` AND ``located_in``,
    # ``is_based_in`` AND ``based_in``, ``has_status`` AND ``status`` — so
    # returning the raw form when it happens to be canonical would let two rows
    # stating the SAME attribute land on two different canonical predicates and
    # never match. That is precisely the failure this function exists to remove,
    # so the bare form always wins and both spellings converge on it.
    for prefix in _PREDICATE_PREFIXES:
        if norm.startswith(prefix):
            stripped = norm[len(prefix) :]
            if stripped in SINGLE_VALUE_PREDICATES:
                return stripped
    if norm in SINGLE_VALUE_PREDICATES:
        return norm
    return None


# CAURA graph-build fix (A): reject literal VALUES and attribute/field NAMES so they
# never become entity nodes (and thus hub bridges that explode entity_lookup's pool).
# Shapes only — preserves legit named identifiers like "PR-2025-A" / "gpt-5.4-nano"
# (no underscores, contain letters) while dropping dates, numbers/money/percent, and
# snake_case field names (sla_uptime, q3_revenue, founded_year).
_LITERAL_OR_ATTR_RE = re.compile(
    r"^(?:"
    r"\d{4}-\d{2}-\d{2}"  # ISO date: 2024-03-23
    r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"  # slashed/dashed date
    r"|\$?\d[\d,]*(?:\.\d+)?\s*%?\s*[kmb]?"  # number / money / percent: 14402, $35.4M, 95.1%, 1935
    r"|[a-z][a-z0-9]*(?:_[a-z0-9]+)+"  # snake_case field/attribute name
    r")$",
    re.IGNORECASE,
)


# A42 / graph-build fix (B): the identifier guard lives in ``common.entity_naming``
# so the nightly duplicate resolver in core-storage-api applies the same rule.
_qualifier_signature = _entity_naming.qualifier_signature
_same_identifier_signature = _entity_naming.same_identifier_signature


def _is_valid_entity(name: str, blocklist: frozenset[str] | None = None) -> bool:
    """Reject obviously generic names that are not real named entities."""
    bl = blocklist if blocklist is not None else ENTITY_NAME_BLOCKLIST
    if len(name) < MIN_ENTITY_NAME_LENGTH or name.lower() in bl:
        return False
    # CAURA graph-build fix (A): drop literal values + attribute/field names. Dropping
    # the node cascades to its edges — relations require both endpoints to be persisted
    # nodes (relation loop: `if from_id and to_id`).
    if _LITERAL_OR_ATTR_RE.match(name.strip()):
        return False
    return True


def _merge_alias_into(item: dict, *names: str) -> None:
    """Fold ``names`` into an already-built upsert item's ``_aliases``.

    L-32. The second surface form that lands on a row already claimed by this
    batch contributes its alias to the FIRST item rather than becoming a second
    item for the same ``entity_id``. Everything else about the row is
    first-seen-wins — ``canonical_name``, ``entity_type``, ``name_embedding`` —
    so the alias list is the only field that has to accumulate, and it is
    exactly the field the lost update was destroying.

    Order-preserving and idempotent: appended in the order the extraction named
    them, and a name already present is not repeated. The ``_aliases`` value is
    read defensively because it comes from a storage response.
    """
    attrs = item.setdefault("attributes", {})
    aliases = list(attrs.get("_aliases") or [])
    for name in names:
        if name and name not in aliases:
            aliases.append(name)
    attrs["_aliases"] = aliases


def _apply_defined_abbreviations(
    content: str, filtered: list[tuple[str, str, str]]
) -> tuple[list[tuple[str, str, str]], dict[str, str]]:
    """Fold an abbreviation the memory defines into the name it abbreviates.

    Returns the entities with a trailing "(abbr)" dropped from the name and any
    separately extracted bare abbreviation removed (its role passes to the full
    name when it was the subject), plus ``{full_name: abbreviation}`` for the
    alias write. See ``core_api.services.abbreviations``.
    """
    found = defined_abbreviations(content, [name for name, _type, _role in filtered])
    if not found:
        return filtered, {}
    abbrs = {abbr for _full, abbr in found.values()}
    bare_subject = {name for name, _type, role in filtered if name in abbrs and role == "subject"}
    out: list[tuple[str, str, str]] = []
    alias_of: dict[str, str] = {}
    seen: set[str] = set()
    for name, entity_type, role in filtered:
        if name in abbrs and name not in found:
            continue
        if name in found:
            full, abbr = found[name]
            if abbr in bare_subject:
                role = "subject"
            name = full
            alias_of[full] = abbr
        key = canonical_match_key(name)
        if key in seen:
            continue
        seen.add(key)
        out.append((name, entity_type, role))
    if len([1 for _n, _t, r in out if r == "subject"]) > 1 and bare_subject:
        # The bare abbreviation was the subject and the full name was too: keep one.
        first = next(i for i, (_n, _t, r) in enumerate(out) if r == "subject")
        out = [(n, t, "mentioned" if r == "subject" and i != first else r) for i, (n, t, r) in enumerate(out)]
    return out, alias_of


async def _resolve_abbreviations(
    sc: Any,
    tenant_id: str,
    fleet_id: str | None,
    content: str,
    filtered: list[tuple[str, str, str]],
    resolved: list[dict | None],
) -> None:
    """Resolve an unmatched bare abbreviation ("rep") to the one entity of the
    fleet that carries it as an alias and whose name it abbreviates.

    Best effort and conservative: exactly one such entity, or nothing changes
    and the name goes on to similarity resolution as before.
    """
    for i, (name, _type, _role) in enumerate(filtered):
        if resolved[i] is not None or not looks_like_abbreviation(name, content):
            continue
        try:
            ids = await sc.fts_search_entities(
                {
                    "tokens": [name],
                    "tenant_id": tenant_id,
                    "fleet_ids": [fleet_id] if fleet_id else None,
                    # As name resolution: only this fleet's own entities.
                    "strict_fleet_scoping": True,
                }
            )
            rows = await sc.get_entities_by_ids(list(ids)[:20], tenant_id) if ids else {}
        except Exception:
            logger.warning("abbreviation lookup failed for tenant %s", tenant_id, exc_info=True)
            continue
        hits = [
            (eid, row)
            for eid, row in (rows or {}).items()
            if name in [str(a).lower() for a in ((row.get("attributes") or {}).get("_aliases") or [])]
            and initials(row.get("canonical_name") or "").endswith(name)
        ]
        if len(hits) == 1:
            eid, row = hits[0]
            resolved[i] = {"entity_id": eid, "canonical_name": row.get("canonical_name")}


async def _discover_cross_links_for_memory(
    memory_id: UUID,
    tenant_id: str,
    fleet_id: str | None,
) -> None:
    """Run cross-link discovery for a single memory after entity extraction.

    DB-free as of Fix 2 Ph6: the discover-cross-links step folds its candidate
    read + LATERAL match + ON-CONFLICT insert into one atomic core-storage-api
    call, so this calls the storage client directly (the single-step
    PipelineContext indirection — and its ``async_session`` — is no longer
    needed). Targeted mode keys off ``target_memory_ids``.
    """
    resp = await get_storage_client().discover_cross_links(
        tenant_id=tenant_id,
        fleet_id=fleet_id,
        batch_size=CROSS_LINK_MEMORY_BATCH_SIZE,
        threshold=CROSS_LINK_SIMILARITY_THRESHOLD,
        text_verify=CROSS_LINK_TEXT_VERIFY,
        target_memory_ids=[memory_id],
    )
    links = resp.get("links_created", 0)
    if links:
        logger.info(
            "Cross-link discovery created %d links for memory %s",
            links,
            memory_id,
        )


def _content_changed(row: dict, content: str) -> bool:
    """M-39: does the row hold different text from the text this run extracted?

    Only a string that differs counts. A row without a readable ``content``
    proves nothing, and the answer to "changed" is a reset, so it has to be
    earned.
    """
    stored = row.get("content")
    return isinstance(stored, str) and stored != content


async def _reset_and_re_extract(sc: Any, memory_id: UUID, tenant_id: str, row: dict) -> None:
    """M-39: replace the graph this run wrote for text the row no longer holds.

    The edit that changed the text ran its own reset before these rows existed,
    so it found nothing to clear. This is the same reset, run again now that
    there is something to clear. It also removes rows the edit's own
    re-extraction may already have written, which is why the current text is
    re-extracted here rather than left to that run.

    Inline, in this tracked task, rather than scheduled: the edit already
    scheduled one extraction, and a failure here is recorded against the same
    memory. Bounded by the edits themselves: the re-extraction is handed the
    text it just read, so it only comes back here if another edit lands.
    """
    try:
        await sc.reset_entity_artifacts(tenant_id, str(memory_id))
    except Exception:
        logger.exception(
            "entity extraction: memory %s was edited while its old text was being "
            "extracted, and the rows written for the old text could NOT be reset; "
            "they stay beside the new text's",
            memory_id,
        )
    logger.warning(
        "entity extraction: memory %s was edited while its old text was being "
        "extracted; reset its extraction rows and re-extracting the current text",
        memory_id,
    )
    await process_entity_extraction(
        memory_id,
        tenant_id,
        row.get("fleet_id"),
        row.get("agent_id"),
        row["content"],
        row.get("memory_type"),
    )


async def _recheck_row_after_writes(
    sc: Any, memory_id: UUID, tenant_id: str, content: str
) -> Literal["live", "dropped", "edited", "unknown"]:
    """Undo our own graph writes when the memory died or changed while we made them.

    Reports WHAT IT FOUND and leaves the policy to the caller, because the two
    call sites want different things from the same answer. An earlier revision
    returned a bool meaning "you must stop", which forced the indeterminate case
    to pick one of the two real answers and pretend — it chose "stop", and that
    silently discarded the audit-log entry, the contradiction trigger and
    cross-link discovery for a memory that a transient read timeout had said
    nothing bad about. Three states, named:

    ``dropped``
        The row is gone or soft-deleted, and its graph rows have been purged
        (or the purge failed, loudly — either way it is not coming back).
    ``edited``
        M-39. The row is live but holds different text from ``content``: it was
        edited mid-extraction. Its extraction rows have been reset and the
        current text re-extracted (``_reset_and_re_extract``), so nothing more
        of this run's may be written.
    ``live``
        The row is there, holding ``content``. Nothing was purged and nothing
        should stop.
    ``unknown``
        The read itself failed. Nothing is known and nothing was purged.

    Purging is only half of the job at the first call site: everything after the
    link upsert — relation upserts carrying ``evidence_memory_id``, the subject
    write-back, cross-link discovery — writes MORE graph rows for this memory. A
    version that purged and fell through cleaned the table and then immediately
    refilled it, moving the leak from the link table to the relation table rather
    than closing it.

    H-02. The liveness check before the persistence block narrows the window; it
    cannot close it. Between that check and the links landing there are embedding
    round-trips and three storage calls, and a governance drop can complete
    inside them — including its own purge, which finds nothing because these rows
    do not exist yet. The entities then land moments later and nothing ever
    revisits them: the memory is gone, so no verdict names it again.

    Re-checking AFTER the writes closes it, and the argument is about what is
    observable rather than about timing:

    * the drop committed before our writes — its purge found nothing, but this
      check sees the row deleted, and we purge what we just wrote,
    * the drop commits after our writes — its own purge sees our rows and takes
      them,
    * the drop commits between the two — whichever purge runs later sees the
      rows, and both are keyed on the same ``memory_id``.

    That argument only holds for rows written BEFORE the call, which is why
    ``process_entity_extraction`` calls this THREE times rather than once. An
    earlier revision called it once, after the link upsert, and claimed "there is
    no ordering left in which the rows survive" — untrue of everything written
    afterwards: the subject write-back, the relation upserts, the links
    cross-link discovery creates. The call sites, and what each is for:

    * after the link upsert — an optimisation. It saves the relation upserts and
      a cross-link pass when the row is already gone, and is allowed to fall
      through on anything short of ``dropped``.
    * at the end of the ``try`` — the guarantee for the path that completes. It
      sits after every graph-mutating write, so the rows it can find are all of
      them.
    * in the ``except`` — the same guarantee for the path that leaves by
      raising, which the previous one cannot reach.

    Both of the trailing two are guarded on ``wrote_graph_rows``, so a run that
    wrote nothing does not pay for a read, and the ``except`` one also runs on
    failures early enough that ``sc`` does not exist yet.

    The WRITER read is load-bearing at every site for the same reason as the
    pre-write check: the whole question is whether a delete that just committed
    is visible.

    A failed PURGE still reports ``dropped``: the memory is gone whether or not
    the cleanup worked, and the caller's decision does not change. Only a failed
    READ is ``unknown``.

    M-39 is the same race with an edit in place of a drop, and the same
    argument closes it: the edit's reset runs before or after our writes, and
    this check sees the new text in every ordering where the reset ran first.
    The subject and predicate write-backs are columns the reset does not clear,
    so they carry the extracted text and storage applies them only while the row
    still holds it.
    """
    try:
        live = await sc.get_memory(str(memory_id), tenant_id, read=False)
    except Exception:
        logger.exception(
            "entity extraction: could not establish whether memory %s survived its own "
            "extraction; nothing purged and nothing concluded",
            memory_id,
            extra={"liveness_check": "unknown", "memory_id": str(memory_id)},
        )
        return "unknown"

    if live is not None and live.get("deleted_at") is None:
        if not _content_changed(live, content):
            return "live"
        await _reset_and_re_extract(sc, memory_id, tenant_id, live)
        return "edited"

    try:
        counts = await sc.purge_entity_artifacts(tenant_id, str(memory_id))
    except Exception:
        logger.exception(
            "entity extraction: memory %s was dropped while its entities were being "
            "written, and the rows just written could NOT be purged; they are live in "
            "the graph for content the policy removed",
            memory_id,
        )
        return "dropped"
    if not isinstance(counts, dict):
        # Same gap as the governance-side purge: reading ``counts`` as a dict
        # would raise from outside the try above. Lower stakes at two of this
        # function's three call sites, which sit inside the worker's catch-all —
        # but NOT at the one in the ``except`` handler, where a raise escapes
        # ``process_entity_extraction`` entirely and surfaces as an unhandled
        # task exception. The purge still happened as far as anything here can
        # tell; only the counts are unreadable.
        logger.warning(
            "entity extraction: memory %s was dropped mid-extraction and the purge "
            "answered with %s rather than an object, so what it removed is unknown",
            memory_id,
            type(counts).__name__,
        )
        return "dropped"
    logger.warning(
        "entity extraction: memory %s was dropped mid-extraction; purged the graph "
        "rows just written for it (links=%s relations=%s entities=%s)",
        memory_id,
        counts.get("links"),
        counts.get("relations"),
        counts.get("entities"),
    )
    return "dropped"


# ``background_task_log.task_name`` for an extraction that settled for the regex
# heuristic because every provider kept failing through ``_extract_asking_again``'s
# retries. Apart from ``entity_extraction``: the run did not fail, it wrote the
# heuristic's graph (which may be empty), and that is what an operator counts.
_DEGRADED_TASK = "entity_extraction_degraded"
# The same, for an extraction that settled for the heuristic at once because
# every provider failed in a way asking again would repeat
# (``UnretryableProviderFailureError``). A task of its own so that the hourly
# re-run sweep, which reads ``entity_extraction_degraded``, does not ask again a
# request that fails the same way every hour; an operator still counts these,
# and re-runs them by hand once the cause is fixed.
_DEGRADED_UNRETRYABLE_TASK = "entity_extraction_degraded_unretryable"

# What ``_extract_asking_again`` hands back for a graph the heuristic made.
_ProviderFailure = ProvidersUnavailableError | UnretryableProviderFailureError

# What ``process_entity_extraction`` did:
#   * ``heuristic``: it settled for the heuristic's graph after a provider failure;
#   * ``model``: it kept the extractor's graph. With no usable provider the
#     extractor degrades by itself and nothing is handed back (see
#     ``_extract_asking_again``), so that graph is the heuristic's too;
#   * ``skipped``: the row was gone, held or edited before its graph was written,
#     or while it was, so what this extracted is not the memory's graph;
#   * ``failed``: it raised, and logged and recorded the failure.
# Either graph may be empty. The schedulers that fire it and forget ignore this.
# ``maintenance.reextract_heuristic_graphs`` reads it, because a model graph that
# names no subject has the heuristic's shape and the graph alone cannot tell them
# apart.
ExtractionOutcome = Literal["model", "heuristic", "skipped", "failed", "deferred"]


async def _still_wants_extraction(memory_id: UUID, tenant_id: str, content: str) -> bool:
    """Is the row still live, and still holding this text?

    From the writer, as the check after extraction reads it. A row that is gone
    or held (a held row reads as gone, and its release replays extraction) or
    was edited (the edit scheduled its own extraction) gains nothing from
    another try.

    A read that fails says nothing about the row, so it answers yes, as
    ``_recheck_row_after_writes`` treats an unknown read: the extraction goes on
    and still ends in a graph, and the check after extraction reads the row
    again before anything is written.
    """
    try:
        live = await get_storage_client().get_memory(str(memory_id), tenant_id, read=False)
    except Exception:
        logger.warning(
            "entity extraction: could not read memory %s to decide whether to ask again; going on",
            memory_id,
            exc_info=True,
        )
        return True
    return live is not None and live.get("deleted_at") is None and not _content_changed(live, content)


async def _extract_asking_again(
    memory_id: UUID, tenant_id: str, content: str, memory_type: str, tenant_cfg: Any
) -> tuple[ExtractedGraph, _ProviderFailure | None] | None:
    """Extract, and if every provider fails, ask again later before the heuristic.

    A provider failure is usually brief. On staging (2026-10-07) a Vertex 429
    during a release fell straight through to the regex heuristic, which found
    nothing, and the memory kept no entities with nothing to retry it. So the
    whole provider chain runs again after each of
    ``ENTITY_EXTRACTION_PROVIDER_RETRY_DELAYS_S``, and only then does this
    settle for the heuristic. A failure asking again cannot fix (a rejected
    request, output that does not parse) is not retried: this settles for the
    heuristic at once, as before, and hands back that failure too. With no
    usable provider the extractor degrades by itself, and nothing is handed back.

    This runs in a background task, so the waits cost no request anything.

    The tradeoff, chosen over settling for the heuristic at once: the
    heuristic's graph, which used to be written within seconds, now waits behind
    the retries, up to about 7.5 minutes. If the instance shuts down during a
    wait, the task is cancelled and nothing is written; ``tracked_task`` records
    it (``entity_extraction``, ``cancelled``), as it does every task in flight
    at shutdown. Writing the heuristic's graph on that cancellation would not
    finish: shutdown gives tasks 2 s to drain and 0.5 s to settle
    (``core_api.tasks``), and a graph write is several storage calls and an
    embedding per entity name. The cancelled row is what brings it back: the
    hourly re-run sweep (``services.extraction_rerun``) resets the memory's
    extraction and runs it again.

    Returns the graph and, when it is the heuristic's after a provider failure,
    that failure. ``None`` when the row stopped wanting this extraction while
    the providers were failing.
    """

    async def _extract() -> tuple[ExtractedGraph, UnretryableProviderFailureError | None]:
        try:
            graph = await extract_entities_from_content(
                content, memory_type, tenant_config=tenant_cfg, raise_on_provider_failure=True
            )
        except UnretryableProviderFailureError as exc:
            return degraded_graph(content, tenant_cfg), exc
        return graph, None

    async def _wanted() -> bool:
        if await _still_wants_extraction(memory_id, tenant_id, content):
            return True
        logger.info(
            "entity extraction: memory %s is gone, held or edited; not asking the failing providers again",
            memory_id,
        )
        return False

    for delay in ENTITY_EXTRACTION_PROVIDER_RETRY_DELAYS_S:
        try:
            return await _extract()
        except ProvidersUnavailableError as exc:
            if not await _wanted():
                return None
            # Lengthened by the retry layer's jitter, never shortened: a bulk
            # write's extractions fail together and would otherwise all ask
            # again in the same second, into the limit that refused them.
            wait = delay + random.uniform(0.0, LLM_RETRY_JITTER_FRACTION * delay)
            logger.warning(
                "entity extraction: every provider failed for memory %s (%s); asking again in %.0fs",
                memory_id,
                exc,
                wait,
            )
            await asyncio.sleep(wait)
    try:
        return await _extract()
    except ProvidersUnavailableError as exc:
        if not await _wanted():
            return None
        return degraded_graph(content, tenant_cfg), exc


async def _record_degraded(memory_id: UUID, tenant_id: str, exc: _ProviderFailure) -> None:
    """One ``background_task_log`` row for an extraction the heuristic finished.

    The provider's own error goes in the message. The traceback prints it first,
    and ``record_task_failure`` keeps only the traceback's tail, so behind a deep
    SDK stack it would be cut off.
    """
    if isinstance(exc, UnretryableProviderFailureError):
        task, tried = _DEGRADED_UNRETRYABLE_TASK, "which asking again would repeat"
    else:
        task, tried = _DEGRADED_TASK, f"on all {len(ENTITY_EXTRACTION_PROVIDER_RETRY_DELAYS_S) + 1} tries"
    cause = exc.__cause__ or exc
    await record_task_failure(
        task,
        memory_id,
        tenant_id,
        RuntimeError(
            f"{exc}, {tried}; the regex heuristic was used. Last error: {type(cause).__name__}: {cause}"
        ),
        tb="".join(traceback.format_exception(exc)),
    )


async def _resolve_entities(
    sc: Any,
    tenant_id: str,
    fleet_id: str | None,
    entities: list[tuple[str, str, str]],
    embeddings: Sequence[list[float] | None],
) -> list[dict | None]:
    """``bulk_resolve_entities`` for *entities*: one slot each, ``None`` for no match.

    Storage's contract is one slot per input item. A shorter answer is a
    storage-layer partial failure, so it is logged rather than read as "no match"
    in silence; the missing slots still come back ``None``, which sends those
    names down the create path.
    """
    resolved = await sc.bulk_resolve_entities(
        tenant_id=tenant_id,
        items=[
            {
                "input_idx": i,
                "fleet_id": fleet_id,
                "canonical_name": name,
                "entity_type": entity_type,
                "name_embedding": embedding,
            }
            for i, ((name, entity_type, _role), embedding) in enumerate(zip(entities, embeddings))
        ],
        threshold=ENTITY_RESOLUTION_THRESHOLD,
    )
    if len(resolved) != len(entities):
        logger.warning(
            "bulk_resolve_entities returned %d result(s) for %d input(s); "
            "items beyond index %d treated as no-match (create path) — "
            "check for storage-layer partial failures",
            len(resolved),
            len(entities),
            # ``max(0, ...)`` avoids a confusing "beyond index -1" when storage
            # returns an empty list (every item a no-match from index 0).
            max(0, len(resolved) - 1),
        )
    return [resolved[i] if i < len(resolved) else None for i in range(len(entities))]


async def _embed_names(names: list[str], tenant_cfg: Any) -> list[list[float] | None]:
    """One vector per name, ``None`` for a name that could not be embedded (L-181).

    One ``get_embeddings_batch`` call for all of them. That call raises on any
    provider error where ``get_embedding`` retries and returns ``None``, so a
    failed batch falls back to one call per name, and one bad name still costs
    only its own vector.
    """
    try:
        vectors = await get_embeddings_batch(names, tenant_cfg, background=True)
    except Exception:
        logger.warning(
            "Embedding %d entity names in one batch failed; embedding each alone",
            len(names),
            exc_info=True,
        )
    else:
        if len(vectors) == len(names):
            return vectors
        logger.warning(
            "Batch embedding returned %d vectors for %d entity names; embedding each alone",
            len(vectors),
            len(names),
        )
    results = await asyncio.gather(
        *(get_embedding(name, tenant_cfg, background=True) for name in names),
        return_exceptions=True,
    )
    embedded: list[list[float] | None] = []
    for name, result in zip(names, results):
        # ``BaseException``: ``gather(return_exceptions=True)`` hands back a
        # ``CancelledError`` as a value too, and one stored as a vector would
        # corrupt the payload. Dropped to ``None`` like any other failure.
        if isinstance(result, BaseException):
            logger.debug("Failed to embed entity name '%s', skipping fuzzy resolution", name)
            embedded.append(None)
        else:
            embedded.append(result)
    return embedded


async def _mirror_to_neo4j(
    memory_id: UUID,
    tenant_id: str,
    fleet_id: str | None,
    filtered: list[tuple[str, str, str]],
    name_to_id: dict[str, UUID],
    key_to_id: dict[str, UUID],
    relations: list,
) -> None:
    """Hand the graph just written to Postgres to the Neo4j mirror (never raises).

    Entities are the ones that got a Postgres id, once each; relations resolve
    their endpoints the way ``_upsert_one`` does, and an edge with an endpoint
    that did not resolve is left out, as it is in Postgres.
    """
    entities: dict[UUID, neo4j_graph.GraphEntity] = {}
    for name, entity_type, role in filtered:
        entity_id = name_to_id.get(name)
        if entity_id is not None and entity_id not in entities:
            entities[entity_id] = neo4j_graph.GraphEntity(entity_id, name, entity_type, role)
    edges: list[neo4j_graph.GraphRelation] = []
    for rel in relations:
        from_id = name_to_id.get(rel.from_entity) or key_to_id.get(canonical_match_key(rel.from_entity))
        to_id = name_to_id.get(rel.to_entity) or key_to_id.get(canonical_match_key(rel.to_entity))
        if from_id and to_id:
            edges.append(neo4j_graph.GraphRelation(from_id, rel.relation_type, to_id))
    await neo4j_graph.mirror_extraction(
        tenant_id=tenant_id,
        fleet_id=fleet_id,
        memory_id=memory_id,
        entities=list(entities.values()),
        relations=edges,
    )


@scoped("entity-extraction", tenant="tenant_id", agent="agent_id", fleet="fleet_id", background=True)
async def process_entity_extraction(
    memory_id: UUID,
    tenant_id: str,
    fleet_id: str | None,
    agent_id: str,
    content: str,
    memory_type: str,
) -> ExtractionOutcome:
    # CAURA-595: today this runs in-process in core-api (every scheduler
    # in the codebase wraps it in `track_task`). That satisfies the
    # literal "off the hot path" framing but not the original intent of
    # the scaling plan, which was to land the work on a dedicated worker
    # fleet so core-api isn't CPU/memory-contended by burst-time LLM
    # calls. Full migration: CAURA-593 lands Pub/Sub first, then a new
    # worker service and topic contract land together, with this function as
    # the handler body.
    #
    # H-02. Guards both of the trailing liveness checks — the one at the end of
    # the ``try`` and the one in the ``except``. It means "this memory MAY have
    # graph rows", not "the persistence block ran": there are two independent
    # writers below (the entity/link upserts, and cross-link discovery, which
    # runs even when every extracted name was filtered out), and both set it.
    #
    # False means nothing was written, so there is nothing to purge and no reason
    # to spend a writer read. That matters because the early exits above the
    # persistence block — no entities extracted, row already gone — are the
    # common case, and because ``sc`` is not yet bound on the first of them.
    wrote_graph_rows = False
    try:
        # A5c: resolve tenant_config BEFORE the extraction call so the
        # tenant-level ``entity_extraction.provider`` / ``.model``
        # overrides on ResolvedConfig actually take effect. Pre-A5c the
        # worker passed nothing here, falling back to global settings,
        # so per-tenant routing was dead code.
        from core_api.services.organization_settings import resolve_config

        tenant_cfg = await resolve_config(tenant_id)

        extracted = await _extract_asking_again(memory_id, tenant_id, content, memory_type, tenant_cfg)
        if extracted is None:
            return "skipped"
        graph, degraded_by = extracted
        made_by: ExtractionOutcome = "heuristic" if degraded_by is not None else "model"
        # Only an extraction the heuristic finished is marked, so the audit
        # entries of every other run read as they always have.
        degraded = {"degraded": True} if degraded_by is not None else {}
        if degraded_by is not None:
            await _record_degraded(memory_id, tenant_id, degraded_by)
        if not graph.entities:
            if degraded_by is not None:
                # The heuristic found nothing. Without this entry the memory
                # reads as "never extracted" in the audit trail, which is how
                # the staging miss went unseen.
                await log_action(
                    tenant_id=tenant_id,
                    agent_id=agent_id,
                    action="entity_extraction",
                    resource_type="memory",
                    resource_id=memory_id,
                    detail={"entities_count": 0, "relations_count": 0, **degraded},
                )
            return made_by

        sc = get_storage_client()

        # H-02: is the memory still there? This is scheduled fire-and-forget at
        # write time on both non-inline paths, in parallel with the enrichment
        # that carries the governance verdict — so by the time the LLM call above
        # returns, the policy may already have dropped the row. Writing entities
        # for it would re-create the leak the drop exists to close, in a table
        # the drop does not reach.
        #
        # ``read=False`` — the WRITER. The whole point is to observe a delete
        # that just committed; a replica under lag would report the row live and
        # this check would pass exactly when it most needed to fail.
        #
        # This check alone does NOT close the window, and it is not claimed to:
        # the writes below are several round-trips away, so a drop can land after
        # it passes. ``_recheck_row_after_writes`` at the end of the
        # persistence block is what closes that; this one is here to avoid doing
        # the work at all in the common case where the row is already gone.
        live = await sc.get_memory(str(memory_id), tenant_id, read=False)
        if live is None or live.get("deleted_at") is not None:
            logger.info(
                "entity extraction: memory %s is gone by the time extraction finished; "
                "discarding %d extracted entit(ies) rather than writing them to a "
                "dropped row's graph",
                memory_id,
                len(graph.entities),
            )
            return "skipped"
        # M-39: the same check for an edit. Nothing is written yet, so there is
        # nothing to reset, and the edit scheduled its own extraction of the new
        # text.
        if _content_changed(live, content):
            logger.info(
                "entity extraction: memory %s was edited while its old text was being "
                "extracted; discarding %d entit(ies) for text it no longer holds",
                memory_id,
                len(graph.entities),
            )
            return "skipped"

        blocklist = tenant_cfg.entity_blocklist

        # ---- Filter + dedupe entities up-front ----
        #
        # The old serial path interleaved blocklist filtering with
        # per-entity HTTPs. Collapsing into the bulk path means filtering
        # first so the resolve / upsert / link batches don't carry
        # already-rejected names. Duplicate ``canonical_name`` values in
        # ``graph.entities`` (the LLM occasionally repeats them across
        # mentions) collapse to the FIRST occurrence here — preserves
        # today's role binding (``entity_roles[ent.canonical_name] =
        # ent.role`` in the old serial path also picked first-wins).
        #
        # WT-2: dedupe on ``canonical_match_key`` rather than the raw
        # string, so one extraction that returns two surface forms of the
        # SAME subject — ``analytics service`` twice, ``Analytics Service``
        # vs ``analytics service``, or ``new analytics service`` alongside
        # ``analytics service`` — mints ONE entity and ONE link instead of
        # duplicating both. First occurrence wins (surface form, type, and
        # role alike), same first-wins contract as before.
        filtered: list[tuple[str, str, str]] = []  # (canonical_name, entity_type, role)
        seen_names: set[str] = set()
        for ent in graph.entities:
            if not _is_valid_entity(ent.canonical_name, blocklist):
                logger.debug("Skipping invalid entity name '%s'", ent.canonical_name)
                continue
            match_key = canonical_match_key(ent.canonical_name)
            if match_key in seen_names:
                continue
            seen_names.add(match_key)
            filtered.append((ent.canonical_name, ent.entity_type, ent.role))

        filtered, alias_of = _apply_defined_abbreviations(content, filtered)

        if not filtered:
            # Nothing to persist; skip the bulk flow but keep the
            # downstream audit-log + contradiction-trigger paths so a
            # zero-entity memory still records the run.
            name_to_id: dict[str, UUID] = {}
        else:
            # ---- Step 1: resolve by name ----
            #
            # One HTTP replaces N x (find_exact + optional similarity).
            # Storage-side ``/entities/bulk-resolve`` mirrors the
            # ``upsert_entity`` precedence: exact match, then the normalised
            # match, then cosine similarity (Phase 2) only for an item that
            # carries a ``name_embedding``.
            #
            # L-181: so this first call carries none. Every name used to be
            # embedded first, one provider call each, though a name that
            # matches by name needs no vector to resolve and its row keeps the
            # vector it has: ``entity_merge`` only fills a row with none, and
            # the nightly ``BackfillEntityEmbeddings`` fills the rest.
            resolved = await _resolve_entities(sc, tenant_id, fleet_id, filtered, [None] * len(filtered))

            # ---- Step 1b: a bare abbreviation resolves through the aliases ----
            await _resolve_abbreviations(sc, tenant_id, fleet_id, content, filtered, resolved)

            # ---- Step 2a: embed what that left, then resolve it by similarity ----
            #
            # ``tenant_cfg`` (resolved above for the extraction call) also
            # routes the embeds: tenant provider/key overrides apply, and
            # resolution can't fall to the raw env default — entity vectors
            # must live in the same space as this tenant's memory vectors.
            # A name that fails to embed stays unmatched and is created
            # without a vector, as before.
            unmatched = [i for i, match in enumerate(resolved) if match is None]
            name_embeddings: dict[str, list[float] | None] = {}
            if unmatched:
                vectors = await _embed_names([filtered[i][0] for i in unmatched], tenant_cfg)
                name_embeddings = {filtered[i][0]: vector for i, vector in zip(unmatched, vectors)}
                embedded = [i for i in unmatched if name_embeddings[filtered[i][0]] is not None]
                if embedded:
                    similar = await _resolve_entities(
                        sc,
                        tenant_id,
                        fleet_id,
                        [filtered[i] for i in embedded],
                        [name_embeddings[filtered[i][0]] for i in embedded],
                    )
                    for i, match in zip(embedded, similar):
                        resolved[i] = match

            # ---- Step 2b: client-side merge — first-seen-wins canonical ----
            #
            # CRITICAL correctness gate. Mirrors ``entity_service.upsert_entity``
            # lines 74-100 exactly: when an existing entity is found
            # (exact or similarity), the EXISTING ``canonical_name`` wins
            # ("first-seen-wins"), and the new surface form is added to
            # ``_aliases``. Comment at entity_service.py:91-100 warns
            # about the prior "longest-wins" regression that turned LLM
            # hallucinations into canonical rows — this preservation is
            # the audit P1 fix's correctness gate.
            # L-32. ``upsert_names[j]`` is every surface form that item ``j``
            # stands for — usually one, more when two of them resolved to the
            # same existing row. See the coalescing branch below for why the
            # items cannot simply be 1:1 with ``filtered`` any more.
            upsert_items: list[dict] = []
            upsert_names: list[list[str]] = []
            entity_id_to_item: dict[str, int] = {}
            for i, (name, entity_type, _role) in enumerate(filtered):
                match = resolved[i]
                # CAURA graph-build fix (B): reject a similarity-merge when the two
                # names carry DIFFERENT identifier tokens (e.g. "#0002" vs "#0012").
                # Forces the create path so suffix-distinct entities stay separate.
                if match and not _same_identifier_signature(name, match.get("canonical_name") or ""):
                    match = None
                item: dict = {
                    # Index into ``upsert_items``, NOT into ``filtered`` — the
                    # two stop being the same list the moment anything
                    # coalesces, and storage validates that these tile
                    # ``[0, len(items))`` contiguously.
                    "input_idx": len(upsert_items),
                    "tenant_id": tenant_id,
                    "fleet_id": fleet_id,
                    "entity_type": entity_type,
                }
                emb = name_embeddings.get(name)
                if emb is not None:
                    item["name_embedding"] = emb

                if match:
                    # Existing row found — merge into it. Storage merges the
                    # item's ``attributes`` into the locked row (L-46), so the
                    # item carries only what this extraction adds: its aliases.
                    # A copy of the row's other attributes from the resolve
                    # snapshot would write stale values back over a key another
                    # writer changed in between.
                    #
                    # NOTE: ``ExtractedEntity`` currently emits no extra
                    # attributes (only ``canonical_name`` / ``entity_type``
                    # / ``role`` come back from the LLM). If the
                    # extraction schema later grows attribute fields,
                    # add them to ``added_attrs`` here, as
                    # ``entity_service.upsert_entity`` sends its caller's.
                    #
                    # Defensive fallback: storage-side ``bulk_resolve_entities``
                    # SHOULD always carry a non-empty ``canonical_name`` on a
                    # match (the row had to exist for a match to fire). An
                    # empty / missing value here would degenerately become
                    # the new canonical under first-seen-wins, which is
                    # worse than just using the incoming name. Log + fall
                    # back so a malformed resolve response gets surfaced
                    # rather than silently corrupting the entity row.
                    existing_name = match.get("canonical_name") or ""
                    if not existing_name:
                        # The matched id, not the name (L-77).
                        logger.warning(
                            "bulk_resolve_entities match %s has no canonical_name; "
                            "falling back to incoming name",
                            match.get("entity_id"),
                        )
                        existing_name = name
                    added_attrs = {"_aliases": list(dict.fromkeys((existing_name, name)))}
                    # Defensive guard mirroring the ``canonical_name``
                    # fallback above: a malformed resolve match without
                    # ``entity_id`` would otherwise crash with KeyError
                    # inside the upsert payload. Fall through to the
                    # create path so the row still lands; log so the
                    # storage-side data hygiene issue is surfaced.
                    match_entity_id = match.get("entity_id")
                    if not match_entity_id:
                        logger.warning(
                            "bulk_resolve_entities match for a %s entity of tenant %s has no entity_id; "
                            "falling back to create path",
                            entity_type,
                            tenant_id,
                        )
                        item["action"] = "create"
                        item["canonical_name"] = name
                        item["attributes"] = {}
                    else:
                        # L-32: intra-batch alias lost-update.
                        #
                        # Two surface forms in ONE extraction can resolve to the
                        # SAME existing row — "IBM" exact-matches it while
                        # "I.B.M." reaches it by embedding similarity, and the
                        # WT-2 dedupe above does not collapse them because their
                        # ``canonical_match_key``s genuinely differ. Both then
                        # built ``merged_attrs`` from the SAME resolve snapshot,
                        # so neither payload contained the other's alias, and
                        # storage applies ``attributes`` wholesale per item in
                        # list order (``entity_bulk_upsert``: "caller
                        # pre-computed the merged attributes — server side does
                        # not re-merge"). Last item won; the first surface form's
                        # alias was written and then overwritten in the same
                        # batch. Deterministic, not racy — which is why it never
                        # looked like a race and never got chased.
                        #
                        # Fixed by coalescing here rather than storage-side,
                        # because the merge contract was the caller's: this is the
                        # same "dedupe at the write site" the link batch below
                        # already does for the same cause, and the same
                        # first-seen-wins rule applies to everything except the
                        # alias list, which accumulates.
                        #
                        # Storage now merges each item into the locked row
                        # (L-46), which also covers this case and two
                        # extractions racing across batches. Coalescing stays:
                        # one item per row is what keeps ``upsert_names`` mapping
                        # every surface form to its id.
                        #
                        # Only the UPDATE path can collide. Two creates cannot
                        # name the same row: the natural key is
                        # ``lower(canonical_name)``, and two names that differ
                        # only in case share a ``canonical_match_key`` and were
                        # already deduped.
                        prior = entity_id_to_item.get(str(match_entity_id))
                        if prior is not None:
                            _merge_alias_into(upsert_items[prior], name, existing_name)
                            upsert_names[prior].append(name)
                            continue
                        item["action"] = "update"
                        item["entity_id"] = match_entity_id
                        item["canonical_name"] = existing_name  # first-seen wins
                        item["attributes"] = added_attrs
                        entity_id_to_item[str(match_entity_id)] = len(upsert_items)
                else:
                    # No match — create.
                    item["action"] = "create"
                    item["canonical_name"] = name
                    item["attributes"] = {}
                upsert_items.append(item)
                upsert_names.append([name])

            # An abbreviation this memory defines becomes an alias of its entity.
            for j, names in enumerate(upsert_names):
                for n in names:
                    if n in alias_of:
                        _merge_alias_into(upsert_items[j], alias_of[n])

            # ---- Step 2c: bulk upsert ----
            #
            # Returns ``{input_idx, entity_id, action}`` per row, where
            # ``action`` may be ``"created" | "updated" | "merged" |
            # "missing"`` (see /entities/bulk-upsert). ``merged`` covers
            # the TOCTOU race where another writer created the natural-
            # key match between our resolve and our upsert — semantically
            # equivalent to ``updated`` for the worker.
            # H-02. From here this memory MAY have graph rows, so every exit
            # from this function owes it a liveness check — including the ones
            # that leave by raising.
            #
            # Set BEFORE the await, not after. "The call raised" does not mean
            # "nothing was written": a timeout can land on a request the storage
            # side already committed, and a malformed response does not un-write
            # rows either. The flag has to mean "might have written", because
            # the only failure it is allowed to make is the cheap one — a wasted
            # writer read on a call that never landed, on a path that is already
            # an error. Getting it wrong the other way leaks the rows.
            wrote_graph_rows = True
            upserted = await sc.bulk_upsert_entities(items=upsert_items)
            # Explicit loop (not a comprehension) so an out-of-range
            # ``input_idx`` from a misbehaving storage response surfaces
            # as a WARN log instead of an IndexError → 500. Mirrors the
            # length-mismatch warning above on ``bulk_resolve_entities``
            # — same "treat malformed responses defensively" pattern.
            name_to_id: dict[str, UUID] = {}
            # H-02. Only the rows THIS run brought into existence. An entity that
            # already existed is reachable through whatever linked it before and
            # is nobody's orphan; a created one is reachable only through the link
            # we are about to write. See the link upsert below for why that
            # distinction is worth carrying.
            created_entity_ids: list[str] = []
            for r in upserted:
                if not r.get("entity_id"):
                    continue
                # L-29. ``missing``: the entity was deleted between resolve and
                # upsert (a content-edit reset, a governance purge or the
                # nightly merge). Its id names nothing, so mapping it would link,
                # relate and subject-write this memory to a row that does not
                # exist, and count it in the audit. Left out instead: the memory
                # simply lacks that entity, as it did, minus the dangling writes.
                if r.get("action") == "missing":
                    logger.warning(
                        "entity extraction: entity %s for memory %s was deleted between resolve "
                        "and upsert; leaving it out of this memory's graph",
                        r["entity_id"],
                        memory_id,
                    )
                    continue
                idx = r["input_idx"]
                if idx >= len(upsert_names):
                    logger.warning(
                        "bulk_upsert_entities returned out-of-range input_idx %d (items len=%d); skipping",
                        idx,
                        len(upsert_names),
                    )
                    continue
                # L-32: one item can stand for several surface forms. Every one
                # of them has to reach ``name_to_id``, or the relation loop
                # below cannot resolve an endpoint the extractor named by the
                # coalesced form and silently drops that edge.
                for nm in upsert_names[idx]:
                    name_to_id[nm] = UUID(r["entity_id"])
                if r.get("action") == "created":
                    created_entity_ids.append(str(r["entity_id"]))

            # ---- Step 3: bulk entity-link upsert ----
            #
            # Idempotent (memory_id, entity_id) writes — pre-existing
            # rows have their role preserved.
            # ``input_idx`` must be contiguous in ``[0, len(link_items))``
            # for the storage-side ``_validate_input_idxs`` check —
            # otherwise gaps in the source ``filtered`` list (entries
            # filtered out because their upsert came back as ``missing``
            # / no entity_id) would produce non-contiguous indexes and
            # trip the 422. Use a dedicated ``link_idx`` counter so the
            # response idxs always tile the payload contiguously.
            # WT-2 Fix A: dedupe at the write site — two DIFFERENT surface
            # forms in one batch can resolve to the SAME entity row (via the
            # normalised match or embedding similarity), and the same
            # (memory, entity) pair must never be sent twice. The DB's
            # composite PK ``(memory_id, entity_id)`` is the backstop
            # (migration 001 — no new migration needed); this keeps the
            # batch itself clean and the role binding first-wins.
            link_items = []
            link_idx = 0
            linked_entity_ids: set[UUID] = set()
            for name, _et, role in filtered:
                if name not in name_to_id:
                    continue
                entity_id = name_to_id[name]
                if entity_id in linked_entity_ids:
                    continue
                linked_entity_ids.add(entity_id)
                link_items.append(
                    {
                        "input_idx": link_idx,
                        "memory_id": str(memory_id),
                        "entity_id": str(entity_id),
                        "role": role,
                    }
                )
                link_idx += 1
            if link_items:
                try:
                    link_result = await sc.bulk_upsert_entity_links(tenant_id, items=link_items)
                except Exception:
                    # H-02, and this is the one gap the purge cannot close from
                    # its own side. ``memory_purge_entity_artifacts`` finds
                    # entities THROUGH the memory's links — deliberately, because
                    # the first draft swept every unlinked entity in the tenant
                    # and would have raced a concurrent writer that had created
                    # an entity but not yet linked it. Over-deleting is the
                    # direction that does not come back.
                    #
                    # The cost of that bounding is exactly here: entities
                    # committed a moment ago whose links never landed are
                    # reachable by nothing, so a purge for this memory runs,
                    # finds no links, and honestly reports zero. Indistinguishable
                    # in the audit trail from "there was nothing to purge" —
                    # which is what makes it worth a log rather than nothing.
                    #
                    # Widening the candidate set instead was considered and not
                    # done: passing these ids to the purge re-introduces the same
                    # race the bounding exists to prevent, since an id we upserted
                    # may be a row another writer created and is about to link.
                    # A person with a concrete list can check that; a query
                    # cannot.
                    #
                    # Re-raised, so the except handler below still runs its
                    # liveness check and purges whatever IS reachable.
                    if created_entity_ids:
                        logger.exception(
                            "entity extraction: entity rows for memory %s were committed but "
                            "their links were not, so a governance purge for this memory will "
                            "find and report nothing while these rows survive; entity ids "
                            "created by this run: %s",
                            memory_id,
                            ", ".join(created_entity_ids),
                            extra={
                                "unlinked_entity_ids": created_entity_ids,
                                "memory_id": str(memory_id),
                                "tenant_id": tenant_id,
                            },
                        )
                    raise
                # H-02: the rows exist NOW, so from here the leak is recoverable
                # by the same purge governance uses. See the helper for why this
                # is where the window actually closes.
                #
                # The RETURN has to be honoured, not just the purge. Everything
                # below writes more graph rows for this memory — relations
                # carrying ``evidence_memory_id``, the subject write-back,
                # cross-link discovery. Purging and then falling through refills
                # the table we just cleaned.
                #
                # ``dropped`` ONLY. This site is an optimisation — it saves the
                # relation upserts and a cross-link discovery pass — so it must
                # not act on ``unknown``. Stopping here also skips the audit-log
                # entry below, and losing an audit record to a read timeout is a
                # real cost with no later repair.
                #
                # Falling through on ``unknown`` is safe because a later check
                # covers every remaining exit: the one at the end of the ``try``
                # if the rest of the run succeeds, the one in the ``except`` if
                # it raises. Neither is a guarantee that the rows are cleaned —
                # both call the same read, and a read that failed once will
                # likely fail again — but the failure is a bounded leak that
                # governance's purge can still reach, and the alternative was
                # destroying an audit record nothing rebuilds.
                #
                # ``edited`` stops too (M-39): by the time it returns, the rows
                # are reset and the current text re-extracted, and everything
                # below would write the old text's graph back.
                recheck = await _recheck_row_after_writes(sc, memory_id, tenant_id, content)
                if recheck in ("dropped", "edited"):
                    return "skipped"
                # Surface any FK violations from the per-item path
                # (storage-side reports ``error="fk_violation"`` for rows
                # whose memory_id or entity_id no longer exists). Same
                # observability shape we added on the contradiction
                # detector's batch path.
                fk_errors = [r for r in link_result if r.get("error")]
                if fk_errors:
                    logger.warning(
                        "Entity link upsert: %d/%d row(s) failed with FK violation for memory %s",
                        len(fk_errors),
                        len(link_items),
                        memory_id,
                    )

            # ---- Step 3b: subject write-back (A63) ----
            #
            # ``memories.subject_entity_id`` is NULL on nearly every row
            # because the write-time triple path (CAURA-123) only fires on
            # narrow predicate regexes — which keeps the deterministic RDF
            # contradiction path and the A1 #17 cross-subject preflight
            # dormant, and blocks subject-scoped candidate selection.
            # The extraction LLM already names a subject: when the links
            # we just wrote contain EXACTLY ONE distinct subject-role
            # entity, write it back. Ambiguity (0 or 2+ subjects) skips —
            # a wrong subject is worse than none, because downstream
            # gates treat the column as authoritative (A1 #17 compares it
            # across rows). Storage-side the update is guarded by
            # ``subject_entity_id IS NULL`` so a triple-path value or a
            # concurrent delivery's write is never clobbered.
            subject_ids = {
                str(name_to_id[name])
                for name, _et, role in filtered
                if role == "subject" and name in name_to_id
            }
            if len(subject_ids) == 1:
                subject_id = next(iter(subject_ids))
                try:
                    # ``content``: storage writes it only while the row still
                    # holds the text it was extracted from (M-39).
                    updated = await sc.set_subject_entity_if_null(
                        memory_id=str(memory_id),
                        tenant_id=tenant_id,
                        subject_entity_id=subject_id,
                        content=content,
                    )
                    logger.info(
                        "subject_writeback memory=%s subject_entity_id=%s outcome=%s",
                        memory_id,
                        subject_id,
                        "set" if updated else "kept_existing",
                    )
                except Exception:
                    # Non-fatal: the row simply stays subject-less, which
                    # is exactly today's behaviour.
                    logger.warning(
                        "subject_writeback failed for memory %s (non-fatal)",
                        memory_id,
                        exc_info=True,
                    )
            elif len(subject_ids) > 1:
                logger.info(
                    "subject_writeback memory=%s outcome=skipped_ambiguous n_subjects=%d",
                    memory_id,
                    len(subject_ids),
                )
            else:
                # The silent branch. "Set a subject" and "found two and refused"
                # both logged; "no entity claimed one" logged nothing, so a row
                # that will never take part in subject-scoped contradiction
                # detection looked identical to a row that was never processed
                # — the same "ran and found nothing" vs "never ran" ambiguity
                # D3 closed for the contradiction detector.
                #
                # Zero subjects is the SIGNATURE of a degraded extraction:
                # ``_fake_extract`` stamps role="mentioned" on everything it
                # finds, so a heuristic graph never names a subject. Together
                # with ``entity_extraction_degraded_to_heuristic`` this makes
                # the degrade countable from the outside, per memory.
                logger.info(
                    "subject_writeback memory=%s outcome=skipped_no_subject n_links=%d",
                    memory_id,
                    len(filtered),
                )

        # Upsert relations. Endpoints resolve by raw name first (today's
        # contract), then by ``canonical_match_key`` — the WT-2 dedupe above
        # can collapse a surface form out of ``filtered`` (e.g. ``analytics
        # service`` deduped under ``new analytics service``), and a relation
        # that names the collapsed form must still land on the merged row.
        key_to_id: dict[str, UUID] = {canonical_match_key(n): i for n, i in name_to_id.items()}
        # 09/02 L-37: the upserts below run CONCURRENTLY under a bounded
        # semaphore. Everything else this worker does is already batched —
        # ``bulk_upsert_entities``, ``bulk_upsert_entity_links`` — and then
        # relations went back to one sequential HTTP POST each, so a memory
        # with a dozen relations paid a dozen serial round-trips while the rest
        # of the extraction had been reduced to two.
        #
        # Concurrency rather than a bulk endpoint, deliberately. There is no
        # bulk relations route, and adding one means a router, a service method
        # and a client method — plus PER-ITEM result reporting, because the
        # per-relation guard below is load-bearing (see its comment: one failed
        # upsert used to skip the A65 predicate write-back and the
        # ``Trigger.ENTITY`` fire that is the only thing running A40's RDF
        # pass). A single bulk call that succeeds-or-fails as a unit would
        # throw that isolation away to save round-trips. This keeps every
        # relation's own request and its own ``try``, and only stops them
        # queueing behind each other.
        #
        # Safe to gather here because ``upsert_relation`` goes through the
        # storage HTTP client, not a shared ``AsyncSession`` — gathering two
        # ``db.execute`` calls on one session is what is unsafe.
        rel_sem = asyncio.Semaphore(_RELATION_UPSERT_CONCURRENCY)

        async def _upsert_one(rel) -> bool | None:
            """True = landed, False = failed, None = endpoints unresolvable.

            Never raises: the caller counts outcomes, and one relation's
            failure must not cost the others (or the stages after this loop).
            """
            from_id = name_to_id.get(rel.from_entity) or key_to_id.get(canonical_match_key(rel.from_entity))
            to_id = name_to_id.get(rel.to_entity) or key_to_id.get(canonical_match_key(rel.to_entity))
            if not (from_id and to_id):
                # Unresolvable endpoints are not a failure — the same silent
                # skip the sequential loop did, counted in neither bucket.
                return None

            # Guarded PER RELATION, matching ``subject_writeback`` /
            # ``predicate_writeback`` below. Unguarded, ONE failing upsert
            # threw out of this whole function into the outer "(non-fatal)"
            # handler — and everything after this loop is what actually
            # feeds the deterministic contradiction path: the A65 predicate
            # write-back, and the ``Trigger.ENTITY`` fire that is the ONLY
            # thing that runs A40's RDF pass. So a single transient storage
            # error on one relation out of dozens left that memory with a
            # NULL predicate forever and no Path C detection at all, and
            # said "non-fatal" while doing it. Nothing retries.
            #
            # Observed, not hypothesised: a storage 500 on
            # ``POST /entities/relations`` produced exactly this — every
            # later stage skipped, one warning line, predicate never set.
            async with rel_sem:
                try:
                    await upsert_relation(
                        RelationUpsert(
                            tenant_id=tenant_id,
                            fleet_id=fleet_id,
                            from_entity_id=from_id,
                            relation_type=rel.relation_type,
                            to_entity_id=to_id,
                            evidence_memory_id=memory_id,
                        ),
                    )
                    return True
                except Exception:
                    logger.warning(
                        "relation_upsert failed for memory %s (%s -[%s]-> %s) (non-fatal)",
                        memory_id,
                        rel.from_entity,
                        rel.relation_type,
                        rel.to_entity,
                        exc_info=True,
                    )
                    return False

        # ``return_exceptions=True`` as a backstop: ``_upsert_one`` already
        # swallows everything, but a bug in the resolution above it would
        # otherwise cancel the siblings mid-flight and lose relations that had
        # already succeeded.
        outcomes = await asyncio.gather(
            *(_upsert_one(rel) for rel in graph.relations), return_exceptions=True
        )
        # Counted from the outcomes themselves rather than by re-deriving which
        # relations were resolvable — one source of truth, and the two cannot
        # drift. A ``BaseException`` in the list means the backstop fired and
        # is counted as a failure, which is what it is.
        rel_count = sum(1 for o in outcomes if o is True)
        rel_failed = sum(1 for o in outcomes if o is not True and o is not None)
        if neo4j_graph.enabled():
            await _mirror_to_neo4j(
                memory_id, tenant_id, fleet_id, filtered, name_to_id, key_to_id, graph.relations
            )
        if rel_failed:
            # Surfaced as its own line so a partial graph is visible as a
            # COUNT rather than N scattered warnings — a spike here means the
            # entity graph is degrading quietly.
            logger.warning(
                "relation_upsert_partial memory=%s created=%d failed=%d",
                memory_id,
                rel_count,
                rel_failed,
            )

        # ---- A65: predicate write-back ----
        #
        # A63 filled in ``subject_entity_id`` from the extractor and stopped
        # there, so ``predicate`` and ``object_value`` stayed NULL on nearly
        # every row — and the deterministic RDF contradiction path keys on
        # (subject, predicate), so populating one of the three columns left it
        # exactly as dormant as before. This is the same write-back for the
        # other two.
        #
        # Only when EXACTLY ONE relation canonicalises, and it starts at the
        # subject we just wrote back. The ambiguity rule is A63's, for A63's
        # reason: downstream gates treat these columns as authoritative, so a
        # wrong predicate is worse than none — it makes two unrelated attributes
        # compare as the same one. Two canonical relations about one subject is
        # exactly that risk, so it skips.
        # Recomputed here rather than reused from the subject write-back above:
        # that block is nested inside a conditional, so reaching into its locals
        # would NameError on every path where it did not run. Same expression,
        # same inputs, no cross-scope dependency.
        subject_names = {name for name, _et, role in filtered if role == "subject" and name in name_to_id}
        if len(subject_names) == 1:
            subject_name = next(iter(subject_names))
            canonical_rels = [
                (p, rel.to_entity)
                for rel in graph.relations
                if rel.from_entity == subject_name and (p := _canonical_predicate(rel.relation_type))
            ]
            if len(canonical_rels) == 1:
                pred, obj = canonical_rels[0]
                try:
                    updated = await sc.set_predicate_if_null(
                        memory_id=str(memory_id),
                        tenant_id=tenant_id,
                        predicate=pred,
                        object_value=str(obj),
                        content=content,
                    )
                    logger.info(
                        "predicate_writeback memory=%s predicate=%s outcome=%s",
                        memory_id,
                        pred,
                        "set" if updated else "kept_existing",
                    )
                except Exception:
                    # Non-fatal, exactly like the subject write-back: the row
                    # simply keeps a NULL predicate, which is today's behaviour.
                    logger.warning(
                        "predicate_writeback failed for memory %s (non-fatal)",
                        memory_id,
                        exc_info=True,
                    )
            elif canonical_rels:
                logger.info(
                    "predicate_writeback memory=%s outcome=skipped_ambiguous n_predicates=%d",
                    memory_id,
                    len(canonical_rels),
                )
            else:
                # The common case: the extractor named relations, none of which
                # are single-valued attributes. Logged so "no canonical
                # predicate" stays distinguishable from "never ran".
                logger.info(
                    "predicate_writeback memory=%s outcome=skipped_no_canonical n_relations=%d",
                    memory_id,
                    len(graph.relations),
                )

        # Audit log
        await log_action(
            tenant_id=tenant_id,
            agent_id=agent_id,
            action="entity_extraction",
            resource_type="memory",
            resource_id=memory_id,
            detail={
                "entities_count": len(name_to_id),
                "relations_count": rel_count,
                **degraded,
            },
        )

        logger.info(
            "Entity extraction complete for memory %s: %d entities, %d relations",
            memory_id,
            len(name_to_id),
            rel_count,
        )

        # Trigger entity-based contradiction detection now that entity links exist
        if name_to_id:
            from core_api.services.contradiction import (
                Trigger,
                run_contradiction_detection,
            )
            from core_api.tasks import track_task

            track_task(run_contradiction_detection(memory_id, tenant_id, fleet_id, trigger=Trigger.ENTITY))

        # Cross-link discovery (non-fatal)
        if tenant_cfg.auto_entity_linking_enabled:
            # H-02. This writes ``memory_entity_links`` rows for THIS memory —
            # storage-side it is an ON CONFLICT DO NOTHING insert into exactly
            # the table the purge deletes from — and it does not go through the
            # persistence block above, so it is a second, independent way for
            # this memory to acquire graph rows. It runs even when every
            # extracted name was filtered out and ``bulk_upsert_entities`` was
            # never called.
            #
            # Before the await, for the same reason as the upsert: a call that
            # raised may still have committed.
            wrote_graph_rows = True
            try:
                await _discover_cross_links_for_memory(memory_id, tenant_id, fleet_id)
            except Exception:
                logger.warning(
                    "Cross-link discovery failed for memory %s (non-fatal)",
                    memory_id,
                    exc_info=True,
                )

        # H-02, and this is the call that actually closes the window. The check
        # after the link upsert only covers rows written UP TO it; everything
        # between the two — the subject write-back, the relation upserts carrying
        # ``evidence_memory_id``, the links cross-link discovery creates — is
        # written after it has already passed. A drop landing in that stretch
        # runs its own purge against rows that do not exist yet, and nothing
        # revisits them.
        #
        # This one runs after every graph-mutating write for this memory, so the
        # rows it finds are all of them. The earlier check is kept as an early
        # exit: it saves the relation upserts and a cross-link discovery pass in
        # the common case where the row was already gone.
        #
        # It covers the SUCCESSFUL path only. The ``except`` handler carries the
        # same check for the path where something in between raised.
        #
        # Contradiction detection above is deliberately not covered here. It is
        # spawned via ``track_task`` and writes conflict rows rather than graph
        # rows, and it re-checks ``deleted_at`` itself for exactly this race.
        #
        # Guarded on the flag, so a run that reached here having written nothing
        # — every extracted name filtered out AND cross-link discovery disabled —
        # does not pay for a writer read to find nothing. Note what the flag has
        # to mean for that to be safe: "this memory may have graph rows", not
        # "the persistence block ran". Cross-link discovery sets it too, and
        # gating on the narrower reading would leak exactly the links it creates.
        #
        # Only the outcome branches on the result. ``live`` and ``unknown`` mean
        # do nothing; ``dropped`` has already purged by the time it returns, and
        # ``edited`` has reset and re-extracted, so the graph written above is no
        # longer this memory's.
        if wrote_graph_rows and await _recheck_row_after_writes(sc, memory_id, tenant_id, content) in (
            "dropped",
            "edited",
        ):
            return "skipped"
        return made_by

    except BackgroundWorkDeferred as exc:
        await defer_work(get_storage_client(), tenant_id, memory_id, "extraction", exc)
        return "deferred"
    except Exception as exc:
        logger.exception("Entity extraction failed for memory %s (non-fatal)", memory_id)
        # 09/02 M-40 — make the failure a ROW, not just a LINE.
        #
        # Every call site wraps this coroutine in ``tracked_task``, but that
        # wrapper writes a ``BackgroundTaskLog`` row ONLY when the coroutine
        # raises. This handler catches and returns normally — deliberately, and
        # several tests pin that — so the wrapper saw success, the table an
        # operator actually inspects stayed empty, the memory kept no entities,
        # and nothing retried it or knew to.
        #
        # Recording here rather than re-raising keeps the non-raising contract
        # intact. Raising would also work for the six production call sites,
        # which are all wrapped, but it would turn a documented "logged
        # non-fatal failure" into an unhandled task exception for any caller
        # that is not — a distinction this module's handler comments reason
        # about repeatedly.
        #
        # Observed cost of the silence: a storage 500 on
        # ``POST /entities/relations`` killed the predicate write-back and the
        # whole ``Trigger.ENTITY`` path for that memory, and presented as "A40
        # does not work" — because nothing anywhere recorded a task had failed.
        await record_task_failure("entity_extraction", memory_id, tenant_id, exc)
        # H-02, and the reason the check below is duplicated rather than moved
        # into a ``finally``. The normal-path call at the end of the ``try`` is
        # unreachable once anything between the link upsert and it raises — the
        # relation upserts, the subject write-back, the audit log — and the rows
        # already written stay behind for a memory that may have been dropped.
        # That is the leak this PR exists to close, arriving by a different door.
        #
        # A ``finally`` would cover this in one place, but it also fires on the
        # three early ``return``s in the ``try``, and all three are wrong for it:
        # the no-entities exit happens before ``sc`` is even bound, so an
        # unguarded ``finally`` raises ``NameError`` out of a fire-and-forget
        # task; the already-dropped exit would spend a writer read to learn what
        # it just learned; and the ``dropped`` exit would repeat a purge that had
        # just run. Those are the common paths, not the rare ones. The flag would
        # have to gate a ``finally`` anyway, so all ``finally`` buys is one fewer
        # call site.
        #
        # Nothing is branched on. ``dropped`` has purged by the time it returns,
        # and ``edited`` has reset and re-extracted (M-39); ``live`` and
        # ``unknown`` both mean leave it alone. ``unknown`` is the
        # likely answer when the storage failure that landed us here is still
        # going, and the rows do leak in that case — bounded to what was written
        # before the raise, and reachable by governance's own purge later. The
        # alternative was losing the audit record outright.
        if wrote_graph_rows:
            await _recheck_row_after_writes(sc, memory_id, tenant_id, content)
        return "failed"
