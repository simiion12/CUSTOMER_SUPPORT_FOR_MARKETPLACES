from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.search import Search, SearchPage
from src.core.timezones import local_days_where
from src.models import CallList, CallListOrder, Customer, Order, VoucherPromise
from src.services.vouchers.schemas import IssuedVoucherFilter, VoucherRowOut


class VoucherRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def add(self, promise: VoucherPromise) -> None:
        self._db.add(promise)

    async def find_order(self, order_id: UUID, *, credential_ids: list[UUID]) -> Order | None:
        return await self._db.scalar(select(Order).where(Order.id == order_id, Order.credential_id.in_(credential_ids)))

    async def find_promise(self, promise_id: int, *, credential_ids: list[UUID]) -> VoucherPromise | None:
        return await self._db.scalar(
            select(VoucherPromise)
            .join(Order, Order.id == VoucherPromise.order_id)
            .where(VoucherPromise.id == promise_id, Order.credential_id.in_(credential_ids))
        )

    async def search_promises(self, *, credential_ids: list[UUID], search: Search) -> SearchPage[VoucherRowOut]:
        stmt = self._voucher_rows().where(
            Order.credential_id.in_(credential_ids),
            VoucherPromise.confirmed_at.is_not(None),
            VoucherPromise.issued_at.is_(None),
        )
        stmt = search.where(stmt, Customer.name, Order.external_id)
        stmt = stmt.order_by(VoucherPromise.confirmed_at, VoucherPromise.id)
        return await search.page(self._db, stmt, VoucherRowOut, total=True)

    async def search_issued_promises(
        self, *, credential_ids: list[UUID], filters: IssuedVoucherFilter, tz: str, search: Search
    ) -> SearchPage[VoucherRowOut]:
        stmt = self._voucher_rows().where(
            Order.credential_id.in_(credential_ids),
            VoucherPromise.issued_at.is_not(None),
            *local_days_where(VoucherPromise.issued_at, filters.issued_from, filters.issued_to, tz),
        )
        stmt = search.where(stmt, Customer.name, Order.external_id)
        stmt = stmt.order_by(VoucherPromise.issued_at.desc(), VoucherPromise.id.desc())
        return await search.page(self._db, stmt, VoucherRowOut, total=True)

    @staticmethod
    def _voucher_rows() -> Select:
        """call_list_id is the newest list holding the order, so the drawer can open it; None once it is listed nowhere."""
        newest_list = (
            select(CallList.id)
            .join(CallListOrder, CallListOrder.call_list_id == CallList.id)
            .where(CallListOrder.order_id == VoucherPromise.order_id)
            .order_by(CallList.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        return (
            select(
                VoucherPromise.id,
                VoucherPromise.order_id,
                VoucherPromise.amount,
                VoucherPromise.currency,
                VoucherPromise.email,
                VoucherPromise.promised_by_user_id,
                VoucherPromise.created_at,
                VoucherPromise.confirmed_at,
                VoucherPromise.confirmed_by_user_id,
                VoucherPromise.issued_at,
                VoucherPromise.issued_by_user_id,
                newest_list.label("call_list_id"),
                Order.credential_id,
                Order.external_id.label("order_external_id"),
                Customer.name.label("customer_name"),
            )
            .join(Order, Order.id == VoucherPromise.order_id)
            .join(Customer, Customer.id == Order.customer_id)
        )
