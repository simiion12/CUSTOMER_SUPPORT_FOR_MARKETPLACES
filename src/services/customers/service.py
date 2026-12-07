from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import NotFoundError
from src.models import Customer
from src.services.customers.repository import CustomerRepository
from src.services.customers.schemas import WhatsAppPhoneIn


class CustomerService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = CustomerRepository(session)

    async def set_whatsapp_phone(
        self, *, credential_ids: list[UUID], customer_id: UUID, data: WhatsAppPhoneIn
    ) -> Customer:
        """Override lives beside the synced phone because /api/sync rewrites `phone` on every batch."""
        customer = await self._repo.find(customer_id, credential_ids=credential_ids)
        if customer is None:
            raise NotFoundError("customer not found")
        customer.whatsapp_phone = data.whatsapp_phone
        await self._session.commit()
        return customer
