from typing import Self
from uuid import UUID

import httpx

from src.core.config import settings
from src.core.exceptions import MainApiRejectedError, MainApiSignatureError, MainApiUnavailableError
from src.integrations.sellup.auth import AgentServiceAuth
from src.integrations.sellup.schemas import (
    ExpenseCreateRequest,
    MainCredentials,
    OrderConfirmationRequest,
)


class MainApiClient:
    """START_SELL_BACK owns grants, so this service asks it on every request instead of mirroring them."""

    def __init__(self, *, base_url: str, timeout: float = 10.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    @classmethod
    def from_settings(cls) -> Self:
        return cls(base_url=settings.main_api_url)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch_credentials(
        self,
        *,
        token: str,
        organization_id: UUID | None,
        group_id: UUID | None,
        client: str | None,
        accounts: list[str] | None,
    ) -> MainCredentials:
        """The web scopes by id and MCP by name; SellUp owns the names, so it resolves them."""
        scope = {"organization_id": organization_id, "group_id": group_id, "client": client, "accounts": accounts}
        response = await self._request(
            "GET",
            "/me/credentials",
            params={key: value for key, value in scope.items() if value is not None},
            headers={"Authorization": f"Bearer {token}"},
        )
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.NOT_FOUND):
            raise MainApiRejectedError(response.json()["detail"], status_code=response.status_code)
        response.raise_for_status()
        return MainCredentials.model_validate(response.json())

    async def fetch_colleagues(self, *, token: str) -> dict[UUID, str]:
        """User names live only in SellUp; someone who lost access is absent, so readers look up with .get."""
        response = await self._request("GET", "/me/colleagues", headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        return {UUID(row["user_id"]): row["name"] for row in response.json()}

    async def create_expense(self, *, token: str, request: ExpenseCreateRequest) -> int:
        response = await self._request(
            "POST",
            "/internal/expenses",
            json=request.model_dump(mode="json"),
            headers={"Authorization": f"Bearer {token}"},
            auth=AgentServiceAuth(),
        )
        self._raise_for_expense(response)
        return response.json()["id"]

    async def delete_expense_by_source(self, *, token: str, source_key: str) -> None:
        response = await self._request(
            "DELETE",
            f"/internal/expenses/source/{source_key}",
            headers={"Authorization": f"Bearer {token}"},
            auth=AgentServiceAuth(),
        )
        self._raise_for_expense(response)

    async def send_order_answer(self, request: OrderConfirmationRequest) -> None:
        response = await self._request(
            "POST", "/internal/orders/confirmation", json=request.model_dump(mode="json"), auth=AgentServiceAuth()
        )
        response.raise_for_status()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json: dict | None = None,
        headers: dict | None = None,
        auth: httpx.Auth | None = None,
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, params=params, json=json, headers=headers, auth=auth)
        except httpx.TransportError as exc:
            raise MainApiUnavailableError(f"{method} {path} -> {exc!r}") from exc
        if response.is_server_error:
            raise MainApiUnavailableError(f"{method} {path} -> {response.status_code}")
        return response

    @staticmethod
    def _raise_for_expense(response: httpx.Response) -> None:
        """401 here is the shared secret, not the admin's session, so it must not log the browser out."""
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise MainApiSignatureError(response.json()["detail"])
        if response.is_client_error:
            raise MainApiRejectedError(response.json()["detail"], status_code=response.status_code)
        response.raise_for_status()
