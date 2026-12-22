"""``entities.dedup_checked_at``: when the nightly duplicate merge last checked a row.

``entity_resolve_duplicates`` took the tenant's first ``batch_size`` entities by
``id`` every night, 100 of them, and nothing recorded which it had checked. So
it checked the same 100 every night: in prod on 2026-12-01 that was 0.02% of one
tenant's 409,694 entities and 0.005% of another's 2.7 million. A pair was found
only if its lower-id member was among them. The sweep now takes entities this
column marks unchecked and stamps each batch, as ``memories.last_dedup_checked_at``
does for the memory sweep, so every entity is reached in turn.

Nullable with no default: PostgreSQL adds it from the catalog without rewriting
the table, and every existing row starts unchecked.

``ix_entities_dedup_unchecked`` serves the sweep's batch: the tenant's unchecked
rows that have a name embedding, in ``id`` order. Partial, so it shrinks as rows
are checked and a batch never steps over the checked ones. Built CONCURRENTLY,
as every index on this table is.

Revision ID: 082
Revises: 081
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from core_storage_api.database.migration_helpers import drop_invalid_indexes

revision: str = "082"
down_revision: str | None = "081"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "entities",
        sa.Column("dedup_checked_at", sa.DateTime(timezone=True), nullable=True),
        if_not_exists=True,
    )

    with op.get_context().autocommit_block():
        drop_invalid_indexes("ix_entities_dedup_unchecked")
        # One source line, so ``test_no_plain_create_index_on_large_tables`` sees CONCURRENTLY.
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_entities_dedup_unchecked ON entities "
            "(tenant_id, id) WHERE dedup_checked_at IS NULL AND name_embedding IS NOT NULL"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_entities_dedup_unchecked")
    op.drop_column("entities", "dedup_checked_at")
