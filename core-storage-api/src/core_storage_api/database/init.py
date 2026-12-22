"""Database initialization — runs Alembic migrations on startup."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core_storage_api.config import db_connect_args, settings
from core_storage_api.database.connection_loss import retry_dropped_connects

logger = logging.getLogger(__name__)

# Table created only by the migration chain (019, raw SQL, no ORM model).
# See ``init_database``'s stamp decision for why this specific name.
_CHAIN_SENTINEL_TABLE = "tenant_suppression"

# Evidence that the chain reached HEAD, not merely that it ran. The sentinel
# above proves 019 ran; stamping certifies every migration through head, so on
# its own it would certify 020 onwards over a database that may have stopped
# anywhere after 019 — a selective restore, or an operator who dropped
# ``alembic_version`` to clear a wedged upgrade. The probe is an object the head
# migration creates; for 062 those were ``ix_memories_session`` and
# ``ix_memories_held``, both, since one build can stop between them. An index
# probe must check the index is VALID, since an interrupted CONCURRENTLY build
# leaves an invalid one. The probe need not be migration-only — the sentinel
# already rules out a ``create_all`` schema — but it must not exist before head.
# It is checked against the script head at boot, so a stale entry refuses rather
# than stamps. Each new migration updates both values;
# ``test_the_head_fingerprint_names_the_current_head`` fails until it does. A
# head with no object of its own may set the probe to ``None``, which makes the
# stamp branch refuse — the safe answer when there is nothing to check.
#
# 063 only drops ``ix_memories_recall_count``, so its probe is that index's
# absence. 062's indexes stay in it: the absence alone also holds on an older
# database the index was dropped from by hand. 064 adds
# ``background_task_log.handled_at``, so that column joins the probe; 062's and
# 063's checks stay with it. 065 adds ``ix_memories_contradicted_window``,
# ``ix_memories_expires_at`` and ``ix_memories_valid_end`` (all three valid, as
# one build can stop between them) and drops ``ix_memories_status_changed_at``,
# last; both join the probe. 066 creates the usage-metering tables
# (``llm_usage_minutes``, ``value_usage_minutes``, ``usage_flush_batches``) in
# one transaction, so the last of them joins the probe. 067 adds the value
# metering tables (``agent_sessions``, ``memory_origins``, ``memory_reuse``),
# also in one transaction; the last joins the probe. 068 merges duplicate
# entities and builds ``uq_entities_tenant_type_name_fleet`` where it is missing,
# so that index, valid, joins the probe. It is the one probe that can exist before
# its head: a chain-built database has had it since 001. That is safe here, as
# 068 does nothing where the index stands valid, so stamping 068 over such a 067
# database skips no work. 069 adds ``organization_settings_audit.actor_kind`` and
# ``actor_credential_id`` in one transaction, so the second joins the probe. 070
# changes data only: it marks status-less skills ``active`` in tenants that never
# turned the Skill Factory on. Its probe is that no such row is left, which is
# exactly when stamping 070 skips no work, as with 068. It reads ``documents``
# and ``organization_settings`` (001 and 014), so boot runs the probe only where
# the stamp branch can use it, after 019's sentinel; an empty database has
# neither table. 071 adds the evidence columns and builds
# ``ix_memories_verification`` last, so that index, valid, joins the probe. 072
# creates ``memory_exposure`` and its index in one transaction, so the table
# joins the probe. 073 creates ``memory_correction`` and then
# ``memory_correction_recipient`` in one transaction, so the second joins the
# probe. 074 adds the send columns and builds
# ``ix_memory_correction_recipient_agent`` last, in one transaction, so that
# index joins the probe. 075 builds ``ix_memories_baton``, so that index, valid,
# joins the probe. 076 creates ``baton_recipient`` and builds
# ``ix_baton_recipient_waiting`` last, in one transaction, so that index joins
# the probe. 077 creates ``agent_tombstones`` in one transaction, so the table
# joins the probe. 078 creates ``projection_models`` and ``memory_projections``
# and builds ``ix_memory_projections_memory`` last, in one transaction, so that
# index joins the probe.
# 079 creates the install-bound fetch table and its retention index in one
# transaction. Its unique binding includes a non-null fleet (empty for tenant
# scope); a metadata-created schema must have these before stamping.
# 080 creates the three background-model tables and
# builds its due-time and C-collated tenant-discovery indexes in the same
# transaction, so both indexes, valid, join the probe. 081 adds
# ``background_model_work.deferrals``, so the column joins the probe. 082 adds
# ``entities.dedup_checked_at`` and builds ``ix_entities_dedup_unchecked``
# last, so that index, valid, joins the probe.
_HEAD_FINGERPRINT_REVISION = "082"
_HEAD_FINGERPRINT_SQL: str | None = (
    "SELECT (SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' AND c.relname IN ('ix_memories_session', 'ix_memories_held', "
    "'ix_memories_contradicted_window', 'ix_memories_expires_at', 'ix_memories_valid_end') "
    "AND i.indisvalid) = 5 "
    "AND NOT EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
    "AND indexname IN ('ix_memories_recall_count', 'ix_memories_status_changed_at')) "
    "AND EXISTS (SELECT 1 FROM information_schema.columns "
    "WHERE table_schema = 'public' AND table_name = 'background_task_log' AND column_name = 'handled_at') "
    "AND EXISTS (SELECT 1 FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_name = 'usage_flush_batches') "
    "AND EXISTS (SELECT 1 FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_name = 'memory_reuse') "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'uq_entities_tenant_type_name_fleet' AND i.indisvalid) "
    "AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
    "AND table_name = 'organization_settings_audit' AND column_name = 'actor_credential_id') "
    "AND NOT EXISTS (SELECT 1 FROM documents WHERE collection = 'skills' "
    "AND ((data::jsonb) ->> 'status') IS NULL AND tenant_id NOT IN ("
    "SELECT org_id FROM organization_settings WHERE (settings -> 'skills_factory' ->> 'enabled') = 'true')) "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'ix_memories_verification' AND i.indisvalid) "
    "AND EXISTS (SELECT 1 FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_name = 'memory_exposure') "
    "AND EXISTS (SELECT 1 FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_name = 'memory_correction_recipient') "
    "AND EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
    "AND indexname = 'ix_memory_correction_recipient_agent') "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'ix_memories_baton' AND i.indisvalid) "
    "AND EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
    "AND indexname = 'ix_baton_recipient_waiting') "
    "AND EXISTS (SELECT 1 FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_name = 'agent_tombstones') "
    "AND EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
    "AND indexname = 'ix_memory_projections_memory') "
    "AND EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
    "AND indexname = 'ix_keystone_fetch_retention') "
    "AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
    "AND table_name = 'keystone_fetches' AND column_name = 'fleet_id' AND is_nullable = 'NO') "
    "AND EXISTS (SELECT 1 FROM information_schema.key_column_usage WHERE table_schema = 'public' "
    "AND table_name = 'keystone_fetches' AND constraint_name = 'uq_keystone_fetch_bucket' "
    "AND column_name = 'fleet_id') "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'ix_background_model_work_due' AND i.indisvalid) "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'ix_background_model_work_tenant_due' AND i.indisvalid) "
    "AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
    "AND table_name = 'background_model_work' AND column_name = 'deferrals') "
    "AND EXISTS (SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
    "AND c.relname = 'ix_entities_dedup_unchecked' AND i.indisvalid)"
)

_engine: AsyncEngine | None = None
_read_engine: AsyncEngine | None = None


def _schema_is_at_head(connection: Connection, head: str | None) -> bool:
    """True when the DB's Alembic revision already equals ``head``.

    Lets a replica that isn't the one running the migration start serving as
    soon as the schema is current — WITHOUT acquiring the migration advisory
    lock — instead of queueing behind every other booting replica to acquire
    the lock and run a redundant no-op ``upgrade``. That serialized
    acquire-then-no-op is what pushed tail replicas past the Cloud Run startup
    probe during multi-replica scale-ups (prod 2026-06-24 02:04: storage-writer
    instances killed on a 240s STARTUP TCP probe DEADLINE_EXCEEDED).

    ``head`` (the script head) is computed once by the caller and passed in —
    it's constant for the process lifetime, so the per-poll follower check stays
    a single ``alembic_version`` SELECT rather than re-walking the migrations
    directory each poll. Returns False on a fresh DB (no ``alembic_version`` row
    → current is None), so the bootstrap/stamp path still runs under the lock.
    """
    # Deferred alembic import to match this module's existing convention
    # (``init_database`` imports ``command``/``Config`` inside the function).
    from alembic.runtime.migration import MigrationContext

    current = MigrationContext.configure(connection).get_current_revision()
    return current is not None and current == head


def schema_bootstrap_action(
    *,
    has_tables: bool,
    has_alembic_version: bool,
    has_chain_evidence: bool,
    has_head_evidence: bool,
) -> str:
    """What to do with a database before serving: ``upgrade``, ``stamp`` or ``refuse``.

    A pure function of the four probes so the decision can be read — and
    tested — without a database. It used to be two branches inline, and the
    branch that mattered was the one with no evidence behind it.

    ``stamp`` records that every migration through head has already been
    applied. That is a claim about a database, and the only thing the old code
    checked before making it was that a ``memories`` table existed. Any schema
    built some other way — ``Base.metadata.create_all`` is the one in this
    repo, in ``tests/conftest.py`` — was certified as current. The error is
    permanent and silent: once stamped, every future ``upgrade head`` is a
    no-op, so the 17 partial/GIN/HNSW indexes that live only in migrations
    (measured in #1602) never arrive, and nothing ever says so. Searches
    quietly stop using an index.

    So ``stamp`` now requires evidence that the chain really ran, and the
    absence of evidence is a refusal rather than a guess.

    And evidence that it ran to HEAD. The sentinel alone proves only migration
    019, so a chain-built database that stopped earlier than head and lost its
    version row was stamped at head too, skipping every migration in between
    for good — with the ORM then selecting columns that were never added.
    ``has_head_evidence`` is the head migration's own fingerprint; without it
    the true revision is unknown, and the operator has to say which it is.
    """
    if has_alembic_version or not has_tables:
        # Either Alembic already tracks this database, or it is empty. Both are
        # the ordinary path: run whatever is pending, which may be everything.
        return "upgrade"
    if has_chain_evidence and has_head_evidence:
        # Chain-built through head but missing its version row — e.g. a dump
        # restored without ``alembic_version``. Stamping records what the
        # schema shows.
        return "stamp"
    return "refuse"


def _build_engine(url: str) -> AsyncEngine:
    return retry_dropped_connects(
        create_async_engine(
            url,
            # Request and migration pools share the same TLS floor.
            connect_args=db_connect_args(url),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
        )
    )


def get_engine() -> AsyncEngine:
    """Return the writer engine (primary DB), creating on first call.

    On a reader given ``read_database_url`` this is the read engine (L-139). A
    reader serves no writes and runs no migrations, and ``config.py`` says it
    uses the read pool as its primary connection. The SaaS reader does that by
    setting ``DATABASE_URL`` to the read pool. A reader set up from the README
    sets ``READ_DATABASE_URL`` and leaves ``DATABASE_URL`` on the primary, and
    there every ``get_session`` call site, about two thirds of them, used to
    read from the primary.
    """
    global _engine
    if settings.core_storage_role == "reader" and settings.read_database_url.get_secret_value():
        return get_read_engine()
    if _engine is None:
        _engine = _build_engine(settings.database_url.get_secret_value())
    return _engine


def get_read_engine() -> AsyncEngine:
    """Return the reader engine. Same as writer when ``read_database_url``
    isn't configured (OSS standalone); otherwise its own pool against
    the replica so read traffic doesn't share primary's connection
    budget."""
    global _read_engine
    read_database_url = settings.read_database_url.get_secret_value()
    if not read_database_url:
        return get_engine()
    if _read_engine is None:
        _read_engine = _build_engine(read_database_url)
    return _read_engine


async def dispose_engines() -> None:
    """Close every engine this process built, whatever its role (L-139).

    Shutdown used to dispose only the writer engine, and on a reader nothing,
    so the read engine's pool was never closed, nor the writer engine a reader's
    ``get_session`` call sites built. An engine never built is not built here.
    """
    for engine in (_engine, _read_engine):
        if engine is not None:
            await engine.dispose()


async def get_session():
    """Yield an async session for writes / read-after-write work."""
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(get_engine(), expire_on_commit=False) as session:
        yield session


async def init_database() -> None:
    """Run all pending Alembic migrations to initialize/update the database schema.

    What happens to an existing database is decided by
    :func:`schema_bootstrap_action`, which this calls with four probes:

    * ``alembic_version`` present, or no tables at all → ``upgrade``, the
      ordinary path.
    * tables but no ``alembic_version``, the chain's sentinel table present,
      and the head migration's fingerprint present → ``stamp`` head. The
      schema was built by the chain through head and merely lost its version
      row.
    * tables but no ``alembic_version`` and either probe missing → ``refuse``,
      raising ``RuntimeError``. Without the sentinel the schema was not built
      by the chain; without the fingerprint it was, but nothing says how far.
      The operator stamps the revision the database really is at, and the next
      boot runs the rest.

    This used to stamp head on the first case alone — any database with a
    ``memories`` table. That certified a schema which may never have run the
    chain (a ``Base.metadata.create_all`` one is missing every migration-only
    index), and because a stamped database treats each later ``upgrade head``
    as a no-op, the mistake was permanent and raised nothing.

    Uses a PostgreSQL advisory lock so that when multiple uvicorn workers start
    concurrently, only one runs migrations; the others wait and then no-op.

    Role=reader (CAURA-591 Part B): no-op. The writer owns schema; reader-role
    services connect to the read-replica pool which rejects DDL anyway, so
    attempting to migrate would just fail with a confusing error.
    """
    if settings.core_storage_role == "reader":
        logger.info("Skipping Alembic (role=reader — writer owns schema)")
        return

    # A separate owner pool never becomes the request-serving engine.
    migration_url = settings.migration_database_url.get_secret_value()
    if migration_url:
        engine = _build_engine(migration_url)
        try:
            await _init_database(engine)
        finally:
            await engine.dispose()
    else:
        await _init_database(get_engine())


async def _init_database(engine: AsyncEngine) -> None:
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import text

    migrations_dir = str(Path(__file__).parent / "migrations")

    alembic_cfg = Config()
    alembic_cfg.set_main_option("script_location", migrations_dir)

    # The script head is constant for the process lifetime — compute it once
    # (a migrations-dir walk) and reuse it for every at-head check, so the
    # follower poll loop below stays a single ``alembic_version`` SELECT per
    # poll rather than re-walking the migrations directory each time.
    schema_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    # Fast path: if the schema is already at head there's no migration to run,
    # so start serving immediately without contending on the advisory lock.
    # This is the steady-state boot (nothing pending), and it lets
    # simultaneously-booting replicas skip the lock entirely when there's no
    # work — only a genuine pending migration falls through to the serialized
    # leader/follower path below.
    async with engine.connect() as check_conn:
        if await check_conn.run_sync(_schema_is_at_head, schema_head):
            logger.info("Schema already at head — starting without migration lock")
            return

    # Session-scoped advisory lock on a dedicated connection so it survives
    # the per-migration commits Alembic performs — migrations that use
    # ``autocommit_block`` (e.g. ``CREATE INDEX CONCURRENTLY``) commit and
    # reopen the transaction on the work connection, and the transaction-scoped
    # variant would be released by those commits, breaking the multi-worker
    # serialisation guarantee.
    _MIGRATION_LOCK_ID = 8_675_309  # arbitrary unique int
    _LOCK_POLL_INTERVAL = 0.5
    _LOCK_LOG_EVERY_SECONDS = 30.0
    # The winning replica holds this lock for the WHOLE ``alembic upgrade head``
    # (including minutes-long ``CREATE INDEX CONCURRENTLY`` builds / backfills),
    # so the wait is a stuck-migration backstop, not a routine cap. It must
    # exceed the slowest real migration or a slow-but-progressing one crashes the
    # N-1 booting replicas waiting on it (2026-06-16: a hardcoded 300s cap that
    # migration 025 blew past, failing 6 writer boots). Tunable via env.
    lock_wait_seconds = settings.migration_lock_wait_seconds
    async with engine.connect() as lock_conn:
        # AUTOCOMMIT so the lock_conn never sits "idle in transaction": a
        # blocking ``pg_advisory_lock`` waiter keeps an open tx for the full
        # wait, and ``CREATE INDEX CONCURRENTLY`` waits for all in-flight txs
        # before proceeding — so a blocking waiter would stall the winning
        # worker's migration. ``pg_try_advisory_lock`` polled in autocommit
        # holds a tx for sub-ms per attempt and avoids that interaction.
        lock_conn = await lock_conn.execution_options(isolation_level="AUTOCOMMIT")
        loop = asyncio.get_event_loop()
        start = loop.time()
        deadline = start + lock_wait_seconds
        next_log = start + _LOCK_LOG_EVERY_SECONDS
        while True:
            got = await lock_conn.scalar(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": _MIGRATION_LOCK_ID},
            )
            if got:
                break
            # Not the leader. Start as soon as the leader's migration lands
            # (schema reaches head) WITHOUT acquiring the lock — so every
            # waiting follower unblocks together when the migration completes,
            # instead of serializing through acquire→no-op-upgrade→release one
            # at a time (whose tail exceeded the startup probe). Reuse the
            # AUTOCOMMIT ``lock_conn`` for the read — no per-poll connection churn.
            if await lock_conn.run_sync(_schema_is_at_head, schema_head):
                logger.info("Migration completed by another replica — starting without lock")
                return
            now = loop.time()
            if now >= deadline:
                raise TimeoutError(
                    f"Migration advisory lock {_MIGRATION_LOCK_ID} not acquired "
                    f"within {lock_wait_seconds}s — another worker is likely stuck "
                    "running migrations. A healthy slow migration should finish "
                    "within this window; if a legitimate migration needs longer, "
                    "raise MIGRATION_LOCK_WAIT_SECONDS (keeping it <= the Cloud Run "
                    "startup-probe deadline)."
                )
            # Surface the wait so a long-but-healthy migration looks like progress
            # in the logs, not a silently hung boot.
            if now >= next_log:
                logger.info(
                    "Waiting on migration advisory lock (%.0fs of %ds elapsed) — "
                    "another worker is running migrations",
                    now - start,
                    lock_wait_seconds,
                )
                next_log = now + _LOCK_LOG_EVERY_SECONDS
            await asyncio.sleep(_LOCK_POLL_INTERVAL)
        try:
            async with engine.connect() as work_conn:
                has_tables = await work_conn.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = 'memories')"
                    )
                )
                has_alembic = await work_conn.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = 'alembic_version')"
                    )
                )
                # Evidence that the migration chain — not something else — built
                # this schema. ``tenant_suppression`` is created in raw SQL by
                # migration 019 and has NO ORM model, so it is present in a
                # chain-built database and absent from one built with
                # ``Base.metadata.create_all``. That is the only discriminator
                # available before the stamp decision below, and
                # ``test_the_stamp_sentinel_is_still_a_migration_only_table``
                # keeps it true.
                has_chain_evidence = await work_conn.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = :name)"
                    ),
                    {"name": _CHAIN_SENTINEL_TABLE},
                )
                # The head fingerprint is only meaningful for the head it was
                # written for: a stale entry proves nothing about this head, so
                # it counts as no evidence and the stamp branch refuses. It is
                # read only where that branch is reachable, since a probe may
                # read tables the chain creates.
                has_head_evidence = False
                if (
                    _HEAD_FINGERPRINT_SQL is not None
                    and schema_head == _HEAD_FINGERPRINT_REVISION
                    and has_tables
                    and not has_alembic
                    and has_chain_evidence
                ):
                    has_head_evidence = bool(await work_conn.scalar(text(_HEAD_FINGERPRINT_SQL)))
                # End the implicit read tx so Alembic owns transaction lifecycle
                # on this connection — required for ``autocommit_block``.
                await work_conn.commit()

                action = schema_bootstrap_action(
                    has_tables=bool(has_tables),
                    has_alembic_version=bool(has_alembic),
                    has_chain_evidence=bool(has_chain_evidence),
                    has_head_evidence=has_head_evidence,
                )

                def _run_upgrade(connection: Connection) -> None:
                    alembic_cfg.attributes["connection"] = connection
                    if action == "upgrade":
                        command.upgrade(alembic_cfg, "head")
                        return
                    if action == "refuse" and has_chain_evidence:
                        # Built by the chain, so the database is not foreign —
                        # but it carries nothing that says how far the chain
                        # got. Stamping head would skip whatever lies between
                        # its real revision and head, permanently; guessing a
                        # lower revision would re-run migrations already
                        # applied. Only the operator knows which it is.
                        raise RuntimeError(
                            "Refusing to stamp Alembic at head: this database was built by the "
                            f"migration chain (it has '{_CHAIN_SENTINEL_TABLE}') but has no "
                            "'alembic_version', and it lacks the change the head migration "
                            f"({schema_head}) makes, so it cannot be shown to be at head. "
                            "Stamping head would skip every migration it has not run. Find the "
                            "revision it was really at (the alembic_version of the database it "
                            "was copied from, or the release it last ran), stamp that with "
                            "'alembic stamp <revision>' from the repository root, and restart: "
                            "the remaining migrations then run on boot."
                        )
                    if action == "refuse":
                        # REFUSE rather than stamp. Stamping says "every
                        # migration through head has been applied here", and
                        # about this database that is a guess — the tables came
                        # from somewhere other than the chain. Getting it wrong
                        # is permanent in the quiet direction: once stamped,
                        # every future ``upgrade head`` is a no-op, so whatever
                        # the chain would have added (17 partial/GIN/HNSW
                        # indexes and this very table, measured in #1602) is
                        # missing from a database that reports itself current.
                        # Search stops using an index and starts scanning; no
                        # error is raised, then or ever.
                        raise RuntimeError(
                            "Refusing to stamp Alembic at head: this database has a "
                            f"'memories' table but no 'alembic_version' and no "
                            f"'{_CHAIN_SENTINEL_TABLE}', so its schema was not built by the "
                            "migration chain (most likely Base.metadata.create_all — see "
                            "CONTRIBUTING.md on the two test databases). Stamping would "
                            "certify migrations that never ran and silence every future "
                            "upgrade. Point this service at a database built by "
                            "'alembic upgrade head', or — if you are certain the schema "
                            "really is current — stamp it deliberately: 'alembic stamp head' "
                            "from the repository root, the same way AGENT-INSTALL.md runs "
                            "'alembic upgrade head'."
                        )
                    # Chain-built through head but missing its version row
                    # (e.g. restored without ``alembic_version``): stamping is
                    # recording what the evidence already shows.
                    logger.info("Existing chain-built schema with no alembic_version — stamping at head")
                    command.stamp(alembic_cfg, "head")

                await work_conn.run_sync(_run_upgrade)
        finally:
            # Must release before the connection returns to the pool —
            # SQLAlchemy's rollback-on-return doesn't release session-scoped
            # advisory locks, so a pooled session could otherwise hand the
            # lock to the next caller.
            await lock_conn.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": _MIGRATION_LOCK_ID},
            )

    logger.info("Database initialization complete")
