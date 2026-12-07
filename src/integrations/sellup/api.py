from abc import abstractmethod
from typing import Protocol
from uuid import UUID

from src.integrations.sellup.schemas import ExpenseCreateRequest, MainCredentials, OrderConfirmationRequest


class MainApi(Protocol):
    """Callers depend on this, so a cache can stand in front of the HTTP client without them knowing."""

    @abstractmethod
    async def fetch_credentials(
        self, *, token: str, organization_id: UUID | None, group_id: UUID | None
    ) -> MainCredentials: ...

    @abstractmethod
    async def create_expense(self, *, token: str, request: ExpenseCreateRequest) -> int: ...

    @abstractmethod
    async def delete_expense_by_source(self, *, token: str, source_key: str) -> None: ...

    @abstractmethod
    async def send_order_answer(self, request: OrderConfirmationRequest) -> None: ...
