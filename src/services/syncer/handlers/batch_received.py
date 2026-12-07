from uuid import UUID

from src.events.orders import OrderCreatedEvent
from src.models import Order
from src.services.syncer.repository import OrderRepository, ReviewRepository
from src.services.syncer.schemas import BatchOrderPayload, BatchReviewPayload


class BatchReviewsReceivedHandler:
    async def handle(self, batch: BatchReviewPayload, repo: ReviewRepository) -> None:
        review_map = await repo.upsert_reviews(batch)
        await repo.replace_review_matches(batch, review_map)


class BatchOrdersReceivedHandler:
    async def handle(self, batch: BatchOrderPayload, repo: OrderRepository) -> list[OrderCreatedEvent]:
        customer_map = await repo.upsert_customers(batch)
        await repo.upsert_addresses(batch, customer_map)
        existing = await repo.fetch_existing_keys(batch)
        order_map = await repo.upsert_orders(batch, customer_map)
        product_map = await repo.upsert_products(batch)
        await repo.upsert_order_products(batch, order_map, product_map)
        return _build_events(order_map, existing)


def _build_events(
    order_map: dict[tuple[str, UUID], Order],
    existing: set[tuple[str, UUID]],
) -> list[OrderCreatedEvent]:
    return [
        OrderCreatedEvent(order_id=order.id, credential_id=order.credential_id)
        for key, order in order_map.items()
        if key not in existing
    ]
