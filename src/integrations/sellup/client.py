import hashlib
from typing import Self
from uuid import UUID

import httpx

from src.core.config import settings
from src.core.exceptions import MainApiRejectedError, MainApiSignatureError, MainApiUnavailableError
from src.core.redis import RedisManager
from src.integrations.sellup.api import MainApi
from src.integrations.sellup.auth import AgentServiceAuth
from src.integrations.sellup.schemas import (
    ExpenseCreateRequest,
    MainCredentials,
    OrderConfirmationRequest,
)


class MainApiClient(MainApi):
    """START_SELL_BACK owns grants, so this service asks it on every request instead of mirroring them."""

    def __init__(self, *, base_url: str, timeout: float = 10.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    @classmethod
    def from_settings(cls) -> Self:
        return cls(base_url=settings.main_api_url)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch_credentials(
        self, *, token: str, organization_id: UUID | None, group_id: UUID | None
    ) -> MainCredentials:
        scope = {"organization_id": organization_id, "group_id": group_id}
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


class CachedMainApiClient(MainApi):
    """Every authenticated request needs the caller's grants, so repeats are answered from Redis, not SellUp."""

    def __init__(self, main_api: MainApi, redis: RedisManager) -> None:
        self._main_api = main_api
        self._redis = redis

    async def fetch_credentials(
        self, *, token: str, organization_id: UUID | None, group_id: UUID | None
    ) -> MainCredentials:
        token_digest = hashlib.sha256(token.encode()).hexdigest()
        cached = await self._redis.find_main_credentials(token_digest, organization_id, group_id)
        if cached is not None:
            return MainCredentials.model_validate(cached)
        body = await self._main_api.fetch_credentials(token=token, organization_id=organization_id, group_id=group_id)
        await self._redis.store_main_credentials(token_digest, organization_id, group_id, body.model_dump(mode="json"))
        return body

    async def create_expense(self, *, token: str, request: ExpenseCreateRequest) -> int:
        return await self._main_api.create_expense(token=token, request=request)

    async def delete_expense_by_source(self, *, token: str, source_key: str) -> None:
        await self._main_api.delete_expense_by_source(token=token, source_key=source_key)

    async def send_order_answer(self, request: OrderConfirmationRequest) -> None:
        await self._main_api.send_order_answer(request)
