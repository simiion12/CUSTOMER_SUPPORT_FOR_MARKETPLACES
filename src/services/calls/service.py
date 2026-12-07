from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import get_credential_id
from src.core.enums import CallPurpose
from src.core.exceptions import ConflictError, NotFoundError
from src.core.search import Search, SearchPage
from src.models import Call, CallList, Order
from src.services.calls.orders import OrderRows
from src.services.calls.repository import CallRepository
from src.services.calls.schemas import (
    AddedOrdersOut,
    CallIn,
    CallListIn,
    CallListOrderCountsOut,
    CallListOrderFilter,
    CallListOrderOut,
    CallListOrderQuery,
    CallListOrdersIn,
    CallListOrdersPage,
    CallListOut,
    CallListPreviewOut,
    CallListUpdate,
    CallUpdate,
    ClosedCallListFilter,
    FilterSelection,
    FreeOrderFilter,
    ListedSearchItem,
    OrderIdsIn,
    OrderLineOut,
    PreviewOrderOut,
    PreviewProductOut,
    RemovedOrdersOut,
)


class CallService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = CallRepository(session)

    async def list_lists(
        self, *, credential_ids: list[UUID], managed_credential_ids: list[UUID], caller_id: UUID
    ) -> list[CallListOut]:
        rows = await self._repo.list_summaries(
            credential_ids=credential_ids, managed_credential_ids=managed_credential_ids, caller_id=caller_id
        )
        return [CallListOut(**row) for row in rows]

    async def list_closed(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        filters: ClosedCallListFilter,
        tz: str,
        search: Search,
    ) -> SearchPage[CallListOut]:
        if filters.credential_id is not None:
            credential_ids = [get_credential_id(credential_ids, filters.credential_id)]
        return await self._repo.search_closed(
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
            filters=filters,
            tz=tz,
            search=search,
        )

    async def get_list(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        call_list_id: UUID,
    ) -> CallListOut:
        row = await self._repo.find_summary(
            call_list_id,
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
        )
        if row is None:
            raise NotFoundError("call list not found")
        return CallListOut(**row)

    async def search_listed_orders(
        self, *, credential_ids: list[UUID], managed_credential_ids: list[UUID], caller_id: UUID, search: Search
    ) -> SearchPage[ListedSearchItem]:
        return await self._repo.search_listed_orders(
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
            search=search,
        )

    async def create_list(
        self, *, credential_ids: list[UUID], caller_id: UUID, data: CallListIn, tz: str
    ) -> CallListOut:
        credential_id = get_credential_id(credential_ids, data.selection.credential_id)
        call_list = CallList(
            credential_id=credential_id,
            name=data.name,
            deadline=data.deadline,
            assigned_user_ids=data.assigned_user_ids,
            created_by_user_id=caller_id,
        )
        self._repo.add(call_list)
        await self._session.flush()
        await self._repo.freeze_orders(call_list.id, credential_id, data.selection, tz)
        await self._session.commit()
        return await self._managed_summary(credential_ids, caller_id, call_list.id)

    async def preview_list(
        self, *, credential_ids: list[UUID], filters: FilterSelection, tz: str
    ) -> CallListPreviewOut:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        counts = await self._repo.preview_counts(credential_id, filters, tz)
        total = await self._repo.count_pending(credential_id, filters, tz)
        return CallListPreviewOut(
            **counts,
            capped=counts["matched"] - counts["dropped"] - counts["already_listed"] - counts["excluded"] - total,
            total=total,
            product_count=await self._repo.count_products(credential_id, filters, tz),
        )

    async def search_preview_products(
        self, *, credential_ids: list[UUID], filters: FilterSelection, tz: str, search: Search
    ) -> SearchPage[PreviewProductOut]:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        return await self._repo.search_products(credential_id, filters, tz, search)

    async def search_preview_orders(
        self, *, credential_ids: list[UUID], filters: FilterSelection, tz: str, search: Search
    ) -> SearchPage[PreviewOrderOut]:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        page = await self._repo.search_orders(credential_id, filters, tz, search)
        lines = await self._repo.lines_by_order([order.order_id for order in page.items])
        for order in page.items:
            order.products = [OrderLineOut(**line) for line in lines[order.order_id]]
        return page

    async def search_free_orders(
        self, *, credential_ids: list[UUID], filters: FreeOrderFilter, search: Search
    ) -> SearchPage[PreviewOrderOut]:
        credential_id = get_credential_id(credential_ids, filters.credential_id)
        page = await self._repo.search_free_orders(credential_id, search)
        lines = await self._repo.lines_by_order([order.order_id for order in page.items])
        for order in page.items:
            order.products = [OrderLineOut(**line) for line in lines[order.order_id]]
        return page

    async def update_list(
        self, *, credential_ids: list[UUID], caller_id: UUID, call_list_id: UUID, data: CallListUpdate
    ) -> CallListOut:
        call_list = await self._managed_list(credential_ids, call_list_id)
        if call_list.closed_at is not None:
            raise ConflictError("call list is closed, reopen it first")
        call_list.name = data.name
        call_list.deadline = data.deadline
        call_list.assigned_user_ids = data.assigned_user_ids
        await self._session.commit()
        return await self._managed_summary(credential_ids, caller_id, call_list_id)

    async def add_orders(
        self, *, credential_ids: list[UUID], call_list_id: UUID, data: CallListOrdersIn, tz: str
    ) -> AddedOrdersOut:
        """Caps count the added batch only, since orders already on an open list are never free."""
        call_list = await self._managed_list(credential_ids, call_list_id)
        if call_list.closed_at is not None:
            raise ConflictError("call list is closed, reopen it first")
        if data.selection.credential_id != call_list.credential_id:
            raise ConflictError("selection credential differs from the call list's")
        added = await self._repo.freeze_orders(call_list_id, call_list.credential_id, data.selection, tz)
        await self._session.commit()
        return AddedOrdersOut(added=added)

    async def remove_orders(
        self, *, credential_ids: list[UUID], call_list_id: UUID, data: OrderIdsIn
    ) -> RemovedOrdersOut:
        """Calls stay on the order, so a removed order carries its history into whichever list takes it next."""
        call_list = await self._managed_list(credential_ids, call_list_id)
        if call_list.closed_at is not None:
            raise ConflictError("call list is closed, reopen it first")
        removed = await self._repo.remove_orders(call_list_id, data.order_ids)
        await self._session.commit()
        return RemovedOrdersOut(removed=removed)

    async def close_list(self, *, credential_ids: list[UUID], caller_id: UUID, call_list_id: UUID) -> CallListOut:
        call_list = await self._managed_list(credential_ids, call_list_id)
        if call_list.closed_at is not None:
            raise ConflictError("call list is already closed")
        call_list.closed_at = datetime.now(UTC)
        await self._session.commit()
        return await self._managed_summary(credential_ids, caller_id, call_list_id)

    async def reopen_list(self, *, credential_ids: list[UUID], caller_id: UUID, call_list_id: UUID) -> CallListOut:
        call_list = await self._managed_list(credential_ids, call_list_id)
        if call_list.closed_at is None:
            raise ConflictError("call list is not closed")
        if await self._repo.overlaps_open(call_list_id):
            raise ConflictError("some orders of this list are in another open list")
        call_list.closed_at = None
        await self._session.commit()
        return await self._managed_summary(credential_ids, caller_id, call_list_id)

    async def delete_list(self, *, credential_ids: list[UUID], call_list_id: UUID) -> None:
        call_list = await self._managed_list(credential_ids, call_list_id)
        if await self._repo.has_calls(call_list_id):
            raise ConflictError("call list has logged calls")
        await self._repo.delete_list(call_list)
        await self._session.commit()

    async def list_orders(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        call_list_id: UUID,
        query: CallListOrderQuery,
    ) -> CallListOrdersPage:
        await self.get_list(
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
            call_list_id=call_list_id,
        )
        return await self._listed(call_list_id).page(query)

    async def count_orders(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        call_list_id: UUID,
        filters: CallListOrderFilter,
    ) -> CallListOrderCountsOut:
        await self.get_list(
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
            call_list_id=call_list_id,
        )
        return await self._listed(call_list_id).counts(filters)

    async def get_order(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        call_list_id: UUID,
        order_id: UUID,
    ) -> CallListOrderOut:
        await self.get_list(
            credential_ids=credential_ids,
            managed_credential_ids=managed_credential_ids,
            caller_id=caller_id,
            call_list_id=call_list_id,
        )
        return await self._listed(call_list_id).get(order_id)

    async def list_calls(self, *, credential_ids: list[UUID], order_id: UUID) -> list[Call]:
        await self._order(credential_ids, order_id)
        return await self._repo.list_calls(order_id)

    async def log_call(self, *, credential_ids: list[UUID], caller_id: UUID, order_id: UUID, data: CallIn) -> Call:
        await self._order(credential_ids, order_id)
        if data.call_list_id is not None:
            if not await self._repo.is_listed(data.call_list_id, order_id):
                raise NotFoundError("order is not in that call list")
            if (await self._repo.get_list(data.call_list_id)).closed_at is not None:
                raise ConflictError("call list is closed")
        call = Call(order_id=order_id, agent_user_id=caller_id, **data.model_dump())
        self._repo.add(call)
        await self._session.commit()
        await self._session.refresh(call)
        return call

    async def update_call(
        self,
        *,
        credential_ids: list[UUID],
        managed_credential_ids: list[UUID],
        caller_id: UUID,
        call_id: int,
        data: CallUpdate,
    ) -> Call:
        call = await self._call(credential_ids, call_id)
        if call.agent_user_id != caller_id:
            await self._call(managed_credential_ids, call_id)
        if call.call_list_id is not None and (await self._repo.get_list(call.call_list_id)).closed_at is not None:
            raise ConflictError("call list is closed")
        call.outcome = data.outcome
        call.review_intent = data.review_intent
        call.note = data.note
        await self._session.commit()
        return call

    async def resolve_call(self, *, credential_ids: list[UUID], caller_id: UUID, call_id: int) -> Call:
        call = await self._call(credential_ids, call_id)
        if call.resolved_at is None:
            call.resolved_at = datetime.now(UTC)
            call.resolved_by_user_id = caller_id
            await self._session.commit()
        return call

    def _listed(self, call_list_id: UUID) -> OrderRows:
        return OrderRows(self._session, self._repo.listed_rows(call_list_id), CallPurpose.REVIEW)

    async def _order(self, credential_ids: list[UUID], order_id: UUID) -> Order:
        order = await self._repo.find_order(order_id, credential_ids=credential_ids)
        if order is None:
            raise NotFoundError("order not found")
        return order

    async def _call(self, credential_ids: list[UUID], call_id: int) -> Call:
        call = await self._repo.find_call(call_id, credential_ids=credential_ids)
        if call is None:
            raise NotFoundError("call not found")
        return call

    async def _managed_list(self, credential_ids: list[UUID], call_list_id: UUID) -> CallList:
        call_list = await self._repo.get_list(call_list_id)
        if call_list is None or call_list.credential_id not in credential_ids:
            raise NotFoundError("call list not found")
        return call_list

    async def _managed_summary(self, credential_ids: list[UUID], caller_id: UUID, call_list_id: UUID) -> CallListOut:
        row = await self._repo.find_summary(
            call_list_id, credential_ids=credential_ids, managed_credential_ids=credential_ids, caller_id=caller_id
        )
        return CallListOut(**row)
