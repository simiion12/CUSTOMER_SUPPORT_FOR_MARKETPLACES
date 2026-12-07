from typing import Literal
from uuid import UUID

from src.events.base import Event


class OrderCreatedEvent(Event):
    event: Literal["order_created"] = "order_created"
    order_id: UUID
    credential_id: UUID
