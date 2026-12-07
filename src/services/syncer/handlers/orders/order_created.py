from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import TemplateStage
from src.events.orders import OrderCreatedEvent
from src.integrations.chatwoot.client import ChatwootClients
from src.services.messaging.due import DueFinder
from src.services.messaging.service import MessagingService


class OrderCreatedHandler:
    async def handle(
        self,
        event: OrderCreatedEvent,
        session: AsyncSession,
        chatwoot: ChatwootClients,
    ) -> None:
        finder = DueFinder(session)
        for stage in (TemplateStage.POST_ORDER, TemplateStage.ORDER_CONFIRMATION):
            item = await finder.find_due_for_order(event.order_id, stage=stage)
            if item is not None:
                await MessagingService(session, clients=chatwoot).send(item=item)
