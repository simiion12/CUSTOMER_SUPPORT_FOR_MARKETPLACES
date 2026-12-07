from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db, get_publisher
from src.events.event_publisher import EventPublisher
from src.services.syncer.dependencies import batch_payload, review_batch_payload
from src.services.syncer.handlers.batch_received import BatchOrdersReceivedHandler, BatchReviewsReceivedHandler
from src.services.syncer.repository import OrderRepository, ReviewRepository
from src.services.syncer.schemas import BatchOrderPayload, BatchReviewPayload

router = APIRouter(prefix="/api")


@router.post("/sync", status_code=204)
async def sync_orders(
    batch: BatchOrderPayload = Depends(batch_payload),
    db: AsyncSession = Depends(get_db),
    publisher: EventPublisher = Depends(get_publisher),
) -> None:
    events = await BatchOrdersReceivedHandler().handle(batch, OrderRepository(db))
    await db.commit()
    for event in events:
        await publisher.publish(event)


@router.post("/sync/reviews", status_code=204)
async def sync_reviews(
    batch: BatchReviewPayload = Depends(review_batch_payload),
    db: AsyncSession = Depends(get_db),
) -> None:
    await BatchReviewsReceivedHandler().handle(batch, ReviewRepository(db))
    await db.commit()
