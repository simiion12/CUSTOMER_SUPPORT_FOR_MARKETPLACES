from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from src.auth.cognito import CallerId, CallsReadCredentialIds, CallsWriteCredentialIds
from src.core.dependencies import get_messaging_service
from src.services.messaging.schemas import MessageOptionOut, MessageOptionQuery, OrderMessageIn
from src.services.messaging.service import MessagingService

router = APIRouter(prefix="/api", tags=["messaging"])


@router.post("/orders/{order_id}/messages", status_code=status.HTTP_204_NO_CONTENT)
async def send_order_message(
    order_id: UUID,
    data: OrderMessageIn,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: MessagingService = Depends(get_messaging_service),
) -> Response:
    await service.send_message(credential_ids=credential_ids, caller_id=caller_id, order_id=order_id, data=data)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/orders/{order_id}/message-options", response_model=list[MessageOptionOut])
async def list_message_options(
    order_id: UUID,
    query: Annotated[MessageOptionQuery, Query()],
    credential_ids: CallsReadCredentialIds,
    service: MessagingService = Depends(get_messaging_service),
) -> list[MessageOptionOut]:
    return await service.message_options(credential_ids=credential_ids, order_id=order_id, product_id=query.product_id)


@router.post("/dispatches/{dispatch_id}/resend", status_code=status.HTTP_204_NO_CONTENT)
async def resend_dispatch(
    dispatch_id: int,
    credential_ids: CallsWriteCredentialIds,
    caller_id: CallerId,
    service: MessagingService = Depends(get_messaging_service),
) -> Response:
    await service.resend(credential_ids=credential_ids, caller_id=caller_id, dispatch_id=dispatch_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
