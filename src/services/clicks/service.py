from datetime import UTC, datetime

from src.core.enums import AnswerSource, OrderAnswer
from src.core.redis import RedisManager
from src.events.clicks import OrderAnsweredEvent
from src.events.event_publisher import EventPublisher
from src.services.clicks.schemas import OrderToken

ORDER_ANSWER_PAGES = {OrderAnswer.CONFIRMED: "comanda-confirmata", OrderAnswer.CANCELLED: "comanda-anulata"}


class ClickService:
    def __init__(self, redis: RedisManager, publisher: EventPublisher) -> None:
        self._redis = redis
        self._publisher = publisher

    async def answer_order(self, token: OrderToken, answer: OrderAnswer) -> str:
        """Publishing before the 302 turns a lost enqueue into a 500 the customer retaps, not a silent unconfirmed order."""
        acted = await self._redis.find_order_answer(token.dispatch_id)
        if acted != answer:
            await self._publisher.publish(
                OrderAnsweredEvent(
                    dispatch_id=token.dispatch_id,
                    answer=answer,
                    source=AnswerSource.CUSTOMER,
                    agent_user_id=None,
                    answered_at=datetime.now(UTC),
                )
            )
        standing = OrderAnswer.CANCELLED if OrderAnswer.CANCELLED in (acted, answer) else OrderAnswer.CONFIRMED
        return f"https://{token.storefront}/pages/{ORDER_ANSWER_PAGES[standing]}"
