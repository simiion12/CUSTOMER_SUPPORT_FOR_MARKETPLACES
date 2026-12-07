from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from src.models import Address, Customer, Order, OrderProduct, Product, Review, ReviewCredential, ReviewOrder
from src.services.syncer.schemas import BatchOrderPayload, BatchReviewPayload


class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def upsert_customers(self, batch: BatchOrderPayload) -> dict[tuple[int, UUID], Customer]:
        seen: dict[tuple[int, UUID], dict] = {}
        for o in batch.orders:
            key = (o.customer.emag_id, o.credential_id)
            if key not in seen:
                seen[key] = {"credential_id": o.credential_id, **o.customer.model_dump(exclude={"address"})}
        customers = await _bulk_upsert(
            self._db,
            Customer,
            list(seen.values()),
            constraint="uq_customer_emag_credential",
            update_cols=["name", "phone", "email"],
            returning=True,
        )
        return {(c.emag_id, c.credential_id): c for c in customers}

    async def upsert_addresses(self, batch: BatchOrderPayload, customer_map: dict[tuple[int, UUID], Customer]) -> None:
        seen: dict[UUID, dict] = {}
        for o in batch.orders:
            if not o.customer.address:
                continue
            customer_id = customer_map[(o.customer.emag_id, o.credential_id)].id
            if customer_id not in seen:
                seen[customer_id] = {"customer_id": customer_id, **o.customer.address.model_dump()}
        await _bulk_upsert(
            self._db,
            Address,
            list(seen.values()),
            constraint="uq_address_customer",
            update_cols=["country", "suburb", "city", "street"],
        )

    async def fetch_existing_keys(self, batch: BatchOrderPayload) -> set[tuple[str, UUID]]:
        keys = [(o.external_id, o.credential_id) for o in batch.orders]
        if not keys:
            return set()
        stmt = select(Order.external_id, Order.credential_id).where(
            tuple_(Order.external_id, Order.credential_id).in_(keys)
        )
        rows = (await self._db.execute(stmt)).all()
        result = {(external_id, credential_id) for external_id, credential_id in rows}
        return result

    async def upsert_orders(
        self, batch: BatchOrderPayload, customer_map: dict[tuple[int, UUID], Customer]
    ) -> dict[tuple[str, UUID], Order]:
        seen: dict[tuple[str, UUID], dict] = {}
        for o in batch.orders:
            key = (o.external_id, o.credential_id)
            if key not in seen:
                seen[key] = {
                    **o.model_dump(exclude={"customer", "order_products"}),
                    "customer_id": customer_map[(o.customer.emag_id, o.credential_id)].id,
                }
        orders = await _bulk_upsert(
            self._db,
            Order,
            list(seen.values()),
            constraint="uq_order_external_credential",
            update_cols=["display_name", "order_date", "country", "currency", "status", "needs_confirmation"],
            returning=True,
        )
        return {(o.external_id, o.credential_id): o for o in orders}

    async def upsert_products(self, batch: BatchOrderPayload) -> dict[tuple[int, UUID], Product]:
        seen: dict[tuple[int, UUID], dict] = {}
        for o in batch.orders:
            for op in o.order_products:
                p = op.product
                key = (p.emag_id, o.credential_id)
                if key not in seen:
                    seen[key] = {"credential_id": o.credential_id, **p.model_dump()}
        products = await _bulk_upsert(
            self._db,
            Product,
            list(seen.values()),
            constraint="uq_product_emag_credential",
            update_cols=["pnk", "part_number", "name", "review_url", "image_url", "url"],
            returning=True,
        )
        return {(p.emag_id, p.credential_id): p for p in products}

    async def upsert_order_products(
        self,
        batch: BatchOrderPayload,
        order_map: dict[tuple[str, UUID], Order],
        product_map: dict[tuple[int, UUID], Product],
    ) -> None:
        seen: dict[tuple[UUID, UUID], dict] = {}
        for o in batch.orders:
            order_id = order_map[(o.external_id, o.credential_id)].id
            for op in o.order_products:
                product_id = product_map[(op.product.emag_id, o.credential_id)].id
                key = (order_id, product_id)
                if key not in seen:
                    seen[key] = {
                        "order_id": order_id,
                        "product_id": product_id,
                        "quantity": op.quantity,
                        "sale_price_without_vat_per_unit": op.sale_price_without_vat_per_unit,
                    }
        await _bulk_upsert(
            self._db,
            OrderProduct,
            list(seen.values()),
            constraint="uq_order_product",
            update_cols=["quantity", "sale_price_without_vat_per_unit"],
        )


class ReviewRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def upsert_reviews(self, batch: BatchReviewPayload) -> dict[str, Review]:
        seen: dict[str, dict] = {}
        for r in batch.reviews:
            seen[r.external_id] = r.model_dump(exclude={"matches", "orders"})
        reviews = await _bulk_upsert(
            self._db,
            Review,
            list(seen.values()),
            constraint="uq_review_external_id",
            update_cols=[
                "pnk",
                "family_id",
                "offer_id",
                "rating",
                "title",
                "content",
                "author_name",
                "reviewed_at",
                "modified_at",
                "published_at",
                "removed_at",
                "verified_buyer",
                "votes",
            ],
            returning=True,
        )
        return {r.external_id: r for r in reviews}

    async def replace_review_matches(self, batch: BatchReviewPayload, review_map: dict[str, Review]) -> None:
        """Each push carries a review's full match list; an order never forwarded here has no row to link."""
        review_ids = [review.id for review in review_map.values()]
        await self._db.execute(delete(ReviewCredential).where(ReviewCredential.review_id.in_(review_ids)))
        await self._db.execute(delete(ReviewOrder).where(ReviewOrder.review_id.in_(review_ids)))
        keys = [(o.external_id, o.credential_id) for r in batch.reviews for o in r.orders]
        order_ids: dict[tuple[str, UUID], UUID] = {}
        if keys:
            stmt = select(Order.external_id, Order.credential_id, Order.id).where(
                tuple_(Order.external_id, Order.credential_id).in_(keys)
            )
            order_ids = {
                (external_id, credential_id): order_id
                for external_id, credential_id, order_id in (await self._db.execute(stmt)).all()
            }
        credentials: dict[int, list[dict]] = {}
        orders: dict[int, list[dict]] = {}
        for r in batch.reviews:
            review_id = review_map[r.external_id].id
            credentials[review_id] = [{"review_id": review_id, **m.model_dump()} for m in r.matches]
            orders[review_id] = [
                {"review_id": review_id, "order_id": order_ids[key]}
                for o in r.orders
                if (key := (o.external_id, o.credential_id)) in order_ids
            ]
        credential_rows = [row for rows in credentials.values() for row in rows]
        if credential_rows:
            await self._db.execute(insert(ReviewCredential), credential_rows)
        order_rows = [row for rows in orders.values() for row in rows]
        if order_rows:
            await self._db.execute(insert(ReviewOrder), order_rows)


async def _bulk_upsert(
    db: AsyncSession,
    model: type[DeclarativeBase],
    values: list[dict[str, Any]],
    *,
    constraint: str,
    update_cols: list[str],
    returning: bool = False,
) -> list[Any] | None:
    if not values:
        return [] if returning else None
    stmt = pg_insert(model).values(values)
    stmt = stmt.on_conflict_do_update(
        constraint=constraint,
        set_={col: stmt.excluded[col] for col in update_cols},
    )
    if returning:
        return (await db.scalars(stmt.returning(model), execution_options={"populate_existing": True})).all()
    await db.execute(stmt)
    return None
