from datetime import datetime
from typing import Literal
from uuid import UUID

from src.core.enums import AnswerSource, OrderAnswer
from src.events.base import Event


class LinkClickedEvent(Event):
    event: Literal["link_clicked"] = "link_clicked"
    dispatch_id: int
    clicked_at: datetime
    ip: str | None
    user_agent: str | None


class OrderAnsweredEvent(Event):
    event: Literal["order_answered"] = "order_answered"
    dispatch_id: int
    answer: OrderAnswer
    source: AnswerSource
    agent_user_id: UUID | None
    answered_at: datetime
