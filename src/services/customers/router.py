from uuid import UUID

from fastapi import APIRouter, Depends

from src.auth.cognito import SupportWriteCredentialIds
from src.core.dependencies import get_customer_service
from src.models import Customer
from src.services.customers.schemas import CustomerPhoneOut, WhatsAppPhoneIn
from src.services.customers.service import CustomerService

router = APIRouter(prefix="/api/customers", tags=["customers"])


@router.put("/{customer_id}/whatsapp-phone", response_model=CustomerPhoneOut)
async def set_whatsapp_phone(
    customer_id: UUID,
    data: WhatsAppPhoneIn,
    credential_ids: SupportWriteCredentialIds,
    service: CustomerService = Depends(get_customer_service),
) -> Customer:
    return await service.set_whatsapp_phone(credential_ids=credential_ids, customer_id=customer_id, data=data)
