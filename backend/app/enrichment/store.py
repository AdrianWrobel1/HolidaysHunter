"""Atomic upserts for the enrichment cache tables, so concurrent requests can't collide on
their unique keys (two first requests for the same destination would otherwise both INSERT)."""

import uuid

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession


async def upsert(
    session: AsyncSession,
    model,
    key_column: str,
    values: dict,
    *,
    overwrite: bool = True,
) -> None:
    """INSERT, or on a key conflict UPDATE (overwrite=True) / do nothing (overwrite=False)."""
    stmt = insert(model).values(id=uuid.uuid4(), **values)
    if overwrite:
        stmt = stmt.on_conflict_do_update(
            index_elements=[key_column],
            set_={**{k: getattr(stmt.excluded, k) for k in values if k != key_column},
                  "updated_at": func.now()},
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=[key_column])
    await session.execute(stmt)
