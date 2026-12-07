from src.core.enums import OrderAnswer
from src.events.clicks import OrderAnsweredEvent
from src.services.clicks.repository import ClickRepository


class OrderAnsweredHandler:
    async def handle(self, event: OrderAnsweredEvent, repo: ClickRepository) -> None:
        """A cancel is the only change a shop can still act on; a flip back to confirmed is shown, never forwarded."""
        order = await repo.get_dispatch_order(event.dispatch_id)
        is_new = await repo.insert_confirmation_if_new(order.id, event)
        if not is_new:
            await repo.record_changed_answer(order.id, event)
        if is_new or event.answer == OrderAnswer.CANCELLED:
            await repo.forward_order_answer(order, event)
            await repo.mark_answered(event)
