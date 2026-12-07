from collections.abc import Mapping
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import RowMapping, Subquery
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.enums import CallListFlag, CallPurpose, CallState
from src.core.exceptions import NotFoundError
from src.services.calls.repository import CallRepository
from src.services.calls.schemas import (
    CallListOrderCountsOut,
    CallListOrderFilter,
    CallListOrderOut,
    CallListOrderQuery,
    CallListOrdersPage,
    CallOut,
    ConfirmationOut,
    DispatchOut,
    OrderConversationOut,
    OrderLineOut,
    VoucherPromiseOut,
)


def _opt[T: BaseModel](model: type[T], rows: Mapping[UUID, object], order_id: UUID) -> T | None:
    return model.model_validate(rows[order_id]) if order_id in rows else None


class OrderRows:
    """A page, its counts and one row read the same subquery, so every queue over orders shares one presenter."""

    def __init__(self, session: AsyncSession, rows: Subquery, purpose: CallPurpose) -> None:
        self._repo = CallRepository(session)
        self._rows = rows
        self._purpose = purpose

    async def page(self, query: CallListOrderQuery) -> CallListOrdersPage:
        located = await self._repo.locate_orders(self._rows, query)
        position = located["position"]
        offset = query.offset if position is None else (position - 1) // query.limit * query.limit
        items = await self._outs(await self._repo.list_orders(self._rows, query, offset=offset))
        return CallListOrdersPage(items=items, total=located["total"], offset=offset)

    async def counts(self, filters: CallListOrderFilter) -> CallListOrderCountsOut:
        row = await self._repo.count_orders(self._rows, filters)
        return CallListOrderCountsOut(
            states={state: row[state] for state in CallState},
            total=row["total"],
            flags={flag: row[flag] for flag in CallListFlag},
        )

    async def get(self, order_id: UUID) -> CallListOrderOut:
        row = await self._repo.find_order_row(self._rows, order_id)
        if row is None:
            raise NotFoundError("order is not in that list")
        [order] = await self._outs([row])
        return order

    async def _outs(self, rows: list[RowMapping]) -> list[CallListOrderOut]:
        order_ids = [row["order_id"] for row in rows]
        lines = await self._repo.lines_by_order(order_ids)
        dispatches = await self._repo.dispatches_by_order(order_ids)
        last_calls = await self._repo.last_call_by_order(order_ids, self._purpose)
        promises = await self._repo.promise_by_order(order_ids)
        conversations = await self._repo.conversation_by_order(order_ids)
        confirmations = await self._repo.confirmation_by_order(order_ids)
        return [
            CallListOrderOut(
                **row,
                products=[OrderLineOut(**line) for line in lines[row["order_id"]]],
                dispatches=[DispatchOut(**dispatch) for dispatch in dispatches[row["order_id"]]],
                last_call=_opt(CallOut, last_calls, row["order_id"]),
                voucher_promise=_opt(VoucherPromiseOut, promises, row["order_id"]),
                conversation=_opt(OrderConversationOut, conversations, row["order_id"]),
                confirmation=_opt(ConfirmationOut, confirmations, row["order_id"]),
            )
            for row in rows
        ]
