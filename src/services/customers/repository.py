from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Customer


class CustomerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def find(self, customer_id: UUID, *, credential_ids: list[UUID]) -> Customer | None:
        stmt = select(Customer).where(Customer.id == customer_id, Customer.credential_id.in_(credential_ids))
        return await self._db.scalar(stmt)
