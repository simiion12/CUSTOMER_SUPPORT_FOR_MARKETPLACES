from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Credential
from src.services.credentials.schemas import CredentialPayload


class CredentialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def upsert(self, payload: CredentialPayload) -> None:
        stmt = pg_insert(Credential).values(
            id=payload.credential_id,
            name=payload.name,
            chatwoot_inbox_id=payload.chatwoot_inbox_id,
            chatwoot_account_id=payload.chatwoot_account_id,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[Credential.id],
            set_={col: stmt.excluded[col] for col in ("name", "chatwoot_inbox_id", "chatwoot_account_id")},
        )
        await self._db.execute(stmt)

    async def find_held(self, credential_ids: Collection[UUID]) -> set[UUID]:
        return set(await self._db.scalars(select(Credential.id).where(Credential.id.in_(credential_ids))))
