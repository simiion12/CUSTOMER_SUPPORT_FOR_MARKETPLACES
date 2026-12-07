from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import get_credential_id
from src.core.exceptions import ConflictError, NotFoundError
from src.core.search import Search, SearchPage
from src.core.timezones import reporting_timezone
from src.integrations.sellup.client import MainApiClient
from src.integrations.sellup.schemas import ExpenseCreateRequest
from src.models import Order, VoucherPromise
from src.services.vouchers.repository import VoucherRepository
from src.services.vouchers.schemas import IssuedVoucherFilter, VoucherFilter, VoucherPromiseIn, VoucherRowOut


class VoucherService:
    def __init__(self, session: AsyncSession, *, main_api: MainApiClient) -> None:
        self._session = session
        self._main_api = main_api
        self._repo = VoucherRepository(session)

    async def promise(
        self, *, credential_ids: list[UUID], caller_id: UUID, order_id: UUID, data: VoucherPromiseIn
    ) -> VoucherPromise:
        order = await self._order(credential_ids, order_id)
        promise = VoucherPromise(
            order_id=order_id, currency=order.currency, promised_by_user_id=caller_id, **data.model_dump()
        )
        self._repo.add(promise)
        await self._session.commit()
        await self._session.refresh(promise)
        return promise

    async def update(self, *, credential_ids: list[UUID], promise_id: int, data: VoucherPromiseIn) -> VoucherPromise:
        promise = await self._promise(credential_ids, promise_id)
        if promise.issued_at is not None:
            raise ConflictError("unissue first")
        promise.amount = data.amount
        promise.email = data.email
        await self._session.commit()
        return promise

    async def confirm(self, *, credential_ids: list[UUID], caller_id: UUID, promise_id: int) -> VoucherPromise:
        promise = await self._promise(credential_ids, promise_id)
        if promise.confirmed_at is None:
            promise.confirmed_at = datetime.now(UTC)
            promise.confirmed_by_user_id = caller_id
            await self._session.commit()
        return promise

    async def list_pending(
        self, *, credential_ids: list[UUID], filters: VoucherFilter, search: Search
    ) -> SearchPage[VoucherRowOut]:
        if filters.credential_id is not None:
            credential_ids = [get_credential_id(credential_ids, filters.credential_id)]
        return await self._repo.search_promises(credential_ids=credential_ids, search=search)

    async def list_issued(
        self, *, credential_ids: list[UUID], filters: IssuedVoucherFilter, tz: str, search: Search
    ) -> SearchPage[VoucherRowOut]:
        if filters.credential_id is not None:
            credential_ids = [get_credential_id(credential_ids, filters.credential_id)]
        return await self._repo.search_issued_promises(
            credential_ids=credential_ids, filters=filters, tz=tz, search=search
        )

    async def issue(
        self, *, credential_ids: list[UUID], caller_id: UUID, token: str, promise_id: int
    ) -> VoucherPromise:
        """SellUp first: its expense is idempotent on source_key, so a failed local commit converges on re-click."""
        promise = await self._promise(credential_ids, promise_id)
        if promise.confirmed_at is None:
            raise ConflictError("voucher promise not confirmed")
        if promise.issued_at is not None:
            return promise
        order = await self._order(credential_ids, promise.order_id)
        await self._main_api.create_expense(
            token=token,
            request=ExpenseCreateRequest(
                name=f"Support voucher #{order.external_id}",
                kind="expense",
                category="customer_support",
                subcategory="voucher",
                type="one_time",
                calculation_type="fixed",
                amount=promise.amount,
                currency=promise.currency,
                start_date=datetime.now(ZoneInfo(reporting_timezone.get())).date(),
                credential_ids=[order.credential_id],
                notes=f"promise {promise.id}",
                source_key=f"support_voucher:{promise.id}",
            ),
        )
        promise.issued_at = datetime.now(UTC)
        promise.issued_by_user_id = caller_id
        await self._session.commit()
        return promise

    async def unissue(self, *, credential_ids: list[UUID], token: str, promise_id: int) -> VoucherPromise:
        """SellUp first: its delete is idempotent, so a failed local commit converges on re-click."""
        promise = await self._promise(credential_ids, promise_id)
        if promise.issued_at is None:
            return promise
        await self._main_api.delete_expense_by_source(token=token, source_key=f"support_voucher:{promise.id}")
        promise.issued_at = None
        promise.issued_by_user_id = None
        await self._session.commit()
        return promise

    async def _order(self, credential_ids: list[UUID], order_id: UUID) -> Order:
        order = await self._repo.find_order(order_id, credential_ids=credential_ids)
        if order is None:
            raise NotFoundError("order not found")
        return order

    async def _promise(self, credential_ids: list[UUID], promise_id: int) -> VoucherPromise:
        promise = await self._repo.find_promise(promise_id, credential_ids=credential_ids)
        if promise is None:
            raise NotFoundError("voucher promise not found")
        return promise
